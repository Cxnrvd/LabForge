"""Faults you can inject into one running machine, and undo again.

Five kinds: stop a service, fill the disk, cut the network, drift the clock, spike the CPU.
Each one is a pair of shell scripts, the fault and its undo. The undo also runs by itself
after the chosen time, started inside the machine so it still fires if the monitor is closed.
Active faults are kept in ``faults.json`` in the lab workspace.
"""

from __future__ import annotations

import json
import re
import shlex
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from labforge_core.services import machine_ops
from labforge_core.services.machine_ops import MachineOpError, check_hostname

MIN_SECONDS = 5
MAX_SECONDS = 3600
_SERVICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._-]{0,63}$")
_FILE = "faults.json"
_MARK = "labforge-fault"


@dataclass(frozen=True)
class FaultKind:
    id: str
    label: str
    summary: str
    param: str | None  # name of the one parameter, or None
    param_label: str = ""
    default: str = ""


KINDS: dict[str, FaultKind] = {
    "stop-service": FaultKind("stop-service", "Stop a service", "Stops one service on the machine, then starts it again.", "service", "Service name", "apache2"),
    "fill-disk": FaultKind("fill-disk", "Fill the disk", "Writes a large file to /var/tmp until it is undone.", "megabytes", "Size in MB", "512"),
    "cut-link": FaultKind("cut-link", "Cut the network", "Drops all lab traffic to and from the machine. A shell over the network may drop too.", None),
    "drift-clock": FaultKind("drift-clock", "Drift the clock", "Moves the machine's clock forward, then back by the same amount.", "seconds", "Seconds ahead", "3600"),
    "spike-cpu": FaultKind("spike-cpu", "Spike the CPU", "Runs a busy loop on every core.", None),
}


def catalog() -> list[dict[str, Any]]:
    return [
        {"id": k.id, "label": k.label, "summary": k.summary, "param": k.param, "param_label": k.param_label, "default": k.default}
        for k in KINDS.values()
    ]


def _clean_param(kind: FaultKind, value: str | None) -> str:
    if kind.param is None:
        return ""
    raw = (value or kind.default).strip()
    if kind.id == "stop-service":
        if not _SERVICE_RE.match(raw):
            raise MachineOpError("That is not a service name")
        return raw
    if not raw.isdigit():
        raise MachineOpError(f"{kind.param_label} must be a whole number")
    number = int(raw)
    limit = 20_000 if kind.id == "fill-disk" else 86_400
    if not 1 <= number <= limit:
        raise MachineOpError(f"{kind.param_label} must be between 1 and {limit}")
    return str(number)


def scripts(kind_id: str, param: str) -> tuple[str, str]:
    """The shell for the fault and for undoing it."""
    if kind_id == "stop-service":
        svc = shlex.quote(param)
        stop = f"systemctl stop {svc} 2>/dev/null || service {svc} stop 2>/dev/null || pkill -x {svc}"
        start = f"systemctl start {svc} 2>/dev/null || service {svc} start 2>/dev/null || true"
        return stop, start
    if kind_id == "fill-disk":
        target = f"/var/tmp/{_MARK}.fill"
        return (f"fallocate -l {param}M {target} 2>/dev/null || dd if=/dev/zero of={target} bs=1M count={param} 2>/dev/null",
                f"rm -f {target}")
    if kind_id == "cut-link":
        add = "iptables -I INPUT -j DROP && iptables -I OUTPUT -j DROP"
        remove = "iptables -D INPUT -j DROP; iptables -D OUTPUT -j DROP; true"
        return add, remove
    if kind_id == "drift-clock":
        return (f"date -s @$(( $(date +%s) + {param} ))", f"date -s @$(( $(date +%s) - {param} ))")
    if kind_id == "spike-cpu":
        loop = f"for i in $(seq 1 $(nproc)); do nohup sh -c 'while :; do :; done # {_MARK}-cpu' >/dev/null 2>&1 & done"
        # Minimal images have no pkill, so find the loops through /proc. The pattern is written
        # c[p]u so this very command line does not match itself.
        kill = ("for d in /proc/[0-9]*; do p=${d#/proc/}; [ \"$p\" = \"$$\" ] && continue; "
                f"tr '\\000' ' ' < \"$d/cmdline\" 2>/dev/null | grep -q '{_MARK}-c[p]u' && kill \"$p\" 2>/dev/null; done; true")
        return loop, kill
    raise MachineOpError(f"Unknown fault {kind_id!r}")


def _store(workspace: Path) -> dict[str, list[dict[str, Any]]]:
    try:
        data = json.loads((workspace / _FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(workspace: Path, data: dict[str, list[dict[str, Any]]]) -> None:
    (workspace / _FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")


def active(workspace: Path, hostname: str | None = None, *, now: float | None = None) -> dict[str, list[dict[str, Any]]]:
    """Faults that have not run out yet, by machine."""
    t = time.time() if now is None else now
    out: dict[str, list[dict[str, Any]]] = {}
    for host, rows in _store(workspace).items():
        if hostname is not None and host != hostname:
            continue
        live = [r for r in rows if float(r.get("ends", 0)) > t]
        if live:
            out[host] = live
    return out


def inject(workspace: Path, hostname: str, kind_id: str, value: str | None, seconds: int, *, use_docker: bool) -> dict[str, Any]:
    check_hostname(hostname)
    kind = KINDS.get(kind_id)
    if kind is None:
        raise MachineOpError(f"Unknown fault {kind_id!r}")
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise MachineOpError(f"Undo after must be between {MIN_SECONDS} and {MAX_SECONDS} seconds")
    param = _clean_param(kind, value)
    if any(r["kind"] == kind_id for r in active(workspace, hostname).get(hostname, [])):
        raise MachineOpError(f"{hostname} already has this fault running. Undo it first")
    fault, undo = scripts(kind_id, param)
    # The timer starts first and lives in its own session so it outlasts this shell.
    timer = f"nohup setsid sh -c {shlex.quote(f'sleep {seconds}; {undo}')} >/dev/null 2>&1 &"
    # The subshell makes a failing `a && b` fault count as a failure (set -e skips those).
    script = f"set -e\n( {fault}\n) || {{ echo 'the fault could not be applied' >&2; exit 1; }}\n{timer}\necho applied\n"
    proc = machine_ops._run(workspace, hostname, script, use_docker=use_docker, timeout=60)
    if proc.returncode != 0 or "applied" not in (proc.stdout or ""):
        raise MachineOpError(machine_ops._tail(proc) or f"Could not inject {kind.label.lower()} on {hostname}")
    now = time.time()
    record = {"id": uuid.uuid4().hex[:8], "kind": kind_id, "label": kind.label, "param": param,
              "started": now, "ends": now + seconds}
    data = _store(workspace)
    data.setdefault(hostname, []).append(record)
    _save(workspace, data)
    return record


def undo(workspace: Path, hostname: str, *, use_docker: bool) -> int:
    """Undo every fault on a machine now. Returns how many were undone."""
    check_hostname(hostname)
    live = active(workspace, hostname).get(hostname, [])
    for row in live:
        _fault, undo_script = scripts(row["kind"], row.get("param", ""))
        proc = machine_ops._run(workspace, hostname, undo_script + "\n", use_docker=use_docker, timeout=60)
        if proc.returncode != 0:
            raise MachineOpError(machine_ops._tail(proc) or f"Could not undo {row['label'].lower()} on {hostname}")
    data = _store(workspace)
    data.pop(hostname, None)
    _save(workspace, data)
    return len(live)

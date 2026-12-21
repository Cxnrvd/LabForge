"""Run the Vulnerability Pack checks (verify/<host>.sh) inside a built lab's machines.

The scripts are written by the generators next to the Vagrantfile / compose file. Each check
is read-only (an HTTP request to localhost, a file or version check, a port probe); none of
them exploits anything. Results are kept in ``<workspace>/.labforge-verify.json`` so the
monitor can show them without re-running.
"""

from __future__ import annotations

import base64
import json
import shlex
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig

from labforge_core.packs.render import check_names, parse_verify_output, plan_topology

RESULTS_FILE = ".labforge-verify.json"


def _run_docker(workspace: Path, host: str, script: str, timeout: int) -> subprocess.CompletedProcess[str]:
    from labforge_core.services import docker_runtime

    project = docker_runtime.read_project(workspace) or ""
    argv = ["docker", "compose", "-p", project, "exec", "-T", "-u", "0", host, "sh", "-s"]
    # Send bytes: in text mode Windows turns every "\n" into "\r\n", and the shell in the
    # container then trips over the carriage returns.
    raw = subprocess.run(argv, input=script.encode("utf-8"), cwd=str(workspace), capture_output=True,
                         timeout=timeout, check=False)
    return subprocess.CompletedProcess(
        raw.args, raw.returncode,
        raw.stdout.decode("utf-8", errors="replace"), raw.stderr.decode("utf-8", errors="replace"))


def _run_vm(workspace: Path, host: str, script: str, timeout: int) -> subprocess.CompletedProcess[str]:
    from labforge_core.services.build_runner import guest_exec

    encoded = base64.b64encode(script.encode()).decode()
    return guest_exec(workspace, host, f"echo {encoded} | base64 -d | sudo sh", timeout=timeout)


def run_in_machine(workspace: Path, host: str, script: str, *, use_docker: bool,
                   timeout: int) -> subprocess.CompletedProcess[str]:
    """Run a POSIX sh script as root inside a lab machine (container exec or SSH)."""
    runner = _run_docker if use_docker else _run_vm
    return runner(workspace, host, script, timeout)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def run_verify(workspace: Path, *, use_docker: bool, hostnames: list[str] | None = None,
               only: tuple[str, str] | None = None, timeout: int = 240) -> dict[str, Any]:
    """Run the checks on all machines, on some, or (with ``only`` = (pack, check)) on one check.

    Each result carries when it ran, how long it took and how many tries a failure got. A run
    of part of the lab keeps the other results as they were.
    """
    verify_dir = workspace / "verify"
    hosts: dict[str, Any] = {}
    previous = read_verify(workspace) or {}
    prev_hosts: dict[str, Any] = dict(previous.get("hosts") or {})
    if hostnames:
        hosts.update({h: v for h, v in prev_hosts.items() if h not in hostnames})
    for path in sorted(verify_dir.glob("*.sh")) if verify_dir.is_dir() else []:
        host = path.stem
        if hostnames and host not in hostnames:
            continue
        script = path.read_text(encoding="utf-8")
        if only:
            script = f"LF_ONLY={shlex.quote(only[0] + chr(9) + only[1])}\nexport LF_ONLY\n{script}"
        started = time.monotonic()
        ran_at = _now()
        try:
            runner = _run_docker if use_docker else _run_vm
            proc = runner(workspace, host, script, timeout)
        except subprocess.TimeoutExpired:
            hosts[host] = {"status": "error", "checks": [], "ran_at": ran_at,
                           "error": f"checks did not finish within {timeout}s"}
            continue
        except OSError as exc:
            hosts[host] = {"status": "error", "checks": [], "ran_at": ran_at, "error": str(exc)}
            continue
        took_ms = int((time.monotonic() - started) * 1000)
        checks = parse_verify_output(proc.stdout or "")
        for c in checks:
            c["ran_at"] = ran_at
        if not checks:
            tail = ((proc.stderr or "") + (proc.stdout or "")).strip()[-400:]
            hosts[host] = {"status": "error", "checks": [], "ran_at": ran_at,
                           "error": tail or f"could not run checks (exit {proc.returncode})"}
            continue
        if only:
            # Replace just that check in the last results for this machine.
            old = [c for c in (prev_hosts.get(host) or {}).get("checks", [])
                   if (c["pack"], c["check"]) != only]
            checks = old + checks
        failed = any(c["status"] != "ok" for c in checks)
        hosts[host] = {"status": "failed" if failed else "ok", "checks": checks, "error": None,
                       "ran_at": ran_at, "took_ms": took_ms}
    result = {"ran_at": _now(), "hosts": hosts}
    (workspace / RESULTS_FILE).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def read_verify(workspace: Path) -> dict[str, Any] | None:
    path = workspace / RESULTS_FILE
    if not path.exists():
        return None
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def pack_summary(topology: LabConfig) -> dict[str, list[dict[str, Any]]]:
    """hostname -> the packs it runs, for the monitor (no params with secrets)."""
    out: dict[str, list[dict[str, Any]]] = {}
    plans = plan_topology(topology)
    for node in topology.nodes:
        plan = plans.get(node.id)
        if plan is None or not plan.uses:
            continue
        rows = []
        for use in plan.uses:
            spec = use.pack.spec
            secret = {k for k, v in spec.params.items() if v.type == "secret"}
            rows.append({
                "pack_id": spec.id,
                "title": spec.title,
                "kind": spec.kind,
                "fidelity": spec.fidelity,
                "cves": spec.cves,
                "source": use.source,
                "provided_by_role": use.satisfied_by_role,
                "params": {k: v for k, v in use.params.items() if k not in secret},
                "exposes": [e.model_dump() for e in spec.exposes],
                "telemetry": spec.telemetry,
                "notes": spec.notes,
                "checks": len(spec.verify),
                "check_names": check_names(node, topology, use),
            })
        out[node.config.hostname] = rows
    return out


def machine_info(topology: LabConfig) -> dict[str, dict[str, Any]]:
    """hostname -> address and whether checks can run there (Windows machines report through evidence)."""
    from labforge_core.packs.render import is_windows_node

    return {
        n.config.hostname: {"ip": n.config.ip, "windows": is_windows_node(n)}
        for n in topology.nodes
    }

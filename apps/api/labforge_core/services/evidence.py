"""Evidence you can pull from one running Linux machine: a process list and a triage bundle.

Both run read-only commands inside the machine. The triage bundle is a gzip tar of the usual
first-look files and command output, sent back as one download.
"""

from __future__ import annotations

import base64
import binascii
from pathlib import Path
from typing import Any

from labforge_core.services import machine_ops
from labforge_core.services.machine_ops import MAX_DOWNLOAD_BYTES, MachineOpError, check_hostname

# Minimal images have no `ps`, so fall back to reading /proc: pid, ppid, uid, cpu and ram (not known), "-", command.
_PS = r"""
if command -v ps >/dev/null 2>&1; then
  ps -eo pid=,ppid=,user=,pcpu=,pmem=,etime=,args= --sort=-pcpu 2>/dev/null | head -n 200
else
  for d in /proc/[0-9]*; do
    pid=${d#/proc/}
    ppid=$(sed -n 's/^PPid:[[:space:]]*//p' "$d/status" 2>/dev/null)
    uid=$(sed -n 's/^Uid:[[:space:]]*\([0-9]*\).*/\1/p' "$d/status" 2>/dev/null)
    cmd=$(tr '\000' ' ' < "$d/cmdline" 2>/dev/null)
    [ -n "$cmd" ] || cmd=$(sed -n 's/^Name:[[:space:]]*//p' "$d/status" 2>/dev/null)
    [ -n "$ppid" ] && echo "$pid $ppid uid:${uid:-?} 0.0 0.0 - $cmd"
  done | head -n 200
fi
"""


def parse_ps(text: str) -> list[dict[str, Any]]:
    """Rows of ``pid ppid user cpu mem elapsed command`` into dicts. Bad lines are skipped."""
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        parts = line.split(None, 6)
        if len(parts) < 7 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        try:
            cpu, mem = float(parts[3]), float(parts[4])
        except ValueError:
            continue
        rows.append({"pid": int(parts[0]), "ppid": int(parts[1]), "user": parts[2], "cpu": cpu, "mem": mem,
                     "elapsed": parts[5], "command": parts[6][:300]})
    return rows


def processes(workspace: Path, hostname: str, *, use_docker: bool) -> list[dict[str, Any]]:
    check_hostname(hostname)
    proc = machine_ops._run(workspace, hostname, _PS + "\n", use_docker=use_docker, timeout=30)
    if proc.returncode != 0 and not (proc.stdout or "").strip():
        raise MachineOpError(machine_ops._tail(proc) or f"Could not list the processes on {hostname}")
    return parse_ps(proc.stdout or "")


# Every command is best effort: a machine without `ss` or `last` still gives the rest.
_TRIAGE = r"""
d=$(mktemp -d /tmp/triage.XXXXXX) || exit 2
{ date -u; uname -a; id; } > "$d/system.txt" 2>&1
ps -eo pid,ppid,user,pcpu,pmem,etime,args > "$d/processes.txt" 2>&1
(ss -tulpn || netstat -tulpn) > "$d/listening.txt" 2>&1
(ip addr || ifconfig) > "$d/network.txt" 2>&1
last -n 50 > "$d/logins.txt" 2>&1
cp /etc/passwd /etc/group /etc/hosts "$d/" 2>/dev/null
(crontab -l; ls -la /etc/cron* ) > "$d/cron.txt" 2>&1
for f in /var/log/auth.log /var/log/secure /var/log/syslog /var/log/messages; do
  [ -f "$f" ] && tail -n 500 "$f" > "$d/$(basename "$f").tail" 2>&1
done
tar -C "$d" -czf "$d.tgz" . 2>/dev/null
base64 < "$d.tgz"
rm -rf "$d" "$d.tgz"
"""


def triage(workspace: Path, hostname: str, *, use_docker: bool) -> bytes:
    """A gzip tar of first-look evidence from the machine."""
    check_hostname(hostname)
    proc = machine_ops._run(workspace, hostname, _TRIAGE, use_docker=use_docker, timeout=120)
    if proc.returncode != 0:
        raise MachineOpError(machine_ops._tail(proc) or f"Could not collect evidence from {hostname}")
    try:
        data = base64.b64decode("".join((proc.stdout or "").split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise MachineOpError("The machine sent back something that is not an archive") from exc
    if not data:
        raise MachineOpError(f"{hostname} returned no evidence")
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise MachineOpError("The evidence bundle is too big to download here")
    return data

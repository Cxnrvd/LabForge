"""Compare two Docker snapshots of a machine (or a snapshot and the machine as it is now).

A manifest is the sha256 of every regular file in the folders a lab user changes. The diff lists
added, removed and modified files, plus accounts added or removed, taken from /etc/passwd.
Docker labs only: a VM snapshot has to be booted to be read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from labforge_core.services import machine_ops, snapshots
from labforge_core.services.machine_ops import MachineOpError, check_hostname

CURRENT = "current"
MAX_FILES = 20000
_DIRS = "/etc /home /root /opt /srv /tmp /usr/local /var/www /var/spool"
_SCRIPT = (
    f"find {_DIRS} -xdev -type f -size -2000k 2>/dev/null | head -n {MAX_FILES} | while IFS= read -r f; do "
    'h=$(sha256sum "$f" 2>/dev/null | cut -d" " -f1); [ -n "$h" ] && printf "%s  %s\\n" "$h" "$f"; done'
)


def parse_manifest(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        h, _, path = line.partition("  ")
        if len(h) == 64 and path.startswith("/"):
            out[path] = h
    return out


def users_from(files: dict[str, str], passwd: str) -> set[str]:
    return {ln.split(":", 1)[0] for ln in passwd.splitlines() if ":" in ln and not ln.startswith("#")}


def diff_manifests(a: dict[str, str], b: dict[str, str]) -> dict[str, list[str]]:
    return {
        "added": sorted(set(b) - set(a)),
        "removed": sorted(set(a) - set(b)),
        "modified": sorted(p for p in set(a) & set(b) if a[p] != b[p]),
    }


def _read(workspace: Path, hostname: str, snapshot: str) -> tuple[dict[str, str], set[str]]:
    script = _SCRIPT + '\necho "---PASSWD---"; cat /etc/passwd 2>/dev/null\n'
    if snapshot == CURRENT:
        proc = machine_ops._run(workspace, hostname, script, use_docker=True, timeout=120)
    else:
        snapshots.check_snapshot_name(snapshot)
        ref = f"{snapshots._repo(snapshots._project(workspace), hostname)}:{snapshot}"
        proc = snapshots._docker(workspace, ["run", "--rm", "--network", "none", "--entrypoint", "sh", ref, "-c", script], timeout=180)
    if proc.returncode != 0:
        raise MachineOpError(machine_ops._tail(proc) or f"Could not read {snapshot} of {hostname}")
    files_part, _, passwd = (proc.stdout or "").partition("---PASSWD---")
    files = parse_manifest(files_part)
    return files, users_from(files, passwd)


def compare(workspace: Path, hostname: str, before: str, after: str, *, use_docker: bool) -> dict[str, Any]:
    check_hostname(hostname)
    if not use_docker:
        raise MachineOpError("Comparing snapshots works on Docker labs only for now")
    if before == after:
        raise MachineOpError("Pick two different snapshots")
    fa, ua = _read(workspace, hostname, before)
    fb, ub = _read(workspace, hostname, after)
    d = diff_manifests(fa, fb)
    users = {"added": sorted(ub - ua), "removed": sorted(ua - ub)}
    return {"host": hostname, "before": before, "after": after, "files": d, "users": users,
            "summary": {"added": len(d["added"]), "removed": len(d["removed"]), "modified": len(d["modified"]), "users_added": len(users["added"])}}


def ioc_list(result: dict[str, Any]) -> str:
    """Paths and accounts that appeared or changed, one per line, for a detection or an answer key."""
    lines = [f"file {p}" for p in result["files"]["added"] + result["files"]["modified"]]
    lines += [f"user {u}" for u in result["users"]["added"]]
    return "\n".join(lines) + ("\n" if lines else "")

"""Evidence kept for a lab: what was collected from which machine, with size and sha256.

Files live in ``<workspace>/evidence/`` and the list in ``evidence/index.json``.
Collecting runs synchronously, so a record is ``ready`` or the call fails (nothing is kept).
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from pathlib import Path
from typing import Any

from labforge_core.services import evidence
from labforge_core.services.machine_ops import MachineOpError, check_hostname

KINDS = {
    "triage": ("Triage collection", "triage.tar.gz"),
    "processes": ("Process list", "processes.json"),
    "capture": ("Packet capture", "capture.pcap"),
    "recording": ("Terminal recording", "session.cast"),
}


def _dir(workspace: Path) -> Path:
    d = workspace / "evidence"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load(workspace: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads((workspace / "evidence" / "index.json").read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(workspace: Path, rows: list[dict[str, Any]]) -> None:
    (_dir(workspace) / "index.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")


def list_items(workspace: Path, host: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
    return [r for r in _load(workspace) if (host is None or r["host"] == host) and (kind is None or r["kind"] == kind)]


def collect(workspace: Path, hostname: str, kind: str, *, use_docker: bool) -> dict[str, Any]:
    check_hostname(hostname)
    if kind not in KINDS or kind in ("capture", "recording"):
        raise MachineOpError(f"{kind!r} cannot be collected yet")
    label, suffix = KINDS[kind]
    if kind == "triage":
        data = evidence.triage(workspace, hostname, use_docker=use_docker)
    elif kind == "processes":
        data = json.dumps(evidence.processes(workspace, hostname, use_docker=use_docker), indent=2).encode()
    return add(workspace, hostname, kind, label, suffix, data)


def add(workspace: Path, hostname: str, kind: str, label: str, suffix: str, data: bytes, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    eid = uuid.uuid4().hex[:10]
    name = f"{eid}-{hostname}-{suffix}"
    (_dir(workspace) / name).write_bytes(data)
    rec = {"id": eid, "host": hostname, "kind": kind, "item": label, "file": name, "size": len(data),
           "sha256": hashlib.sha256(data).hexdigest(), "collected": time.time(), "status": "ready", **(extra or {})}
    _save(workspace, [rec, *_load(workspace)])
    return rec


def read(workspace: Path, eid: str) -> tuple[dict[str, Any], bytes]:
    for r in _load(workspace):
        if r["id"] == eid:
            try:
                return r, (_dir(workspace) / r["file"]).read_bytes()
            except OSError as exc:
                raise MachineOpError("The evidence file is missing") from exc
    raise MachineOpError("There is no such evidence item")


def delete(workspace: Path, eid: str) -> bool:
    rows = _load(workspace)
    keep = [r for r in rows if r["id"] != eid]
    if len(keep) == len(rows):
        return False
    for r in rows:
        if r["id"] == eid:
            (_dir(workspace) / r["file"]).unlink(missing_ok=True)
    _save(workspace, keep)
    return True

"""The lab journal: notes written while working a lab, stored in ``<workspace>/journal.json``."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labforge_core.services.machine_ops import MachineOpError

_TECH = re.compile(r"^T\d{4}(\.\d{3})?$")
MAX_BODY = 50_000


def _load(workspace: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads((workspace / "journal.json").read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(workspace: Path, rows: list[dict[str, Any]]) -> None:
    (workspace / "journal.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")


def _clean(title: str, body: str, machine: str | None, techniques: list[str]) -> dict[str, Any]:
    title = title.strip()
    if not title or len(title) > 120:
        raise MachineOpError("Give the entry a title of up to 120 characters")
    if len(body) > MAX_BODY:
        raise MachineOpError("That entry is too long")
    bad = [t for t in techniques if not _TECH.match(t)]
    if bad:
        raise MachineOpError(f"{bad[0]!r} is not an ATT&CK technique id such as T1190")
    return {"title": title, "body": body, "machine": machine or None, "techniques": list(dict.fromkeys(techniques))[:20]}


def list_entries(workspace: Path) -> list[dict[str, Any]]:
    return sorted(_load(workspace), key=lambda e: -e["created"])


def create(workspace: Path, title: str, body: str, machine: str | None, techniques: list[str]) -> dict[str, Any]:
    now = time.time()
    entry = {"id": uuid.uuid4().hex[:10], "created": now, "updated": now, **_clean(title, body, machine, techniques)}
    _save(workspace, [*_load(workspace), entry])
    return entry


def update(workspace: Path, eid: str, title: str, body: str, machine: str | None, techniques: list[str]) -> dict[str, Any] | None:
    rows = _load(workspace)
    for e in rows:
        if e["id"] == eid:
            e.update(_clean(title, body, machine, techniques), updated=time.time())
            _save(workspace, rows)
            return e
    return None


def delete(workspace: Path, eid: str) -> bool:
    rows = _load(workspace)
    keep = [e for e in rows if e["id"] != eid]
    if len(keep) == len(rows):
        return False
    _save(workspace, keep)
    return True


def to_markdown(workspace: Path, lab_name: str) -> str:
    out = [f"# {lab_name}: journal", ""]
    for e in sorted(_load(workspace), key=lambda e: e["created"]):
        stamp = datetime.fromtimestamp(e["created"], UTC).strftime("%Y-%m-%d %H:%M UTC")
        out += [f"## {e['title']}", f"*{stamp}*" + (f" · {e['machine']}" if e.get("machine") else ""), ""]
        if e.get("techniques"):
            out += ["ATT&CK: " + ", ".join(e["techniques"]), ""]
        out += [e["body"], ""]
    return "\n".join(out).rstrip() + "\n"

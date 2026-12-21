"""A lab's guided walkthrough: steps in ``<workspace>/guide.json``, progress in ``guide-progress.json``.

A template that ships a guide writes ``guide.json`` into the workspace:
``{"title": "...", "steps": [{"id": "s1", "title": "...", "body": "...", "hint": "...", "commands": [{"host": "kali", "command": "nmap -sV 10.10.0.10"}]}]}``
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load(workspace: Path) -> dict[str, Any] | None:
    doc = _read(workspace / "guide.json")
    if not isinstance(doc, dict) or not isinstance(doc.get("steps"), list):
        return None
    steps = []
    for i, s in enumerate(doc["steps"]):
        if isinstance(s, dict) and s.get("title"):
            steps.append({"id": str(s.get("id") or f"s{i + 1}"), "title": str(s["title"]), "body": str(s.get("body") or ""),
                          "hint": str(s.get("hint") or ""),
                          "commands": [{"host": str(c.get("host") or ""), "command": str(c.get("command") or "")}
                                       for c in s.get("commands") or [] if isinstance(c, dict) and c.get("command")]})
    if not steps:
        return None
    done = _read(workspace / "guide-progress.json")
    ids = {s["id"] for s in steps}
    return {"title": str(doc.get("title") or "Guide"), "steps": steps,
            "done": [d for d in (done if isinstance(done, list) else []) if d in ids]}


def set_done(workspace: Path, step_id: str, done: bool) -> list[str] | None:
    g = load(workspace)
    if g is None or step_id not in {s["id"] for s in g["steps"]}:
        return None
    cur = [d for d in g["done"] if d != step_id] + ([step_id] if done else [])
    (workspace / "guide-progress.json").write_text(json.dumps(cur), encoding="utf-8")
    return cur

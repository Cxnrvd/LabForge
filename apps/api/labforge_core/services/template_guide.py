"""Guided walkthroughs that ship with a bundled template.

A guide is a file ``guides/<template-id>.guide.json`` next to the template files, in the format that
``services/guide.py`` reads. When a lab is built from that template the file is copied into the lab's
workspace as ``guide.json``, and the Guide tab on the monitor page picks it up.
"""

from __future__ import annotations

import json
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Any

from labforge_core.settings import get_settings


def _path(template_id: str) -> Path | None:
    if not template_id or "/" in template_id or "\\" in template_id or template_id.startswith("."):
        return None
    return get_settings().templates_dir / "guides" / f"{template_id}.guide.json"


@lru_cache(maxsize=64)
def _valid(path: str, mtime: float) -> bool:
    """A guide counts only if it has a title for every step. Checked once per file change."""
    try:
        doc: Any = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    steps = doc.get("steps") if isinstance(doc, dict) else None
    return isinstance(steps, list) and bool(steps) and all(isinstance(s, dict) and s.get("title") for s in steps)


def has_guide(template_id: str) -> bool:
    p = _path(template_id)
    try:
        return bool(p and p.is_file() and _valid(str(p), p.stat().st_mtime))
    except OSError:
        return False


def copy_into(template_id: str, workspace: Path) -> bool:
    """Put the template's guide in a new lab's workspace. Returns whether there was one."""
    if not has_guide(template_id):
        return False
    p = _path(template_id)
    assert p is not None
    shutil.copyfile(p, workspace / "guide.json")
    return True

"""Tabletop exercises: a discussion run with no lab.

A facilitator writes a list of messages ("injects") with a time offset, then runs the exercise: sends
messages when the room is ready, writes down the decisions the team makes, and exports the notes.
Each exercise is one JSON file in ``<config>/tabletops``. Nothing here starts a machine. Starter
exercises ship read-only under ``packages/schema/tabletops/`` and are cloned into the user's own
space with :func:`clone_bundled`.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labforge_core.services.workspace import config_dir

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_BUNDLED_DIR = Path(__file__).resolve().parents[3].parent / "packages" / "schema" / "tabletops"

MAX_MESSAGES = 60
MAX_PROMPTS = 20
MAX_DECISIONS = 500
_ID = re.compile(r"^[0-9a-f]{12}$")


class TabletopError(ValueError):
    pass


class NotFound(LookupError):
    pass


def _dir() -> Path:
    return config_dir() / "tabletops"


def _path(tid: str) -> Path:
    if not _ID.match(tid):
        raise NotFound(tid)
    return _dir() / f"{tid}.json"


def _read(tid: str) -> dict[str, Any]:
    try:
        doc = json.loads(_path(tid).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotFound(tid) from exc
    if not isinstance(doc, dict):
        raise NotFound(tid)
    return doc


def _write(doc: dict[str, Any]) -> None:
    _dir().mkdir(parents=True, exist_ok=True)
    tmp = _path(doc["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(_path(doc["id"]))


def _clean_text(value: Any, field: str, *, limit: int, required: bool = False) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise TabletopError(f"{field} is required")
    if len(text) > limit:
        raise TabletopError(f"{field} is too long (limit {limit} characters)")
    return text


def _clean_messages(raw: Any, old: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise TabletopError("Add at least one message")
    if len(raw) > MAX_MESSAGES:
        raise TabletopError(f"At most {MAX_MESSAGES} messages")
    kept = {m["id"] for m in old or []}
    out = []
    for m in raw:
        if not isinstance(m, dict):
            raise TabletopError("A message is not valid")
        at = m.get("at", 0)
        if not isinstance(at, int) or isinstance(at, bool) or not 0 <= at <= 86400:
            raise TabletopError("A message time must be 0 to 86400 seconds")
        mid = str(m.get("id") or "")
        out.append({
            "id": mid if mid in kept else uuid.uuid4().hex[:8],
            "title": _clean_text(m.get("title"), "Message title", limit=120, required=True),
            "body": _clean_text(m.get("body"), "Message text", limit=4000),
            "at": at,
        })
    return out


def _clean_prompts(raw: Any) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_PROMPTS:
        raise TabletopError(f"At most {MAX_PROMPTS} discussion prompts")
    return [_clean_text(p, "Prompt", limit=300) for p in raw if str(p or "").strip()]


def create(title: str, description: str, messages: Any, prompts: Any) -> dict[str, Any]:
    doc = {
        "id": uuid.uuid4().hex[:12],
        "title": _clean_text(title, "Title", limit=120, required=True),
        "description": _clean_text(description, "Description", limit=500),
        "prompts": _clean_prompts(prompts),
        "messages": _clean_messages(messages),
        "created": time.time(),
        "run": None,
    }
    _write(doc)
    return doc


def update(tid: str, title: str, description: str, messages: Any, prompts: Any) -> dict[str, Any]:
    doc = _read(tid)
    if doc.get("run") and doc["run"]["status"] == "running":
        raise TabletopError("End the exercise before you edit it")
    doc["title"] = _clean_text(title, "Title", limit=120, required=True)
    doc["description"] = _clean_text(description, "Description", limit=500)
    doc["prompts"] = _clean_prompts(prompts)
    doc["messages"] = _clean_messages(messages, doc["messages"])
    doc["run"] = None
    _write(doc)
    return doc


def get(tid: str) -> dict[str, Any]:
    return _read(tid)


def delete(tid: str) -> None:
    _path(tid).unlink(missing_ok=True) if _ID.match(tid) else None


def _load_bundled(slug: str) -> dict[str, Any]:
    if not _SLUG.match(slug):
        raise NotFound(slug)
    path = _BUNDLED_DIR / f"{slug}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotFound(slug) from exc
    if not isinstance(doc, dict) or doc.get("slug") != slug:
        raise NotFound(slug)
    return doc


def list_bundled() -> list[dict[str, Any]]:
    """Starter exercises shipped in-tree; read-only. The UI clones one into a draft."""
    out: list[dict[str, Any]] = []
    if not _BUNDLED_DIR.is_dir():
        return out
    for f in sorted(_BUNDLED_DIR.glob("*.json")):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and _SLUG.match(str(doc.get("slug", ""))):
            out.append({
                "slug": doc["slug"],
                "title": str(doc.get("title", "")),
                "description": str(doc.get("description", "")),
                "messages": len(doc.get("messages") or []),
                "prompts": len(doc.get("prompts") or []),
            })
    return out


def clone_bundled(slug: str) -> dict[str, Any]:
    """Create an editable draft from a bundled exercise and return it."""
    src = _load_bundled(slug)
    return create(
        title=str(src.get("title", "Untitled")),
        description=str(src.get("description", "")),
        messages=src.get("messages") or [],
        prompts=src.get("prompts") or [],
    )


def list_all() -> list[dict[str, Any]]:
    out = []
    if _dir().is_dir():
        for f in _dir().glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and _ID.match(str(d.get("id", ""))):
                run = d.get("run")
                out.append({"id": d["id"], "title": d["title"], "description": d.get("description", ""),
                            "messages": len(d["messages"]), "created": d.get("created", 0),
                            "status": run["status"] if run else "draft"})
    return sorted(out, key=lambda d: -d["created"])


def _running(doc: dict[str, Any]) -> dict[str, Any]:
    run = doc.get("run")
    if not run or run["status"] != "running":
        raise TabletopError("The exercise is not running")
    return run  # type: ignore[no-any-return]


def start(tid: str, *, now: float | None = None) -> dict[str, Any]:
    doc = _read(tid)
    if doc.get("run") and doc["run"]["status"] == "running":
        raise TabletopError("The exercise is already running")
    doc["run"] = {"status": "running", "started": now if now is not None else time.time(), "ended": None, "sent": [], "decisions": []}
    _write(doc)
    return doc


def send(tid: str, message_id: str, *, now: float | None = None) -> dict[str, Any]:
    doc = _read(tid)
    run = _running(doc)
    if message_id not in {m["id"] for m in doc["messages"]}:
        raise TabletopError("No such message")
    if any(s["message"] == message_id for s in run["sent"]):
        raise TabletopError("That message was already sent")
    run["sent"].append({"message": message_id, "at": now if now is not None else time.time()})
    _write(doc)
    return doc


def reorder(tid: str, order: list[str]) -> dict[str, Any]:
    doc = _read(tid)
    ids = [m["id"] for m in doc["messages"]]
    if sorted(order) != sorted(ids):
        raise TabletopError("The order must list every message once")
    by_id = {m["id"]: m for m in doc["messages"]}
    doc["messages"] = [by_id[i] for i in order]
    _write(doc)
    return doc


def add_decision(tid: str, text: str, *, now: float | None = None) -> dict[str, Any]:
    doc = _read(tid)
    run = _running(doc)
    if len(run["decisions"]) >= MAX_DECISIONS:
        raise TabletopError("Too many decisions logged")
    run["decisions"].append({"at": now if now is not None else time.time(), "text": _clean_text(text, "Decision", limit=1000, required=True)})
    _write(doc)
    return doc


def end(tid: str, *, now: float | None = None) -> dict[str, Any]:
    doc = _read(tid)
    run = _running(doc)
    run["status"] = "finished"
    run["ended"] = now if now is not None else time.time()
    _write(doc)
    return doc


def _clock(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%H:%M")


def _offset(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"T+{s // 3600:02d}:{s % 3600 // 60:02d}" if s >= 3600 else f"T+{s // 60:02d}:{s % 60:02d}"


def notes_markdown(tid: str) -> str:
    doc = _read(tid)
    run = doc.get("run")
    if not run:
        raise TabletopError("Nothing to export: the exercise has not run")
    by_id = {m["id"]: m for m in doc["messages"]}
    end_ts = run["ended"] or time.time()
    out = [f"# {doc['title']}: notes", ""]
    if doc.get("description"):
        out += [doc["description"], ""]
    started = datetime.fromtimestamp(run["started"], UTC).strftime("%Y-%m-%d %H:%M UTC")
    out += [f"Started {started}. Length {_offset(end_ts - run['started'])[2:]}. "
            f"{len(run['sent'])} of {len(doc['messages'])} messages sent, {len(run['decisions'])} decisions logged.", ""]
    out += ["## Messages sent", ""]
    for s in run["sent"]:
        m = by_id.get(s["message"])
        if m:
            out += [f"### {m['title']}", f"*{_offset(s['at'] - run['started'])}, sent {_clock(s['at'])} UTC*", "", m["body"], ""]
    if not run["sent"]:
        out += ["No messages were sent.", ""]
    out += ["## Decisions", ""]
    out += [f"- {_clock(d['at'])} {d['text']}" for d in run["decisions"]] or ["No decisions were logged."]
    if doc.get("prompts"):
        out += ["", "## Discussion prompts", ""] + [f"- {p}" for p in doc["prompts"]]
    return "\n".join(out).rstrip() + "\n"

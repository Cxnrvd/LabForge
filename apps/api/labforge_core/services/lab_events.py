"""Turn a lab's heartbeat history into a short list of things that happened.

Heartbeats say what every machine was doing every few seconds. Most of that is repetition,
so this keeps only the changes: a machine going down or coming back, a machine that restarted
by itself, the lab reaching a new state, and a build that finished.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

_UP = {"running"}
_DOWN_WORDS = {"poweroff": "stopped", "exited": "stopped", "stopped": "stopped", "aborted": "stopped",
               "saved": "paused", "paused": "paused", "suspended": "paused", "unhealthy": "unhealthy",
               "not_created": "missing", "dead": "stopped", "created": "stopped"}


def _word(state: str) -> str:
    return _DOWN_WORDS.get(state, state)


def events_from_heartbeats(rows: list[tuple[datetime, dict[str, Any]]], *, limit: int = 30) -> dict[str, Any]:
    """``rows`` oldest first. Returns ``{"events": [...newest first], "restarts": {host: n}}``.

    A machine that was running, was seen not running, and is running again with the lab still up
    counts as one restart ("healed itself"): it is the same sequence a crash and a self-heal leave.
    """
    events: list[dict[str, Any]] = []
    last_state: dict[str, str] = {}
    went_down: dict[str, bool] = {}
    restarts: dict[str, int] = {}
    last_lab: str | None = None
    for at, payload in rows:
        when = (at if at.tzinfo else at.replace(tzinfo=UTC)).isoformat()
        lab = str(payload.get("lab_status") or "")
        vms = payload.get("vms") or []
        for vm in vms:
            host, state = str(vm.get("hostname")), str(vm.get("state"))
            before = last_state.get(host)
            if before is not None and before != state:
                if state in _UP and went_down.get(host):
                    restarts[host] = restarts.get(host, 0) + 1
                    events.append({"at": when, "kind": "healed", "machine": host, "title": f"{host} restarted",
                                   "detail": f"It was {_word(before)} and came back on its own."})
                    went_down[host] = False
                elif state in _UP:
                    events.append({"at": when, "kind": "up", "machine": host, "title": f"{host} is up", "detail": ""})
                else:
                    went_down[host] = before in _UP
                    events.append({"at": when, "kind": "down", "machine": host, "title": f"{host} is {_word(state)}",
                                   "detail": f"It was {_word(before)}."})
            last_state[host] = state
        if vms and all(str(v.get("state")) in _UP for v in vms) and last_lab not in (None, "running") and lab == "running":
            events.append({"at": when, "kind": "lab", "machine": None, "title": f"All {len(vms)} machines up",
                           "detail": "Build finished" if last_lab == "building" else ""})
        if lab and last_lab is not None and lab != last_lab and lab in ("failed", "stopped", "paused", "partial"):
            events.append({"at": when, "kind": "lab", "machine": None, "title": f"Lab is {lab}", "detail": ""})
        if lab:
            last_lab = lab
    events.reverse()
    return {"events": events[:limit], "restarts": restarts}

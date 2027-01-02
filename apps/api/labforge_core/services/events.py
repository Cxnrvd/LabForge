"""Things that happen in LabForge: recorded, shown in the bell, and sent to local webhooks.

``emit`` is the one entry point. A watcher thread turns lab status changes into events, and runs
the idle sweep. Email is not offered: LabForge sends nothing off this computer.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC
from typing import Any

from sqlmodel import Session, col, select

from labforge_core.models import EventRecord, Lab, Webhook, get_engine
from labforge_core.services import hub_settings, webhooks

_LOGGER = logging.getLogger("labforge.events")
KEEP_RECORDS = 500


def emit(
    event: str, title: str, *, detail: str = "", lab_id: int | None = None, link: str = "",
    payload: dict[str, Any] | None = None, wait: bool = False,
) -> int | None:
    """Record an event and send it to the webhooks that want it. Returns the record id.

    Webhook delivery runs on a thread unless ``wait`` is true (tests). Errors are logged, never raised.
    """
    try:
        with Session(get_engine()) as session:
            matrix = hub_settings.get_matrix(session)
            row_key = hub_settings.EVENT_TO_KEY.get(event)
            channels = matrix.get(row_key or "", {})
            record = EventRecord(
                event=event, title=title, detail=detail, lab_id=lab_id, link=link,
                notify=bool(channels.get("in_app", True)),
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            _trim(session)
            hooks = []
            if channels.get("webhook"):
                hooks = [h for h in session.exec(select(Webhook).where(Webhook.enabled)).all() if event in webhooks.events_of(h)]
            body = {"title": title, "detail": detail, "lab_id": lab_id, **(payload or {})}
            ids = [h.id for h in hooks]
            rid = record.id
        if ids:
            if wait:
                _send(ids, event, body)
            else:
                threading.Thread(target=_send, args=(ids, event, body), daemon=True, name="webhook-send").start()
        return rid
    except Exception as exc:
        _LOGGER.warning("emit_failed", extra={"event_name": event, "error": str(exc)})
        return None


def _send(ids: list[int | None], event: str, body: dict[str, Any]) -> None:
    with Session(get_engine()) as session:
        for hid in ids:
            hook = session.get(Webhook, hid) if hid else None
            if hook is not None:
                webhooks.deliver(session, hook, event, body)


def _trim(session: Session) -> None:
    rows = session.exec(select(EventRecord.id).order_by(col(EventRecord.id).desc()).offset(KEEP_RECORDS)).all()
    if rows:
        for rid in rows:
            obj = session.get(EventRecord, rid)
            if obj:
                session.delete(obj)
        session.commit()


def describe(rec: EventRecord) -> dict[str, Any]:
    at = rec.at if rec.at.tzinfo else rec.at.replace(tzinfo=UTC)
    return {
        "id": rec.id, "at": at.isoformat(), "event": rec.event, "title": rec.title, "detail": rec.detail,
        "lab_id": rec.lab_id, "link": rec.link, "read": rec.read,
    }


# ------------------------------------------------------------------ watcher


def transitions(before: dict[int, str], labs: list[Lab]) -> list[tuple[str, Lab]]:
    """Events for labs whose status changed since ``before``. Pure, so it can be tested."""
    out: list[tuple[str, Lab]] = []
    for lab in labs:
        old = before.get(lab.id or 0)
        if old is None or old == lab.status:
            continue
        if old == "building" and lab.status in ("running", "partial"):
            out.append(("build.finished", lab))
        elif old == "building" and lab.status == "failed":
            out.append(("build.failed", lab))
        elif old == "running" and lab.status == "partial":
            out.append(("machine.down", lab))
        elif old == "running" and lab.status == "paused" and _paused_for_idle(lab):
            out.append(("lab.idle", lab))
    return out


def _paused_for_idle(lab: Lab) -> bool:
    """True when the idle limit is on and nobody had used the lab for longer than it."""
    from labforge_core.services import lab_insights

    limit = lab_insights.idle_policy()["pause_after_minutes"]
    if limit is None:
        return False
    _, last = lab_insights.activity.state(lab.id or 0, 0.0)
    return time.time() - last >= limit * 60


_TITLES = {
    "lab.idle": "Lab paused for idle: {}",
    "build.finished": "Build finished: {}",
    "build.failed": "Build failed: {}",
    "machine.down": "A machine is down in {}",
}


def watch_once(session: Session, before: dict[int, str]) -> dict[int, str]:
    labs = list(session.exec(select(Lab)).all())
    for event, lab in transitions(before, labs):
        emit(event, _TITLES[event].format(lab.name), lab_id=lab.id, link=f"/monitor/{lab.id}",
             payload={"lab": lab.name, "status": lab.status})
    return {lab.id or 0: lab.status for lab in labs}


def watch_forever(stop: threading.Event, poll_seconds: float = 5.0, sweep_every: float = 30.0) -> None:
    from labforge_core.services import limits

    state: dict[int, str] | None = None
    last_sweep = 0.0
    while not stop.is_set():
        try:
            with Session(get_engine()) as session:
                if state is None:
                    state = {lab.id or 0: lab.status for lab in session.exec(select(Lab)).all()}
                else:
                    state = watch_once(session, state)
                if time.time() - last_sweep >= sweep_every:
                    last_sweep = time.time()
                    limits.sweep(session)
        except Exception as exc:
            _LOGGER.warning("watcher_failed", extra={"error": str(exc)})
        stop.wait(poll_seconds)


def start_watcher(stop: threading.Event) -> threading.Thread:
    t = threading.Thread(target=watch_forever, args=(stop,), name="event-watcher", daemon=True)
    t.start()
    return t


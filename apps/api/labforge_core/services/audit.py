"""Audit log: a record of what was done through the API, kept in the local database.

Only changes are recorded (a launch, a snapshot, a fault), never reads. There are no user accounts,
so an entry carries the address the request came from instead of a name.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from labforge_core.models.db import AuditEvent

# code -> sentence-case label shown in the log and offered as a filter.
ACTIONS: dict[str, str] = {
    "health.run": "Ran health checks",
    "health.schedule": "Changed health check schedule",
    "lab.launch": "Launched",
    "lab.destroy": "Destroyed",
    "lab.stop": "Stopped",
    "lab.pause": "Paused",
    "lab.resume": "Resumed",
    "lab.rebuild": "Ran the setup again on",
    "lab.cancel_build": "Cancelled build",
    "machine.start": "Started machine",
    "machine.stop": "Stopped machine",
    "machine.restart": "Restarted machine",
    "machine.reprovision": "Re-provisioned machine",
    "machine.remove": "Removed machine",
    "machine.run": "Ran a command",
    "machine.upload": "Uploaded a file",
    "machine.capture": "Captured traffic",
    "snapshot.take": "Took snapshot",
    "snapshot.restore": "Restored snapshot",
    "snapshot.delete": "Deleted snapshot",
    "fault.inject": "Injected fault",
    "fault.undo": "Undid faults",
    "atomic.run": "Ran atomic test",
    "evidence.collect": "Collected evidence",
    "evidence.delete": "Deleted evidence",
    "chaos.save": "Saved chaos plan",
    "chaos.start": "Started chaos plan",
    "chaos.stop": "Stopped chaos plan",
    "cleanup.remove": "Removed leftovers",
    "selftest.run": "Ran the self-test",
    "workshop.warm": "Pre-downloaded images for a workshop",
    "tabletop.start": "Started a tabletop exercise",
    "tabletop.end": "Ended a tabletop exercise",
}


@dataclass(frozen=True)
class Route:
    method: str
    pattern: re.Pattern[str]
    action: str


def _r(method: str, pattern: str, action: str) -> Route:
    return Route(method, re.compile(pattern + r"$"), action)


_L = r"^/api/v1/labs/(?P<lab>\d+)"
_N = _L + r"/nodes/(?P<host>[A-Za-z0-9.-]+)"
ROUTES: list[Route] = [
    _r("POST", r"^/api/v1/health-checks/(run|templates/[^/]+/run)$", "health.run"),
    _r("PUT", r"^/api/v1/health-checks/schedule$", "health.schedule"),
    _r("POST", r"^/api/v1/labs/build", "lab.launch"),
    _r("DELETE", _L, "lab.destroy"),
    _r("POST", _L + "/halt", "lab.stop"),
    _r("POST", _L + "/pause", "lab.pause"),
    _r("POST", _L + "/resume", "lab.resume"),
    _r("POST", _L + "/rebuild", "lab.rebuild"),
    _r("POST", _L + "/build/stop", "lab.cancel_build"),
    _r("POST", _N + "/start", "machine.start"),
    _r("POST", _N + "/stop", "machine.stop"),
    _r("POST", _N + "/restart", "machine.restart"),
    _r("POST", _N + "/reprovision", "machine.reprovision"),
    _r("DELETE", _N, "machine.remove"),
    _r("POST", _N + "/run", "machine.run"),
    _r("POST", _N + "/files", "machine.upload"),
    _r("POST", _N + "/capture", "machine.capture"),
    _r("POST", _N + "/snapshots", "snapshot.take"),
    _r("POST", _N + "/snapshots/restore", "snapshot.restore"),
    _r("DELETE", _N + r"/snapshots/(?P<name>[^/]+)", "snapshot.delete"),
    _r("POST", _N + "/faults", "fault.inject"),
    _r("DELETE", _N + "/faults", "fault.undo"),
    _r("POST", _N + "/atomic", "atomic.run"),
    _r("POST", _L + "/evidence", "evidence.collect"),
    _r("DELETE", _L + r"/evidence/(?P<eid>[^/]+)", "evidence.delete"),
    _r("PUT", _L + "/chaos", "chaos.save"),
    _r("POST", _L + "/chaos/start", "chaos.start"),
    _r("POST", _L + "/chaos/stop", "chaos.stop"),
    _r("POST", r"^/api/v1/cleanup/remove$", "cleanup.remove"),
    _r("POST", r"^/api/v1/selftest$", "selftest.run"),
    _r("POST", r"^/api/v1/workshops/[0-9a-f]{12}/warm$", "workshop.warm"),
    _r("POST", r"^/api/v1/tabletops/[0-9a-f]{12}/start", "tabletop.start"),
    _r("POST", r"^/api/v1/tabletops/[0-9a-f]{12}/end", "tabletop.end"),
]


@dataclass
class Match:
    action: str
    lab_id: int | None
    host: str | None
    groups: dict[str, str] = field(default_factory=dict)


def classify(method: str, path: str) -> Match | None:
    for r in ROUTES:
        if r.method != method:
            continue
        m = r.pattern.match(path)
        if m:
            g = {k: v for k, v in m.groupdict().items() if v is not None}
            return Match(r.action, int(g["lab"]) if "lab" in g else None, g.get("host"), g)
    return None


def _details(m: Match, body: dict[str, Any]) -> str:
    """One plain line about what happened, from the request."""
    g = m.groups
    if m.action in ("snapshot.take", "snapshot.restore"):
        return f"Snapshot {body.get('name', '')}".strip()
    if m.action == "snapshot.delete":
        return f"Snapshot {g.get('name', '')}"
    if m.action == "fault.inject":
        return str(body.get("kind", "")).replace("-", " ").capitalize()
    if m.action == "atomic.run":
        return str(body.get("test_id", ""))
    if m.action == "evidence.collect":
        return f"{body.get('kind', '')} from {body.get('host', 'a machine')}".strip()
    if m.action == "chaos.save":
        n = len(body.get("steps", [])) if isinstance(body.get("steps"), list) else 0
        return f"{n} {'step' if n == 1 else 'steps'}"
    if m.action == "machine.run":
        return str(body.get("command", ""))[:200]
    if m.action == "machine.upload":
        return str(body.get("name", ""))
    return ""


def record(
    session: Session,
    match: Match,
    *,
    lab_name: str | None,
    body: dict[str, Any] | None,
    source_ip: str,
    at: datetime | None = None,
) -> AuditEvent:
    target = lab_name or ""
    if match.host:
        target = f"{match.host} in {lab_name}" if lab_name else match.host
    ev = AuditEvent(
        at=at or datetime.now(UTC),
        action=match.action,
        target=target,
        details=_details(match, body or {}),
        lab_id=match.lab_id,
        source_ip=source_ip,
        extra_json=json.dumps({"host": match.host, **{k: v for k, v in match.groups.items() if k not in ("lab", "host")}}),
    )
    session.add(ev)
    session.commit()
    session.refresh(ev)
    return ev


RANGES = {"today": 1, "7d": 7, "30d": 30}


def query(
    session: Session,
    *,
    action: str | None = None,
    since: str | None = None,
    lab_id: int | None = None,
    limit: int = 200,
    now: datetime | None = None,
) -> list[AuditEvent]:
    stmt = select(AuditEvent).order_by(col(AuditEvent.at).desc(), col(AuditEvent.id).desc())
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if lab_id is not None:
        stmt = stmt.where(AuditEvent.lab_id == lab_id)
    if since in RANGES:
        n = now or datetime.now(UTC)
        start = n.replace(hour=0, minute=0, second=0, microsecond=0) if since == "today" else n - timedelta(days=RANGES[since])
        stmt = stmt.where(AuditEvent.at >= start.replace(tzinfo=None))
    return list(session.exec(stmt.limit(max(1, min(limit, 1000)))).all())


def to_row(e: AuditEvent) -> dict[str, Any]:
    return {
        "id": e.id,
        "at": e.at.replace(tzinfo=UTC).isoformat(),
        "action": e.action,
        "label": ACTIONS.get(e.action, e.action),
        "target": e.target,
        "details": e.details,
        "lab_id": e.lab_id,
        "source_ip": e.source_ip,
        "raw": {
            "time": e.at.replace(tzinfo=UTC).isoformat(),
            "action": e.action,
            "target": e.target,
            "details": e.details,
            "lab_id": e.lab_id,
            "source_ip": e.source_ip,
            **json.loads(e.extra_json or "{}"),
        },
    }


def _safe_cell(v: str) -> str:
    """A cell that starts like a spreadsheet formula is made plain text so opening the file cannot run it."""
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def to_csv(events: list[AuditEvent]) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Time", "Action", "Target", "Details", "Source IP"])
    for e in events:
        w.writerow([e.at.replace(tzinfo=UTC).isoformat(), ACTIONS.get(e.action, e.action), _safe_cell(e.target), _safe_cell(e.details), e.source_ip])
    return out.getvalue()

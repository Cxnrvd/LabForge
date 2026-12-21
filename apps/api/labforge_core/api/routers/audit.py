"""Audit log routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlmodel import Session

from labforge_core.models import get_session
from labforge_core.models.db import AuditEvent
from labforge_core.services import audit

router = APIRouter(prefix="/audit", tags=["audit"])

Db = Annotated[Session, Depends(get_session)]


@router.get("")
def list_audit(
    session: Db,
    action: Annotated[str | None, Query()] = None,
    since: Annotated[str | None, Query(pattern="^(today|7d|30d)$")] = None,
    lab_id: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    events = audit.query(session, action=action, since=since, lab_id=lab_id, limit=limit)
    return {"events": [audit.to_row(e) for e in events], "actions": [{"id": k, "label": v} for k, v in audit.ACTIONS.items()]}


@router.get("/export.csv")
def export_csv(
    session: Db,
    action: Annotated[str | None, Query()] = None,
    since: Annotated[str | None, Query(pattern="^(today|7d|30d)$")] = None,
) -> Response:
    body = audit.to_csv(audit.query(session, action=action, since=since, limit=1000))
    return Response(body, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit-log.csv"'})


@router.get("/{event_id}")
def one(event_id: int, session: Db) -> dict[str, Any]:
    ev = session.get(AuditEvent, event_id)
    if ev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such entry", "code": "not_found"})
    return audit.to_row(ev)

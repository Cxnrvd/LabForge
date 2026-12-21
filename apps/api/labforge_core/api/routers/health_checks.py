"""Nightly health checks of the templates."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlmodel import Session

from labforge_core.models import get_session
from labforge_core.models.db import HealthRun
from labforge_core.services import health_checks as hc

router = APIRouter(prefix="/health-checks", tags=["health-checks"])

Db = Annotated[Session, Depends(get_session)]


class ScheduleUpdate(BaseModel):
    run_at: str
    enabled: bool = True


def _err(e: hc.HealthError) -> HTTPException:
    return HTTPException(e.status, detail={"detail": e.message, "code": e.code})


@router.get("")
def overview(session: Db) -> dict[str, Any]:
    return hc.overview(session)


@router.put("/schedule")
def schedule(body: ScheduleUpdate, session: Db) -> dict[str, Any]:
    try:
        return hc.set_schedule(session, body.run_at, body.enabled)
    except hc.HealthError as e:
        raise _err(e) from e


@router.post("/run", status_code=status.HTTP_202_ACCEPTED)
def run_all() -> dict[str, Any]:
    try:
        return hc.start_batch("manual")
    except hc.HealthError as e:
        raise _err(e) from e


@router.post("/templates/{template_id}/run", status_code=status.HTTP_202_ACCEPTED)
def run_one(template_id: str) -> dict[str, Any]:
    try:
        return hc.start_batch("manual", only=template_id)
    except hc.HealthError as e:
        raise _err(e) from e


@router.get("/templates/{template_id}/runs")
def runs(template_id: str, session: Db) -> dict[str, Any]:
    return {"runs": hc.runs_for(session, template_id)}


@router.get("/runs/{run_id}")
def one(run_id: int, session: Db) -> dict[str, Any]:
    r = session.get(HealthRun, run_id)
    if r is None:
        raise HTTPException(404, detail={"detail": "No such run", "code": "not_found"})
    return hc.run_row(r, detail=True)

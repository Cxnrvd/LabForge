"""Extras for the System check page: how the backend is doing, and a metrics endpoint."""

from __future__ import annotations

import sqlite3
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func
from sqlmodel import Session, select

from labforge_core.models import get_session
from labforge_core.models.db import Lab
from labforge_core.services import telemetry
from labforge_core.settings import get_settings

router = APIRouter(tags=["doctor"])
Db = Annotated[Session, Depends(get_session)]


def _database() -> dict[str, Any]:
    url = get_settings().database_url
    if not url.startswith("sqlite"):
        return {"engine": url.split(":", 1)[0], "version": None, "size_bytes": None}
    from pathlib import Path

    path = url.split("///", 1)[-1]
    size = Path(path).stat().st_size if path and Path(path).exists() else None
    return {"engine": "SQLite", "version": sqlite3.sqlite_version, "size_bytes": size}


@router.get("/doctor/backend")
def backend(session: Db) -> dict[str, Any]:
    building = session.exec(select(func.count()).select_from(Lab).where(Lab.status == "building")).one()
    now = time.time()
    return {
        "database": _database(),
        "builds": {"running": int(building), "queued": 0},
        "workers": [
            {"name": name, "seconds_ago": max(0, int(now - at))} for name, at in sorted(telemetry.heartbeats().items())
        ],
    }


@router.get("/doctor/metrics")
def metrics() -> dict[str, Any]:
    return {**telemetry.summary(), "slowest": telemetry.slowest()}


@router.get("/metrics")
def prometheus() -> Response:
    return Response(telemetry.prometheus(), media_type="text/plain; version=0.0.4")

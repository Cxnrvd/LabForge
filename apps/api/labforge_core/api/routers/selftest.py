"""Self-test routes: start a short end-to-end check and read its progress."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status

from labforge_core.services import selftest

router = APIRouter(prefix="/selftest", tags=["selftest"])


@router.get("")
def read_selftest() -> dict[str, Any]:
    return selftest.status()


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def start_selftest() -> dict[str, Any]:
    if not selftest.start():
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": "A self-test is already running", "code": "busy"})
    return selftest.status()

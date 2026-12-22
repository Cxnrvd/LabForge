"""Leftovers LabForge made, and one-click removal."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session

from labforge_core.models import get_session
from labforge_core.services import cleanup

router = APIRouter(prefix="/cleanup", tags=["cleanup"])
Db = Annotated[Session, Depends(get_session)]


class RemoveRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)


@router.get("")
def list_leftovers(session: Db) -> dict[str, Any]:
    return cleanup.scan(session)


@router.post("/remove")
def remove_leftovers(body: RemoveRequest, session: Db) -> dict[str, Any]:
    return cleanup.remove(session, body.ids)

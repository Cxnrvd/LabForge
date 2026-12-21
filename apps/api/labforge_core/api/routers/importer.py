"""Read machines out of a Vagrantfile, docker-compose.yml or nmap XML."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from labforge_core.services import importers

router = APIRouter(prefix="/import", tags=["import"])


class ParseRequest(BaseModel):
    text: str = Field(min_length=1, max_length=importers.MAX_TEXT)


@router.post("/parse")
def parse(body: ParseRequest) -> dict[str, Any]:
    try:
        return importers.parse(body.text)
    except importers.ImportError_ as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"detail": str(exc), "code": "cannot_read"}) from exc

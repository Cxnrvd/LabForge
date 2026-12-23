"""Workshop mode routes: saved sets of labs, a fit check and image warm-up."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from labforge_core.models import get_session
from labforge_core.services import images
from labforge_core.services import workshop as svc

router = APIRouter(prefix="/workshops", tags=["workshops"])
Db = Annotated[Session, Depends(get_session)]


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    ref: str


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    items: list[Item] = Field(default_factory=list)


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such workshop", "code": "not_found"})


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"detail": str(exc), "code": "invalid"})


@router.get("")
def list_workshops() -> dict[str, Any]:
    return {"workshops": svc.list_all()}


@router.get("/bundled")
def list_bundled() -> dict[str, Any]:
    """Starter workshops shipped in-tree; the UI shows these on the empty state."""
    return {"bundled": svc.list_bundled()}


class CloneBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str


@router.post("/bundled/clone", status_code=status.HTTP_201_CREATED)
def clone_bundled(body: CloneBody) -> dict[str, Any]:
    try:
        return svc.clone_bundled(body.slug)
    except svc.NotFound as exc:
        raise _not_found() from exc
    except svc.WorkshopError as exc:
        raise _bad(exc) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
def create_workshop(body: Definition) -> dict[str, Any]:
    try:
        return svc.save(body.name, [i.model_dump() for i in body.items])
    except svc.WorkshopError as exc:
        raise _bad(exc) from exc


@router.get("/{wid}")
def get_workshop(wid: str) -> dict[str, Any]:
    try:
        return svc.get(wid)
    except svc.NotFound as exc:
        raise _not_found() from exc


@router.put("/{wid}")
def update_workshop(wid: str, body: Definition) -> dict[str, Any]:
    try:
        return svc.save(body.name, [i.model_dump() for i in body.items], wid)
    except svc.NotFound as exc:
        raise _not_found() from exc
    except svc.WorkshopError as exc:
        raise _bad(exc) from exc


@router.delete("/{wid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workshop(wid: str) -> Response:
    try:
        svc.delete(wid)
    except svc.NotFound as exc:
        raise _not_found() from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{wid}/check")
def check_workshop(wid: str, session: Db) -> dict[str, Any]:
    try:
        return svc.check(session, wid)
    except svc.NotFound as exc:
        raise _not_found() from exc
    except images.ImageError as exc:
        raise HTTPException(exc.status, detail={"detail": str(exc), "code": exc.code}) from exc


@router.post("/{wid}/warm")
def warm_workshop(wid: str, session: Db) -> dict[str, Any]:
    try:
        return svc.warm(session, wid)
    except svc.NotFound as exc:
        raise _not_found() from exc
    except svc.WorkshopError as exc:
        raise _bad(exc) from exc
    except images.ImageError as exc:
        raise HTTPException(exc.status, detail={"detail": str(exc), "code": exc.code}) from exc

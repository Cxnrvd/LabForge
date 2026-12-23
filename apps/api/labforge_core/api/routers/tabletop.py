"""Tabletop exercise routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

from labforge_core.services import tabletop as svc

router = APIRouter(prefix="/tabletops", tags=["tabletop"])


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str | None = None
    title: str
    body: str = ""
    at: int = 0


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    description: str = ""
    messages: list[Message] = Field(default_factory=list)
    prompts: list[str] = Field(default_factory=list)


class SendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: str


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class OrderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order: list[str]


def _call(fn: Any, *a: Any, **k: Any) -> Any:
    try:
        return fn(*a, **k)
    except svc.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such tabletop exercise", "code": "not_found"}) from exc
    except svc.TabletopError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail={"detail": str(exc), "code": "bad_tabletop"}) from exc


@router.get("")
def list_tabletops() -> dict[str, Any]:
    return {"tabletops": svc.list_all()}


@router.get("/bundled")
def list_bundled() -> dict[str, Any]:
    """Starter exercises shipped in-tree; the UI shows these on the empty state."""
    return {"bundled": svc.list_bundled()}


class CloneBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slug: str


@router.post("/bundled/clone", status_code=status.HTTP_201_CREATED)
def clone_bundled(body: CloneBody) -> dict[str, Any]:
    return _call(svc.clone_bundled, body.slug)  # type: ignore[no-any-return]


@router.post("", status_code=status.HTTP_201_CREATED)
def create(body: Definition) -> dict[str, Any]:
    return _call(svc.create, body.title, body.description, [m.model_dump() for m in body.messages], body.prompts)  # type: ignore[no-any-return]


@router.get("/{tid}")
def get_one(tid: str) -> dict[str, Any]:
    return _call(svc.get, tid)  # type: ignore[no-any-return]


@router.put("/{tid}")
def update(tid: str, body: Definition) -> dict[str, Any]:
    return _call(svc.update, tid, body.title, body.description, [m.model_dump() for m in body.messages], body.prompts)  # type: ignore[no-any-return]


@router.delete("/{tid}", status_code=status.HTTP_204_NO_CONTENT)
def delete(tid: str) -> Response:
    svc.delete(tid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{tid}/start")
def start(tid: str) -> dict[str, Any]:
    return _call(svc.start, tid)  # type: ignore[no-any-return]


@router.post("/{tid}/send")
def send(tid: str, body: SendBody) -> dict[str, Any]:
    return _call(svc.send, tid, body.message_id)  # type: ignore[no-any-return]


@router.post("/{tid}/reorder")
def reorder(tid: str, body: OrderBody) -> dict[str, Any]:
    return _call(svc.reorder, tid, body.order)  # type: ignore[no-any-return]


@router.post("/{tid}/decisions")
def decision(tid: str, body: DecisionBody) -> dict[str, Any]:
    return _call(svc.add_decision, tid, body.text)  # type: ignore[no-any-return]


@router.post("/{tid}/end")
def end(tid: str) -> dict[str, Any]:
    return _call(svc.end, tid)  # type: ignore[no-any-return]


@router.get("/{tid}/notes.md")
def notes(tid: str) -> Response:
    text = _call(svc.notes_markdown, tid)
    return Response(text, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="tabletop-{tid}.md"'})

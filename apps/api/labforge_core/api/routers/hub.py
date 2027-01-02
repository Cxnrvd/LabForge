"""Settings pages that are more than one value: sources, API tokens and webhooks, limits,
notifications, storage and providers. Everything stays on this computer."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, col, select

from labforge_core.api.rate_limit import rate_limited
from labforge_core.api.security import require_agent_token, require_agent_token_ws
from labforge_core.models import (
    ApiToken,
    EventRecord,
    Lab,
    LocalSource,
    Webhook,
    WebhookDelivery,
    get_engine,
    get_session,
)
from labforge_core.services import (
    api_tokens,
    events,
    hub_settings,
    providers,
    sources,
    storage,
    vmware_list,
    webhooks,
)
from labforge_core.settings import get_settings

_AUTH = [Depends(require_agent_token), rate_limited("hub", capacity=60, per_seconds=60.0)]
Db = Annotated[Session, Depends(get_session)]


def _fail(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=getattr(exc, "status", 422),
        detail={"detail": str(exc), "code": getattr(exc, "code", "invalid")},
    )


def _not_found(what: str) -> HTTPException:
    return HTTPException(404, detail={"detail": f"{what} not found", "code": "not_found"})


# ------------------------------------------------------------------ sources

sources_router = APIRouter(prefix="/sources", tags=["sources"])


class SourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(max_length=4096)
    name: str | None = Field(default=None, max_length=120)
    require_signed: bool = False


class SourceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None
    require_signed: bool | None = None


@sources_router.get("")
def list_sources(session: Db) -> dict[str, Any]:
    rows = session.exec(select(LocalSource).order_by(col(LocalSource.id))).all()
    return {"sources": [sources.describe(s) for s in rows]}


@sources_router.get("/templates")
def source_templates(session: Db) -> dict[str, Any]:
    """Valid templates from every enabled source, for the Templates page."""
    return {"templates": sources.community_templates(session)}


@sources_router.get("/templates/{source_id}/{template_id}")
def source_template(source_id: int, template_id: str, session: Db) -> dict[str, Any]:
    try:
        return sources.template_payload(session, source_id, template_id)
    except sources.SourceError as exc:
        raise _fail(exc) from exc


@sources_router.get("/{kind}")
def source_items(kind: str, session: Db) -> dict[str, Any]:
    if kind not in ("roles", "scenarios", "packs"):
        raise _not_found("Kind")
    return {kind: sources.community_items(session, kind)}


@sources_router.post("", status_code=201, dependencies=_AUTH)
def add_source(body: SourceCreate, session: Db) -> dict[str, Any]:
    try:
        return sources.describe(sources.add(session, body.path, name=body.name, require_signed=body.require_signed))
    except sources.SourceError as exc:
        raise _fail(exc) from exc


def _source(session: Session, source_id: int) -> LocalSource:
    src = session.get(LocalSource, source_id)
    if src is None:
        raise _not_found("Source")
    return src


@sources_router.patch("/{source_id}", dependencies=_AUTH)
def edit_source(source_id: int, body: SourceUpdate, session: Db) -> dict[str, Any]:
    src = sources.update(session, _source(session, source_id), name=body.name, enabled=body.enabled,
                         require_signed=body.require_signed)
    return sources.describe(src)


@sources_router.post("/{source_id}/sync", dependencies=_AUTH)
def sync_source(source_id: int, session: Db) -> dict[str, Any]:
    return sources.describe(sources.sync(session, _source(session, source_id)))


@sources_router.delete("/{source_id}", status_code=204, dependencies=_AUTH)
def remove_source(source_id: int, session: Db) -> None:
    """Forget the source. The folder itself is not touched."""
    session.delete(_source(session, source_id))
    session.commit()


# ------------------------------------------------------------------ API tokens and webhooks

tokens_router = APIRouter(prefix="/api-access", tags=["api-access"])


class TokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=120)
    scopes: list[str] = Field(max_length=10)
    expires: str = "90 days"


class WebhookCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=2048)
    events: list[str] = Field(max_length=10)


class WebhookUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    events: list[str] | None = Field(default=None, max_length=10)


@tokens_router.get("/tokens")
def list_tokens(session: Db) -> dict[str, Any]:
    rows = session.exec(select(ApiToken).order_by(col(ApiToken.id).desc())).all()
    return {
        "tokens": [api_tokens.describe(t) for t in rows],
        "scopes": [{"id": k, "label": v} for k, v in api_tokens.SCOPES.items()],
        "expiries": list(api_tokens.EXPIRIES),
        "enforced": bool(get_settings().agent_token),
    }


@tokens_router.post("/tokens", status_code=201, dependencies=_AUTH)
def create_token(body: TokenCreate, session: Db) -> dict[str, Any]:
    """The only response that holds the token itself."""
    try:
        row, token = api_tokens.create(session, body.name, body.scopes, body.expires)
    except api_tokens.TokenError as exc:
        raise _fail(exc) from exc
    return {**api_tokens.describe(row), "token": token}


@tokens_router.delete("/tokens/{token_id}", dependencies=_AUTH)
def revoke_token(token_id: int, session: Db) -> dict[str, Any]:
    from datetime import UTC, datetime

    row = session.get(ApiToken, token_id)
    if row is None:
        raise _not_found("Token")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        session.add(row)
        session.commit()
    return api_tokens.describe(row)


@tokens_router.get("/webhooks")
def list_webhooks(session: Db) -> dict[str, Any]:
    rows = session.exec(select(Webhook).order_by(col(Webhook.id))).all()
    return {"webhooks": [webhooks.describe(session, h) for h in rows], "events": list(webhooks.EVENTS),
            "emitted": [e for e in hub_settings.EMITTED_EVENTS if e in webhooks.EVENTS]}


@tokens_router.post("/webhooks", status_code=201, dependencies=_AUTH)
def create_webhook(body: WebhookCreate, session: Db) -> dict[str, Any]:
    try:
        return webhooks.describe(session, webhooks.create(session, body.url, body.events))
    except webhooks.WebhookError as exc:
        raise _fail(exc) from exc


def _hook(session: Session, hook_id: int) -> Webhook:
    hook = session.get(Webhook, hook_id)
    if hook is None:
        raise _not_found("Webhook")
    return hook


@tokens_router.patch("/webhooks/{hook_id}", dependencies=_AUTH)
def edit_webhook(hook_id: int, body: WebhookUpdate, session: Db) -> dict[str, Any]:
    import json

    hook = _hook(session, hook_id)
    if body.enabled is not None:
        hook.enabled = body.enabled
    if body.events is not None:
        chosen = [e for e in dict.fromkeys(body.events) if e in webhooks.EVENTS]
        if not chosen:
            raise _fail(webhooks.WebhookError("Choose at least one event."))
        hook.events_json = json.dumps(chosen)
    session.add(hook)
    session.commit()
    return webhooks.describe(session, hook)


@tokens_router.delete("/webhooks/{hook_id}", status_code=204, dependencies=_AUTH)
def delete_webhook(hook_id: int, session: Db) -> None:
    hook = _hook(session, hook_id)
    for row in session.exec(select(WebhookDelivery).where(WebhookDelivery.webhook_id == hook_id)).all():
        session.delete(row)
    session.delete(hook)
    session.commit()


@tokens_router.post("/webhooks/{hook_id}/test", dependencies=_AUTH)
def test_webhook(hook_id: int, session: Db) -> dict[str, Any]:
    """Send a test event to the webhook's local URL and return what came back."""
    hook = _hook(session, hook_id)
    row = webhooks.deliver(session, hook, "test", {"title": "Test from LabForge", "detail": "", "lab_id": None})
    return webhooks.describe_delivery(row)


@tokens_router.get("/webhooks/{hook_id}/deliveries")
def webhook_deliveries(hook_id: int, session: Db, limit: Annotated[int, Query(ge=1, le=100)] = 25) -> dict[str, Any]:
    _hook(session, hook_id)
    rows = session.exec(
        select(WebhookDelivery).where(WebhookDelivery.webhook_id == hook_id).order_by(col(WebhookDelivery.id).desc()).limit(limit)
    ).all()
    return {"deliveries": [webhooks.describe_delivery(r) for r in rows]}


# ------------------------------------------------------------------ events and notifications

events_router = APIRouter(tags=["events"])


@events_router.get("/events")
def list_events(session: Db, limit: Annotated[int, Query(ge=1, le=200)] = 50, after: int = 0) -> dict[str, Any]:
    """The latest events, newest first. ``after`` returns only newer ones, oldest first, for following."""
    q = select(EventRecord)
    if after:
        rows = session.exec(q.where(col(EventRecord.id) > after).order_by(col(EventRecord.id)).limit(limit)).all()
    else:
        rows = session.exec(q.order_by(col(EventRecord.id).desc()).limit(limit)).all()
    return {"events": [events.describe(r) for r in rows], "names": list(webhooks.EVENTS)}


@events_router.websocket("/events/ws")
async def events_ws(ws: WebSocket) -> None:
    """Pushes each new event as JSON as it happens."""
    # Read-level: the event stream is informational (B3 flagged it as open
    # to anyone). labs:read is enough; closes on a missing/invalid token.
    if not await require_agent_token_ws(ws):
        return
    await ws.accept()
    with Session(get_engine()) as s:
        last = s.exec(select(EventRecord.id).order_by(col(EventRecord.id).desc()).limit(1)).first() or 0
    try:
        while True:
            with Session(get_engine()) as s:
                rows = s.exec(select(EventRecord).where(col(EventRecord.id) > last).order_by(col(EventRecord.id))).all()
                batch = [events.describe(r) for r in rows]
            for item in batch:
                await ws.send_json(item)
                last = max(last, int(item["id"]))
            await asyncio.sleep(1.0)
    except (WebSocketDisconnect, RuntimeError):
        return


class MatrixUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    matrix: dict[str, dict[str, bool]]


@events_router.get("/notifications")
def notifications(session: Db, limit: Annotated[int, Query(ge=1, le=100)] = 30) -> dict[str, Any]:
    rows = session.exec(
        select(EventRecord).where(EventRecord.notify).order_by(col(EventRecord.id).desc()).limit(limit)
    ).all()
    unread = len(session.exec(select(EventRecord.id).where(EventRecord.notify, EventRecord.read == False)).all())  # noqa: E712
    return {
        "items": [events.describe(r) for r in rows],
        "unread": unread,
        "matrix": hub_settings.get_matrix(session),
        "events": [
            {"key": k, "label": label, "event": ev, "emitted": ev in hub_settings.EMITTED_EVENTS}
            for k, (label, ev) in hub_settings.NOTIFICATION_EVENTS.items()
        ],
    }


@events_router.post("/notifications/read", dependencies=_AUTH)
def mark_read(session: Db) -> dict[str, int]:
    rows = session.exec(select(EventRecord).where(EventRecord.read == False)).all()  # noqa: E712
    for r in rows:
        r.read = True
        session.add(r)
    session.commit()
    return {"marked": len(rows)}


@events_router.put("/notifications/settings", dependencies=_AUTH)
def save_notifications(body: MatrixUpdate, session: Db) -> dict[str, Any]:
    try:
        return {"matrix": hub_settings.put_matrix(session, body.matrix)}
    except ValueError as exc:
        raise HTTPException(422, detail={"detail": str(exc), "code": "validation_error"}) from exc


# ------------------------------------------------------------------ limits

limits_router = APIRouter(prefix="/limits", tags=["limits"])


@limits_router.get("")
def get_limits(session: Db) -> dict[str, Any]:
    labs = session.exec(select(Lab).order_by(col(Lab.id))).all()
    return {**hub_settings.get_limits(session).model_dump(), "labs": [{"id": lab.id, "name": lab.name} for lab in labs]}


@limits_router.put("", dependencies=_AUTH)
def put_limits(body: hub_settings.LimitSettings, session: Db) -> dict[str, Any]:
    return hub_settings.put_limits(session, body).model_dump()


# ------------------------------------------------------------------ storage and providers

storage_router = APIRouter(prefix="/storage", tags=["storage"])


class RemoveItems(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(max_length=200)


@storage_router.get("")
def storage_report(session: Db) -> dict[str, Any]:
    return storage.report(session)


@storage_router.post("/remove", dependencies=_AUTH)
def storage_remove(body: RemoveItems, session: Db) -> dict[str, Any]:
    try:
        return storage.remove(session, body.ids)
    except storage.StorageError as exc:
        raise _fail(exc) from exc


providers_router = APIRouter(prefix="/providers", tags=["providers"])


@providers_router.get("")
def list_providers() -> dict[str, Any]:
    return {"providers": providers.list_providers()}


@providers_router.get("/vmware/list")
def vmware_machine_list() -> dict[str, Any]:
    """Deleted LabForge machines that VMware still lists."""
    try:
        return vmware_list.report()
    except (vmware_list.VmwareListError, OSError):
        return {"supported": False, "open": False, "total": 0, "dead": 0}


@providers_router.post("/vmware/list/clean", dependencies=_AUTH)
def clean_vmware_machine_list() -> dict[str, Any]:
    try:
        return vmware_list.clean()
    except vmware_list.VmwareListError as exc:
        raise HTTPException(status_code=409, detail={"detail": str(exc), "code": "vmware_list"}) from exc


@providers_router.post("/{provider_id}/test", dependencies=_AUTH)
def test_provider(provider_id: str) -> dict[str, Any]:
    try:
        return providers.test_connection(provider_id)
    except KeyError as exc:
        raise _not_found("Provider") from exc

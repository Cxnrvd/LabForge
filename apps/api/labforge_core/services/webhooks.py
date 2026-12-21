"""Webhooks to local URLs. A webhook can only point at this computer; nothing is sent elsewhere."""

from __future__ import annotations

import ipaddress
import json
import socket
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlmodel import Session, col, select

from labforge_core.models import Webhook, WebhookDelivery

EVENTS = ("build.finished", "build.failed", "machine.down", "scenario.step", "detection.fired")
MAX_HOOKS = 20
TIMEOUT_SECONDS = 5.0


class WebhookError(ValueError):
    def __init__(self, message: str, code: str = "invalid_webhook", status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _addresses(host: str, port: int) -> list[str]:
    try:
        return sorted({str(i[4][0]) for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    except OSError as exc:
        raise WebhookError("That address cannot be found on this computer.", "unresolved") from exc


def check_url(url: str) -> str:
    """The URL if it points at this computer (localhost, 127.x or ::1), else WebhookError."""
    text = (url or "").strip()
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise WebhookError("Enter an http or https address, for example http://127.0.0.1:9000/hook.")
    if parts.username or parts.password:
        raise WebhookError("Leave the user name and password out of the address.")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise WebhookError("That port is not valid.") from exc
    for addr in _addresses(parts.hostname, port):
        try:
            if not ipaddress.ip_address(addr.split("%")[0]).is_loopback:
                raise WebhookError(
                    "Webhooks can only go to this computer (localhost or 127.0.0.1). LabForge sends nothing elsewhere.",
                    "not_local",
                )
        except ValueError as exc:
            raise WebhookError("That address is not valid.") from exc
    return text


def events_of(hook: Webhook) -> list[str]:
    try:
        return [e for e in json.loads(hook.events_json) if e in EVENTS]
    except ValueError:
        return []


def create(session: Session, url: str, events: list[str]) -> Webhook:
    url = check_url(url)
    chosen = [e for e in dict.fromkeys(events) if e in EVENTS]
    if not chosen:
        raise WebhookError("Choose at least one event.")
    if len(session.exec(select(Webhook)).all()) >= MAX_HOOKS:
        raise WebhookError(f"You can have up to {MAX_HOOKS} webhooks.", "too_many", 409)
    hook = Webhook(url=url, events_json=json.dumps(chosen))
    session.add(hook)
    session.commit()
    session.refresh(hook)
    return hook


def deliver(session: Session, hook: Webhook, event: str, payload: dict[str, Any]) -> WebhookDelivery:
    """POST one event and record what happened. Never raises."""
    body = json.dumps({"event": event, "at": datetime.now(UTC).isoformat(), **payload}, indent=2)
    row = WebhookDelivery(webhook_id=hook.id or 0, event=event, request_body=body)
    started = time.monotonic()
    try:
        check_url(hook.url)  # again at send time, in case the name now points elsewhere
        with httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False, trust_env=False) as client:
            resp = client.post(
                hook.url, content=body,
                headers={"Content-Type": "application/json", "X-LabForge-Event": event, "User-Agent": "labforge"},
            )
        row.status = resp.status_code
        row.ok = 200 <= resp.status_code < 300
        row.response_body = resp.text[:2000]
    except WebhookError as exc:
        row.error = str(exc)
    except httpx.HTTPError as exc:
        row.error = f"{type(exc).__name__}: {exc}"[:300]
    row.duration_ms = int((time.monotonic() - started) * 1000)
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def last_delivery(session: Session, hook: Webhook) -> WebhookDelivery | None:
    return session.exec(
        select(WebhookDelivery).where(WebhookDelivery.webhook_id == hook.id).order_by(col(WebhookDelivery.id).desc())
    ).first()


def describe_delivery(row: WebhookDelivery) -> dict[str, Any]:
    return {
        "id": row.id, "at": row.at.isoformat() if row.at.tzinfo else row.at.replace(tzinfo=UTC).isoformat(),
        "event": row.event, "status": row.status, "ok": row.ok, "error": row.error,
        "duration_ms": row.duration_ms, "request": row.request_body, "response": row.response_body,
    }


def describe(session: Session, hook: Webhook) -> dict[str, Any]:
    last = last_delivery(session, hook)
    return {
        "id": hook.id, "url": hook.url, "events": events_of(hook), "enabled": hook.enabled,
        "last_delivery": describe_delivery(last) if last else None,
    }

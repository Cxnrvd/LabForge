"""Write an audit entry for each successful change made through the API."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlmodel import Session

from labforge_core.models import get_engine
from labforge_core.models.db import Lab
from labforge_core.services import audit

_LOG = logging.getLogger("labforge.audit")
_MAX_BODY = 16_384
_SAFE = {"GET", "HEAD", "OPTIONS"}


class AuditMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["method"] in _SAFE:
            await self.app(scope, receive, send)
            return
        match = audit.classify(scope["method"], scope["path"])
        if match is None:
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        size = 0

        async def tap_receive():
            nonlocal size
            msg = await receive()
            if msg["type"] == "http.request" and size < _MAX_BODY:
                chunk = msg.get("body", b"")[: _MAX_BODY - size]
                chunks.append(chunk)
                size += len(chunk)
            return msg

        status = 0
        out: list[bytes] = []

        async def tap_send(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body" and match.action == "lab.launch" and len(b"".join(out)) < _MAX_BODY:
                out.append(message.get("body", b""))
            await send(message)

        # The lab may be gone by the time the response is sent, so read its name first.
        lab_name = self._lab_name(match.lab_id)
        await self.app(scope, tap_receive, tap_send)
        if not 200 <= status < 300:
            return
        try:
            body: dict[str, Any] = {}
            raw = b"".join(chunks)
            if raw:
                parsed = json.loads(raw)
                body = parsed if isinstance(parsed, dict) else {}
            if match.action == "lab.launch":
                made = json.loads(b"".join(out) or b"{}")
                match.lab_id = made.get("lab_id")
                lab_name = body.get("topology", {}).get("name") or self._lab_name(match.lab_id)
            client = scope.get("client")
            with Session(get_engine()) as session:
                audit.record(session, match, lab_name=lab_name, body=body, source_ip=client[0] if client else "")
        except Exception:  # an audit failure must never break the request that was already served
            _LOG.warning("could not write audit entry", exc_info=True)

    @staticmethod
    def _lab_name(lab_id: int | None) -> str | None:
        if lab_id is None:
            return None
        try:
            with Session(get_engine()) as session:
                lab = session.get(Lab, lab_id)
                return lab.name if lab else None
        except Exception:
            return None

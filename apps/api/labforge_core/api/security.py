"""Optional bearer-token auth for write endpoints.

If ``settings.agent_token`` is unset, the dependency is a no-op — the API
stays open by default so existing dev setups keep working. If set, every
write endpoint requires ``Authorization: Bearer <token>`` and returns 401
on mismatch.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, WebSocket, status
from sqlmodel import Session

from labforge_core.models import get_engine
from labforge_core.services import api_tokens
from labforge_core.settings import Settings, get_settings


def authorize_token(
    method: str, path: str, authorization: str | None, expected: str | None = None
) -> None:
    """Raise HTTPException unless the request is authorized.

    No-op when no agent token is configured (the API stays open for dev).
    Otherwise the request must carry ``Authorization: Bearer <token>`` where
    the token is either the host's agent token or a scoped API token good
    for this method+path. Shared by the per-route dependency and the
    app-wide auth middleware so a new route can never be left unguarded by
    forgetting a ``dependencies=`` entry (B3).

    ``expected`` is the configured host token; pass it from the injected
    Settings so a dependency override in tests is honoured. When omitted it
    is read from ``get_settings()`` (the middleware path, where there is no
    dependency injection).
    """
    if expected is None:
        expected = get_settings().agent_token
    if not expected:
        return
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Missing bearer token", "code": "auth_required"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    presented = authorization.split(" ", 1)[1].strip()
    if presented != expected and presented.startswith(api_tokens.PREFIX):
        # A token made in Settings, API: valid while not revoked or expired, and only for what its scopes allow.
        with Session(get_engine()) as session:
            problem = api_tokens.authenticate(session, presented, method, path)
        if problem is None:
            return
        if problem == "scope":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"detail": "This token is not allowed to do that", "code": "scope_denied"},
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": f"This token is {problem}" if problem != "invalid" else "Invalid bearer token",
                    "code": "auth_invalid"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    if presented != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Invalid bearer token", "code": "auth_invalid"},
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_agent_token(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> None:
    authorize_token(request.method, request.url.path, authorization, settings.agent_token)


async def require_agent_token_ws(websocket: WebSocket, *, scope_method: str = "GET") -> bool:
    """Token check for a WebSocket handshake.

    Browsers can't set ``Authorization`` on a ``WebSocket`` constructor,
    so this accepts the token via (in order) an ``Authorization: Bearer``
    header (CLI clients), a ``Sec-WebSocket-Protocol`` entry of the form
    ``labforge.token.<token>``, or a ``?token=<token>`` query parameter
    (web client). When no token is configured in settings, the API is
    open and this returns True without checking anything.

    ``scope_method`` is the HTTP method a scoped API token is checked
    against for this socket. A WebSocket has no method of its own, so the
    caller names the privilege level: a read-only stream passes ``"GET"``
    (needs ``labs:read``), but an interactive endpoint that can change the
    box -- the machine console is a root shell -- must pass ``"POST"`` so
    it requires ``labs:launch``. Without this a ``labs:read`` token opened
    a root console (B2).

    The caller must still call ``websocket.accept()`` after a True return.
    On False the socket has been closed with policy-violation (1008) and
    the caller should return immediately.
    """
    expected = get_settings().agent_token
    if not expected:
        return True

    presented: str | None = None
    authorization = websocket.headers.get("authorization")
    if authorization and authorization.lower().startswith("bearer "):
        presented = authorization.split(" ", 1)[1].strip()
    if not presented:
        subprotos = websocket.headers.get("sec-websocket-protocol", "")
        for part in (p.strip() for p in subprotos.split(",")):
            if part.startswith("labforge.token."):
                presented = part[len("labforge.token.") :].strip()
                break
    if not presented:
        presented = websocket.query_params.get("token")

    if presented == expected:
        return True
    if presented and presented.startswith(api_tokens.PREFIX):
        with Session(get_engine()) as session:
            problem = api_tokens.authenticate(session, presented, scope_method, websocket.url.path)
        if problem is None:
            return True

    await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    return False

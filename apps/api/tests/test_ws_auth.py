"""WebSocket token-scope checks (B2).

A scoped API token is checked against a WebSocket with a method the caller
chooses, because a socket has no method of its own. The machine console is
a root shell and must demand a launch-level token; the live telemetry
stream is read-only. Before the fix the console was checked as a GET, so a
labs:read token opened a root shell.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api import security
from labforge_core.services import api_tokens


class _FakeWebSocket:
    def __init__(self, token: str, path: str):
        self.headers = {"authorization": f"Bearer {token}"}
        self.query_params: dict[str, str] = {}
        self.url = SimpleNamespace(path=path)
        self.closed_code: int | None = None

    async def close(self, code: int = 1000) -> None:
        self.closed_code = code


@pytest.fixture
def engine_with_tokens(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        _, read_token = api_tokens.create(s, "reader", ["labs:read"], "Never")
        _, launch_token = api_tokens.create(s, "launcher", ["labs:read", "labs:launch"], "Never")
    monkeypatch.setattr(security, "get_engine", lambda: engine)
    monkeypatch.setattr(security, "get_settings", lambda: SimpleNamespace(agent_token="host-secret"))
    return read_token, launch_token


def _check(ws, **kw) -> bool:
    return asyncio.run(security.require_agent_token_ws(ws, **kw))


def test_read_token_cannot_open_console(engine_with_tokens):
    read_token, _ = engine_with_tokens
    ws = _FakeWebSocket(read_token, "/api/v1/labs/1/nodes/victim/console")
    assert _check(ws, scope_method="POST") is False
    assert ws.closed_code == 1008


def test_console_checked_as_get_would_admit_a_read_token(engine_with_tokens):
    """Documents the pre-fix vulnerability: the console used to be checked as
    a GET (the default), which labs:read satisfies. The console endpoint now
    passes scope_method="POST"; this asserts the old path was the hole."""
    read_token, _ = engine_with_tokens
    ws = _FakeWebSocket(read_token, "/api/v1/labs/1/nodes/victim/console")
    assert _check(ws, scope_method="GET") is True  # the bug, if console used GET


def test_launch_token_can_open_console(engine_with_tokens):
    _, launch_token = engine_with_tokens
    ws = _FakeWebSocket(launch_token, "/api/v1/labs/1/nodes/victim/console")
    assert _check(ws, scope_method="POST") is True
    assert ws.closed_code is None


def test_read_token_can_open_the_live_stream(engine_with_tokens):
    read_token, _ = engine_with_tokens
    ws = _FakeWebSocket(read_token, "/api/v1/labs/1/ws")
    assert _check(ws, scope_method="GET") is True
    assert ws.closed_code is None


def test_host_secret_opens_anything(engine_with_tokens):
    ws = _FakeWebSocket("host-secret", "/api/v1/labs/1/nodes/victim/console")
    assert _check(ws, scope_method="POST") is True

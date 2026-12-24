"""App-wide token enforcement (B3).

When an agent token is configured, every /api/v1 route except a short
public allowlist must reject a request that carries no token. Before this
the token was a per-route dependency, so any route (or new route) without
``dependencies=_AUTH`` was wide open -- 58 GET routes and a batch of write
routes returned 200 with no token.

This walks every HTTP route the app declares and asserts a tokenless call
is refused (401/403), then confirms a valid token opens a guarded route.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from labforge_core.api import security
from labforge_core.api.main import API_PREFIX, _PUBLIC_PATHS, app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(security, "get_settings", lambda: SimpleNamespace(agent_token="host-secret"))
    return TestClient(app)


def _concrete(path: str) -> str:
    """Fill path params with throwaway values; auth runs before routing so
    the value never matters, but the URL must be well-formed."""
    return re.sub(r"\{[^}]+\}", "1", path)


def _guarded_routes():
    seen = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue  # skip WebSocketRoute, Mount, etc.
        path = route.path
        if not path.startswith(API_PREFIX) or path in _PUBLIC_PATHS:
            continue
        methods = sorted((route.methods or set()) - {"OPTIONS", "HEAD"})
        for m in methods:
            seen.append((m, path))
    return seen


ROUTES = _guarded_routes()


def test_there_are_guarded_routes():
    # Guard against the walk silently finding nothing (e.g. app import change).
    assert len(ROUTES) > 30, f"only found {len(ROUTES)} guarded routes"


@pytest.mark.parametrize("method,path", ROUTES, ids=[f"{m} {p}" for m, p in ROUTES])
def test_route_rejects_a_tokenless_request(client, method, path):
    resp = client.request(method, _concrete(path), headers={})
    assert resp.status_code in (401, 403), (
        f"{method} {path} returned {resp.status_code} without a token; "
        "it is reachable unauthenticated"
    )


def test_public_health_needs_no_token(client):
    assert client.get("/api/v1/health").status_code == 200


def test_valid_token_opens_a_guarded_route(client):
    # /api/v1/summary is a plain GET; with the host secret it must not 401.
    resp = client.get("/api/v1/summary", headers={"Authorization": "Bearer host-secret"})
    assert resp.status_code != 401

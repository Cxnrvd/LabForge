"""App settings and summary endpoints: defaults, validation, NVD key privacy, migration parity."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api.routers import settings as settings_router
from labforge_core.api.routers import summary as summary_router
from labforge_core.models import Lab, get_session


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(settings_router.router, prefix="/api/v1")
    app.include_router(summary_router.router, prefix="/api/v1")

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    with TestClient(app) as c:
        c.engine = engine  # type: ignore[attr-defined]
        yield c


def test_get_returns_built_in_defaults(client):
    body = client.get("/api/v1/settings").json()
    assert body["network_defaults"]["cidr"] == "192.168.56.0/24"
    assert body["network_defaults"]["first_host"] == 10
    assert body["credential_defaults"]["fallback"] == {"username": "vagrant", "password": "vagrant"}
    assert body["credential_defaults"]["by_type"] == {}
    assert body["builtin_by_type"]["attacker"] == {"username": "kali", "password": "kali"}
    assert body["untouched"] is True
    assert "nvd_api_key" not in body


def test_put_round_trip_and_nvd_key_is_never_returned(client):
    payload = {
        "profile_name": "Sam",
        "workspace_name": "Home lab",
        "network_defaults": {"cidr": "10.0.0.0/16", "gateway": "10.0.0.1", "subnet_size": 24},
        "credential_defaults": {"by_type": {"firewall": {"username": "admin", "password": "pfsense"}}},
        "nvd_api_key": "abc123",
    }
    saved = client.put("/api/v1/settings", json=payload).json()
    assert saved["profile_name"] == "Sam"
    assert saved["network_defaults"]["cidr"] == "10.0.0.0/16"
    assert saved["credential_defaults"]["by_type"]["firewall"]["password"] == "pfsense"
    assert saved["nvd_key_set"] is True
    assert "abc123" not in str(saved)
    assert saved["untouched"] is False
    # Omitting the key on a later save keeps it; an empty string clears it.
    payload.pop("nvd_api_key")
    assert client.put("/api/v1/settings", json=payload).json()["nvd_key_set"] is True
    payload["nvd_api_key"] = ""
    assert client.put("/api/v1/settings", json=payload).json()["nvd_key_set"] is False


def test_generate_strong_defaults_off_and_round_trips(client):
    assert client.get("/api/v1/settings").json()["credential_defaults"]["generate_strong"] is False
    saved = client.put("/api/v1/settings", json={"credential_defaults": {"generate_strong": True}}).json()
    assert saved["credential_defaults"]["generate_strong"] is True
    assert client.get("/api/v1/settings").json()["credential_defaults"]["generate_strong"] is True
    # Turning it off again, and rows saved before the field existed, both read as off.
    saved = client.put("/api/v1/settings", json={"credential_defaults": {}}).json()
    assert saved["credential_defaults"]["generate_strong"] is False


@pytest.mark.parametrize(
    "network",
    [
        {"cidr": "not-a-cidr"},
        {"cidr": "192.168.56.0/24", "gateway": "10.9.9.1"},
        {"subnet_size": 31},
        {"subnet_size": 15},
        {"cidr": "10.0.0.0/24", "gateway": "10.0.0.1", "subnet_size": 16},
        {"provider": "hyperv"},
        {"dns": ["nope"]},
    ],
)
def test_bad_network_is_rejected(client, network):
    r = client.put("/api/v1/settings", json={"network_defaults": network})
    assert r.status_code == 422


@pytest.mark.parametrize(
    "creds",
    [
        {"fallback": {"username": "", "password": "x"}},
        {"fallback": {"username": "a", "password": "bad$pass"}},
        {"by_type": {"toaster": {"username": "a", "password": "b"}}},
    ],
)
def test_bad_credentials_are_rejected(client, creds):
    assert client.put("/api/v1/settings", json={"credential_defaults": creds}).status_code == 422


def test_summary_counts_labs(client):
    with Session(client.engine) as s:
        for status in ("running", "partial", "failed", "stopped"):
            s.add(Lab(topology_slug=status, name=status, status=status))
        s.commit()
    body = client.get("/api/v1/summary").json()
    assert body["labs_total"] == 4
    assert body["labs_running"] == 2
    assert body["labs_failed"] == 1
    assert body["templates"] > 0


def test_migration_matches_the_model():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0002_app_settings.py"
    spec = importlib.util.spec_from_file_location("m0002", path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    assert mod.down_revision == "0001_initial"
    cols = {c.name for c in SQLModel.metadata.tables["app_settings"].columns}
    assert {"profile_name", "network_defaults", "credential_defaults", "nvd_api_key", "created_at"} <= cols

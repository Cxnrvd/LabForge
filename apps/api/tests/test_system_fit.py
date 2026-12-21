"""/system/about and /system/fit: local facts only."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.services import hostenv, hostfit

client = TestClient(app)


def test_about_reports_version_and_that_update_check_is_not_built() -> None:
    body = client.get("/api/v1/system/about").json()
    assert body["version"]
    assert body["update_check"]["built"] is False
    assert "internet" in body["update_check"]["reason"]


def test_fit_splits_templates_by_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hostenv, "host_memory_mb", lambda: 4096)
    body = client.get("/api/v1/system/fit").json()
    assert body["ram_total_mb"] == 4096
    rows = body["templates"]
    assert rows
    for r in rows:
        assert r["fits"] == (r["ram_mb"] <= 4096 * hostfit.RAM_SHARE and r["reason"] != "disk")
        if not r["fits"] and r["reason"] == "memory":
            assert r["ram_mb"] > 4096 * hostfit.RAM_SHARE
    # Templates that fit are listed first.
    flags = [r["fits"] for r in rows]
    assert flags == sorted(flags, reverse=True)


def test_more_memory_never_fits_fewer_templates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hostenv, "host_memory_mb", lambda: 8192)
    small = client.get("/api/v1/system/fit").json()
    monkeypatch.setattr(hostenv, "host_memory_mb", lambda: 65536)
    big = client.get("/api/v1/system/fit").json()
    assert sum(r["fits"] for r in big["templates"]) >= sum(r["fits"] for r in small["templates"])
    assert big["max_machines"] > small["max_machines"]

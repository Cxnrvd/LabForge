"""Vendor catalog endpoint and the summary count."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api.main import app
from labforge_core.models import get_session


@pytest.fixture(autouse=True)
def _isolated_db():
    """Vendor and summary routes read overrides and labs, so give them a throwaway database."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    yield engine
    app.dependency_overrides.pop(get_session, None)


client = TestClient(app)


def test_vendors_lists_the_catalog_with_real_counts():
    r = client.get("/api/v1/vendors")
    assert r.status_code == 200
    items = r.json()
    assert len(items) >= 90
    ids = [v["id"] for v in items]
    assert len(ids) == len(set(ids)), "vendor ids must be unique"
    for v in items:
        assert v["templates"] >= 0 and v["images"] >= 0
        assert set(v["installers"]) == {"linux", "windows", "docker"}
    # Splunk is used by bundled templates and has a container role.
    splunk = next(v for v in items if v["id"] == "splunk")
    assert splunk["templates"] >= 1


def test_summary_reports_the_vendor_count():
    vendors = client.get("/api/v1/vendors").json()
    s = client.get("/api/v1/summary").json()
    assert s["vendors"] == len(vendors)


def test_template_count_is_per_template_not_per_alias():
    """A template using both a vendor's id and an alias still counts once."""
    from labforge_core.services.template_loader import list_templates

    n = len(list_templates())
    for v in client.get("/api/v1/vendors").json():
        assert v["templates"] <= n, f"{v['id']} counts more templates than exist"


def test_validation_errors_are_readable_not_a_python_repr():
    r = client.put("/api/v1/settings", json={"network_defaults": {"cidr": "999.1.1.0/24"}})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert "[{" not in body["detail"] and "'type'" not in body["detail"]
    assert "network_defaults.cidr" in body["detail"]


def test_hide_and_pin_a_vendor_override():
    base = client.get("/api/v1/summary").json()["vendors"]
    r = client.put("/api/v1/vendors/splunk/override", json={"hidden": True, "pinned_image": "splunk/splunk:9.3.0"})
    assert r.status_code == 200
    assert r.json()["hidden"] is True and r.json()["pinned_image"] == "splunk/splunk:9.3.0"
    listed = {v["id"]: v for v in client.get("/api/v1/vendors").json()}
    assert listed["splunk"]["hidden"] is True
    assert listed["splunk"]["pinned_image"] == "splunk/splunk:9.3.0"
    assert listed["apache"]["hidden"] is False
    # Hidden vendors are not counted for the sidebar, but still listed so Settings can unhide them.
    assert client.get("/api/v1/summary").json()["vendors"] == base - 1
    # Hidden off and no image clears the row.
    r = client.put("/api/v1/vendors/splunk/override", json={"hidden": False, "pinned_image": ""})
    assert r.status_code == 200
    again = {v["id"]: v for v in client.get("/api/v1/vendors").json()}
    assert again["splunk"]["hidden"] is False and again["splunk"]["pinned_image"] is None
    assert client.get("/api/v1/summary").json()["vendors"] == base


@pytest.mark.parametrize("image", ["has space", "bad;rm -rf", "$(whoami)", "back`tick`", "-leading-dash"])
def test_bad_pinned_image_is_refused(image):
    r = client.put("/api/v1/vendors/splunk/override", json={"hidden": False, "pinned_image": image})
    assert r.status_code == 422


def test_unknown_vendor_override_is_404_and_delete_is_idempotent():
    assert client.put("/api/v1/vendors/not-a-vendor/override", json={"hidden": True}).status_code == 404
    assert client.delete("/api/v1/vendors/splunk/override").status_code == 204
    assert client.delete("/api/v1/vendors/splunk/override").status_code == 204


def test_migration_0003_matches_the_model():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0003_catalog_overrides.py"
    spec = importlib.util.spec_from_file_location("m0003", path)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    assert mod.down_revision == "0002_app_settings"
    cols = {c.name for c in SQLModel.metadata.tables["catalog_overrides"].columns}
    assert cols == {"vendor_id", "hidden", "pinned_image", "updated_at"}

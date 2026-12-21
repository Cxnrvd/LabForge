"""Template card chips."""

from __future__ import annotations

from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.services.template_chips import chips
from labforge_core.services.template_loader import get_template


def test_chips_come_from_the_template():
    assert "Parameters" in chips(get_template("basic-ad"))
    assert "OT" in chips(get_template("smart-factory"))
    assert "Large" not in chips(get_template("wifi-lab"))


def test_large_needs_a_lot_of_memory():
    t = get_template("basic-ad").model_copy(deep=True)
    for n in t.nodes:
        n.config.memory_mb = 16384
    assert "Large" in chips(t)


def test_listing_carries_chips():
    rows = {r["id"]: r for r in TestClient(app).get("/api/v1/templates").json()}
    assert all(isinstance(r["chips"], list) for r in rows.values())
    assert "Parameters" in rows["basic-ad"]["chips"]

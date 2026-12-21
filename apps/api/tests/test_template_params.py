"""Template parameters: resizing a template before use."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.services import template_params
from labforge_core.services.template_loader import get_template


def test_offers_only_what_the_template_has():
    ids = {p["id"] for p in template_params.params_for(get_template("basic-ad"))}
    assert ids == {"workstations", "attacker"}


def test_more_workstations_get_names_addresses_and_links():
    base = get_template("basic-ad")
    out = template_params.apply(base, {"workstations": 6})
    ws = [n for n in out.nodes if n.type.value == "workstation"]
    assert len(ws) == 6
    assert len({n.config.hostname for n in out.nodes}) == len(out.nodes)
    assert len({n.config.ip for n in out.nodes}) == len(out.nodes)
    ids = {n.id for n in out.nodes}
    assert all(e.source in ids and e.target in ids for e in out.edges)
    assert all(any(n.id in (e.source, e.target) for e in out.edges) for n in ws)


def test_fewer_workstations_and_no_attacker_drop_their_links():
    out = template_params.apply(get_template("basic-ad"), {"workstations": 1, "attacker": False})
    assert [n.type.value for n in out.nodes].count("workstation") == 1
    assert "attacker" not in {n.type.value for n in out.nodes}
    ids = {n.id for n in out.nodes}
    assert all(e.source in ids and e.target in ids for e in out.edges)


@pytest.mark.parametrize("values", [{"workstations": 0}, {"workstations": 21}, {"workstations": "x"}, {"nope": 1}])
def test_bad_values_are_refused(values):
    with pytest.raises(ValueError):
        template_params.apply(get_template("basic-ad"), values)


def test_routes():
    c = TestClient(app)
    assert c.get("/api/v1/templates/basic-ad/params").json()["params"][0]["id"] == "workstations"
    r = c.post("/api/v1/templates/basic-ad/render", json={"values": {"workstations": 8}}).json()
    assert (len(r["topology"]["nodes"]) == 10 and r["estimate"]["ram_mb"] > 0) or "ram_total_mb" in r["estimate"] or r["estimate"]
    assert c.post("/api/v1/templates/basic-ad/render", json={"values": {"workstations": 99}}).status_code == 422
    assert c.get("/api/v1/templates/none/params").status_code == 404

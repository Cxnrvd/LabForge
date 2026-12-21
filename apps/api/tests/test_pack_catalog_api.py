"""Pack catalog endpoints used by the Packs screen: usage, file viewer and library check."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from labforge_schema import LabConfig
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api.routers import cves
from labforge_core.api.routers import packs as packs_router
from labforge_core.models import Lab
from labforge_core.packs import get_registry
from labforge_core.services import pack_usage


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(packs_router.router, prefix="/api/v1")
    return TestClient(app)


@pytest.fixture
def engine(monkeypatch):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    monkeypatch.setattr(pack_usage, "get_engine", lambda: eng)
    yield eng
    eng.dispose()


def _topology(pack_id: str) -> LabConfig:
    return LabConfig.model_validate({
        "name": "usage-test",
        "network_cidr": "10.55.0.0/24",
        "provider": "docker",
        "nodes": [{
            "id": "n1", "type": "target", "label": "web01", "position": {"x": 0, "y": 0},
            "config": {
                "os": "ubuntu_2204", "ip": "10.55.0.10", "hostname": "web01",
                "credentials": {"username": "labuser", "password": "LabPass123!"},
                "packs": [{"id": pack_id, "params": {}}],
            },
        }],
    })


def test_usage_lists_labs_that_attach_a_pack(engine, tmp_path: Path):
    workspace = tmp_path / "lab-1"
    workspace.mkdir()
    (workspace / "topology.json").write_text(_topology("cve-2021-41773").model_dump_json(), encoding="utf-8")
    with Session(engine) as s:
        s.add(Lab(topology_slug="usage-test", name="Acme IR lab", workspace_path=str(workspace), status="running"))
        s.add(Lab(topology_slug="gone", name="No workspace", workspace_path=str(tmp_path / "missing")))
        s.commit()
    body = _client().get("/api/v1/packs/usage").json()["usage"]
    assert [row["name"] for row in body["cve-2021-41773"]["labs"]] == ["Acme IR lab"]
    assert body["cve-2021-41773"]["labs"][0]["status"] == "running"


def test_usage_lists_bundled_templates(engine, monkeypatch):
    template = _topology("cve-2021-41773")
    monkeypatch.setattr(pack_usage, "list_templates", lambda: [template])
    usage = _client().get("/api/v1/packs/usage").json()["usage"]
    assert usage["cve-2021-41773"]["templates"] == [{"id": template.id, "name": "usage-test"}]
    assert usage["cve-2021-41773"]["labs"] == []


def test_pack_files_lists_and_reads_only_inside_the_pack():
    client = _client()
    pack_id = "cve-2021-41773"
    files = client.get(f"/api/v1/packs/{pack_id}/files").json()["files"]
    paths = [f["path"] for f in files]
    assert "pack.yaml" in paths
    body = client.get(f"/api/v1/packs/{pack_id}/files/pack.yaml").json()
    assert body["path"] == "pack.yaml"
    assert pack_id in body["text"]
    assert client.get(f"/api/v1/packs/{pack_id}/files/../../README.md").status_code == 404
    assert client.get(f"/api/v1/packs/{pack_id}/files/nope.txt").status_code == 404
    assert client.get("/api/v1/packs/no-such-pack/files").status_code == 404


def test_pack_file_too_large_is_not_sent(monkeypatch):
    monkeypatch.setattr(packs_router, "_MAX_FILE_BYTES", 10)
    body = _client().get("/api/v1/packs/cve-2021-41773/files/pack.yaml").json()
    assert body["text"] is None
    assert body["truncated"] is True


def test_library_check_reports_pack_count_and_problems():
    body = _client().post("/api/v1/packs/check").json()
    assert body["packs"] == len(get_registry().packs)
    assert body["problems"] == []


def test_library_check_can_target_one_pack():
    client = _client()
    body = client.post("/api/v1/packs/check", params={"pack": "cve-2021-41773"}).json()
    assert body == {"packs": 1, "problems": []}
    assert client.post("/api/v1/packs/check", params={"pack": "no-such-pack"}).status_code == 404


def test_node_suggestions_follow_cves_and_roles_and_skip_attached():
    client = _client()
    body = {"cves": ["CVE-2021-41773"], "roles": [], "attached": [], "os": "ubuntu_2204", "provider": "docker"}
    rows = client.post("/api/v1/packs/suggest-for-node", json=body).json()["suggestions"]
    assert any(r["pack_id"] == "cve-2021-41773" and r["detail"] == "Matches CVE-2021-41773 on this machine" for r in rows)
    body["attached"] = ["cve-2021-41773"]
    again = client.post("/api/v1/packs/suggest-for-node", json=body).json()["suggestions"]
    assert all(r["pack_id"] != "cve-2021-41773" for r in again)
    roles = {**body, "cves": [], "attached": [], "roles": ["apache@2.4.49"]}
    by_role = client.post("/api/v1/packs/suggest-for-node", json=roles).json()["suggestions"]
    assert all(r["how"] == "role" for r in by_role)


def test_node_suggestions_ignore_bad_cve_ids():
    body = {"cves": ["nope"], "roles": [], "attached": [], "os": "ubuntu_2204", "provider": "virtualbox"}
    assert _client().post("/api/v1/packs/suggest-for-node", json=body).json() == {"suggestions": []}


def test_cve_coverage_lists_packs_and_uncovered_cves():
    app = FastAPI()
    app.include_router(cves.router, prefix="/api/v1")
    rows = {r["cve_id"]: r for r in TestClient(app).get("/api/v1/cves/coverage").json()}
    apache = rows["CVE-2021-41773"]
    assert apache["coverage"] == "real" and apache["packs"][0]["id"] == "cve-2021-41773"
    assert apache["packs"][0]["checks"] > 0
    assert rows["CVE-2017-0144"]["coverage"] == "none" and rows["CVE-2017-0144"]["packs"] == []
    assert {r["coverage"] for r in rows.values()} <= {"real", "equivalent", "evidence", "notes", "none"}

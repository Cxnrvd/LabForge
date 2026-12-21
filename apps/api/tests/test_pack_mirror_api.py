"""Pack mirror endpoints: verify, remove, air-gapped mode."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from labforge_schema import OsType, Provider

from labforge_core.api.routers import packs as packs_router
from labforge_core.packs import artifacts as pack_artifacts
from labforge_core.packs import get_registry
from labforge_core.packs.artifacts import Artifact
from labforge_core.packs.render import plan_node
from labforge_core.packs.selftest import artifacts_needed, sample_topology
from labforge_core.services import air_gap


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(packs_router.router, prefix="/api/v1")
    return TestClient(app)


@pytest.fixture
def mirror(tmp_path: Path, monkeypatch) -> Path:
    root = tmp_path / "mirror"
    root.mkdir()
    monkeypatch.setattr(pack_artifacts, "mirror_dir", lambda: root)
    return root


def _pin(monkeypatch, name: str, data: bytes) -> Artifact:
    art = Artifact(name=name, url="https://example.test/" + name, sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    monkeypatch.setattr(pack_artifacts, "load_lock", lambda paths=None: {name: art})
    return art


def test_verify_reports_ok_mismatch_missing_and_unpinned(mirror: Path, monkeypatch):
    _pin(monkeypatch, "tool.tar.gz", b"good bytes")
    client = _client()
    assert client.post("/api/v1/packs/artifacts/tool.tar.gz/verify").json()["status"] == "missing"
    (mirror / "tool.tar.gz").write_bytes(b"good bytes")
    assert client.post("/api/v1/packs/artifacts/tool.tar.gz/verify").json()["status"] == "ok"
    (mirror / "tool.tar.gz").write_bytes(b"tampered")
    body = client.post("/api/v1/packs/artifacts/tool.tar.gz/verify").json()
    assert body["status"] == "mismatch"
    assert body["sha256"] == hashlib.sha256(b"tampered").hexdigest()
    assert client.post("/api/v1/packs/artifacts/other.zip/verify").json()["status"] == "unpinned"


def test_verify_all_only_hashes_files_that_exist(mirror: Path, monkeypatch):
    _pin(monkeypatch, "tool.tar.gz", b"x")
    client = _client()
    assert client.post("/api/v1/packs/artifacts/verify").json() == {"results": []}
    (mirror / "tool.tar.gz").write_bytes(b"x")
    assert [r["status"] for r in client.post("/api/v1/packs/artifacts/verify").json()["results"]] == ["ok"]


def test_remove_deletes_the_mirrored_copy_but_keeps_the_pin(mirror: Path, monkeypatch):
    _pin(monkeypatch, "tool.tar.gz", b"x")
    (mirror / "tool.tar.gz").write_bytes(b"x")
    client = _client()
    assert client.delete("/api/v1/packs/artifacts/tool.tar.gz").json() == {"removed": True}
    assert not (mirror / "tool.tar.gz").exists()
    assert client.delete("/api/v1/packs/artifacts/tool.tar.gz").json() == {"removed": False}
    assert client.delete("/api/v1/packs/artifacts/..bad").status_code in (400, 404)


def test_status_lists_hash_kind_and_mirror_usage(mirror: Path, monkeypatch):
    _pin(monkeypatch, "ubuntu.box", b"abc")
    monkeypatch.setattr(packs_router, "artifacts_needed", lambda ids=None: {"ubuntu.box"} if ids is None else set())
    (mirror / "ubuntu.box").write_bytes(b"abc")
    body = _client().get("/api/v1/packs/artifacts").json()
    row = body["artifacts"][0]
    assert row["kind"] == "box"
    assert row["sha256"] == hashlib.sha256(b"abc").hexdigest()
    assert row["mirrored"] is True
    assert body["used_bytes"] == 3
    assert body["free_bytes"] > 0
    assert body["air_gapped"] is False
    assert row["packs"] == []


def test_air_gapped_blocks_downloads_and_nvd(mirror: Path, monkeypatch):
    client = _client()
    assert client.put("/api/v1/packs/air-gapped", json={"enabled": True}).json() == {"air_gapped": True}
    assert air_gap.is_air_gapped()
    assert client.post("/api/v1/packs/artifacts/fetch").status_code == 409
    body = client.get("/api/v1/packs/suggest", params={"cve": "CVE-2021-41773"}).json()
    assert body["nvd_checked"] is False
    assert "air-gapped" in body["nvd_error"]
    with pytest.raises(air_gap.AirGapped):
        pack_artifacts._download("https://example.test/x", mirror / "x")
    assert client.put("/api/v1/packs/air-gapped", json={"enabled": False}).json() == {"air_gapped": False}


def test_air_gapped_build_plan_names_unmirrored_artifacts(mirror: Path):
    registry = get_registry()
    pack = next(p for p in registry.all() if p.spec.platforms.docker and artifacts_needed([p.id]))
    topo = sample_topology(pack, Provider.DOCKER, OsType.UBUNTU_2204)
    assert plan_node(topo.nodes[0], topo).errors == []
    air_gap.set_air_gapped(True)
    errors = plan_node(topo.nodes[0], topo).errors
    assert any("air-gapped mode blocks downloads" in e and pack.id in e for e in errors)


def test_a_file_of_the_wrong_size_is_on_disk_but_not_mirrored(mirror: Path, monkeypatch):
    _pin(monkeypatch, "tool.tar.gz", b"expected")
    monkeypatch.setattr(packs_router, "artifacts_needed", lambda ids=None: {"tool.tar.gz"} if ids is None else set())
    (mirror / "tool.tar.gz").write_bytes(b"short")
    row = _client().get("/api/v1/packs/artifacts").json()["artifacts"][0]
    assert row["on_disk"] is True
    assert row["mirrored"] is False

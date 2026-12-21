"""Vulhub importer: scan a local checkout and make packs from the ready environments."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.packs import reload_registry
from labforge_core.services import vulhub_import, workspace


def _env(root, product, name, compose, readme="Apache HTTP Server 2.4.49 path traversal.\n"):
    d = root / product / name
    d.mkdir(parents=True)
    (d / "docker-compose.yml").write_text(compose)
    (d / "README.md").write_text("# Title\n\n" + readme)


@pytest.fixture()
def vulhub(tmp_path, monkeypatch):
    root = tmp_path / "vulhub"
    _env(root, "apache", "CVE-2021-41773", "services:\n web:\n  image: vulhub/httpd:2.4.49\n  ports: ['8080:80']\n")
    _env(root, "spring", "CVE-2022-22965", "services:\n web:\n  build: .\n  ports: ['8080:8080']\n")
    _env(root, "windows-rdp", "bluekeep", "services:\n w:\n  image: dockurr/windows\n  ports: ['3389:3389']\n", "CVE-2019-0708 BlueKeep.\n")
    _env(root, "multi", "CVE-2020-0001", "services:\n a:\n  image: x\n  ports: ['1:1']\n b:\n  image: y\n")
    monkeypatch.setattr(workspace, "config_dir", lambda: tmp_path / "config")
    reload_registry()
    yield root
    reload_registry()


def test_scan_classifies_each_environment(vulhub):
    r = vulhub_import.scan(vulhub)
    by = {e["path"]: e for e in r["entries"]}
    assert by["apache/CVE-2021-41773"]["status"] == "ready" and by["apache/CVE-2021-41773"]["ports"] == [80]
    assert by["spring/CVE-2022-22965"]["status"] == "review" and "build:" in by["spring/CVE-2022-22965"]["reason"]
    assert by["windows-rdp/bluekeep"]["status"] == "unsupported" and by["windows-rdp/bluekeep"]["cves"] == ["CVE-2019-0708"]
    assert by["multi/CVE-2020-0001"]["status"] == "review"
    assert r["counts"] == {"ready": 1, "review": 2, "unsupported": 1}


def test_scan_refuses_a_bad_folder(tmp_path):
    with pytest.raises(vulhub_import.VulhubError):
        vulhub_import.scan(tmp_path / "missing")
    with pytest.raises(vulhub_import.VulhubError):
        vulhub_import.scan(tmp_path)


def test_import_writes_a_pack_the_library_then_loads(vulhub, tmp_path):
    c = TestClient(app)
    res = c.post("/api/v1/packs/import/vulhub", json={"path": str(vulhub), "selected": ["apache/CVE-2021-41773", "spring/CVE-2022-22965", "../x"]}).json()
    assert res["imported"] == ["vulhub-apache-cve-2021-41773"]
    assert len(res["skipped"]) == 2
    assert c.get("/api/v1/packs/vulhub-apache-cve-2021-41773").status_code == 200
    again = c.post("/api/v1/packs/import/vulhub", json={"path": str(vulhub), "selected": ["apache/CVE-2021-41773"]}).json()
    assert again["imported"] == [] and "already imported" in again["skipped"][0]["reason"]


def test_scan_route(vulhub):
    c = TestClient(app)
    assert c.post("/api/v1/packs/import/vulhub/scan", json={"path": str(vulhub)}).json()["counts"]["ready"] == 1
    assert c.post("/api/v1/packs/import/vulhub/scan", json={"path": "/nope/none"}).status_code == 422

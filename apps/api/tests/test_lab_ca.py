"""Lab certificate authority: CA, issuing, re-issuing and the routes."""

from __future__ import annotations

import os

import pytest
from cryptography import x509
from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.services import lab_ca


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("LABFORGE_CONFIG_DIR", str(tmp_path))
    return tmp_path


def test_nothing_exists_until_something_is_issued(cfg):
    assert lab_ca.ca_info() is None and lab_ca.issued() == []
    assert not (cfg / "ca").exists()


def test_issue_signs_with_the_ca_and_names_the_domain(cfg):
    row = lab_ca.issue("www.acme.lab", "web01")
    assert row["domain"] == "www.acme.lab" and row["machine"] == "web01" and row["status"] == "valid"
    ca = x509.load_pem_x509_certificate(lab_ca.ca_pem())
    leaf = x509.load_pem_x509_certificate((cfg / "ca" / "issued" / "www.acme.lab" / "cert.pem").read_bytes())
    assert leaf.issuer == ca.subject
    san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert san.get_values_for_type(x509.DNSName) == ["www.acme.lab"]
    if os.name != "nt":  # Windows has no POSIX file modes
        assert oct((cfg / "ca" / "ca.key").stat().st_mode & 0o777) == "0o600"
    assert lab_ca.ca_info()["sha256"].count(":") == 31


def test_reissue_replaces_and_short_lifetimes_are_flagged(cfg):
    first = (lab_ca.issue("a.acme.lab", None, 10), (cfg / "ca" / "issued" / "a.acme.lab" / "cert.pem").read_bytes())
    assert first[0]["status"] == "expires_soon"
    again = lab_ca.issue("a.acme.lab", "web01", 365)
    assert again["status"] == "valid" and len(lab_ca.issued()) == 1
    assert (cfg / "ca" / "issued" / "a.acme.lab" / "cert.pem").read_bytes() != first[1]


@pytest.mark.parametrize("bad", ["nodots", "bad_name.lab", "../x.lab", "a" * 300 + ".lab", ""])
def test_bad_domains_are_refused(cfg, bad):
    with pytest.raises(lab_ca.CertError):
        lab_ca.issue(bad)


def test_routes(cfg):
    c = TestClient(app)
    assert c.get("/api/v1/certs/ca.pem").status_code == 404
    assert c.get("/api/v1/certs").json() == {"ca": None, "issued": []}
    r = c.post("/api/v1/certs/issue", json={"domain": "siem.acme.lab", "machine": "siem01"})
    assert r.status_code == 200 and r.json()["ca"]["name"] == "LabForge Lab Root CA"
    assert b"BEGIN CERTIFICATE" in c.get("/api/v1/certs/ca.pem").content
    assert c.post("/api/v1/certs/issue", json={"domain": "nope"}).status_code == 422
    assert [x["domain"] for x in c.get("/api/v1/certs").json()["issued"]] == ["siem.acme.lab"]

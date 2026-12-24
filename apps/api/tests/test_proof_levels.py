"""Proof is shown at the level it was earned (C-b).

A check that only confirms a TCP port is open is not proof that the real
software is there. "Proven" is reserved for checks that confirm the
service (version_confirmed) or an exploit (exploit_confirmed). Read-only
pack checks never exploit, so the ceiling here is version_confirmed.
"""

from __future__ import annotations

from labforge_core.packs.model import VerifyCheck
from labforge_core.services import proof

PACKS = {"web": [{"id": "p-web"}], "db": [{"id": "p-db"}]}


def _checks(host_checks):
    return {"hosts": {h: {"status": "ok", "checks": cs, "error": None} for h, cs in host_checks.items()}}


UP = {"services": [
    {"service": "web", "status": "ready", "message": "Ready"},
    {"service": "db", "status": "ready", "message": "Ready"},
]}


def test_check_proof_level_classification():
    assert VerifyCheck(type="tcp", port=80).proof_level == "port_open"
    assert VerifyCheck(type="http", url="http://x/").proof_level == "port_open"
    assert VerifyCheck(type="http", url="http://x/", expect_body_regex="Apache/2.4").proof_level == "version_confirmed"
    assert VerifyCheck(type="http", url="http://x/", expect_status=200).proof_level == "version_confirmed"
    assert VerifyCheck(type="command", command="true").proof_level == "port_open"
    assert VerifyCheck(type="command", command="httpd -v", expect_regex="2.4.49").proof_level == "version_confirmed"
    assert VerifyCheck(type="file", path="/etc/x", expect_regex="y").proof_level == "version_confirmed"
    assert VerifyCheck(type="service", service="nginx").proof_level == "version_confirmed"


def test_port_only_evidence_is_not_proven():
    verify = _checks({"web": [{"pack": "p-web", "check": "port 80", "status": "ok"}]})
    levels = {("p-web", "port 80"): "port_open"}
    r = proof.build(health={"services": [{"service": "web", "status": "ready", "message": "Ready"}]},
                    verify=verify, packs={"web": [{"id": "p-web"}]}, levels=levels)
    assert r["verdict"] == "partly"
    assert "port is open" in r["summary"] and "web" in r["summary"]
    web = next(m for m in r["machines"] if m["hostname"] == "web")
    assert web["proof_level"] == "port_open"


def test_version_confirmed_evidence_is_proven():
    verify = _checks({
        "web": [{"pack": "p-web", "check": "server banner", "status": "ok"}],
        "db": [{"pack": "p-db", "check": "mysql version", "status": "ok"}],
    })
    levels = {("p-web", "server banner"): "version_confirmed", ("p-db", "mysql version"): "version_confirmed"}
    r = proof.build(health=UP, verify=verify, packs=PACKS, levels=levels)
    assert r["verdict"] == "proven"
    assert all(m["proof_level"] == "version_confirmed" for m in r["machines"])


def test_one_port_only_machine_blocks_the_whole_lab():
    verify = _checks({
        "web": [{"pack": "p-web", "check": "banner", "status": "ok"}],
        "db": [{"pack": "p-db", "check": "port 3306", "status": "ok"}],
    })
    levels = {("p-web", "banner"): "version_confirmed", ("p-db", "port 3306"): "port_open"}
    r = proof.build(health=UP, verify=verify, packs=PACKS, levels=levels)
    assert r["verdict"] == "partly" and "db" in r["summary"] and "web" not in r["summary"]


def test_without_levels_the_verdict_is_unchanged():
    # Back-compat: no levels map means no grading, so port-only still proves.
    verify = _checks({"web": [{"pack": "p-web", "check": "port 80", "status": "ok"}]})
    r = proof.build(health={"services": [{"service": "web", "status": "ready", "message": "Ready"}]},
                    verify=verify, packs={"web": [{"id": "p-web"}]})
    assert r["verdict"] == "proven"

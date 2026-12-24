"""Proof is shown at the level it was earned (C-b).

A check that only confirms a TCP port is open is not proof that the real
software is there. "Proven" is reserved for checks that confirm the
service (version_confirmed) or an exploit (exploit_confirmed). Read-only
pack checks never exploit, so the ceiling here is version_confirmed.
"""

from __future__ import annotations

from labforge_core.packs.model import VerifyCheck
from labforge_core.services import pack_verify, proof
from labforge_core.services.template_loader import get_template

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


# Retest item 5: "Proven" needs EVERY pack on EVERY machine to pass at least one
# version-level check. A machine's single strongest piece of evidence used to be
# enough, which let these three cases read as proven when they should not.
def test_a_pack_with_no_checks_is_not_proven():
    # web's pack is confirmed; db carries a pack but ships no checks at all.
    verify = _checks({"web": [{"pack": "p-web", "check": "banner", "status": "ok"}], "db": []})
    levels = {("p-web", "banner"): "version_confirmed"}
    r = proof.build(health=UP, verify=verify, packs=PACKS, levels=levels)
    assert r["verdict"] == "partly" and "db" in r["summary"] and "web" not in r["summary"]


def test_a_check_of_unknown_strength_is_not_proven():
    # The passing check has no entry in the levels map, so its strength is unknown.
    verify = _checks({"web": [{"pack": "p-web", "check": "mystery", "status": "ok"}]})
    r = proof.build(health={"services": [{"service": "web", "status": "ready", "message": "Ready"}]},
                    verify=verify, packs={"web": [{"id": "p-web"}]}, levels={})
    assert r["verdict"] == "partly" and "web" in r["summary"]


def test_a_confirmed_pack_does_not_mask_a_port_only_pack_on_the_same_machine():
    # One machine, two packs: p-web confirmed, p-extra only an open port. The
    # machine's best evidence is version_confirmed, but p-extra is not proven.
    verify = _checks({"web": [
        {"pack": "p-web", "check": "banner", "status": "ok"},
        {"pack": "p-extra", "check": "port 8080", "status": "ok"},
    ]})
    levels = {("p-web", "banner"): "version_confirmed", ("p-extra", "port 8080"): "port_open"}
    r = proof.build(health={"services": [{"service": "web", "status": "ready", "message": "Ready"}]},
                    verify=verify, packs={"web": [{"id": "p-web"}, {"id": "p-extra"}]}, levels=levels)
    assert r["verdict"] == "partly" and "web" in r["summary"]


def test_every_pack_version_confirmed_on_every_machine_is_proven():
    verify = _checks({"web": [
        {"pack": "p-web", "check": "banner", "status": "ok"},
        {"pack": "p-extra", "check": "cfg", "status": "ok"},
    ]})
    levels = {("p-web", "banner"): "version_confirmed", ("p-extra", "cfg"): "version_confirmed"}
    r = proof.build(health={"services": [{"service": "web", "status": "ready", "message": "Ready"}]},
                    verify=verify, packs={"web": [{"id": "p-web"}, {"id": "p-extra"}]}, levels=levels)
    assert r["verdict"] == "proven"


# Retest (regression from 5506850): proof.build read p["id"], but the rows
# pack_summary() actually hands it key the id as "pack_id". With real data the
# machine's pack list was a stringified dict that never matched the graded
# pack ids, so "proven" could never happen. These two build their packs and
# levels the real way instead of by hand, so the key mismatch fails the test.
def _real_lab(cve: str):
    """A one-vuln Docker topology plus the packs/levels/all-pass verify the
    real services produce for it, so the data shape matches the running app."""
    topo = get_template("cve-lab-log4shell")
    topo = topo.model_validate(topo.model_dump())  # a fresh copy to mutate
    for n in topo.nodes:
        if n.config.cves:
            n.config.cves = [cve]
    packs = {h: rows for h, rows in pack_verify.pack_summary(topo).items() if rows}
    levels = pack_verify.check_level_map(topo)
    hosts = {}
    for h, rows in packs.items():
        checks = [{"pack": row["pack_id"], "check": cn, "status": "ok"}
                  for row in rows for cn in row["check_names"]]
        hosts[h] = {"status": "ok", "checks": checks, "error": None}
    verify = {"hosts": hosts}
    health = {"services": [{"service": h, "status": "ready", "message": "Ready"} for h in packs]}
    return health, verify, packs, levels


def test_real_pack_summary_shape_with_a_version_check_is_proven():
    # GNU Bash Shellshock (vulhub-bash-cve-2014-6271) ships a version_confirmed
    # check, so a lab where every check passes must read "proven".
    health, verify, packs, levels = _real_lab("CVE-2014-6271")
    r = proof.build(health=health, verify=verify, packs=packs, levels=levels)
    assert r["verdict"] == "proven", r["summary"]
    m = next(x for x in r["machines"] if x["packs"])
    # The machine's pack list is the real id, not a stringified dict.
    assert m["packs"] == ["vulhub-bash-cve-2014-6271"]


def test_real_pack_summary_shape_with_a_port_only_pack_is_partly():
    # 1Panel (vulhub-1panel-cve-2024-39907) ships only a tcp check, so even with
    # every check passing the best evidence is an open port: "partly".
    health, verify, packs, levels = _real_lab("CVE-2024-39907")
    r = proof.build(health=health, verify=verify, packs=packs, levels=levels)
    assert r["verdict"] == "partly", r["summary"]
    assert "port is open" in r["summary"]

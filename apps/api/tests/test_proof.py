"""The one-answer proof of a lab, built from results the lab already has."""

from __future__ import annotations

from labforge_core.services import atomics, proof

UP = {"services": [{"service": "web", "status": "ready", "message": "Ready"}, {"service": "db", "status": "ready", "message": "Ready"}]}
PACKS = {"web": [{"id": "cve-2021-41773"}], "db": []}


def _verify(status="ok", failed=False):
    checks = [{"pack": "cve-2021-41773", "check": "CGI loaded", "status": "fail" if failed else "ok", "detail": "no cgid module" if failed else ""}]
    return {"hosts": {"web": {"status": "failed" if failed else status, "checks": checks, "error": None}}}


def test_all_checks_pass_and_machines_up_is_proven():
    r = proof.build(health=UP, verify=_verify(), packs=PACKS)
    assert (r["verdict"] == "proven" and "1 checks" in r["summary"]) or "All 1" in r["summary"]


def test_a_failed_check_names_the_machine_and_the_check():
    r = proof.build(health=UP, verify=_verify(failed=True), packs=PACKS)
    web = next(m for m in r["machines"] if m["hostname"] == "web")
    assert web["state"] == "failed" and web["failed"][0]["check"] == "CGI loaded"
    assert r["verdict"] in ("partly", "not_proven") and "web" in r["summary"]


def test_a_container_that_is_not_ready_cannot_be_proven_even_if_checks_passed():
    h = {"services": [{"service": "web", "status": "unhealthy", "message": "Unhealthy"}]}
    r = proof.build(health=h, verify=_verify(), packs=PACKS)
    web = next(m for m in r["machines"] if m["hostname"] == "web")
    assert r["verdict"] != "proven" and web["up"] is False


def test_checks_that_never_ran_are_partly_not_proven():
    r = proof.build(health=UP, verify={"hosts": {}}, packs=PACKS)
    assert r["verdict"] == "partly" and "web" in r["summary"]


def test_a_lab_without_packs_says_there_is_nothing_to_check():
    r = proof.build(health=UP, verify=None, packs={})
    assert r["verdict"] == "nothing_to_check"


def test_a_siem_agent_that_is_not_active_blocks_the_proof():
    r = proof.build(health=UP, verify=_verify(), packs=PACKS, agents=[{"name": "victim", "status": "unknown"}])
    assert r["verdict"] != "proven" and "victim" in r["summary"]


def test_an_error_running_checks_is_reported_not_hidden():
    v = {"hosts": {"web": {"status": "error", "checks": [], "error": "did not finish"}}}
    r = proof.build(health=UP, verify=v, packs=PACKS)
    web = next(m for m in r["machines"] if m["hostname"] == "web")
    assert web["state"] == "error" and web["error"] == "did not finish"


def test_siem_agents_lists_clients_but_not_the_manager(tmp_path, monkeypatch):
    out = "ID: 000, Name: wazuh-manager (server), IP: 127.0.0.1, Active/Local\nID: 001, Name: victim, IP: any, Unknown\n"
    monkeypatch.setattr(atomics, "wazuh_host", lambda ws: "mgr")

    class P:
        returncode, stdout = 0, out

    monkeypatch.setattr(atomics.machine_ops, "_run", lambda *a, **k: P())
    assert atomics.siem_agents(tmp_path) == [{"name": "victim", "status": "unknown"}]

"""Windows guest report service and the host-side verify runner."""

from __future__ import annotations

from labforge_core.services import pack_verify, windows_report


def test_report_ps1_opens_the_right_port_and_only_reads():
    script = windows_report.report_ps1()
    assert "55900" in script
    assert "GetContext" in script and "HttpListener" in script
    # Read-only: no Set-ItemProperty, no New-Item on registry, no exploit.
    for forbidden in ("Set-ItemProperty", "Remove-Item HKLM", "Invoke-Mimikatz"):
        assert forbidden not in script


def test_parse_report_keeps_only_known_fields():
    body = '{"build": 17763, "ubr": 1457, "nla_enabled": false, "unknown": 42}'
    out = windows_report.parse_report(body)
    assert out == {"build": 17763, "ubr": 1457, "nla_enabled": False}


def test_parse_report_rejects_a_non_object_or_invalid_json():
    assert windows_report.parse_report("not json") == {}
    assert windows_report.parse_report("[1, 2, 3]") == {}


def test_judge_build_matches_the_wanted_number():
    row = {"pack": "p", "check": "n", "fact": "build", "value": 17763, "expect_regex": None}
    at = "now"
    assert pack_verify._judge_win_fact(row, {"build": 17763}, at)["status"] == "ok"
    assert pack_verify._judge_win_fact(row, {"build": 19041}, at)["status"] == "fail"


def test_judge_hotfix_missing_or_present():
    at = "now"
    ok = pack_verify._judge_win_fact(
        {"pack": "p", "check": "no kb", "fact": "hotfix_missing", "value": "KB4499175", "expect_regex": None},
        {"hotfixes": ["KB5000001", "KB5000002"]}, at)
    assert ok["status"] == "ok"
    bad = pack_verify._judge_win_fact(
        {"pack": "p", "check": "kb installed", "fact": "hotfix_present", "value": "KB4499175", "expect_regex": None},
        {"hotfixes": ["KB5000001"]}, at)
    assert bad["status"] == "fail"


def test_judge_bool_facts():
    at = "now"
    for fact in ("nla_enabled", "rdp_disabled", "rdp_port_listening", "netlogon_full_secure_channel"):
        row = {"pack": "p", "check": fact, "fact": fact, "value": True, "expect_regex": None}
        assert pack_verify._judge_win_fact(row, {fact: True}, at)["status"] == "ok"
        assert pack_verify._judge_win_fact(row, {fact: False}, at)["status"] == "fail"
        # Missing reports fail honestly.
        missing = pack_verify._judge_win_fact(row, {fact: None}, at)
        assert missing["status"] == "fail" and "not reported" in missing["detail"]


def test_judge_product_regex_anchored_on_the_product_name():
    at = "now"
    row = {"pack": "p", "check": "it is Windows", "fact": "product_regex", "value": None,
           "expect_regex": "Windows Server 2019"}
    assert pack_verify._judge_win_fact(row, {"product": "Windows Server 2019 Standard"}, at)["status"] == "ok"
    assert pack_verify._judge_win_fact(row, {"product": "Ubuntu 22.04"}, at)["status"] == "fail"


def test_windows_posture_pack_loads_and_lists_its_three_checks():
    from labforge_core.packs import get_registry

    pack = get_registry().get("windows-posture")
    assert [c.type for c in pack.spec.verify] == ["win_fact", "win_fact", "win_fact"]
    facts = [c.fact for c in pack.spec.verify]
    assert facts == ["product_regex", "rdp_port_listening", "rdp_disabled"]


def test_win_fact_is_rejected_when_the_required_field_is_absent():
    from pydantic import ValidationError

    from labforge_core.packs.model import VerifyCheck

    try:
        VerifyCheck.model_validate({"type": "win_fact", "name": "x"})
    except ValidationError:
        return
    msg = "a win_fact check must require 'fact'"
    raise AssertionError(msg)


def test_netlogon_not_enforced_treats_missing_registry_as_vulnerable():
    from labforge_core.services import pack_verify

    row = {"pack": "cve-2020-1472", "check": "no enforcement", "fact": "netlogon_not_enforced",
           "value": None, "expect_regex": None}
    at = "now"
    # Missing key (null) = pre-enforcement default = vulnerable: passes.
    assert pack_verify._judge_win_fact(row, {"netlogon_full_secure_channel": None}, at)["status"] == "ok"
    # Explicit 0 = vulnerable: passes.
    assert pack_verify._judge_win_fact(row, {"netlogon_full_secure_channel": False}, at)["status"] == "ok"
    # Explicit 1 = enforcement on, patched: fails.
    assert pack_verify._judge_win_fact(row, {"netlogon_full_secure_channel": True}, at)["status"] == "fail"


def test_the_two_windows_cve_packs_carry_real_win_fact_checks():
    from labforge_core.packs import get_registry

    reg = get_registry()
    bk = reg.get("cve-2019-0708")
    assert bk.spec.fidelity == "notes-only"
    assert {c.type for c in bk.spec.verify} == {"win_fact"}
    bk_facts = {c.fact for c in bk.spec.verify}
    assert "rdp_port_listening" in bk_facts and "nla_enabled" in bk_facts and "hotfix_missing" in bk_facts

    zl = reg.get("cve-2020-1472")
    zl_facts = {c.fact for c in zl.spec.verify}
    assert "netlogon_not_enforced" in zl_facts and "product_regex" in zl_facts

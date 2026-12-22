"""A Windows machine can install from the person's own ISO instead of a downloaded one."""

from __future__ import annotations

from labforge_core.services import compose_generator, preflight
from tests.test_packs import _topology


def _win(roles):
    topo = _topology("docker", os="windows_server_2019")
    topo.nodes[0].config.roles = roles
    return topo


def test_a_custom_iso_is_mounted_at_the_path_the_windows_image_reads(tmp_path):
    iso = tmp_path / "win.iso"
    iso.write_bytes(b"0" * (101 * 1024 * 1024))
    art = compose_generator.render(_win([f"custom-iso@{iso}"]))
    svc = next(iter(__import__("yaml").safe_load(art.compose_yaml)["services"].values()))
    mounts = [v for v in svc["volumes"] if isinstance(v, dict)]
    assert mounts and mounts[0]["target"] == "/custom.iso" and mounts[0]["read_only"] is True
    assert "VERSION" not in next(iter(art.env_files.values()))
    assert any("your own image" in w for w in art.warnings)


def test_without_the_role_the_download_path_is_unchanged():
    art = compose_generator.render(_win([]))
    svc = next(iter(__import__("yaml").safe_load(art.compose_yaml)["services"].values()))
    assert "VERSION=2019" in next(iter(art.env_files.values()))
    assert not [v for v in svc["volumes"] if isinstance(v, dict)]


def test_a_missing_or_wrong_file_blocks_the_build_with_a_clear_message(tmp_path, monkeypatch):
    for path, expect in (("relative.iso", "full path"), (str(tmp_path / "nope.iso"), "not a file"),):
        assert expect in compose_generator.custom_iso_problem(path)
    small = tmp_path / "tiny.iso"
    small.write_bytes(b"x")
    assert "too small" in compose_generator.custom_iso_problem(str(small))
    monkeypatch.setattr(preflight, "run", lambda **kw: {"checks": []})
    code, message = preflight.blocking_problem(_win([f"custom-iso@{tmp_path / 'nope.iso'}"]))
    assert code == "custom_iso_missing" and "Nothing was built" in message


def test_windows_style_iso_paths_pass_the_role_check():
    from labforge_schema import topology as t
    from labforge_schema.topology import NodeConfig  # noqa: F401

    for ok in (r"custom-iso@C:\Isos\Win 7 SP1.iso", "custom-iso@D:/isos/win.iso", "custom-iso@/home/me/win.iso"):
        assert t._CUSTOM_ISO_ROLE_RE.match(ok), ok
    for bad in ("custom-iso@/x.iso; rm -rf /", "custom-iso@`id`.iso", "custom-iso@"):
        assert not t._CUSTOM_ISO_ROLE_RE.match(bad), bad


def test_a_wazuh_rule_id_counts_when_the_alert_has_no_mitre_tag():
    from labforge_core.services import atomics

    rec = {"host": "victim", "technique": "T1078", "started": 1000.0, "wazuh_rules": ["5501"]}
    alert = {"agent": "victim", "time": 1010.0, "mitre": [], "rule_id": "5501", "description": "login", "level": 3}
    out = atomics.judge(rec, [alert], now=1020.0)
    assert out["state"] == "detected"
    other = dict(alert, rule_id="5999")
    assert atomics.judge(rec, [other], now=1020.0 + atomics.DETECTION_WAIT_SECONDS)["state"] == "not-detected"


def test_the_vmware_network_error_gets_a_plain_hint():
    from labforge_core.services import build_runner

    lines = build_runner._with_hints(["Vagrant failed to create a new VMware networking device. Failed to create new device"])
    assert len(lines) == 2 and "Virtual Network Editor" in lines[1]

"""apply_wifi_scenario must say why a switch failed instead of a generic 'unknown error'."""

from __future__ import annotations

import subprocess

from labforge_core.provisioners.role_installers import LINUX_INSTALLERS
from labforge_core.services import build_runner as br


def _run(monkeypatch, tmp_path, *, rc, stdout="", stderr=""):
    monkeypatch.setattr(br, "vagrant_available", lambda: True)
    monkeypatch.setattr(
        br, "guest_exec",
        lambda *a, **k: subprocess.CompletedProcess(a, rc, stdout, stderr),
    )
    return br.apply_wifi_scenario(tmp_path, "ap-target", False, "wep")


def test_unreachable_vm_reports_the_transport_error(monkeypatch, tmp_path):
    ok, msg = _run(monkeypatch, tmp_path, rc=1, stderr="A VM must be running to SSH.\n")
    assert not ok
    assert "could not reach ap-target" in msg
    assert "A VM must be running" in msg


def test_active_hostapd_is_success(monkeypatch, tmp_path):
    ok, msg = _run(monkeypatch, tmp_path, rc=0, stdout="active\nhostapd[1]: wlan0: AP-ENABLED")
    assert ok
    assert "'wep'" in msg


def test_failed_hostapd_still_reports_its_own_log_line(monkeypatch, tmp_path):
    ok, msg = _run(monkeypatch, tmp_path, rc=0, stdout="failed\nhostapd[9]: invalid WEP key")
    assert not ok
    assert "invalid WEP key" in msg


def test_no_interface_sentinel_is_unchanged(monkeypatch, tmp_path):
    ok, msg = _run(monkeypatch, tmp_path, rc=0, stdout="__NO_IFACE__")
    assert not ok
    assert "no interface found" in msg


def _script(monkeypatch, tmp_path, scenario):
    sent = []
    monkeypatch.setattr(br, "vagrant_available", lambda: True)
    monkeypatch.setattr(
        br, "guest_exec",
        lambda w, h, script, **k: sent.append(script) or subprocess.CompletedProcess([], 0, "active", ""),
    )
    br.apply_wifi_scenario(tmp_path, "ap-target", False, scenario)
    return sent[0]


def test_only_the_two_network_scenario_has_a_second_interface(monkeypatch, tmp_path):
    # A spare wlan01 with wlan0's address stopped a Realtek access point from ever starting.
    role = LINUX_INSTALLERS["hostapd"].script
    assert "interface add" not in role and 'iw dev "${IFACE}1" del' in role
    assert "interface add" not in _script(monkeypatch, tmp_path, "wpa2")
    assert "interface add" in _script(monkeypatch, tmp_path, "owe-transition")


def test_the_two_networks_have_different_addresses(monkeypatch, tmp_path):
    script = _script(monkeypatch, tmp_path, "owe-transition")
    lines = "\n".join(x for x in script.splitlines() if x.startswith(("FIRST=", "SECOND_MAC=")))
    # A real adapter's address, and a simulated radio's: that one once became all zeros.
    for own, second in (("00:11:22:33:44:55", "02:11:22:33:44:55"), ("02:00:00:00:00:00", "06:00:00:00:00:00")):
        done = subprocess.run(
            ["bash", "-c", f'IFACE_MAC={own}\n{lines}\necho "$SECOND_MAC"'],
            capture_output=True, text=True, check=True,
        )
        assert done.stdout == f"{second}\n"
    assert "\nbss=$SECOND_IFACE\nbssid=$SECOND_MAC\n" in script

"""Every role gets an honest type: real, stand-in or label-only (C-a).

The README claims labs run "the genuine software each scenario calls for,
not a simulation of it". For many roles that was not true and nothing said
so. role_fidelity classifies each role from its install script plus a
curated set of known stand-ins and markers.
"""

from __future__ import annotations

import pytest

from labforge_core.provisioners import role_installers
from labforge_core.services import role_fidelity, roles_catalog


def _script(role_id: str) -> str | None:
    snip = role_installers.LINUX_INSTALLERS.get(role_id) or role_installers.WINDOWS_INSTALLERS.get(role_id)
    return snip.script if snip else None


# The C6 roles the audit found are "comments only, nothing is installed".
@pytest.mark.parametrize("role_id", [
    "siemens-simatic", "schneider-modicon", "rockwell-allenbradley",
    "hikvision", "dahua", "office", "domain-joined", "DNS", "burpsuite",
    "rtsp-server", "rapidscada",
])
def test_marker_roles_are_label_only(role_id):
    assert role_fidelity.fidelity_of(role_id, _script(role_id)) == role_fidelity.LABEL_ONLY


# C7: pfSense/OPNsense/OpenWrt are an nftables/dnsmasq box, a real service
# standing in for the named appliance.
@pytest.mark.parametrize("role_id", ["pfsense", "opnsense", "openwrt", "pfsense-emulator"])
def test_appliance_stand_ins(role_id):
    assert role_fidelity.fidelity_of(role_id, _script(role_id), is_docker=True) == role_fidelity.STAND_IN


@pytest.mark.parametrize("role_id", ["apache", "mysql", "wazuh-manager", "metasploit"])
def test_real_installers_are_real(role_id):
    assert role_fidelity.fidelity_of(role_id, _script(role_id)) == role_fidelity.REAL


def test_detector_flags_a_comment_only_script():
    assert role_fidelity.is_label_only_script("# nothing here\n") is True
    assert role_fidelity.is_label_only_script('echo "placeholder"\n') is True
    assert role_fidelity.is_label_only_script("") is True
    assert role_fidelity.is_label_only_script("apt-get install -y nginx\n") is False
    assert role_fidelity.is_label_only_script("# note\nsystemctl enable x\n") is False


def test_catalog_labels_every_role():
    roles = roles_catalog.list_roles()["roles"]
    assert roles, "no roles in catalog"
    valid = {role_fidelity.REAL, role_fidelity.STAND_IN, role_fidelity.LABEL_ONLY}
    for r in roles:
        assert r["fidelity"] in valid, f"{r['id']} has fidelity {r.get('fidelity')!r}"
    # The catalog must contain at least one of each type (sanity on the mix).
    kinds = {r["fidelity"] for r in roles}
    assert valid == kinds, f"missing fidelity kinds: {valid - kinds}"

"""MAC pinning and lab-NIC provisioner for Windows guests on vmware_desktop.

Vagrant's own Windows guest cap refuses to set private_network IPs on
vmware_desktop. Our workaround is: pin a stable MAC in the .vmx, then run
labforge_set_lab_nic.ps1 first thing to put the IP on the adapter with
that MAC. These tests pin the shape of the generated bundle.
"""

from __future__ import annotations

import io
import zipfile

import pytest
from labforge_schema import (
    Credentials,
    LabConfig,
    NodeConfig,
    NodeType,
    OsType,
    Position,
    Provider,
    TopologyNode,
)

from labforge_core.services.generator import (
    _lab_mac,
    _prefix_from_netmask,
    generate_zip,
)


def _node(node_type: NodeType, hostname: str, ip: str, os_type: OsType, roles=None) -> TopologyNode:
    return TopologyNode(
        id=hostname.lower(),
        type=node_type,
        label=hostname,
        position=Position(x=0.0, y=0.0),
        config=NodeConfig(
            hostname=hostname,
            os=os_type,
            ip=ip,
            memory_mb=4096,
            cpus=2,
            credentials=Credentials(username="administrator", password="LabForge2024!"),
            roles=roles or [],
        ),
    )


def test_lab_mac_stays_in_vmware_manual_range():
    mac = _lab_mac("some-lab", "dc01", 0)
    assert len(mac) == 12
    assert mac.startswith("005056")
    host = int(mac[6:], 16)
    # VMware's manual-assignment range is 00:50:56:00:00:00 - 00:50:56:3F:FF:FF.
    assert host <= 0x3FFFFF


def test_lab_mac_stable_and_distinct():
    a = _lab_mac("lab-a", "dc01", 0)
    assert a == _lab_mac("lab-a", "dc01", 0)
    assert a != _lab_mac("lab-a", "dc01", 1)
    assert a != _lab_mac("lab-a", "wks01", 0)
    assert a != _lab_mac("lab-b", "dc01", 0)


def test_lab_mac_lab_id_separates_copies_of_the_same_template():
    # S45: two labs built from the same template must not share a MAC on
    # the same vmnet; a collision trips Windows DAD and the second build
    # hangs. Including lab_id in the seed splits the copies.
    plain = _lab_mac("same-template", "dc01", 0)
    assert _lab_mac("same-template", "dc01", 0, lab_id=7) != plain
    assert _lab_mac("same-template", "dc01", 0, lab_id=7) != _lab_mac(
        "same-template", "dc01", 0, lab_id=8
    )
    # Same lab id, same tuple: deterministic.
    assert _lab_mac("same-template", "dc01", 0, lab_id=7) == _lab_mac(
        "same-template", "dc01", 0, lab_id=7
    )
    # No lab_id = old behaviour (download-zip path).
    assert _lab_mac("same-template", "dc01", 0, lab_id=None) == plain


def test_prefix_from_netmask_covers_common_cases():
    assert _prefix_from_netmask("255.255.255.0") == 24
    assert _prefix_from_netmask("255.255.0.0") == 16
    assert _prefix_from_netmask(None) is None
    assert _prefix_from_netmask("nonsense") is None


@pytest.fixture
def windows_vmware_topology() -> LabConfig:
    return LabConfig(
        name="windows-vmware-mac-test",
        network_cidr="192.168.56.0/24",
        provider=Provider.VMWARE,
        nodes=[
            _node(NodeType.DOMAIN_CONTROLLER, "DC01", "192.168.56.10", OsType.WINDOWS_SERVER_2019),
            _node(NodeType.WORKSTATION, "WKS01", "192.168.56.20", OsType.WINDOWS_10, roles=["domain-joined"]),
        ],
    )


def test_bundle_pins_mac_and_ships_lab_nic_script(windows_vmware_topology):
    data = generate_zip(windows_vmware_topology)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "provision/labforge_set_lab_nic.ps1" in names, (
        "Windows-on-VMware lab must ship the lab-NIC fixer script"
    )
    # Every DC and workstation private_network line pins a MAC in VMware's
    # manual range so our provisioner can match the adapter.
    dc_mac = _lab_mac(windows_vmware_topology.name, "DC01", 0)
    wks_mac = _lab_mac(windows_vmware_topology.name, "WKS01", 0)
    assert f'mac: "{dc_mac}"' in vagrantfile
    assert f'mac: "{wks_mac}"' in vagrantfile
    # Each Windows guest gets a labforge-lab-nic-<n> provisioner invoking
    # the script with the matching MAC + IP + prefix.
    assert 'labforge-lab-nic-1' in vagrantfile
    assert 'path: "provision/labforge_set_lab_nic.ps1"' in vagrantfile
    assert '"192.168.56.10"' in vagrantfile
    assert '"192.168.56.20"' in vagrantfile


def test_windows_bundle_owns_the_rename_not_vagrant(windows_vmware_topology):
    # Vagrant's own Windows rename step raises WinRM connection refused with
    # no retry on vmware_desktop (debug log of 1f13f1e, same shape on
    # 2506a76). We skip m.vm.hostname for Windows guests and rename in a
    # provisioner that does shutdown /r /t 30 so winrm.max_tries covers the
    # reconnect, matching the pattern that already works for AD DCPROMO.
    data = generate_zip(windows_vmware_topology)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "provision/labforge_set_hostname.ps1" in names
    assert 'path: "provision/labforge_set_hostname.ps1"' in vagrantfile
    # No m.vm.hostname for either Windows guest.
    assert 'm.vm.hostname = "DC01"' not in vagrantfile
    assert 'm.vm.hostname = "WKS01"' not in vagrantfile


def test_virtualbox_windows_bundle_does_not_pin_mac_or_ship_script():
    topo = LabConfig(
        name="windows-vbox-mac-test",
        network_cidr="192.168.56.0/24",
        provider=Provider.VIRTUALBOX,
        nodes=[_node(NodeType.DOMAIN_CONTROLLER, "DC01", "192.168.56.10", OsType.WINDOWS_SERVER_2019)],
    )
    data = generate_zip(topo)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        vagrantfile = zf.read("Vagrantfile").decode("utf-8")
    assert "provision/labforge_set_lab_nic.ps1" not in names
    assert "labforge-lab-nic-" not in vagrantfile
    assert "005056" not in vagrantfile

"""Guard against silently-ignored WinRM settings in the generated Vagrantfile.

Vagrant's WinRM communicator config class validates against a fixed list
of attributes. Anything else (notoriously ``retry_limit`` — DetectionLab
uses it too) is accepted at parse time and then dropped at merge time, so
a value like ``retry_limit = 100`` looks fine but does nothing. This test
pins the allowed list for ``m.winrm.*`` assignments in Vagrantfile.j2 so
a future edit can't reintroduce the mistake.
"""

from __future__ import annotations

import io
import re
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

from labforge_core.services.generator import generate_zip

# From vagrant/plugins/communicators/winrm/config.rb (2.4.x).
_VALID_WINRM_KEYS = {
    "username",
    "password",
    "host",
    "port",
    "guest_port",
    "max_tries",
    "retry_delay",
    "execution_time_limit",
    "transport",
    "ssl_peer_verification",
    "basic_auth_only",
    "codepage",
    "timeout",
}


def _node(ip: str, hostname: str) -> TopologyNode:
    return TopologyNode(
        id=hostname.lower(),
        type=NodeType.DOMAIN_CONTROLLER,
        label=hostname,
        position=Position(x=0.0, y=0.0),
        config=NodeConfig(
            hostname=hostname,
            os=OsType.WINDOWS_SERVER_2019,
            ip=ip,
            memory_mb=4096,
            cpus=2,
            credentials=Credentials(username="administrator", password="LabForge2024!"),
        ),
    )


@pytest.fixture
def vagrantfile_text() -> str:
    topo = LabConfig(
        name="winrm-keys",
        network_cidr="192.168.56.0/24",
        provider=Provider.VMWARE,
        nodes=[_node("192.168.56.10", "DC01")],
    )
    data = generate_zip(topo)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return zf.read("Vagrantfile").decode("utf-8")


def test_every_m_winrm_assignment_is_a_real_setting(vagrantfile_text):
    used = set(re.findall(r"m\.winrm\.([a-z_]+)\s*=", vagrantfile_text))
    bad = used - _VALID_WINRM_KEYS
    assert not bad, (
        "Vagrantfile.j2 uses WinRM settings Vagrant will silently ignore: "
        + ", ".join(sorted(bad))
    )
    # retry_limit is the historical mistake; make absence explicit.
    assert "retry_limit" not in used


def test_max_tries_and_retry_delay_are_set(vagrantfile_text):
    assert re.search(r"m\.winrm\.max_tries\s*=\s*\d+", vagrantfile_text)
    assert re.search(r"m\.winrm\.retry_delay\s*=\s*\d+", vagrantfile_text)


def test_vmware_windows_sets_both_ip_knobs(vagrantfile_text):
    # Only both together land Vagrant on the NAT address. Alone, each lands
    # somewhere unhelpful (127.0.0.1 or the lab adapter). Pin both so a
    # future edit can't silently reintroduce the race that S33 to S40 chased.
    assert re.search(r"v\.ssh_info_public\s*=\s*true", vagrantfile_text)
    assert re.search(r"v\.enable_vmrun_ip_lookup\s*=\s*false", vagrantfile_text)

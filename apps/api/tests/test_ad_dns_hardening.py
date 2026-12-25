"""DNS hardening for the AD roles.

domain-joined must pin DC DNS on every Up physical adapter, not just the
first. AD-Domain-Services stage-2 must clean up stale A records on the DC
and verify the FQDN resolves to only the lab IP before writing
ad-ready.flag. These asserts pin those two behaviours at template-source
level so a future edit can't silently undo them.
"""

from __future__ import annotations

import pytest

from labforge_core.provisioners.role_installers import WINDOWS_INSTALLERS as WINDOWS_SNIPPETS


@pytest.fixture
def domain_joined_body() -> str:
    return WINDOWS_SNIPPETS["domain-joined"].script


@pytest.fixture
def ad_dc_body() -> str:
    return WINDOWS_SNIPPETS["AD-Domain-Services"].script


def test_domain_joined_pins_dns_on_every_up_physical_adapter(domain_joined_body):
    # The "first Up adapter" approach lost on VMware when NAT happened to
    # be primary; cover every Up physical adapter instead.
    assert "foreach ($nic in Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' })" in domain_joined_body
    assert "Set-DnsClientServerAddress -InterfaceIndex $nic.ifIndex -ServerAddresses $dcIp" in domain_joined_body
    # Fail loud if no adapter was pinned, so the build surfaces instead of
    # silently moving on and timing out at _ldap._tcp.labforge.local.
    assert 'throw "domain-joined: no Up physical adapter to pin DNS on"' in domain_joined_body
    # The old single-adapter pin is gone.
    assert "Select-Object -First 1" not in domain_joined_body


def test_ad_stage2_cleans_stale_dc_records_before_flag(ad_dc_body):
    # Before writing ad-ready.flag, stage-2 must sweep any non-lab A
    # records for the DC's own host name out of the labforge.local zone.
    assert 'Get-DnsServerResourceRecord -ZoneName "labforge.local" -Name $hostName -RRType A' in ad_dc_body
    assert "Remove-DnsServerResourceRecord" in ad_dc_body
    # And verify the result against the DC's own resolver before the flag.
    assert 'Resolve-DnsName -Name $fqdn -Type A -Server 127.0.0.1' in ad_dc_body
    # Flag write happens after the verify.
    flag_index = ad_dc_body.index("ad-ready.flag")
    verify_index = ad_dc_body.index("Resolve-DnsName -Name $fqdn -Type A -Server 127.0.0.1")
    assert verify_index < flag_index, "ad-ready.flag must be written after the DNS verify"

"""The VMware labs with Windows: the domain with its weak accounts, and the DFIR lab with Splunk."""

from __future__ import annotations

import re

from labforge_core.services import generator, startup_order
from labforge_core.services.template_loader import get_template


def _scripts() -> dict[str, str]:
    return dict(generator.generate_artifacts(get_template("basic-ad")).provisioner_scripts)


def test_kali_is_built_last():
    waves, loop = startup_order.waves(get_template("basic-ad"))
    assert loop is None
    assert waves == [["DC01"], ["WKS01", "WKS02"], ["kali"]]


def test_kali_waits_for_every_login_the_lab_needs():
    script = _scripts()["provision_kali.sh"]
    waits = re.findall(r"(?m)^wait_login (\S+) (\S+) ", script)
    assert [(ip.strip("'"), user.strip("'")) for ip, user in waits] == [
        ("192.168.56.10", "Administrator"), ("192.168.56.10", "it-admin"),
        ("192.168.56.20", "alice"), ("192.168.56.21", "bob"),
    ]


def test_weak_accounts_exist_before_the_domain_is_called_ready():
    script = _scripts()["provision_dc01.ps1"]
    for name in ("svc-scan", "svc-sql", "it-admin"):
        assert script.index(f'Add-WeakUser "{name}"') < script.index("New-Item C:\\Labforge\\ad-ready.flag")
    assert "-DoesNotRequirePreAuth $true" in script and "MSSQLSvc/db01.labforge.local:1433" in script


def test_other_domains_get_no_weak_accounts():
    made = generator.generate_artifacts(get_template("red-team-range")).provisioner_scripts
    assert "Add-WeakUser" not in made["provision_dc01.ps1"]


def test_dfir_lab_has_a_real_splunk_and_a_shipper_that_knows_where_it_is():
    made = generator.generate_artifacts(get_template("dfir-lab"))
    assert made.warnings == []
    splunk, endpoint = (made.provisioner_scripts[f"provision_{n}"] for n in ("splunk01.sh", "endpoint01.ps1"))
    assert "splunktcp://9997" in splunk and "splunk-9.3.0" in splunk
    assert "server = 192.168.58.50:9997" in endpoint
    for log in ("Security", "Microsoft-Windows-Sysmon/Operational", "Microsoft-Windows-PowerShell/Operational"):
        assert f"[WinEventLog://{log}]" in endpoint
    assert "$name = 'user'" in endpoint

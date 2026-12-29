"""The VMware labs with Windows: the domain with its weak accounts, and the DFIR lab with Splunk."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from labforge_core.provisioners import role_installers
from labforge_core.services import generator, startup_order
from labforge_core.services.template_loader import get_template, list_templates

REPO = Path(__file__).resolve().parents[3]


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


def test_a_role_that_the_restart_took_out_is_installed_again():
    # Seen on a runner: after the restart ADDSDeployment was gone, and every further try failed on that.
    script = _scripts()["provision_dc01.ps1"]
    stage2 = script[script.index("$stage2 = @'"):]
    again = stage2.index("Install-WindowsFeature AD-Domain-Services, DNS -IncludeManagementTools -ErrorAction Stop")
    assert again < stage2.index("Import-Module ADDSDeployment") < stage2.index("Install-ADDSForest")
    assert "try $tries of 5" in stage2 and "$tries -le 5" in stage2


def test_a_refused_role_installation_is_asked_again_and_the_reason_is_printed():
    # basic-ad, 28 December: the build ended five minutes in, and the log did not say why.
    script = _scripts()["provision_dc01.ps1"]
    first = script[script.index("$roleIn = $false"):script.index("$stage2 = @'")]
    assert "foreach ($try in 1..8)" in first and "-ErrorAction Stop" in first
    assert "installation refused, try $try of 8: $_" in first
    # Not installed: no promotion now, but the restart that starts the next stage still comes.
    end = script[script.index("    if ($roleIn) {"):]
    assert end.index("Install-ADDSForest") < end.index("} else {") < end.index("shutdown /r /t 30")


def test_the_last_lines_of_a_windows_script_are_not_lost():
    # Vagrant copies the output from a file and stops looking when the script has ended.
    for name, script in _scripts().items():
        if name.startswith("provision_") and name.endswith(".ps1"):
            for code in ("1", "0"):
                assert re.search(rf"Start-Sleep -Seconds 3\n\s*exit {code}\n", script), (name, code)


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


@pytest.mark.parametrize("slug", ["identity-compromise-help-desk", "edge-breach-to-ransom", "qilin-affiliate-replay"])
def test_wazuh_domain_labs_are_complete(slug):
    topology = get_template(slug)
    made = generator.generate_artifacts(topology)
    assert made.warnings == []
    nodes = {n.config.hostname: n.config for n in topology.nodes}
    # The promotion restarts the machine after 30 seconds, so nothing that takes time may follow it.
    roles = nodes["lab-dc"].roles
    assert roles.index("wazuh") < roles.index("AD-Domain-Services")
    assert roles.index("sysmon") < roles.index("AD-Domain-Services")
    # Every machine with an agent starts after the Wazuh server it registers with.
    for host, config in nodes.items():
        if "wazuh" in config.roles:
            assert "siem" in config.start_after, host
    # The file has to name machines that exist, or the exercise would stop halfway.
    exercise = json.loads((REPO / "scripts" / "e2e" / "steps" / f"{slug}.json").read_text())
    named = [s.get("on_node") for s in exercise["steps"]] + [s["verify"]["on_node"] for s in exercise["steps"]]
    named += [exercise["break"].get("stop"), exercise["break"].get("on_node")]
    assert {n for n in named if n} <= set(nodes)


def test_wazuh_server_gets_the_rules_the_exercises_look_for():
    script = generator.generate_artifacts(get_template("qilin-affiliate-replay")).provisioner_scripts["provision_siem.sh"]
    files = {dest: b for b, dest in re.findall(r"echo '([A-Za-z0-9+/=]+)' \| base64 -d > /var/ossec/etc/(\S+)", script)}
    rules = "".join(base64.b64decode(b).decode() for dest, b in files.items() if dest.startswith("rules/"))
    steps = "".join(p.read_text() for p in (REPO / "scripts" / "e2e" / "steps").glob("*.json"))
    wanted = set(re.findall(r"\b(1002[56]\d)\b", steps))
    assert wanted and all(f'<rule id="{i}"' in rules for i in wanted)
    ids = re.findall(r'<rule id="(\d+)"', rules)
    assert len(ids) == len(set(ids))


def test_linux_machines_know_the_other_machines_by_name():
    made = generator.generate_artifacts(get_template("basic-ad")).provisioner_scripts
    assert "192.168.56.10 DC01 dc01.labforge.local # labforge-lab\n" in made["provision_kali.sh"]


def test_checks_and_exercises_of_vmware_labs_use_names():
    # LabForge moves a VMware lab to a network that the computer already has, so a fixed address
    # in a check or an exercise would point at nothing.
    for template in list_templates():
        if template.provider.value != "vmware":
            continue
        made = generator.generate_artifacts(template)
        text = "".join(made.verify_scripts.values())
        steps = REPO / "scripts" / "e2e" / "steps" / f"{template.id}.json"
        text += steps.read_text(encoding="utf-8") if steps.exists() else ""
        for node in template.nodes:
            assert not re.search(re.escape(node.config.ip) + r"(?!\d)", text), (template.id, node.config.hostname)


def test_red_team_range_opens_one_way_in():
    topology = get_template("red-team-range")
    assert topology.enforce_edges
    made = generator.generate_artifacts(topology).provisioner_scripts
    assert "ip daddr 10.84.30.2 tcp dport 80 dnat to 10.84.30.10:8080" in made["provision_fw01.sh"]
    # The only machine that Kali has a connection to is the firewall.
    kali = next(n for n in topology.nodes if n.config.hostname == "kali")
    assert [e.target for e in topology.edges if kali.id in (e.source, e.target)] == ["fw01"]
    # Everything the exercise relies on is really put there.
    assert "VALUES ('carol', 'Spring2025!'" in made["provision_db01.sh"]
    assert "LAB-NIGHTJAR-7741" in made["provision_dc01.ps1"]
    # The firewall waits for the logins, since Kali cannot reach the domain.
    assert len(re.findall(r"(?m)^wait_login \S+ \S+ ", made["provision_fw01.sh"])) == 3


def test_telecom_range_builds_what_its_exercise_uses():
    topology = get_template("telecom-ad-rts")
    made = generator.generate_artifacts(topology).provisioner_scripts
    nodes = {n.config.hostname: n.config for n in topology.nodes}
    # Joining the domain restarts the machine, so it has to come last.
    for host in ("IIS01", "MSSQL01", "CA01"):
        assert nodes[host].roles[-1] == "domain-joined" and "DC01" in nodes[host].start_after
    # Kali waits for all of it, so the lab only counts as running when the whole path works.
    assert set(nodes["kali"].start_after) == set(nodes) - {"kali"}
    assert "Server=MSSQL01;Database=northtel;User Id=portal;Password=Portal-Desk-7" in made["provision_iis01.ps1"]
    assert "CREATE LOGIN portal WITH PASSWORD = 'Portal-Desk-7'" in made["provision_mssql01.ps1"]
    assert '"svc-billing", "Bill-Export-44"' in made["provision_dc01.ps1"]
    assert "DOMAIN_PASSWORD=Bill-Export-44" in made["provision_mssql01.ps1"]
    assert "LabForgeDcCert" in made["provision_dc01.ps1"]
    assert "www IN A 192.168.70.2" in made["provision_dns01.sh"]
    assert "LAB-ROAMING-5582" in made["provision_mail01.sh"]
    # A lab without a certificate authority does not wait for one.
    other = generator.generate_artifacts(get_template("basic-ad")).provisioner_scripts
    assert "LabForgeDcCert" not in other["provision_dc01.ps1"]


@pytest.mark.skipif(not shutil.which("bash") or os.name == "nt", reason="needs bash")
def test_wazuh_password_is_found_in_any_folder(tmp_path):
    """The installer leaves its archive where it ran, which is not always /root."""
    script = role_installers.LINUX_INSTALLERS["wazuh-manager"].script
    part = script[script.index("TARFILE=\n"):script.index("# Out of the box")]
    part = part.replace("/var/log/labforge-wazuh-password", str(tmp_path / "password"))
    files = tmp_path / "wazuh-install-files"
    files.mkdir()
    (files / "wazuh-passwords.txt").write_text("  indexer_username: 'admin'\n  indexer_password: 'a+B*c.1'\n")
    subprocess.run(["tar", "-cf", "wazuh-install-files.tar", "wazuh-install-files"], cwd=tmp_path, check=True)
    subprocess.run(["bash", "-euo", "pipefail", "-c", part + "\necho end"], cwd=tmp_path, check=True)
    assert (tmp_path / "password").read_text() == "a+B*c.1\n"


@pytest.mark.skipif(not shutil.which("bash") or os.name == "nt", reason="needs bash")
def test_wazuh_installer_outlasts_a_slow_indexer_and_a_half_done_install(tmp_path):
    script = role_installers.LINUX_INSTALLERS["wazuh-manager"].script
    part = script[script.index("# Wazuh gives its indexer"):script.index("# The installer generates a random")]
    tool = "/usr/share/wazuh-indexer/plugins/opensearch-security/tools/securityadmin.sh"
    real = tmp_path / "securityadmin.sh"
    # Fails as often as the file `slow` says, then works.
    real.write_text('#!/bin/bash\nn=$(cat slow); echo "$*" >> calls\n[ "$n" = 0 ] || { echo $((n-1)) > slow; exit 255; }\n')
    real.chmod(0o755)
    wrapper = tmp_path / "labforge-securityadmin"
    # The wrapper keeps the real tool's path, the installer must lose it.
    head, tail = part.split("chmod 755", 1)
    part = head.replace(tool, str(real)) + "chmod 755" + tail
    for old, here in (("/usr/local/sbin/labforge-securityadmin", wrapper), ("/var/ossec/etc", tmp_path / "ossec"),
                      ("/var/lib/labforge-wazuh-installing", tmp_path / "halfway"),
                      ("/var/log/wazuh-install.log", tmp_path / "log"), ("sleep 20", "sleep 0")):
        part = part.replace(old, str(here))

    def run(slow):
        (tmp_path / "slow").write_text(f"{slow}\n")
        (tmp_path / "log").write_text("ERROR: Could not load the changes.\n")
        (tmp_path / "wazuh-install.sh").write_text(
            f'echo "$*" >> runs\nmkdir -p ossec\neval "X=1 {tool} -t internalusers"\n[ "${{PIPESTATUS[0]}}" = 0 ] || exit 1\n')
        return subprocess.run(["bash", "-euo", "pipefail", "-c", part], cwd=tmp_path, capture_output=True, text=True)

    assert run(9).returncode == 1  # never answers: still a failure
    assert (tmp_path / "halfway").exists()
    assert run(2).returncode == 0  # installed anew, and the third try works
    assert not (tmp_path / "halfway").exists()
    assert run(9).returncode == 0  # already done: left alone
    assert (tmp_path / "runs").read_text() == "-a -i\n-a -i -o\n"
    assert (tmp_path / "calls").read_text() == "-t internalusers\n" * 8


def test_domain_controller_asks_again_when_windows_wants_a_restart_first():
    dc = _scripts()["provision_dc01.ps1"]
    stage2 = dc[dc.index("$stage2 = @'"):dc.index("\n'@")]
    assert stage2.index("DomainRole -lt 4") < stage2.index("Install-ADDSForest") < stage2.index("$domainUp = $false")
    assert "$tries -le 5" in stage2


def test_certificate_authority_setup_can_run_again():
    """Its task repeats until all of it is there, so a template that exists must not stop it."""
    script = generator.generate_artifacts(get_template("telecom-ad-rts")).provisioner_scripts["provision_ca01.ps1"]
    create = script.index('Children.Add("CN=NorthtelPartner"')
    look = script.index('$_.Properties["cn"].Value -eq "NorthtelPartner"')
    rights = script.index("0e10c968-78fb-11d2-90d4-00c04f79dc55")
    end_of_create = script.index("\n    }\n", create)
    assert look < create < end_of_create < rights
    # PowerShell reads "$t.Options" as a directory attribute that does not exist.
    assert "$t.Options" not in script and "$t.ObjectSecurity" not in script


def test_a_half_finished_certificate_authority_is_set_up_again():
    """28 December: the setup broke off right after a restart, and every later run took it for finished."""
    script = generator.generate_artifacts(get_template("telecom-ad-rts")).provisioner_scripts["provision_ca01.ps1"]
    steps = ["Test-ComputerSecureChannel", "CN=Enrollment Services,$pks", "if (-not $listed)",
             "Uninstall-AdcsCertificationAuthority -Force", "Install-AdcsCertificationAuthority -CAType", "-OverwriteExistingKey",
             'Children.Add("CN=NorthtelPartner"']
    places = [script.index(s) for s in steps]
    assert places == sorted(places)


def test_the_certificate_server_asks_for_a_new_domain_connection():
    # Windows keeps a failed connection for up to half an hour, longer than kali waits.
    script = role_installers.WINDOWS_INSTALLERS["certificate-authority"].script
    assert script.index("nltest /sc_reset:labforge.local") < script.index('throw "no working connection to the domain yet"')

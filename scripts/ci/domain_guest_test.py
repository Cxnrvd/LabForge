#!/usr/bin/env python3
"""Test the domain controller setup of basic-ad on a real Windows Server 2019 guest.

GitHub has no VMware, so this takes the script LabForge writes for DC01 and runs it in a Windows
guest (dockur/windows, KVM). Then a Kali container runs the script LabForge writes for the Kali
machine, up to the part that waits for the domain, and plays the exercise steps that need only the
domain controller. The two joined computers are tested on a Windows machine with VMware.

    python scripts/ci/domain_guest_test.py [--workdir /tmp/domain-test] [--minutes 100]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from labforge_core.packs.render import parse_verify_output
from labforge_core.services import generator
from labforge_core.services.template_loader import get_template

REPO = Path(__file__).resolve().parents[2]
SLUG = "basic-ad"
DC, KALI, NET = "lf-domain-dc", "lf-domain-kali", "lf-domain"

# First logon: rename and restart, as Vagrant does, with DC01's script waiting for the next start.
# The guest has its own address, so it goes in place of the lab's.
FIRST_BOOT = r"""
$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' })[0].IPAddress
New-Item -ItemType Directory -Force C:\Labforge | Out-Null
(Get-Content -Raw C:\OEM\dc.ps1).Replace('@LAB_IP@', $ip) | Set-Content -Encoding UTF8 C:\Labforge\dc.ps1
'schtasks /delete /tn LabForgeDC /f
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Labforge\dc.ps1' | Set-Content -Encoding ASCII C:\Labforge\dc.cmd
schtasks /create /tn LabForgeDC /sc onstart /ru SYSTEM /rl HIGHEST /tr C:\Labforge\dc.cmd /f
'for %%f in (provision.log ad-stage2.log ad-ready.flag) do copy /y C:\Labforge\%%f \\host.lan\Data\' | Set-Content -Encoding ASCII C:\Labforge\logs.cmd
schtasks /create /tn LabForgeLogs /sc minute /mo 1 /ru SYSTEM /tr C:\Labforge\logs.cmd /f
Rename-Computer -NewName DC01 -Force
Restart-Computer -Force
"""


def sh(*argv: str, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, text=True, capture_output=True, check=False, **kw)


def scripts() -> tuple[str, str, str, str, str]:
    topology = get_template(SLUG)
    by_name = {n.config.hostname: n for n in topology.nodes}
    made = generator.generate_artifacts(topology)

    def of(host: str) -> str:
        return next(v for k, v in made.provisioner_scripts.items() if host.lower() in k.lower())

    dc = by_name["DC01"].config
    return of("DC01"), of("kali"), made.verify_scripts["kali"], dc.ip, dc.credentials.password


def without_computers(script: str) -> str:
    """The guest has no joined computers next to it: leave out the lines that wait for them."""
    topology = get_template(SLUG)
    for node in topology.nodes:
        if "domain-joined" in node.config.roles:
            script, n = re.subn(rf"(?m)^wait_login '?{re.escape(node.config.ip)}'? .*$", "", script)
            assert n == 1, node.config.hostname
    return script


def kali(script: str, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    return sh("docker", "exec", "-i", KALI, "bash", "-s", input=script, timeout=timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/domain-test"))
    ap.add_argument("--minutes", type=int, default=100)
    args = ap.parse_args()
    dc, kali_script, verify, lab_ip, password = scripts()

    oem, shared, storage = (args.workdir / d for d in ("oem", "shared", "storage"))
    for d in (oem, shared, storage):
        d.mkdir(parents=True, exist_ok=True)
    (oem / "dc.ps1").write_text(dc.replace(lab_ip, "@LAB_IP@"), encoding="utf-8", newline="\r\n")
    (oem / "first.ps1").write_text(FIRST_BOOT, encoding="utf-8", newline="\r\n")
    (oem / "install.bat").write_text(
        "powershell -NoProfile -ExecutionPolicy Bypass -File C:\\OEM\\first.ps1 > C:\\first.log 2>&1\r\n"
        "copy /y C:\\first.log \\\\host.lan\\Data\\first.log\r\n", encoding="ascii", newline="")

    sh("docker", "network", "create", NET)
    started = sh(
        "docker", "run", "-d", "--name", DC, "--network", NET, "--device", "/dev/kvm", "--device", "/dev/net/tun",
        "--cap-add", "NET_ADMIN", "-e", "VERSION=2019", "-e", "RAM_SIZE=6G", "-e", "CPU_CORES=3", "-e", "DISK_SIZE=40G",
        "-v", f"{storage}:/storage", "-v", f"{oem}:/oem", "-v", f"{shared}:/shared", "--stop-timeout", "120",
        "dockurr/windows:latest")
    if started.returncode:
        print(started.stderr)
        return 1
    print(sh("docker", "run", "-d", "--name", KALI, "--network", NET, "kalilinux/kali-rolling", "sleep", "infinity").stderr)
    print(kali("apt-get update -qq && apt-get install -y -qq smbclient sudo iproute2 >/dev/null 2>&1; echo kali $?").stdout)
    ip = sh("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", DC).stdout.strip()

    # The Kali script waits 15 minutes for the domain; Windows first has to install itself.
    end = time.monotonic() + args.minutes * 60
    while time.monotonic() < end and not (shared / "ad-ready.flag").exists():
        time.sleep(60)
        # The shared folder can be out of reach for a domain controller, so ask the guest as well.
        for name in ("provision.log", "ad-stage2.log", "ad-ready.flag"):
            got = kali(f"smbclient //{ip}/C$ -t 10 -U 'Administrator%{password}' -c 'get Labforge/{name} /tmp/{name}' "
                       f">/dev/null 2>&1 && echo found")
            if "found" in got.stdout:
                sh("docker", "cp", f"{KALI}:/tmp/{name}", str(shared / name))
        names = ", ".join(sorted(p.name for p in shared.iterdir()))
        last = sh("docker", "logs", "--tail", "1", DC)
        print(f"{time.strftime('%T')} shared: [{names}] {(last.stdout + last.stderr).strip()[:160]}", flush=True)
    for log in ("first.log", "provision.log", "ad-stage2.log"):
        if (shared / log).exists():
            raw = (shared / log).read_bytes()
            text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", errors="replace")
            print(f"===== {log}\n{text[-6000:]}")
    if not (shared / "ad-ready.flag").exists():
        print("FAIL the domain controller never finished")
        return 1

    ok = True
    done = kali(without_computers(kali_script).replace(lab_ip, ip))
    print(done.stdout[-5000:], done.stderr[-2000:])
    if done.returncode:
        print("FAIL the Kali setup")
        return 1

    # Checks and steps that need only the domain controller.
    computers = [n.config.ip for n in get_template(SLUG).nodes if "domain-joined" in n.config.roles]
    checks = parse_verify_output(kali(verify.replace(lab_ip, ip)).stdout)
    for c in checks:
        if c["check"].startswith("WKS"):
            continue
        ok &= c["status"] == "ok"
        print(c["status"], c["check"], c["detail"])
    steps = json.loads((REPO / "scripts" / "e2e" / "steps" / f"{SLUG}.json").read_text())["steps"]
    played = 0
    for step in steps:
        if any(c in step["command"] for c in computers):
            continue
        out = kali(step["command"].replace(lab_ip, ip))
        good = kali(step["verify"]["command"].replace(lab_ip, ip)).returncode == 0
        ok, played = ok and good, played + 1
        print("ok  " if good else "FAIL", step["title"], "" if good else (out.stdout + out.stderr)[-1500:])
    admin = kali(f"nxc smb {ip} -d labforge.local -u it-admin -p Football1")
    good = "Pwn3d" in admin.stdout
    print("ok  " if good else "FAIL", "it-admin is a domain administrator", admin.stdout)
    return 0 if ok and good and played == 4 and checks else 1


if __name__ == "__main__":
    sys.exit(main())

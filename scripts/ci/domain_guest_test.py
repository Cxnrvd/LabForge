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
import sys
from pathlib import Path

from follow_along import follow
from lab_records import Records
from vm_pictures import take
from windows_guest import Guest, as_the_app, kali, make_network

from labforge_core.packs.render import parse_verify_output
from labforge_core.services import generator
from labforge_core.services.template_loader import get_template

REPO = Path(__file__).resolve().parents[2]
SLUG = "basic-ad"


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/domain-test"))
    ap.add_argument("--minutes", type=int, default=100)
    args = ap.parse_args()
    dc, kali_script, verify, lab_ip, password = scripts()

    topology = get_template(SLUG)
    nodes = {n.config.hostname: n.config for n in topology.nodes}
    make_network(topology.network_cidr, nodes["DC01"].gateway, nodes["kali"].ip)
    guest = Guest(args.workdir, version="2019", hostname="DC01", setup=dc, lab_ip=lab_ip, ip=lab_ip,
                  login=f"Administrator%{password}", ram="6G")
    finished = guest.wait(args.minutes, "ad-ready.flag")
    guest.show_logs()
    if not finished:
        print("FAIL the domain controller never finished")
        return 1
    ip = guest.ip

    ok = True
    done = kali(without_computers(kali_script).replace(lab_ip, ip))
    print(done.stdout[-5000:], done.stderr[-2000:])
    if done.returncode:
        print("FAIL the Kali setup")
        guest.show_logs(("net.log",))
        return 1

    # Checks and steps that need only the domain controller.
    computers = [n.config.hostname for n in get_template(SLUG).nodes if "domain-joined" in n.config.roles]
    checks = parse_verify_output(kali(as_the_app(verify.replace(lab_ip, ip))).stdout)
    for c in checks:
        if c["check"].startswith("WKS"):
            continue
        ok &= c["status"] == "ok"
        print(c["status"], c["check"], c["detail"])
    steps = json.loads((REPO / "scripts" / "e2e" / "steps" / f"{SLUG}.json").read_text())["steps"]
    played, records = 0, Records(SLUG)
    for step in steps:
        if any(c in step["command"] for c in computers):
            continue
        out = kali(step["command"].replace(lab_ip, ip))
        records.save("kali", step["title"], step["command"], out.stdout + out.stderr)
        good = kali(step["verify"]["command"].replace(lab_ip, ip)).returncode == 0
        ok, played = ok and good, played + 1
        print("ok  " if good else "FAIL", step["title"], "" if good else (out.stdout + out.stderr)[-1500:])
    records.everything(lambda _, script: kali(script), linux=["kali"], windows={"DC01": ("Administrator", password)}, dc="DC01", asks="kali")
    follow(SLUG, lambda _, script: kali(script), records, {"DC01": ip})
    take(SLUG, nodes, linux={}, windows={"DC01": ip}, attacker="kali")
    admin = kali(f"nxc smb {ip} -d labforge.local -u it-admin -p Football1")
    good = "Pwn3d" in admin.stdout
    print("ok  " if good else "FAIL", "it-admin is a domain administrator", admin.stdout)
    return 0 if ok and good and played == 4 and checks else 1


if __name__ == "__main__":
    sys.exit(main())

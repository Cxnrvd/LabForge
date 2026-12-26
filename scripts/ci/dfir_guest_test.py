#!/usr/bin/env python3
"""Test dfir-lab without VMware: this runner is the Splunk server, the Windows computer is a guest.

Runs the scripts LabForge writes for splunk01 (on this machine, so use a throwaway runner),
ENDPOINT01 (in a Windows 10 guest) and Kali (in a container), then the lab's checks, its exercise
and its break.

    python scripts/ci/dfir_guest_test.py [--workdir /tmp/dfir-test] [--minutes 80]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from windows_guest import KALI, Guest, address, kali, make_network, sh

from labforge_core.packs.render import parse_verify_output
from labforge_core.services import generator
from labforge_core.services.template_loader import get_template

REPO = Path(__file__).resolve().parents[2]
SLUG = "dfir-lab"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/dfir-test"))
    ap.add_argument("--minutes", type=int, default=80)
    args = ap.parse_args()
    topology = get_template(SLUG)
    nodes = {n.config.hostname: n.config for n in topology.nodes}
    made = generator.generate_artifacts(topology)
    here = make_network()

    endpoint = nodes["ENDPOINT01"]
    guest = Guest(
        args.workdir, version="10", hostname="ENDPOINT01", lab_ip=endpoint.ip, ram="4G",
        setup=made.provisioner_scripts["provision_endpoint01.ps1"].replace(nodes["splunk01"].ip, here),
        login=f"{endpoint.credentials.username}%{endpoint.credentials.password}")
    real = {endpoint.ip: guest.ip, nodes["kali"].ip: address(KALI)}

    def adapt(script: str) -> str:
        # The longer address first: one is the start of the other.
        for lab, actual in sorted(real.items(), key=lambda kv: -len(kv[0])):
            script = script.replace(lab, actual)
        return script

    def on(host: str, script: str):
        if host == "kali":
            return kali(adapt(script))
        return sh("sudo", "bash", "-s", input=adapt(script), timeout=1800)

    splunk = on("splunk01", made.provisioner_scripts["provision_splunk01.sh"])
    print(splunk.stdout[-3000:], splunk.stderr[-2000:])
    tools = on("kali", made.provisioner_scripts["provision_kali.sh"])
    print(tools.stdout[-1500:], tools.stderr[-1000:])
    finished = guest.wait(args.minutes, "provision.log", "LabForge provisioner complete")
    guest.show_logs()
    if splunk.returncode or tools.returncode or not finished:
        print(f"FAIL setup: splunk01 {splunk.returncode}, kali {tools.returncode}, ENDPOINT01 finished: {finished}")
        return 1

    def prove(show: bool = True) -> list[str]:
        checks = parse_verify_output(on("splunk01", made.verify_scripts["splunk01"]).stdout)
        for c in checks if show else []:
            print(c["status"], c["check"], c["detail"])
        return [c["check"] for c in checks if c["status"] != "ok"] if checks else ["no checks ran"]

    end = time.monotonic() + 300
    while prove(show=False) and time.monotonic() < end:
        time.sleep(15)
    failed = prove()

    exercise = json.loads((REPO / "scripts" / "e2e" / "steps" / f"{SLUG}.json").read_text())
    for step in exercise["steps"]:
        out = on(step["on_node"], step["command"]) if step.get("command") else None
        check, end = step["verify"], time.monotonic() + 120
        while (good := on(check["on_node"], check["command"]).returncode == 0) is False and time.monotonic() < end:
            time.sleep(3)
        print("ok  " if good else "FAIL", step["title"], "" if good or out is None else (out.stdout + out.stderr)[-1500:])
        if not good:
            failed.append(step["title"])

    broken = on(exercise["break"]["on_node"], exercise["break"]["command"])
    noticed = prove()
    print("break:", broken.returncode, "noticed by:", noticed)
    if broken.returncode or not noticed:
        failed.append("the break was not noticed")
    print("failed:", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

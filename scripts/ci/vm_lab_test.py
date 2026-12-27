#!/usr/bin/env python3
"""Test a VMware lab that has one Windows domain controller, without VMware.

Every machine gets the address it has in the lab and runs the script LabForge writes for it: the
domain controller in a Windows guest, each Ubuntu machine in a virtual machine, Kali in a container.
Then the lab's checks, its exercise and its break. A computer that joins the domain is left out, since the
runner has no memory for it: nothing waits for it, and checks that name it are shown as skipped.

    python scripts/ci/vm_lab_test.py <slug> [--workdir /tmp/vm-lab] [--minutes 100]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from linux_guest import LinuxGuest
from windows_guest import Guest, kali, make_network, play

from labforge_core.packs.render import parse_verify_output
from labforge_core.services import generator
from labforge_core.services.template_loader import get_template

REPO = Path(__file__).resolve().parents[2]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/vm-lab"))
    ap.add_argument("--minutes", type=int, default=100)
    args = ap.parse_args()
    topology = get_template(args.slug)
    made = generator.generate_artifacts(topology)
    nodes = {n.config.hostname: n.config for n in topology.nodes}
    os_of = {h: c.os.value for h, c in nodes.items()}
    (attacker,) = [h for h in nodes if os_of[h].startswith("kali")]
    (dc,) = [n.config.hostname for n in topology.nodes if n.type.value == "domain_controller"]
    absent = [h for h in nodes if os_of[h].startswith("windows") and h != dc]
    gateway = nodes[dc].gateway
    make_network(topology.network_cidr, gateway, nodes[attacker].ip)

    guest = Guest(args.workdir, version="2019", hostname=dc, lab_ip=nodes[dc].ip, ip=nodes[dc].ip, ram="5G",
                  setup=made.provisioner_scripts[f"provision_{dc.lower()}.ps1"],
                  login=f"Administrator%{nodes[dc].credentials.password}")
    linux = {h: LinuxGuest(args.workdir / "linux", hostname=h, ip=c.ip, gateway=gateway, ram_mb=c.memory_mb, cpus=2)
             for h, c in nodes.items() if h not in (attacker, dc, *absent)}

    def on(host: str, script: str):
        return kali(script) if host == attacker else linux[host].run(script)

    def setup(host: str) -> bool:
        if host != attacker and not linux[host].ready():
            print(f"FAIL {host} did not start")
            return False
        script = made.provisioner_scripts[f"provision_{host.lower()}.sh"]
        for h in absent:
            script = re.sub(rf"(?m)^wait_login '?{re.escape(nodes[h].ip)}'? .*$", "", script)
        done = on(host, script)
        print(f"===== {host}: exit {done.returncode}\n{done.stdout[-3500:]}{done.stderr[-1500:]}", flush=True)
        return done.returncode == 0

    # As in the lab: first the Wazuh server, then what reports to it, and what needs the domain last.
    wazuh = [h for h in linux if "wazuh-manager" in nodes[h].roles]
    after_dc = [h for h in linux if dc in nodes[h].start_after]
    others = [h for h in linux if h not in wazuh + after_dc]
    with ThreadPoolExecutor() as pool:
        ok = all(list(pool.map(setup, wazuh))) and all(list(pool.map(setup, others)))
    finished = ok and guest.wait(args.minutes, "ad-ready.flag")
    guest.show_logs()
    if not finished or not all(setup(h) for h in [*after_dc, attacker]):
        print(f"FAIL setup: Linux machines {ok}, domain controller {finished}")
        guest.show_logs(("net.log",))
        return 1

    def prove(show: bool = True) -> list[str]:
        failed = []
        for host, script in made.verify_scripts.items():
            checks = parse_verify_output(on(host, script).stdout)
            for c in [c for c in checks if any(f"on {h}" in c["check"] for h in absent)]:
                checks.remove(c)
                print("skipped", host, c["check"]) if show else None
            for c in checks if show else []:
                print(c["status"], host, c["check"], c["detail"])
            failed += [c["check"] for c in checks if c["status"] != "ok"] if checks else [f"no checks ran on {host}"]
        return failed

    end = time.monotonic() + 300
    while prove(show=False) and time.monotonic() < end:
        time.sleep(15)
    failed = prove()
    exercise = json.loads((REPO / "scripts" / "e2e" / "steps" / f"{args.slug}.json").read_text())
    failed += play(exercise["steps"], on)

    if "stop" in exercise["break"]:
        linux[exercise["break"]["stop"]].stop()
        broken = 0
    else:
        broken = on(exercise["break"]["on_node"], exercise["break"]["command"]).returncode
    noticed = prove()
    print("break:", broken, "noticed by:", noticed)
    if broken or not noticed:
        failed.append("the break was not noticed")
    print("failed:", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

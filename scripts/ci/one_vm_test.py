#!/usr/bin/env python3
"""Test a VMware lab of one Ubuntu machine, without VMware: setup, checks, exercise, break.

    python scripts/ci/one_vm_test.py <slug>
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from linux_guest import LinuxGuest
from vm_pictures import take
from windows_guest import NET, as_the_app, play, sh

from labforge_core.packs.render import parse_verify_output
from labforge_core.services import generator
from labforge_core.services.template_loader import get_template

REPO = Path(__file__).resolve().parents[2]


def main(slug: str) -> int:
    topology = get_template(slug)
    made = generator.generate_artifacts(topology)
    (node,) = topology.nodes
    host, conf = node.config.hostname, node.config
    # Kali has no part in this lab, so only the network of the other tests is needed.
    print(sh("docker", "network", "create", "--subnet", topology.network_cidr, "--gateway", conf.gateway, NET).stderr)
    vm = LinuxGuest(Path("/tmp/one-vm"), hostname=host, ip=conf.ip, gateway=conf.gateway, ram_mb=conf.memory_mb, cpus=conf.cpus)
    if not vm.ready():
        print("FAIL the machine did not start")
        return 1

    def on(_: str, script: str):
        return vm.run(script)

    def prove() -> list[str]:
        checks = parse_verify_output(vm.run(as_the_app(made.verify_scripts[host])).stdout)
        for c in checks:
            print(c["status"], c["check"], c["detail"])
        return [c["check"] for c in checks if c["status"] != "ok"] if checks else ["no checks ran"]

    done = vm.run(made.provisioner_scripts[f"provision_{host.lower()}.sh"])
    print(f"===== setup: exit {done.returncode}\n{done.stdout[-3000:]}{done.stderr[-1500:]}", flush=True)
    failed = ["setup"] if done.returncode else []
    failed += prove()
    exercise = json.loads((REPO / "scripts" / "e2e" / "steps" / f"{slug}.json").read_text())
    failed += play(exercise["steps"], on)
    take(slug, {host: conf}, linux={host: vm}, windows={})
    broken = vm.run(exercise["break"]["command"]).returncode
    time.sleep(2)
    noticed = prove()
    print("break:", broken, "noticed by:", noticed)
    if broken or not noticed:
        failed.append("the break was not noticed")
    print("failed:", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

#!/usr/bin/env python3
"""Test a VMware lab that has one Windows domain controller, without VMware.

Every machine gets the address it has in the lab and runs the script LabForge writes for it: the
domain controller in a Windows guest, each Ubuntu machine in a virtual machine, Kali in a container.
Then the lab's checks, its exercise and its break. A computer that joins the domain is left out, unless
--all-windows is given: nothing waits for it, and checks that name it are shown as skipped. With
--all-windows every machine is on the lab's network itself, since joining a domain needs that.

    python scripts/ci/vm_lab_test.py <slug> [--workdir /tmp/vm-lab] [--minutes 100] [--all-windows]
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from follow_along import follow
from lab_records import Records
from linux_guest import LinuxGuest
from vm_pictures import before, take
from windows_guest import Guest, as_the_app, kali, make_network, play, sh

from labforge_core.packs.render import parse_verify_output
from labforge_core.services import generator
from labforge_core.services.template_loader import get_template

REPO = Path(__file__).resolve().parents[2]
ISO = "https://go.microsoft.com/fwlink/p/?linkid=2195167&clcid=0x409&culture=en-us&country=us"  # Windows Server 2019, trial


def half_done_certificate_authority(ca: str, dc: str, login: str, password: str) -> bool:
    """Bring the certificate authority into the state of a setup that broke off, and run its task again."""
    def on_ca(command: str) -> str:
        code = base64.b64encode(command.encode("utf-16-le")).decode()
        done = kali(f"timeout 200 nxc smb {ca} -d labforge.local -u '{login}' -p '{password}' --dcom-timeout 30 --get-output-tries 60 "
                    f"-x 'powershell -NoProfile -EncodedCommand {code}'", timeout=240)
        return done.stdout + done.stderr[-500:]

    entry = "CN=Northtel-CA,CN=Enrollment Services,CN=Public Key Services,CN=Services,CN=Configuration,DC=labforge,DC=local"
    broken = on_ca(
        "$ProgressPreference='SilentlyContinue'; Stop-Service CertSvc; Remove-Item C:\\Labforge\\ca-ready.flag; "
        f"$e = New-Object System.DirectoryServices.DirectoryEntry('LDAP://DC01.labforge.local/{entry}', 'LABFORGE\\{login}', '{password}'); "
        "$e.DeleteTree(); "
        # The domain controller is out of reach while Windows looks for it, as after an unlucky start.
        f"New-NetFirewallRule -Name NoDc -DisplayName NoDc -Direction Outbound -RemoteAddress {dc} -Action Block | Out-Null; "
        "Restart-Service Netlogon -Force; Start-Sleep 30; 'connection without it: ' + (Test-ComputerSecureChannel); "
        "Remove-NetFirewallRule -Name NoDc; Start-Sleep 5; 'connection after it is back: ' + (Test-ComputerSecureChannel); "
        "schtasks /create /f /tn CaAgain /sc once /st 23:59 /ru SYSTEM /rl HIGHEST "
        "/tr 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\\Labforge\\ca-stage2.ps1'; "
        "'before: ' + (Get-Service CertSvc).Status + ' ' + (Test-Path C:\\Labforge\\ca-ready.flag); schtasks /run /tn CaAgain")
    print(broken, flush=True)
    if "before: Stopped False" not in broken:
        print("FAIL the certificate authority could not be broken for this test")
        return False
    answer = ""
    for _ in range(12):
        time.sleep(30)
        answer = on_ca("$ProgressPreference='SilentlyContinue'; 'state: ' + (Get-Service CertSvc).Status + ' ' + (Test-Path C:\\Labforge\\ca-ready.flag); "
                       "'again: ' + [bool](Select-String C:\\Labforge\\ca-stage2.log -Pattern 'stopped halfway' -Quiet)")
        if "state: Running True" in answer and "again: True" in answer:
            print("ok   a certificate authority whose setup broke off is set up again")
            return True
    print(answer, on_ca("Get-Content C:\\Labforge\\ca-stage2.log -Tail 60"))
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/vm-lab"))
    ap.add_argument("--minutes", type=int, default=100)
    ap.add_argument("--all-windows", action="store_true")
    args = ap.parse_args()
    topology = get_template(args.slug)
    made = generator.generate_artifacts(topology)
    nodes = {n.config.hostname: n.config for n in topology.nodes}
    os_of = {h: c.os.value for h, c in nodes.items()}
    (attacker,) = [h for h in nodes if os_of[h].startswith("kali")]
    (dc,) = [n.config.hostname for n in topology.nodes if n.type.value == "domain_controller"]
    joined = [h for h in nodes if os_of[h].startswith("windows") and h != dc]
    absent = [] if args.all_windows else joined
    gateway = nodes[dc].gateway
    make_network(topology.network_cidr, gateway, nodes[attacker].ip)

    windows: dict[str, Guest] = {}
    if args.all_windows:
        args.workdir.mkdir(parents=True, exist_ok=True)
        iso = args.workdir / "server2019.iso"
        print(sh("curl", "-fsSL", "--retry", "3", "-o", str(iso), ISO).stderr, sh("ls", "-l", str(iso)).stdout)
        # Two disks on the runner share the load.
        rooms = [args.workdir, *([Path("/mnt/vm-lab")] if Path("/mnt/vm-lab").is_dir() else [])]
        for i, h in enumerate([dc, *joined]):
            windows[h] = Guest(rooms[i % len(rooms)], version="2019", hostname=h, lab_ip=nodes[h].ip, ip=nodes[h].ip,
                               ram=f"{nodes[h].memory_mb}M", setup=made.provisioner_scripts[f"provision_{h.lower()}.ps1"],
                               login=f"Administrator%{nodes[h].credentials.password}", bridged_to=gateway, iso=iso)
        guest = windows[dc]
    else:
        guest = Guest(args.workdir, version="2019", hostname=dc, lab_ip=nodes[dc].ip, ip=nodes[dc].ip, ram="5G",
                      setup=made.provisioner_scripts[f"provision_{dc.lower()}.ps1"],
                      login=f"Administrator%{nodes[dc].credentials.password}")
    linux = {h: LinuxGuest(args.workdir / "linux", hostname=h, ip=c.ip, gateway=gateway, ram_mb=c.memory_mb, cpus=2)
             for h, c in nodes.items() if h not in (attacker, dc, *joined)}

    def on(host: str, script: str):
        return kali(script, timeout=5400) if host == attacker else linux[host].run(script)

    def setup(host: str) -> bool:
        if host != attacker and not linux[host].ready():
            print(f"FAIL {host} did not start")
            return False
        script = made.provisioner_scripts[f"provision_{host.lower()}.sh"]
        for h in absent:
            script = re.sub(rf"(?m)^wait_login '?{re.escape(nodes[h].ip)}'? .*$", "", script)
        done = on(host, script)
        print(f"===== {host}: exit {done.returncode}\n{done.stdout[-3500:]}{done.stderr[-1500:]}", flush=True)
        for failure in list(re.finditer(r"FAILED with exit code", done.stdout))[:3]:
            print(f"----- {host}, before the failure\n{done.stdout[max(0, failure.start() - 2500):failure.end() + 10]}", flush=True)
        return done.returncode == 0

    # As in the lab: first the Wazuh server, then what reports to it, and what needs the domain last.
    wazuh = [h for h in linux if "wazuh-manager" in nodes[h].roles]
    after_dc = [h for h in linux if dc in nodes[h].start_after]
    others = [h for h in linux if h not in wazuh + after_dc]
    with ThreadPoolExecutor() as pool:
        ok = all(list(pool.map(setup, wazuh))) and all(list(pool.map(setup, others)))
    if args.all_windows:
        end = time.monotonic() + 60 * args.minutes
        while not guest.go() and time.monotonic() < end:
            time.sleep(20)
    finished = ok and guest.wait(args.minutes, "ad-ready.flag")
    guest.show_logs()
    print(sh("df", "-h", "/", "/mnt").stdout, sh("free", "-m").stdout, flush=True)
    if finished and args.all_windows:
        # As in the lab, the joined computers are set up once the domain is there.
        def join(host: str) -> bool:
            end = time.monotonic() + 1800
            while not windows[host].go() and time.monotonic() < end:
                time.sleep(20)
            return windows[host].wait(60, "provision.log", "=== LabForge provisioner complete")

        with ThreadPoolExecutor() as pool:
            finished = all(list(pool.map(join, joined)))
        for h in joined:
            windows[h].show_logs()
    if not finished or not all(setup(h) for h in [*after_dc, attacker]):
        print(f"FAIL setup: Linux machines {ok}, domain controller {finished}")
        for g in windows.values() if windows else [guest]:
            g.wait(1, "nothing")
            g.show_logs(("ca-stage2.log", "net.log"))
        return 1

    def prove(show: bool = True) -> list[str]:
        failed = []
        for host, script in made.verify_scripts.items():
            checks = parse_verify_output(on(host, as_the_app(script)).stdout)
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
    records = Records(args.slug)
    before(args.slug, nodes, {h: g.ip for h, g in (windows or {dc: guest}).items()})
    failed += play(exercise["steps"], on, records)
    # In red-team-range Kali has no way to the domain, and the firewall that has one has no nxc.
    reached = {} if any("domain-ready" in nodes[h].roles for h in linux) else {
        h: (nodes[dc].credentials.username, nodes[dc].credentials.password) for h in [dc, *joined] if h not in absent}
    records.everything(on, linux=[*linux, attacker], dc=dc, asks=attacker, windows=reached)
    follow(args.slug, on, records, {h: c.ip for h, c in nodes.items()})
    take(args.slug, nodes, linux=linux, windows={h: g.ip for h, g in (windows or {dc: guest}).items()}, attacker=attacker)

    if "stop" in exercise["break"]:
        ({**linux, **windows})[exercise["break"]["stop"]].stop()
        broken = 0
    else:
        done = on(exercise["break"]["on_node"], exercise["break"]["command"])
        broken = done.returncode
        print((done.stdout + done.stderr)[-1500:])
    noticed = prove()
    print("break:", broken, "noticed by:", noticed)
    if broken or not noticed:
        failed.append("the break was not noticed")
    # Last, because the new authority has a new key and the lab is not used after this.
    admin = nodes[dc].credentials
    for h in joined if args.all_windows else []:
        if "certificate-authority" in nodes[h].roles and not half_done_certificate_authority(nodes[h].ip, nodes[dc].ip, admin.username, admin.password):
            failed.append("a half done certificate authority was not set up again")
    print("failed:", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

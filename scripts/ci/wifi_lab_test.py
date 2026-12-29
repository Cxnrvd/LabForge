#!/usr/bin/env python3
"""Test the WiFi lab without its three USB adapters: the kernel simulates the radios (mac80211_hwsim).

Both access points, the RADIUS server and Wazuh are virtual machines that run the scripts LabForge
writes for them. Simulated radios only reach others in the same machine, so the radios of Kali and of
the joining device live in network namespaces on the first access point, and the exercise's commands
for those two run there. Kali itself is a container, for its setup and its tools. What this cannot
show: the two drivers of the real adapters and passing them through to the machines.

    python scripts/ci/wifi_lab_test.py
"""

from __future__ import annotations

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from linux_guest import LinuxGuest
from vm_pictures import take
from windows_guest import kali, make_network, play

from labforge_core.packs.render import parse_verify_output
from labforge_core.provisioners.role_installers import ATBM_BUILD
from labforge_core.services import build_runner, generator
from labforge_core.services.template_loader import get_template

REPO = Path(__file__).resolve().parents[2]
DEBIAN = "https://cloud.debian.org/images/cloud/bookworm/latest/debian-12-generic-amd64.qcow2"
WORK = Path("/tmp/wifi-lab")
AP, AP2, KALI = "ap-target", "ap-second", "kali-wifi"
NEEDS_ADAPTER = ("Kali sees its Wi-Fi adapter", "Kali hears Wi-Fi networks")

# The image's own DNS service holds port 53, which the access point needs. The lab's box has none.
PLAIN_DNS = """systemctl disable --now systemd-resolved 2>/dev/null
rm -f /etc/resolv.conf; printf 'nameserver 1.1.1.1\\nnameserver 8.8.8.8\\n' > /etc/resolv.conf
"""
RADIOS = PLAIN_DNS + """set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq; apt-get install -y -qq iw >/dev/null
modprobe mac80211_hwsim radios=1
"""
MORE_RADIOS = """apt-get install -y -qq wpasupplicant aircrack-ng tcpdump curl isc-dhcp-client >/dev/null
rmmod mac80211_hwsim; modprobe mac80211_hwsim radios=3
for pair in station:1 second:2; do
  ns=${pair%:*}; n=${pair#*:}
  ip netns add $ns; mkdir -p /etc/netns/$ns; echo 'nameserver 10.50.50.1' > /etc/netns/$ns/resolv.conf
  iw phy $(cat /sys/class/net/wlan$n/phy80211/name) set netns name $ns
  ip netns exec $ns ip link set lo up
done
"""

PSK, PMF = 'psk="LabForgeDemo123"', "ieee80211w=2"
SAE = 'key_mgmt=SAE\nsae_password="LabForgeDemo123"\n' + PMF
PEAP = 'eap=PEAP\nidentity="labforge"\npassword="LabForgeDemo123"\nphase2="auth=MSCHAPV2"'
# What a client needs to join in each scenario, and the key exchange it must end up with.
CLIENTS = {
    "open": ("key_mgmt=NONE", "NONE"),
    "wep": ('key_mgmt=NONE\nwep_key0="LabForgeWEP01"\nwep_tx_keyidx=0', "NONE"),
    "hidden-ssid": (f"scan_ssid=1\n{PSK}", "WPA2-PSK"),
    "mac-filter": (PSK, "WPA2-PSK"),
    "wpa2": (PSK, "WPA2-PSK"),
    "wpa3": (SAE, "SAE"),
    "wpa3-transition": (SAE, "SAE"),
    "owe": (f"key_mgmt=OWE\n{PMF}", "OWE"),
    # By the open network's name, as a real device does: that network points it to the encrypted one.
    "owe-transition": (f'ssid="LabForge-Open"\nkey_mgmt=OWE\n{PMF}', "OWE"),
    "wpa2-enterprise": (f"key_mgmt=WPA-EAP\n{PEAP}", "WPA2/IEEE 802.1X/EAP"),
    "wpa3-enterprise": (f"key_mgmt=WPA-EAP-SHA256\n{PEAP}\n{PMF}", "WPA2-EAP-SHA256"),
}


def main() -> int:
    topology = get_template("wifi-lab")
    made = generator.generate_artifacts(topology)
    nodes = {n.config.hostname: n.config for n in topology.nodes}
    gateway = nodes[AP].gateway
    make_network(topology.network_cidr, gateway, nodes[KALI].ip)
    vms = {h: LinuxGuest(WORK, hostname=h, ip=c.ip, gateway=gateway, ram_mb=c.memory_mb, cpus=2, image=DEBIAN)
           for h, c in nodes.items() if h != KALI}

    def setup(host: str) -> bool:
        if host == KALI:
            kali("apt-get install -y -qq aircrack-ng >/dev/null 2>&1")  # part of the lab's Kali box
            done = kali(made.provisioner_scripts[f"provision_{host}.sh"], timeout=3000)
        else:
            if not vms[host].ready():
                print(f"FAIL {host} did not start")
                return False
            prepare = {AP: RADIOS + MORE_RADIOS, AP2: RADIOS}.get(host, PLAIN_DNS)
            first = vms[host].run(prepare)
            if first.returncode:
                print(f"FAIL {host}: {first.stdout[-1500:]}{first.stderr[-1500:]}")
                return False
            done = vms[host].run(made.provisioner_scripts[f"provision_{host}.sh"])
        print(f"===== {host}: exit {done.returncode}\n{done.stdout[-2500:]}{done.stderr[-1500:]}", flush=True)
        for bad in list(re.finditer(r"FAILED with exit code", done.stdout))[:3]:
            print(f"----- {host}, before the failure\n{done.stdout[max(0, bad.start() - 2500):bad.end() + 10]}", flush=True)
        return done.returncode == 0

    with ThreadPoolExecutor() as pool:
        if not all(list(pool.map(setup, nodes))):
            print("FAIL setup")
            return 1

    def radio(namespace: str, script: str):
        return vms[AP].run(f"ip netns exec {namespace} bash -s <<'LABSTEP'\n{script}\nLABSTEP\n")

    def on(host: str, script: str):
        if host == KALI:
            return radio("station", script)
        # The second radio has no access point of its own that would have to stop.
        return radio("second", "systemctl() { :; }\n" + script) if host == AP2 else vms[host].run(script)

    def prove(show: bool = True) -> list[str]:
        failed = []
        for host, script in made.verify_scripts.items():
            checks = parse_verify_output((kali(script) if host == KALI else vms[host].run(script)).stdout)
            for c in checks if show else []:
                print("skipped" if c["check"] in NEEDS_ADAPTER else c["status"], host, c["check"], c["detail"])
            failed += [c["check"] for c in checks if c["status"] != "ok" and c["check"] not in NEEDS_ADAPTER]
            failed += [] if checks else [f"no checks ran on {host}"]
        return failed

    # The adapter is not here, but its driver must still build for the kernel Debian ships today.
    built = vms[AP2].run("""set -e
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq linux-headers-amd64 build-essential git bc kmod >/dev/null
KVER=$(ls -d /lib/modules/*/build | sort -V | tail -1 | cut -d/ -f4)
""" + ATBM_BUILD + """modinfo -k "$KVER" atbm6012bx | grep -i 'v007Ap888B'
echo "driver built for $KVER"
""")
    print(f"===== AltoBeam driver: exit {built.returncode}\n{built.stdout[-1500:]}{built.stderr[-1500:]}", flush=True)
    if built.returncode:
        print("FAIL the AltoBeam driver does not build")
        return 1

    end = time.monotonic() + 300
    while prove(show=False) and time.monotonic() < end:
        time.sleep(15)
    failed = prove()
    exercise = json.loads((REPO / "scripts" / "e2e" / "steps" / "wifi-lab.json").read_text())
    failed += play(exercise["steps"], on)
    take("wifi-lab", nodes, linux=vms, windows={}, attacker=KALI)

    # Every scenario button, through LabForge's own code, each with a client that joins.
    workspace = WORK / "workspace"
    workspace.mkdir()
    (workspace / "topology.json").write_text(topology.model_dump_json())
    build_runner.vagrant_available = lambda: True
    build_runner.guest_exec = lambda _ws, host, script, timeout=60: vms[host].run(script, timeout=timeout)

    def join(client: str, mac: str = "") -> str:
        """Join, and return the state, the key exchange and what the portal says at any address."""
        name = "" if client.startswith("ssid=") else 'ssid="LabForge-Demo-AP"\n'
        change = f"ip link set $W down; ip link set $W address {mac}\n" if mac else ""
        done = radio("station", f"""W=$(iw dev | awk '$1=="Interface"{{print $2; exit}}')
{change}cat > /tmp/client.conf <<'CONF'
ctrl_interface=/tmp/wpa-client
network={{
{name}{client}
}}
CONF
wpa_supplicant -B -i $W -c /tmp/client.conf -P /tmp/client.pid -f /tmp/client.log
for i in $(seq 1 25); do
  sleep 1; wpa_cli -p /tmp/wpa-client -i $W status > /tmp/client.txt
  grep -q '^wpa_state=COMPLETED' /tmp/client.txt && break
done
sed -n 's/^wpa_state=//p; s/^key_mgmt=//p' /tmp/client.txt | sort
if grep -q '^wpa_state=COMPLETED' /tmp/client.txt; then
  dhclient -1 -pf /tmp/client-dhcp.pid -lf /tmp/client.leases $W 2>/dev/null
  curl -s -m 15 http://198.51.100.7/ | grep -o 'Lounge WiFi' | head -1
  kill $(cat /tmp/client-dhcp.pid); ip addr flush dev $W
else tail -5 /tmp/client.log
fi
kill $(cat /tmp/client.pid); sleep 1""")
        return done.stdout.strip()

    for name in sorted(build_runner.ALL_WIFI_SCENARIOS):
        client, exchange = CLIENTS[name]
        switched, message = build_runner.apply_wifi_scenario(workspace, AP, False, name)
        refused = True
        if switched and name == "mac-filter":
            refused = "COMPLETED" not in join(client)
        got = join(client, "aa:bb:cc:dd:ee:ff" if name == "mac-filter" else "") if switched else message
        good = refused and sorted(got.splitlines()) == sorted(["COMPLETED", exchange, "Lounge WiFi"])
        print("ok  " if good else "FAIL", "scenario", name, "" if good else f"refused first: {refused}, got: {got}", flush=True)
        if not good:
            failed.append(f"scenario {name}")
            print(vms[AP].run("iw dev; journalctl -u hostapd --no-pager -n 25 -o cat").stdout[-3000:])
            print(radio("station", "tail -25 /tmp/client.log").stdout, flush=True)
    print("back to the first setting:", build_runner.apply_wifi_scenario(workspace, AP, False, "wpa2"))

    broken = vms[exercise["break"]["on_node"]].run(exercise["break"]["command"]).returncode
    noticed = prove()
    print("break:", broken, "noticed by:", noticed)
    if broken or not noticed:
        failed.append("the break was not noticed")
    print("failed:", failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

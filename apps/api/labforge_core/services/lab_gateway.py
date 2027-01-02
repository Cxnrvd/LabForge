"""Lab gateway: lets a machine you already have (a Kali VM in VMware, say) reach a Docker lab.

Docker Desktop keeps lab containers on a private network inside its own Linux VM. The host cannot
route to it and neither can other VMs. The gateway is one small container on the lab network that
runs an SSH server, with one published port. Your own machine connects to that port with a key and
uses ``sshuttle`` (or plain ``ssh -D``) to reach every lab address through it. Nothing is installed
on the lab machines and the connection needs no VPN driver on either side.

Connections can also come back: with ``ssh -R`` the gateway listens on the lab network and hands what it
gets to your machine, which is what a listener for a callback needs.

A VMware lab needs no gateway. Your own VM joins the lab's network with a second network adapter, and
``vm_connect_info`` says which network and which address.

Limits, stated plainly in the connection panel: it carries TCP and DNS, not ICMP (no ping) and not
raw SYN scans, so ``nmap`` needs ``-sT -Pn``.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from pathlib import Path
from typing import Any

import psutil
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from labforge_schema import LabConfig, NodeType, TopologyNode
from pydantic import BaseModel, ConfigDict, field_validator

from labforge_core.packs.render import plan_node, verify_script
from labforge_core.services import vmnet_profile

SERVICE = "labgw"
BUILD_DIR = "labgw"
USER = "labgw"
INFO_FILE = ".labforge-gateway.json"
KEY_DIR = "gateway"
KEY_FILE = f"{KEY_DIR}/labforge_gateway_key"
PORT_RANGE = (2222, 2299)
CALLBACK_PORT = 4444  # an example port for connections that come back from the lab

_KEY_TYPES = ("ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521")

_DOCKERFILE = (
    "FROM debian:bookworm-slim\n"
    'LABEL org.opencontainers.image.title="labforge gateway"\n'
    "RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "
    "openssh-server python3 iproute2 iputils-ping netcat-openbsd curl && rm -rf /var/lib/apt/lists/* "
    f"&& useradd -m -s /bin/bash -p '*' {USER} && mkdir -p /run/sshd /home/{USER}/.ssh\n"
    "COPY sshd_config /etc/ssh/sshd_config.labgw\n"
    f"COPY authorized_keys /home/{USER}/.ssh/authorized_keys\n"
    f"RUN chown -R {USER}:{USER} /home/{USER}/.ssh && chmod 700 /home/{USER}/.ssh "
    f"&& chmod 600 /home/{USER}/.ssh/authorized_keys\n"
    "EXPOSE 22\n"
    'CMD ["sh", "-c", "[ -z \\"$LABFORGE_ROUTE\\" ] || ip route add $LABFORGE_ROUTE; ssh-keygen -A && exec /usr/sbin/sshd -D -e -f /etc/ssh/sshd_config.labgw"]\n'
)

_SSHD_CONFIG = f"""# Written by LabForge. Key login only, one user, forwarding allowed.
Port 22
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PubkeyAuthentication yes
AllowUsers {USER}
AllowTcpForwarding yes
GatewayPorts clientspecified
X11Forwarding no
PermitTTY yes
ClientAliveInterval 30
ClientAliveCountMax 4
LogLevel INFO
"""


class GatewayError(ValueError):
    """The gateway options cannot be used. The message is safe to show."""


class GatewayOptions(BaseModel):
    """What the person chose in the Launch dialog."""

    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    # "loopback" (this computer only), "all" (every adapter), or one IPv4 address of this computer.
    bind: str = "loopback"
    # One OpenSSH public key line. Empty means "make a key for me".
    public_key: str | None = None

    @field_validator("bind")
    @classmethod
    def _bind_ok(cls, v: str) -> str:
        v = v.strip()
        if v in ("loopback", "all"):
            return v
        try:
            ip = ipaddress.IPv4Address(v)
        except ValueError as exc:
            raise ValueError("Pick one of this computer's addresses, or this computer only, or all adapters") from exc
        if ip.is_multicast or ip.is_unspecified or ip.is_link_local:
            raise ValueError("That address cannot be used")
        return v


# ------------------------------------------------------------------ keys


def clean_public_key(text: str) -> str:
    """One valid OpenSSH public key on a single line. Options such as ``command=`` are refused."""
    lines = [ln.strip() for ln in (text or "").strip().splitlines() if ln.strip()]
    if len(lines) != 1:
        raise GatewayError("Paste exactly one public key (the single line from the .pub file)")
    parts = lines[0].split()
    if parts[0] not in _KEY_TYPES:
        raise GatewayError("That is not a public key. It should start with ssh-ed25519 or ssh-rsa. Paste the .pub file, never the private key")
    if len(parts) < 2:
        raise GatewayError("That key is incomplete")
    try:
        serialization.load_ssh_public_key(f"{parts[0]} {parts[1]}".encode())
    except Exception as exc:
        raise GatewayError("That public key could not be read. Copy the whole line from the .pub file") from exc
    return f"{parts[0]} {parts[1]}"


def generate_keypair() -> tuple[str, str]:
    """``(private key in OpenSSH format, public key line)``."""
    key = ed25519.Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()
    ).decode()
    public = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    return private if private.endswith("\n") else private + "\n", f"{public} labforge-gateway"


# ------------------------------------------------------------------ host addresses


def _kind(name: str) -> str:
    low = name.lower()
    if "vmnet" in low or "vmware" in low:
        return "vmware"
    if "virtualbox" in low or "vboxnet" in low:
        return "virtualbox"
    if any(w in low for w in ("docker", "wsl", "veth", "br-", "vethernet", "hyper-v")):
        return "docker"
    return "lan"


def host_addresses() -> list[dict[str, str]]:
    """This computer's IPv4 addresses a VM could reach, with a plain label for each adapter."""
    out: list[dict[str, str]] = []
    try:
        adapters = psutil.net_if_addrs()
    except Exception:
        return out
    for name, addrs in adapters.items():
        for a in addrs:
            if a.family != socket.AF_INET:
                continue
            ip = ipaddress.IPv4Address(a.address)
            if ip.is_loopback or ip.is_link_local or ip.is_unspecified:
                continue
            kind = _kind(name)
            label = {"vmware": "VMware network", "virtualbox": "VirtualBox network",
                     "docker": "Docker or WSL (not reachable from VMs)", "lan": "Your network"}[kind]
            out.append({"ip": str(ip), "interface": name, "kind": kind, "label": label})
    order = {"vmware": 0, "virtualbox": 1, "lan": 2, "docker": 3}
    return sorted(out, key=lambda r: (order[r["kind"]], r["ip"]))


def check_bind(bind: str) -> None:
    """Refuse an address that is not on this computer, so Docker does not fail later with a cryptic error."""
    if bind in ("loopback", "all"):
        return
    if bind not in {a["ip"] for a in host_addresses()}:
        raise GatewayError(
            f"{bind} is not an address of this computer right now. A VMware or VirtualBox network address "
            "disappears when its service stops. Start it, or pick another address."
        )


def bind_ip(bind: str) -> str:
    return {"loopback": "127.0.0.1", "all": "0.0.0.0"}.get(bind, bind)


# ------------------------------------------------------------------ instead of the lab's attacker

def own_node(topology: LabConfig) -> TopologyNode | None:
    """The place your own machine has in the lab, when it replaces the lab's attacker."""
    return next((n for n in topology.nodes if n.own_machine), None)


def replace_attacker(topology: LabConfig) -> LabConfig:
    """A copy of the lab without its attacker machine. Your own machine gets its name, address and lines.

    The node stays in the plan as a place outside the lab, so firewall rules still know its address.
    """
    out = topology.model_copy(deep=True)
    attackers = [n for n in out.nodes if n.type == NodeType.ATTACKER]
    if not attackers or len(out.nodes) == len(attackers):
        return out
    gone = {n.config.hostname for n in attackers} | {n.id for n in attackers}
    for n in attackers:
        n.type = NodeType.INTERNET
        n.own_machine = True
    for n in out.nodes:
        n.config.start_after = [x for x in n.config.start_after if x not in gone]
    return out


def own_checks(topology: LabConfig) -> str | None:
    """The checks that the lab's attacker would have run, as a script."""
    node = own_node(topology)
    if node is None:
        return None
    attacker = node.model_copy(update={"type": NodeType.ATTACKER})
    plan = plan_node(attacker, topology)
    return verify_script(attacker, topology, plan.uses)


# ------------------------------------------------------------------ compose


def pick_ip(topology: LabConfig, taken: set[str]) -> str | None:
    """A free address near the top of the lab network, away from the machines and other helpers."""
    net = ipaddress.ip_network(topology.network_cidr, strict=False)
    used = {n.config.ip for n in topology.nodes} | taken
    first = next(net.hosts(), None)
    for host in reversed(list(net.hosts())[:253]):
        if str(host) not in used and host != first:
            return str(host)
    return None


def service(
    topology: LabConfig, project: str, opts: GatewayOptions, *, host_port: int, taken_ips: set[str]
) -> tuple[dict[str, Any], dict[str, bytes], list[str]]:
    """The Compose service, its build files (and the connection info file), and warnings."""
    if not opts.public_key:
        raise GatewayError("The gateway needs a public key")
    own = own_node(topology)
    ip = str(own.config.ip) if own is not None else pick_ip(topology, taken_ips)
    if ip is None:
        raise GatewayError("The lab network has no free address left for the gateway")
    warnings: list[str] = []
    if opts.bind == "all":
        warnings.append(
            "The gateway port is open on every network adapter of this computer, so anyone on your network who has "
            "the key can reach the lab. Pick one adapter instead if you can."
        )
    files = {
        f"build/{BUILD_DIR}/Dockerfile": _DOCKERFILE.encode(),
        f"build/{BUILD_DIR}/sshd_config": _SSHD_CONFIG.encode(),
        f"build/{BUILD_DIR}/authorized_keys": (opts.public_key.strip() + "\n").encode(),
        INFO_FILE: json.dumps({
            "user": USER, "bind": opts.bind, "bind_ip": bind_ip(opts.bind), "port": host_port,
            "gateway_ip": ip, "subnet": topology.network_cidr,
            "replaced": own.config.hostname if own is not None else None,
            "key_generated": False,  # the build runner flips this when it made the key
        }, indent=2).encode(),
    }
    svc: dict[str, Any] = {
        "build": {"context": f"./build/{BUILD_DIR}"},
        "hostname": SERVICE,
        "init": True,
        "restart": "on-failure:3",
        "mem_limit": "128m",
        "ports": [f"{bind_ip(opts.bind)}:{host_port}:22"],
        "networks": {"labforge": {"ipv4_address": ip}},
        "labels": {"labforge.managed": "true", "labforge.project": project, "labforge.node": SERVICE},
    }
    return svc, files, warnings


# ------------------------------------------------------------------ connection info


def read_info(workspace: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((workspace / INFO_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def key_path(workspace: Path) -> Path:
    return workspace / KEY_FILE


def _lab_hosts(workspace: Path) -> list[str]:
    try:
        text = (workspace / "hosts").read_text(encoding="utf-8")
    except OSError:
        return []
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]


def reachable(address: str, port: int) -> bool:
    try:
        with socket.create_connection((address, port), timeout=1.0):
            return True
    except OSError:
        return False


def _first_lan_address() -> str | None:
    rows = [a for a in host_addresses() if a["kind"] != "docker"]
    return rows[0]["ip"] if rows else None


def subnet_clashes(subnet: str) -> list[str]:
    """Adapters of this computer whose address sits inside the lab network. A VM on such a network
    would send lab traffic to its own network instead of the tunnel."""
    net = ipaddress.ip_network(subnet, strict=False)
    return [f"{a['ip']} ({a['label']})" for a in host_addresses() if a["kind"] != "docker" and ipaddress.ip_address(a["ip"]) in net]


def connect_info(workspace: Path) -> dict[str, Any] | None:
    """Everything the person needs on their own machine, or None when this lab has no gateway."""
    info = read_info(workspace)
    if info is None:
        return None
    bind = str(info["bind"])
    # An address to put in the commands. "All adapters" cannot be typed, so suggest the first real one.
    address = "127.0.0.1" if bind == "loopback" else (_first_lan_address() if bind == "all" else bind)
    port = int(info["port"])
    has_key = key_path(workspace).exists()
    key_arg = "~/labforge_gateway_key" if has_key else "<path to your private key>"
    ssh_opts = f'-i {key_arg} -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -p {port}'
    target = f"{USER}@{address or '<this-computer-address>'}"
    subnet = str(info["subnet"])
    return {
        "kind": "docker",
        "replaced": info.get("replaced"),
        "callback_port": CALLBACK_PORT,
        "user": USER,
        "address": address,
        "bind": bind,
        "port": port,
        "subnet": subnet,
        "gateway_ip": info.get("gateway_ip"),
        "has_key": has_key,
        "reachable": reachable(bind if bind not in ("loopback", "all") else "127.0.0.1", port),
        "from_a_vm": bind != "loopback",
        "clashes": subnet_clashes(subnet),
        "commands": {
            "key": f"chmod 600 {key_arg}" if has_key else None,
            "test": f'ssh {ssh_opts} {target} "echo connected"',
            "sshuttle": f'sshuttle -r {target}:{port} -e "ssh -i {key_arg} -o StrictHostKeyChecking=no '
                        f'-o UserKnownHostsFile=/dev/null" {subnet}',
            "socks": f"ssh {ssh_opts} -N -D 1080 {target}",
            "receive": f"ssh {ssh_opts} -N -R 0.0.0.0:{CALLBACK_PORT}:127.0.0.1:{CALLBACK_PORT} {target}",
        },
        "hosts": _lab_hosts(workspace),
        "limits": [
            "TCP and DNS go through. Ping (ICMP) and raw SYN scans do not.",
            "Use nmap -sT -Pn, not nmap -sS.",
            "The tunnel stops when you close the terminal. Start it again with the same command.",
            "The gateway's host key changes on every launch, so the commands switch host-key checking off for this lab only.",
        ],
    }



# ------------------------------------------------------------------ VM labs


def _network_name(workspace: Path, net: ipaddress.IPv4Network) -> str | None:
    """What VMware or VirtualBox calls the network, such as ``VMnet2``."""
    plan = vmnet_profile.read_plan_file(workspace)
    for m in plan.mappings if plan else ():
        if m.host_cidr == str(net):
            return m.host_vmnet.replace("vmnet", "VMnet")
    for a in host_addresses():
        if a["kind"] in ("vmware", "virtualbox") and ipaddress.ip_address(a["ip"]) in net:
            found = re.search(r"vmnet\d+|vboxnet\d+|VirtualBox Host-Only.*", a["interface"], re.IGNORECASE)
            return re.sub("(?i)^vmnet", "VMnet", found.group(0)) if found else a["interface"]
    return None


def _free_vm_address(net: ipaddress.IPv4Network, used: set[str]) -> str | None:
    """VMware hands out the upper half of a network itself and keeps the first two addresses."""
    for host in range(127, 2, -1):
        ip = str(net.network_address + host)
        if ip not in used:
            return ip
    return None


# What the lab's own Wi-Fi Kali gets on top of a normal Kali.
_WIFI_TOOLS = (
    "sudo apt update && sudo apt install -y iw rfkill usbutils firmware-mediatek aircrack-ng hcxdumptool hcxtools mdk4 eaphammer hostapd-wpe"
)

CHECKS_FILE = "own-machine/labforge-checks.sh"

# Programs the attacker's checks call, and the Kali package each one comes from.
_CHECK_TOOLS = {
    "aircrack-ng": "aircrack-ng",
    "curl": "curl",
    "dig": "bind9-dnsutils",
    "impacket-GetNPUsers": "impacket-scripts",
    "impacket-GetUserSPNs": "impacket-scripts",
    "iw": "iw",
    "nc": "netcat-traditional",
    "nxc": "netexec",
    "smbclient": "smbclient",
    "ssh-keyscan": "openssh-client",
    "sshpass": "sshpass",
}


def _vm_hosts(topology: LabConfig) -> list[str]:
    nodes = [n for n in topology.nodes if n.type != NodeType.INTERNET]
    domain = any(role.split("@")[0] == "AD-Domain-Services" for n in nodes for role in n.config.roles)
    return [
        f"{n.config.ip}\t" + (f"{n.config.hostname}.labforge.local " if domain and n.config.os.value.startswith("windows") else "") + n.config.hostname
        for n in nodes
    ]


def _names_command(hosts: list[str]) -> str:
    """Put the lab's names in /etc/hosts. Running it again replaces the lines of an earlier lab."""
    lines = " ".join("'" + h.replace("\t", " ") + " # labforge'" for h in hosts)
    return f"sudo sed -i '/# labforge$/d' /etc/hosts && printf '%s\\n' {lines} | sudo tee -a /etc/hosts"


def write_vm_checks(topology: LabConfig, workspace: Path) -> None:
    """Keep the attacker's checks as a script for your own machine."""
    script = own_checks(topology)
    if script is None:
        return
    checks = "\n".join(line for line in script.splitlines() if line.startswith("lf_check"))
    tools = " ".join(f"{t}:{pkg}" for t, pkg in _CHECK_TOOLS.items() if re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", checks))
    body = f"""#!/bin/bash
# The checks of this lab that run from the attacker's side. They only look, they change nothing in the lab.
# Run it on your own machine: sudo bash labforge-checks.sh
need=""
for x in {tools}; do command -v "${{x%%:*}}" >/dev/null 2>&1 || need="$need ${{x#*:}}"; done
if [ -n "$need" ]; then
  echo "The checks need programs that this machine does not have. Install them, then run this again:"
  echo "  sudo apt update && sudo apt install -y$need"
  exit 2
fi
t=$(mktemp)
trap 'rm -f "$t"' EXIT
cat > "$t" <<'LABFORGE_CHECKS'
{script}
LABFORGE_CHECKS
bash "$t" </dev/null | awk -F'\t' '
  $1 == "LFVERIFY" {{ n++; if ($4 == "ok") {{ ok++; print "[ok]   " $3 }} else print "[FAIL] " $3 ": " $7; fflush() }}
  END {{ print ok + 0 " of " n + 0 " checks passed"; exit ok != n }}'
"""
    path = workspace / CHECKS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body.encode())  # bytes: bash trips over Windows line ends


def vm_connect_info(workspace: Path) -> dict[str, Any] | None:
    """How a VM of your own joins a VM lab, or None when the lab's plan cannot be read."""
    try:
        topology = LabConfig.model_validate_json((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    nodes = [n for n in topology.nodes if n.type != NodeType.INTERNET]
    if not nodes:
        return None
    own = own_node(topology)
    attacker = own or next((n for n in nodes if n.type == NodeType.ATTACKER), None)
    # Stand where the lab's own attacker stands.
    here = ipaddress.IPv4Address(str((attacker or nodes[0]).config.ip))
    net = ipaddress.IPv4Network(f"{here}/24", strict=False)
    used = {str(n.config.ip) for n in topology.nodes}
    notes = []
    roles = {r.split("@")[0] for r in attacker.config.roles} if attacker else set()
    wifi = "wifi-pentest-env" in roles
    if own is not None:
        address: str | None = str(here)
        notes.append(f"Your machine has the place and the address of {own.config.hostname}, which was not built.")
        if "lure-web-host" in roles:
            notes.append("Your machine is also the web server for news-reader.example. Put your page on port 80, for example with: sudo python3 -m http.server 80")
        if "domain-ready" in roles:
            notes.append("The Windows machines restart once more after the lab is up. If a login fails at first, wait ten minutes and try again.")
    elif topology.enforce_edges and attacker is not None:
        # The machines only answer the addresses that are drawn, so take the attacker's place.
        address = str(here)
        notes.append(f"The machines of this lab only answer {attacker.config.hostname}. Shut {attacker.config.hostname} down first, and your machine takes its address.")
    else:
        address = _free_vm_address(net, used)
    if address is None:
        return None
    dc = next((n for n in nodes if any(role.split("@")[0] == "AD-Domain-Services" for role in n.config.roles)), None)
    second = _free_vm_address(net, used | {address})
    # Windows does not answer a ping, so ask a Linux machine. Where firewall rules apply, ask what is drawn.
    asked = next((n for n in nodes if not n.config.os.value.startswith("windows") and ipaddress.ip_address(n.config.ip) in net), None)
    target = next((n for n in nodes if n.type == NodeType.DOMAIN_CONTROLLER), nodes[0])
    test = f"nc -zv -w 5 {target.config.ip} 445"
    drawn = next(
        ((n, e.port) for e in topology.edges for n in nodes
         if attacker is not None and e.source == attacker.id and e.target == n.id and e.port and e.rule != "deny"), None)
    if topology.enforce_edges and drawn:
        test = f"nc -zv -w 5 {drawn[0].config.ip} {drawn[1]}"
    elif asked is not None and address != str(asked.config.ip):
        test = f"ping -c 2 {asked.config.ip}"
    hosts = _vm_hosts(topology)
    return {
        "kind": "vm",
        "replaced": own.config.hostname if own is not None else None,
        "wifi": wifi,
        "has_checks": (workspace / CHECKS_FILE).is_file(),
        "network": _network_name(workspace, net),
        "subnet": str(net),
        "address": address,
        "commands": {
            "find": "ip -br link",
            "join": "sudo nmcli con delete labforge 2>/dev/null; sudo nmcli con add type ethernet con-name labforge ifname eth1 "
                    f"ipv4.method manual ipv4.addresses {address}/24 ipv6.method disabled "
                    "&& sudo nmcli con up labforge",
            "test": test,
            "names": _names_command(hosts),
            "wifi_tools": _WIFI_TOOLS if wifi else None,
            "wifi_test": "sudo rfkill unblock all; iw dev" if wifi else None,
            "leave": "sudo nmcli con delete labforge; sudo sed -i '/# labforge$/d' /etc/hosts",
            "windows_find": "Get-NetAdapter",
            "windows_join": f"New-NetIPAddress -InterfaceAlias 'Ethernet1' -IPAddress {address} -PrefixLength 24",
            "windows_domain": f"Set-DnsClientServerAddress -InterfaceAlias 'Ethernet1' -ServerAddresses {dc.config.ip}; "
                              "Add-Computer -DomainName labforge.local -Restart" if dc is not None else None,
        },
        "hosts": hosts,
        "notes": [
            *notes,
            "It is a real place on the network: ping, every kind of scan and connections back to your machine all work.",
            "Keep the first adapter of your machine as it is. That one is for the internet.",
            *([f"For a second machine, use {second}."] if second and not topology.enforce_edges else []),
            "A Kali on another computer can attack the Wi-Fi with its own adapter too, when it is near the access points. "
            "It cannot reach the cable side of the lab directly." if wifi
            else "Only VMs on this computer can join. A separate laptop cannot reach this network.",
        ],
    }

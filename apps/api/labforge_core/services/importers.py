"""Read a Vagrantfile, docker-compose.yml or nmap XML and list the machines in it.

This only reads text. Nothing is run, and nothing is fetched. What cannot be told from the file
is left for the person to choose (the type is "unknown").
"""

from __future__ import annotations

import ipaddress
import re
import xml.etree.ElementTree as ET
from typing import Any

import yaml

MAX_TEXT = 2_000_000

# Words in an image name or install line -> LabForge role ids (only kept if the role exists).
_ROLE_WORDS = {
    "apache": "apache", "httpd": "apache", "nginx": "nginx", "php": "php", "mysql": "mysql", "mariadb": "mysql",
    "postgres": "postgres", "redis": "redis", "samba": "samba", "smb": "samba", "vsftpd": "vsftpd",
    "wazuh": "wazuh", "elastic": "elastic", "active-directory": "active-directory",
}
_DB_WORDS = {"mysql", "mariadb", "postgres", "mssql", "mongo", "redis"}
_PORT_ROLE = {80: "apache", 443: "apache", 3306: "mysql", 5432: "postgres", 445: "samba", 21: "vsftpd", 6379: "redis"}


class ImportError_(ValueError):
    """The text is not something this can read."""


def _known_roles() -> set[str]:
    from labforge_core.services import roles_catalog

    return {r["id"] for r in roles_catalog.list_roles()["roles"]}


def detect(text: str) -> str:
    if "<nmaprun" in text[:4000]:
        return "nmap"
    if re.search(r"Vagrant\.configure", text):
        return "vagrant"
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        data = None
    if isinstance(data, dict) and isinstance(data.get("services"), dict):
        return "compose"
    raise ImportError_("That does not look like a Vagrantfile, a docker-compose.yml or nmap XML.")


def _roles(words: str, known: set[str]) -> list[str]:
    out: list[str] = []
    low = words.lower()
    for w, r in _ROLE_WORDS.items():
        if w in low and r in known and r not in out:
            out.append(r)
    return out


def _os_from_words(words: str) -> str | None:
    w = words.lower()
    for key, os_ in (("kali", "kali_rolling"), ("jammy", "ubuntu_2204"), ("22.04", "ubuntu_2204"), ("noble", "ubuntu_2404"), ("24.04", "ubuntu_2404"),
                     ("bookworm", "debian_12"), ("debian", "debian_12"), ("ubuntu", "ubuntu_2204"), ("2022", "windows_server_2022"),
                     ("2019", "windows_server_2019"), ("windows", "windows_10"), ("centos", "centos_stream_9")):
        if key in w:
            return os_
    return None


def _type(roles: list[str], words: str, ports: set[int] | None = None) -> str:
    ports = ports or set()
    low = words.lower()
    if "active-directory" in roles or {88, 389} <= ports:
        return "domain_controller"
    if "kali" in low:
        return "attacker"
    if set(roles) & _DB_WORDS or ports & {3306, 5432, 1433}:
        return "database"
    if roles or ports & {80, 443, 8080, 22}:
        return "server"
    return "unknown"


def _row(host: str, ip: str | None, os_: str | None, roles: list[str], words: str, ports: set[int] | None = None, **extra: Any) -> dict[str, Any]:
    t = _type(roles, words, ports)
    return {"host": host, "ip": ip, "type": t, "os": os_, "roles": roles, "needs_choice": t == "unknown", **extra}


def parse_compose(text: str) -> list[dict[str, Any]]:
    known = _known_roles()
    data = yaml.safe_load(text)
    out = []
    for name, svc in (data.get("services") or {}).items():
        svc = svc if isinstance(svc, dict) else {}
        words = f"{name} {svc.get('image', '')}"
        ip = None
        nets = svc.get("networks")
        if isinstance(nets, dict):
            for v in nets.values():
                if isinstance(v, dict) and v.get("ipv4_address"):
                    ip = str(v["ipv4_address"])
        ports = {int(str(p).split(":")[-1].split("/")[0]) for p in svc.get("ports", []) if str(p).split(":")[-1].split("/")[0].isdigit()}
        out.append(_row(str(name), ip, _os_from_words(words) or "ubuntu_2204", _roles(words, known), words, ports))
    return out


def parse_vagrant(text: str) -> list[dict[str, Any]]:
    known = _known_roles()
    default_box = re.search(r'config\.vm\.box\s*=\s*["\']([^"\']+)', text)
    # One block per `config.vm.define "name" do |x| ... end`, up to the next define.
    parts = re.split(r'(?=config\.vm\.define\s+["\'])', text)
    out = []
    for part in parts[1:]:
        m = re.match(r'config\.vm\.define\s+["\']([^"\']+)["\']', part)
        if not m:
            continue
        box = re.search(r'\.vm\.box\s*=\s*["\']([^"\']+)', part)
        ip = re.search(r'ip:\s*["\']([\d.]+)["\']', part)
        chosen = box or default_box
        words = f"{m.group(1)} {chosen.group(1) if chosen else ''} {part}"
        out.append(_row(m.group(1), ip.group(1) if ip else None, _os_from_words(words) or "ubuntu_2204", _roles(part, known), words))
    return out


def parse_nmap(text: str) -> list[dict[str, Any]]:
    from labforge_core.services import scan_match

    known = _known_roles()
    root = ET.fromstring(text)  # stdlib: external entities are not resolved
    out = []
    for h in root.findall("host"):
        addr = next((a.get("addr") for a in h.findall("address") if a.get("addrtype") == "ipv4"), None)
        name = next((n.get("name") for n in h.findall("hostnames/hostname") if n.get("name")), None)
        ports: set[int] = set()
        words = ""
        services: list[dict[str, Any]] = []
        for p in h.findall("ports/port"):
            st = p.find("state")
            if st is None or st.get("state") != "open" or not (p.get("portid") or "").isdigit():
                continue
            port = int(p.get("portid", "0"))
            ports.add(port)
            svc = p.find("service")
            if svc is not None:
                words += f" {svc.get('name', '')} {svc.get('product', '')}"
                services.append({
                    "port": port, "name": svc.get("name", ""), "product": svc.get("product", ""),
                    "version": svc.get("version", ""), "cpes": [c.text or "" for c in svc.findall("cpe")],
                })
            else:
                services.append({"port": port})
        if not ports:
            continue
        match = scan_match.match_host(services)
        osm = h.find("os/osmatch")
        os_ = _os_from_words(osm.get("name", "") if osm is not None else "")
        roles = [r for r in dict.fromkeys(_PORT_ROLE[p] for p in sorted(ports) if p in _PORT_ROLE) if r in known] or _roles(words, known)
        first = match["packs"][0]["id"] if match["packs"] else None
        out.append(_row(name or addr or "host", addr, os_ or ("windows_10" if 445 in ports and 22 not in ports else "ubuntu_2204"), roles, words, ports,
                        open_ports=sorted(ports), suggested_pack=first, packs=match["packs"],
                        scan_status=match["status"], services=match["services"]))
    return out


def parse(text: str) -> dict[str, Any]:
    if len(text) > MAX_TEXT:
        raise ImportError_("That file is too large to read.")
    kind = detect(text)
    try:
        machines = {"compose": parse_compose, "vagrant": parse_vagrant, "nmap": parse_nmap}[kind](text)
    except (ET.ParseError, yaml.YAMLError) as exc:
        raise ImportError_(f"That {kind} file could not be read: {str(exc).splitlines()[0]}") from exc
    for m in machines:
        if m["ip"]:
            try:
                ipaddress.IPv4Address(m["ip"])
            except ValueError:
                m["ip"] = None
    return {"kind": kind, "machines": machines}

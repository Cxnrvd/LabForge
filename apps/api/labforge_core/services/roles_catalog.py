"""The roles catalog: every built-in and folder role with a category, supported systems and where it is used."""

from __future__ import annotations

from typing import Any

from labforge_core.provisioners import role_installers
from labforge_core.services import docker_roles, role_fidelity, role_files
from labforge_core.services.template_loader import list_templates

_CATEGORY_IDS = {
    "SIEM": "wazuh wazuh-manager wazuh-dashboard wazuh-indexer wazuh-certgen wazuh-secadmin elastic kibana splunk splunk-enterprise grafana prometheus winlogbeat log-replay",
    "EDR": "suricata snort zeek audit-rules pam-watch sysmon powershell-transcripts malware-analysis-tools malware-analysis fakenet wireshark analyst-workstation",
    "Web": "apache nginx lure-web-host lure-site-name log4shell-target captive-portal wordpress-site",
    "Database": "mysql postgresql mongodb redis open-redis open-redis-sessions",
    "Attack": "kali-attack-tooling metasploit bloodhound crackmapexec impacket nmap password-cracking wifi-pentest-env burpsuite ssh-victim planted-box",
    "OT": "openplc modbus-tcp modbus-master rapidscada mqtt siemens-simatic schneider-modicon rockwell-allenbradley mediamtx rtsp-server motion hikvision dahua openplc-boiler openplc-conveyor openplc-substation fuxa-hmi fuxa-substations test-camera eng-workstation",
    "Identity": "AD-Domain-Services lab-user domain-joined weak-ad-accounts help-desk-accounts office-staff office-day harbour-staff harbour-pc help-desk-tickets affiliate-accounts project-share telecom-accounts customer-portal mssql-express certificate-authority company-mail bank-mail office-users office-logins monitored-host public-dns domain-ready telecom-ready ad-cert-tools pivot-tools keycloak vault freeradius samba office rdp",
    "Network": "pfsense opnsense pfsense-emulator frr wan-router zone-firewall branch-workstation branch-fileserver iptables openwrt hostapd hostapd-second wifi-client DNS external network-monitor",
    "AI": "ollama openai anthropic huggingface langchain pytorch vllm ai-jailbreak-detector local-llm rag-chatbot qdrant",
}
_CATEGORY = {rid: cat for cat, ids in _CATEGORY_IDS.items() for rid in ids.split()}


def _used_in() -> dict[str, list[str]]:
    used: dict[str, list[str]] = {}
    for t in list_templates():
        for n in t.nodes:
            for raw in n.config.roles:
                used.setdefault(docker_roles.parse_role(raw)[0], [])
                if t.name not in used[docker_roles.parse_role(raw)[0]]:
                    used[docker_roles.parse_role(raw)[0]].append(t.name)
    return used


def list_roles() -> dict[str, Any]:
    folder_roles, problems = role_files.scan()
    folder_ids = {r["id"] for r in folder_roles}
    used = _used_in()
    ids = set(role_installers.LINUX_INSTALLERS) | set(role_installers.WINDOWS_INSTALLERS) | set(docker_roles.DOCKER_ROLES) | folder_ids
    by_id = {r["id"]: r for r in folder_roles}
    out = []
    for rid in sorted(ids, key=str.lower):
        systems = [s for s, has in (("linux", rid in role_installers.LINUX_INSTALLERS), ("windows", rid in role_installers.WINDOWS_INSTALLERS), ("docker", rid in docker_roles.DOCKER_ROLES)) if has]
        linux = role_installers.LINUX_INSTALLERS.get(rid)
        windows = role_installers.WINDOWS_INSTALLERS.get(rid)
        snippet = linux or windows
        # Fidelity is per platform: a role can be a real install on Windows and
        # only a marker on Linux (AD-Domain-Services). Classify each platform from its
        # own script.
        fidelity_by_system = {}
        if "linux" in systems:
            fidelity_by_system["linux"] = role_fidelity.fidelity_of(rid, linux.script if linux else None, platform="linux")
        if "windows" in systems:
            fidelity_by_system["windows"] = role_fidelity.fidelity_of(rid, windows.script if windows else None, platform="windows")
        if "docker" in systems:
            fidelity_by_system["docker"] = role_fidelity.fidelity_of(rid, None, platform="docker")
        custom = by_id.get(rid)
        out.append({
            "id": rid,
            "name": custom["name"] if custom else rid,
            "category": custom["category"] if custom else _CATEGORY.get(rid, "Other"),
            "systems": systems,
            "source": "Folder" if custom else "Built-in",
            "description": (custom["description"] if custom else (snippet.description if snippet else "")),
            "templates": len(used.get(rid, [])),
            "fidelity": role_fidelity.headline_fidelity(fidelity_by_system),
            "fidelity_by_system": fidelity_by_system,
        })
    return {"roles": out, "categories": role_files.CATEGORIES, "problems": problems, "folder": str(role_files.roles_dirs()[0])}


def detail(rid: str) -> dict[str, Any] | None:
    cat = {r["id"]: r for r in list_roles()["roles"]}.get(rid)
    if cat is None:
        return None
    files: list[dict[str, str]] = []
    params: list[str] = []
    folder = next((r for r in role_files.scan()[0] if r["id"] == rid), None)
    if folder:
        params = folder["parameters"]
        files.append({"name": "role.yaml", "content": (role_files.Path(folder["path"]) / "role.yaml").read_text(encoding="utf-8")})
    for label, table in (("install.sh", role_installers.LINUX_INSTALLERS), ("install.ps1", role_installers.WINDOWS_INSTALLERS)):
        if rid in table:
            files.append({"name": label, "content": table[rid].script})
    d = docker_roles.DOCKER_ROLES.get(rid)
    if d is not None:
        params = params or sorted(d.environment)
        lines = [f"image: {d.image or ('build:' + str(d.build_dir))}"]
        if d.ports:
            lines.append("ports: " + ", ".join(str(p) for p in d.ports))
        if d.command:
            lines.append("command: " + " ".join(d.command))
        if d.depends_on:
            lines.append("needs: " + ", ".join(d.depends_on))
        files.append({"name": "container", "content": "\n".join(lines) + "\n"})
    return {**cat, "parameters": params, "files": files, "used_in": _used_in().get(rid, []), "path": folder["path"] if folder else None}

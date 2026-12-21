"""Facts about a built lab that the Labs list, lab detail, template diff and lab sheet show.

Everything here is read from the lab's own workspace (its frozen ``topology.json`` and files) and
from the bundled templates. Nothing is invented: a lab with no matching template has no template
line, a lab with no Windows machine has no expiry.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import threading
import time
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from labforge_schema import LabConfig, TopologyNode

from labforge_core.services import evidence_store, journal
from labforge_core.services.template_loader import TemplateNotFound, get_template
from labforge_core.services.workspace import config_dir

# Windows guests are evaluation builds. Microsoft's evaluation licence runs 90 days from first start;
# a lab's first start is when it was created, so that is the date the countdown uses.
WINDOWS_EVAL_DAYS = 90
EXPIRY_WARN_DAYS = 30
IDLE_SHOW_MINUTES = 15
KEEP_FILE = ".keep-running"
BUNDLE_MAGIC = b"LFBUNDLE1"
BUNDLE_MAX_BYTES = 256 * 1024 * 1024


def load_topology(workspace: Path | None) -> LabConfig | None:
    if workspace is None:
        return None
    try:
        return LabConfig.model_validate_json((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _is_windows(node: TopologyNode) -> bool:
    return node.config.os.value.startswith("windows")


# ----------------------------------------------------------------------------- template


def _version_key(text: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text)) or (0,)


def template_info(topology: LabConfig | None) -> dict[str, Any] | None:
    """The bundled template this lab was built from, and the newest version of it."""
    if topology is None:
        return None
    try:
        latest = get_template(topology.id)
    except (TemplateNotFound, ValueError, OSError):
        return None
    return {
        "id": topology.id,
        "name": latest.name,
        "version": topology.version,
        "latest_version": latest.version,
        "update_available": _version_key(latest.version) > _version_key(topology.version),
    }


def _describe_node_changes(old: TopologyNode, new: TopologyNode) -> list[str]:
    host = new.config.hostname
    out: list[str] = []
    a, b = old.config, new.config
    for label, x, y in (("role", a.roles, b.roles), ("CVE", a.cves, b.cves)):
        for item in [i for i in y if i not in x]:
            out.append(f"{host}: {label} {item} added")
        for item in [i for i in x if i not in y]:
            out.append(f"{host}: {label} {item} removed")
    old_packs, new_packs = {p.id: p for p in a.packs}, {p.id: p for p in b.packs}
    for pid in new_packs:
        if pid not in old_packs:
            out.append(f"{host}: pack {pid} added")
        elif new_packs[pid].model_dump() != old_packs[pid].model_dump():
            out.append(f"{host}: pack {pid} settings changed")
    for pid in old_packs:
        if pid not in new_packs:
            out.append(f"{host}: pack {pid} removed")
    for label, x, y in (
        ("system", a.os.value, b.os.value),
        ("address", a.ip, b.ip),
        ("memory", f"{a.memory_mb} MB", f"{b.memory_mb} MB"),
        ("CPUs", str(a.cpus), str(b.cpus)),
        ("image", a.compose_image or "default", b.compose_image or "default"),
    ):
        if x != y:
            out.append(f"{host}: {label} {x} → {y}")
    if old.label != new.label:
        out.append(f"{host}: renamed {old.label} → {new.label}")
    return out


def template_diff(workspace: Path, topology: LabConfig) -> dict[str, Any]:
    """Machines and settings that differ between the lab's frozen topology and the template today."""
    info = template_info(topology)
    if info is None:
        raise LookupError("This lab was not built from a bundled template")
    current = get_template(topology.id)
    old = {n.config.hostname: n for n in topology.nodes}
    new = {n.config.hostname: n for n in current.nodes}
    changes: list[dict[str, str]] = []
    machines: dict[str, str] = {}
    for host, node in new.items():
        if host not in old:
            changes.append({"machine": host, "type": "added", "text": f"{host}: new machine, {node.label}"})
            machines[host] = "added"
            continue
        lines = _describe_node_changes(old[host], node)
        if lines:
            machines[host] = "changed"
            changes.extend({"machine": host, "type": "changed", "text": line} for line in lines)
    for host in old:
        if host not in new:
            changes.append({"machine": host, "type": "removed", "text": f"{host}: removed from the template"})
            machines[host] = "removed"
    if current.network_cidr != topology.network_cidr:
        changes.append({"machine": "", "type": "changed", "text": f"network: {topology.network_cidr} → {current.network_cidr}"})

    def tile(n: TopologyNode, state: str | None) -> dict[str, Any]:
        return {"hostname": n.config.hostname, "ip": n.config.ip, "label": n.label, "os": n.config.os.value, "state": state}

    return {
        "template": info,
        "lab_name": topology.name,
        "old_machines": [tile(n, "removed" if machines.get(h) == "removed" else None) for h, n in old.items()],
        "new_machines": [tile(n, machines.get(h)) for h, n in new.items()],
        "changes": changes,
    }


# ----------------------------------------------------------------------------- expiry


def eval_expiry(topology: LabConfig | None, created_at: datetime, now: datetime | None = None) -> dict[str, Any] | None:
    if topology is None:
        return None
    windows = [n for n in topology.nodes if _is_windows(n)]
    if not windows:
        return None
    now = now or datetime.now(UTC)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    expires = created_at + timedelta(days=WINDOWS_EVAL_DAYS)
    days = math.ceil((expires - now).total_seconds() / 86400)
    return {
        "expires_at": expires.isoformat(),
        "days_left": max(days, 0),
        "expired": days <= 0,
        "show": days <= EXPIRY_WARN_DAYS,
        "machines": [{"hostname": n.config.hostname, "os": n.config.os.value} for n in windows],
    }


# ----------------------------------------------------------------------------- idle


class _Activity:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.connections: dict[int, int] = {}
        self.last: dict[int, float] = {}

    def opened(self, lab_id: int) -> None:
        with self.lock:
            self.connections[lab_id] = self.connections.get(lab_id, 0) + 1
            self.last[lab_id] = time.time()

    def closed(self, lab_id: int) -> None:
        with self.lock:
            self.connections[lab_id] = max(self.connections.get(lab_id, 1) - 1, 0)
            self.last[lab_id] = time.time()

    def touch(self, lab_id: int) -> None:
        with self.lock:
            self.last[lab_id] = time.time()

    def state(self, lab_id: int, fallback: float) -> tuple[int, float]:
        with self.lock:
            return self.connections.get(lab_id, 0), self.last.setdefault(lab_id, fallback)


activity = _Activity()


def _policy_file() -> Path:
    return config_dir() / "idle-policy.json"


def idle_policy() -> dict[str, Any]:
    try:
        data = json.loads(_policy_file().read_text(encoding="utf-8"))
        minutes = data.get("pause_after_minutes")
        return {"pause_after_minutes": int(minutes) if isinstance(minutes, int) and minutes >= 1 else None}
    except (OSError, ValueError, AttributeError):
        return {"pause_after_minutes": None}


def set_idle_policy(minutes: int | None) -> dict[str, Any]:
    path = _policy_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pause_after_minutes": minutes}), encoding="utf-8")
    return idle_policy()


def keep_running(workspace: Path | None) -> bool:
    return bool(workspace and (workspace / KEEP_FILE).exists())


def set_keep_running(workspace: Path, on: bool) -> None:
    flag = workspace / KEEP_FILE
    if on:
        flag.write_text("", encoding="utf-8")
    else:
        flag.unlink(missing_ok=True)


def minutes_until_pause(lab_id: int, status: str, workspace: Path | None, updated_at: datetime, now: float | None = None) -> int | None:
    """Whole minutes before an idle lab is paused, or None when no limit applies right now."""
    limit = idle_policy()["pause_after_minutes"]
    if limit is None or status != "running" or keep_running(workspace):
        return None
    now = now if now is not None else time.time()
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=UTC)
    connections, last = activity.state(lab_id, max(updated_at.timestamp(), 0.0))
    if connections > 0:
        return None
    return max(math.ceil((last + limit * 60 - now) / 60), 0)


def idle_loop(stop: threading.Event, pause: Any, interval: float = 30.0) -> None:
    """Pause labs that have been idle past the limit. ``pause(lab_id)`` does the pausing."""
    from sqlmodel import Session, select

    from labforge_core.models import Lab, get_engine

    while not stop.wait(interval):
        try:
            with Session(get_engine()) as session:
                for lab in session.exec(select(Lab).where(Lab.status == "running")).all():
                    ws = Path(lab.workspace_path) if lab.workspace_path else None
                    left = minutes_until_pause(lab.id or 0, lab.status, ws, lab.updated_at)
                    if left is not None and left <= 0:
                        pause(lab.id or 0)
        except Exception:
            continue


def insight(lab: Any) -> dict[str, Any]:
    ws = Path(lab.workspace_path) if lab.workspace_path else None
    topo = load_topology(ws)
    return {
        "id": lab.id,
        "machines": len(topo.nodes) if topo else None,
        "network_cidr": topo.network_cidr if topo else None,
        "template": template_info(topo),
        "eval_expiry": eval_expiry(topo, lab.created_at),
        "keep_running": keep_running(ws),
        "pauses_in_minutes": (
            m if (m := minutes_until_pause(lab.id or 0, lab.status, ws, lab.updated_at)) is not None and m <= IDLE_SHOW_MINUTES else None
        ),
    }


# ----------------------------------------------------------------------------- lab sheet


def _scenario_for(workspace: Path) -> dict[str, str] | None:
    from labforge_core.scenarios import runner
    from labforge_core.scenarios.compile import get_scenarios

    state = runner.read_state(workspace) or runner.read_key(workspace)
    sid = (state or {}).get("scenario_id")
    if not sid:
        return None
    try:
        spec = get_scenarios().get(str(sid))
    except Exception:
        return {"id": str(sid), "title": str((state or {}).get("title", sid)), "briefing": ""}
    return {"id": spec.id, "title": spec.title, "briefing": spec.briefing}


def sheet_data(lab: Any, hide_passwords: bool) -> dict[str, Any]:
    from labforge_core.services.compose_generator import endpoints_from_workspace

    ws = Path(lab.workspace_path) if lab.workspace_path else None
    topo = load_topology(ws)
    if topo is None or ws is None:
        raise LookupError("This lab has no saved topology to print")
    by_id = {n.id: n.config.hostname for n in topo.nodes}
    connections = []
    for e in topo.edges:
        if e.source in by_id and e.target in by_id:
            connections.append({"from": by_id[e.source], "to": by_id[e.target], "port": e.port, "protocol": e.protocol.value})
    try:
        urls = [
            {"label": f"{x.get('label', '')} ({x.get('host', '')})", "url": str(x.get("url") or x.get("address", ""))}
            for x in endpoints_from_workspace(ws)
            if x.get("url") or x.get("address")
        ]
    except Exception:
        urls = []
    return {
        "name": lab.name,
        "description": topo.description,
        "network_cidr": topo.network_cidr,
        "date": datetime.now(UTC).date().isoformat(),
        "hide_passwords": hide_passwords,
        "machines": [
            {
                "hostname": n.config.hostname,
                "ip": n.config.ip,
                "os": n.config.os.value,
                "role": n.label,
                "username": n.config.credentials.username,
                "password": None if hide_passwords else n.config.credentials.password,
            }
            for n in topo.nodes
        ],
        "connections": connections,
        "service_urls": urls,
        "scenario": _scenario_for(ws),
    }


# ----------------------------------------------------------------------------- bundles


def _kdf(password: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    return Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(password.encode("utf-8"))


def encrypt(data: bytes, password: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, nonce = os.urandom(16), os.urandom(12)
    return b"LFENC1" + salt + nonce + AESGCM(_kdf(password, salt)).encrypt(nonce, data, BUNDLE_MAGIC)


def decrypt(blob: bytes, password: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, nonce, body = blob[6:22], blob[22:34], blob[34:]
    try:
        return AESGCM(_kdf(password, salt)).decrypt(nonce, body, BUNDLE_MAGIC)
    except InvalidTag as exc:
        raise ValueError("That password does not open this bundle") from exc


def _scenario_yaml(workspace: Path) -> tuple[str, str] | None:
    from labforge_core.scenarios.compile import LIBRARY_DIR, user_scenarios_dir

    scen = _scenario_for(workspace)
    if not scen:
        return None
    for root in (user_scenarios_dir(), LIBRARY_DIR):
        path = root / f"{scen['id']}.yaml"
        if path.is_file():
            return scen["id"], path.read_text(encoding="utf-8")
    return None


def export_options(lab: Any) -> dict[str, Any]:
    ws = Path(lab.workspace_path) if lab.workspace_path else None
    scenarios = 1 if ws and _scenario_yaml(ws) else 0
    return {"name": lab.name, "scenarios": scenarios, "images": None, "snapshots": None}


def build_bundle(lab: Any, *, scenarios: bool, password: str | None) -> bytes:
    ws = Path(lab.workspace_path) if lab.workspace_path else None
    topo = load_topology(ws)
    if topo is None or ws is None:
        raise LookupError("This lab has no saved topology to export")
    buf = io.BytesIO()
    included = ["topology"]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("topology.json", topo.model_dump_json(indent=2))
        for extra in ("guide.json",):
            if (ws / extra).is_file():
                z.write(ws / extra, extra)
                included.append(extra.removesuffix(".json"))
        if scenarios and (sc := _scenario_yaml(ws)):
            z.writestr(f"scenarios/{sc[0]}.yaml", sc[1])
            included.append("scenarios")
        z.writestr(
            "manifest.json",
            json.dumps(
                {"format": 1, "name": lab.name, "created": datetime.now(UTC).isoformat(), "includes": included,
                 "encrypted": bool(password)},
                indent=2,
            ),
        )
    data = buf.getvalue()
    return encrypt(data, password) if password else data


def read_bundle(blob: bytes, password: str | None) -> tuple[LabConfig, dict[str, str]]:
    """The topology and any scenario files inside a bundle. Raises ValueError with a plain message."""
    if len(blob) > BUNDLE_MAX_BYTES:
        raise ValueError("That file is too large to be a lab bundle")
    if blob.startswith(b"LFENC1"):
        if not password:
            raise ValueError("This bundle is encrypted. Enter its password")
        blob = decrypt(blob, password)
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = set(z.namelist())
            if "topology.json" not in names or "manifest.json" not in names:
                raise ValueError("That file is not a LabForge lab bundle")
            if sum(i.file_size for i in z.infolist()) > BUNDLE_MAX_BYTES:
                raise ValueError("That bundle expands to too much data")
            topo = LabConfig.model_validate_json(z.read("topology.json"))
            scen: dict[str, str] = {}
            for name in names:
                m = re.fullmatch(r"scenarios/([a-z0-9][a-z0-9_-]{0,63})\.yaml", name)
                if m:
                    scen[m.group(1)] = z.read(name).decode("utf-8")
    except zipfile.BadZipFile as exc:
        raise ValueError("That file is not a LabForge lab bundle") from exc
    for sid, text in scen.items():
        try:
            yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ValueError(f"Scenario {sid} in the bundle is not valid") from exc
    return topo, scen


# ----------------------------------------------------------------------------- evidence pack

PACK_KINDS = {
    "triage": "Triage collections",
    "processes": "Process lists",
    "capture": "Packet captures",
    "recording": "Terminal recordings",
}


def evidence_options(lab: Any) -> list[dict[str, Any]]:
    ws = Path(lab.workspace_path) if lab.workspace_path else None
    items = evidence_store.list_items(ws) if ws else []
    out = []
    for kind, label in PACK_KINDS.items():
        rows = [r for r in items if r["kind"] == kind]
        out.append({"id": kind, "label": label, "count": len(rows), "size": sum(int(r["size"]) for r in rows)})
    entries = journal.list_entries(ws) if ws else []
    out.append({"id": "journal", "label": "Journal", "count": len(entries), "size": len(journal.to_markdown(ws, lab.name).encode()) if ws and entries else 0})
    scen = _scenario_for(ws) if ws else None
    out.append({"id": "debrief", "label": "Scenario debrief", "count": 1 if scen else 0, "size": 0})
    out.append({"id": "readme", "label": "Lab README", "count": 1, "size": 0})
    return out


def build_evidence_pack(lab: Any, include: list[str], hash_files: bool) -> bytes:
    import hashlib

    ws = Path(lab.workspace_path) if lab.workspace_path else None
    if ws is None:
        raise LookupError("This lab has no workspace")
    files: dict[str, bytes] = {}
    for row in evidence_store.list_items(ws):
        if row["kind"] in include and row["kind"] in PACK_KINDS:
            try:
                _, data = evidence_store.read(ws, row["id"])
            except Exception:
                continue
            files[f"{row['kind']}/{row['host']}-{row['file']}"] = data
    if "journal" in include and journal.list_entries(ws):
        files["journal.md"] = journal.to_markdown(ws, lab.name).encode("utf-8")
    if "debrief" in include:
        from labforge_core.scenarios import runner

        deb = runner.debrief(ws)
        if deb:
            files["scenario-debrief.json"] = json.dumps(deb, indent=2, default=str).encode("utf-8")
    if "readme" in include:
        files["README.txt"] = (
            f"Evidence pack for {lab.name}\nCreated {datetime.now(UTC).isoformat()}\n"
            "Each folder holds what was collected from the machines of this lab.\n"
        ).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
        if hash_files:
            z.writestr("manifest.sha256", "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in sorted(files.items())))
    return buf.getvalue()

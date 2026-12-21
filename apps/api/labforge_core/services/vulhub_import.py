"""Turn a local Vulhub checkout into LabForge packs.

Reads a folder you already have on this computer. Nothing is downloaded. Only environments that
are one ready-made image are imported automatically; the rest are listed with the reason.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from labforge_core.packs.model import PackSpec

CVE_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE)
_HTTP_PORTS = {80, 8000, 8080, 8081, 8088, 8161, 8983, 9200, 3000, 5000, 7001}
MAX_ENTRIES = 2000


class VulhubError(ValueError):
    """The folder cannot be read as a Vulhub checkout."""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", text.lower()).strip("-")[:48]


def _port(entry: Any) -> int | None:
    s = str(entry).split("/")[0]
    s = s.split(":")[-1]
    return int(s) if s.isdigit() else None


def _read_compose(path: Path) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def _readme(folder: Path) -> str:
    for name in ("README.md", "README.zh-cn.md"):
        f = folder / name
        if f.is_file():
            return f.read_text(encoding="utf-8", errors="replace")[:20_000]
    return ""


def _description(readme: str) -> str:
    for line in readme.splitlines():
        s = line.strip()
        if s and not s.startswith(("#", "!", "[", "```", "|", "<")):
            return s[:400]
    return ""


def _assess(compose: dict[str, Any] | None) -> tuple[str, str, dict[str, Any] | None]:
    """(status, reason, the one service when it is a single image)."""
    if compose is None or not isinstance(compose.get("services"), dict) or not compose["services"]:
        return "unsupported", "Not a readable compose file", None
    services: dict[str, Any] = compose["services"]
    for svc in services.values():
        img = str((svc or {}).get("image", "")).lower()
        if "windows" in img:
            return "unsupported", "Needs a Windows base image", None
    if any("build" in (svc or {}) for svc in services.values()):
        return "review", "Uses build: in compose file", None
    if len(services) > 1:
        return "review", f"Has {len(services)} services; a pack is one machine", None
    svc = next(iter(services.values())) or {}
    if svc.get("privileged") or svc.get("network_mode") == "host" or svc.get("cap_add"):
        return "review", "Needs extra privileges", None
    if not svc.get("image"):
        return "unsupported", "No image to run", None
    if not [p for p in (svc.get("ports") or []) if _port(p)]:
        return "review", "No exposed ports", None
    return "ready", "", svc


def scan(root: Path) -> dict[str, Any]:
    if not root.is_dir():
        raise VulhubError("That folder does not exist.")
    entries: list[dict[str, Any]] = []
    for compose_path in sorted(root.glob("*/*/docker-compose.yml")):
        if len(entries) >= MAX_ENTRIES:
            break
        folder = compose_path.parent
        product_dir, name = folder.parent.name, folder.name
        compose = _read_compose(compose_path)
        state, reason, svc = _assess(compose)
        readme = _readme(folder)
        cves = sorted({c.upper() for c in CVE_RE.findall(name)} or {c.upper() for c in CVE_RE.findall(readme[:4000])})
        entries.append({
            "path": f"{product_dir}/{name}",
            "product": product_dir.replace("-", " ").replace("_", " ").title(),
            "cves": cves,
            "fidelity": "real",
            "status": state,
            "reason": reason,
            "ports": sorted({p for p in (_port(x) for x in ((svc or {}).get("ports") or [])) if p}),
        })
    if not entries:
        raise VulhubError("No Vulhub environments were found. Choose the folder that holds the product folders (apache, log4j and so on).")
    counts = {s: sum(1 for e in entries if e["status"] == s) for s in ("ready", "review", "unsupported")}
    return {"entries": entries, "counts": counts}


def build_spec(root: Path, rel: str) -> PackSpec:
    """The pack for one ready environment. Raises VulhubError if it is not importable."""
    folder = (root / rel).resolve()
    if root.resolve() not in folder.parents or not (folder / "docker-compose.yml").is_file():
        raise VulhubError(f"{rel} is not an environment in that folder.")
    state, reason, svc = _assess(_read_compose(folder / "docker-compose.yml"))
    if state != "ready" or svc is None:
        raise VulhubError(f"{rel} is not ready to import: {reason}.")
    readme = _readme(folder)
    cves = sorted({c.upper() for c in CVE_RE.findall(folder.name)} or {c.upper() for c in CVE_RE.findall(readme[:4000])})
    ports = [p for p in (_port(x) for x in svc["ports"]) if p]
    env = svc.get("environment") or {}
    if isinstance(env, list):
        env = dict(str(e).split("=", 1) for e in env if "=" in str(e))
    product = folder.parent.name.replace("-", " ").replace("_", " ").title()
    return PackSpec.model_validate({
        "id": _slug(f"vulhub-{folder.parent.name}-{folder.name}"),
        "kind": "cve" if cves else "product",
        "title": f"{product}: {folder.name}",
        "description": _description(readme),
        "cves": cves,
        "fidelity": "real",
        "exposes": [{"port": p, "proto": "http" if p in _HTTP_PORTS else "tcp", "label": product} for p in ports],
        "platforms": {"docker": {"image": str(svc["image"]), "ports": ports, "environment": {str(k): str(v) for k, v in env.items()}}},
        "verify": [{"type": "tcp", "name": f"Listening on {ports[0]}", "port": ports[0]}],
        "notes": f"Imported from Vulhub ({rel}). Review it and add checks that show the flaw before relying on it.",
        "tags": ["vulhub", "imported"],
    })


def import_selected(root: Path, rels: list[str], dest: Path) -> dict[str, Any]:
    """Write one pack folder per selected environment. Existing packs are left alone."""
    dest.mkdir(parents=True, exist_ok=True)
    imported: list[str] = []
    skipped: list[dict[str, str]] = []
    for rel in rels:
        try:
            spec = build_spec(root, rel)
        except VulhubError as exc:
            skipped.append({"path": rel, "reason": str(exc)})
            continue
        folder = dest / spec.id
        if folder.exists():
            skipped.append({"path": rel, "reason": "A pack with that id is already imported."})
            continue
        folder.mkdir()
        (folder / "pack.yaml").write_text(
            yaml.safe_dump(spec.model_dump(mode="json", exclude_defaults=True), sort_keys=False, allow_unicode=True), encoding="utf-8"
        )
        imported.append(spec.id)
    return {"imported": imported, "skipped": skipped}

"""Roles kept as folders: ``<id>/role.yaml`` plus ``install.sh`` (Linux) or ``install.ps1`` (Windows).

A folder under a roles directory becomes an installable role. It is added to the same tables the
built-in roles use, so a lab can name it like any other role. Nothing in a role folder is run
until a lab that uses the role is built.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from labforge_core.provisioners import role_installers
from labforge_core.settings import get_settings

ROLE_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,40}$")
CATEGORIES = ["SIEM", "EDR", "Web", "Database", "Attack", "OT", "Identity", "Network", "AI", "Other"]
MAX_SCRIPT_BYTES = 200_000
_LOADED: set[tuple[str, str]] = set()


class RoleFileError(ValueError):
    pass


def roles_dirs() -> list[Path]:
    s = get_settings()
    return list(s.role_dirs) or [s.workspace_root.parent / "roles"]


def _script_name(os_family: str) -> str:
    return "install.ps1" if os_family == "windows" else "install.sh"


def read_role(folder: Path) -> dict[str, Any]:
    """The role in one folder, or RoleFileError saying what is wrong with it."""
    try:
        meta = yaml.safe_load((folder / "role.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise RoleFileError(f"{folder.name}: role.yaml cannot be read") from exc
    if not isinstance(meta, dict):
        raise RoleFileError(f"{folder.name}: role.yaml must be a mapping")
    rid, os_family = str(meta.get("id", folder.name)), str(meta.get("os", "linux"))
    if not ROLE_ID_RE.match(rid):
        raise RoleFileError(f"{folder.name}: the id must be lower-case letters, digits and dashes")
    if os_family not in ("linux", "windows"):
        raise RoleFileError(f"{rid}: os must be linux or windows")
    category = str(meta.get("category", "Other"))
    if category not in CATEGORIES:
        raise RoleFileError(f"{rid}: category must be one of {', '.join(CATEGORIES)}")
    script_path = folder / _script_name(os_family)
    try:
        if script_path.stat().st_size > MAX_SCRIPT_BYTES:
            raise RoleFileError(f"{rid}: {script_path.name} is too large")
        script = script_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RoleFileError(f"{rid}: {script_path.name} is missing") from exc
    return {"id": rid, "name": str(meta.get("name", rid)), "category": category, "os": os_family,
            "description": str(meta.get("description", "")), "script": script, "path": str(folder),
            "parameters": [str(p) for p in meta.get("parameters", []) if isinstance(p, (str, int))]}


def scan() -> tuple[list[dict[str, Any]], list[str]]:
    """Every readable role folder, and a sentence for each one that is not."""
    roles: list[dict[str, Any]] = []
    problems: list[str] = []
    seen: set[str] = set()
    for base in roles_dirs():
        if not base.is_dir():
            continue
        for folder in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")):
            try:
                role = read_role(folder)
            except RoleFileError as exc:
                problems.append(str(exc))
                continue
            if role["id"] in seen:
                problems.append(f"{role['id']}: listed twice, the first one is used")
                continue
            seen.add(role["id"])
            roles.append(role)
    return roles, problems


def register_all() -> list[dict[str, Any]]:
    """Make every folder role installable. A built-in role with the same id is left alone."""
    roles, _ = scan()
    for r in roles:
        table = role_installers.WINDOWS_INSTALLERS if r["os"] == "windows" else role_installers.LINUX_INSTALLERS
        if r["id"] in table and (r["id"], r["os"]) not in _LOADED:
            continue
        table[r["id"]] = role_installers.RoleSnippet(role_id=r["id"], description=r["description"], script=r["script"], platform=r["os"])
        _LOADED.add((r["id"], r["os"]))
    return roles


def scaffold(name: str, category: str, os_family: str) -> Path:
    """Create a new role folder with a starter role.yaml and install script, and return its path."""
    rid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not ROLE_ID_RE.match(rid):
        raise RoleFileError("Give the role a name of at least two letters or digits")
    if category not in CATEGORIES:
        raise RoleFileError(f"Category must be one of {', '.join(CATEGORIES)}")
    if os_family not in ("linux", "windows"):
        raise RoleFileError("Operating system must be linux or windows")
    if rid in role_installers.LINUX_INSTALLERS or rid in role_installers.WINDOWS_INSTALLERS:
        raise RoleFileError(f"A role called {rid} already exists")
    folder = roles_dirs()[0] / rid
    if folder.exists():
        raise RoleFileError(f"The folder {folder} already exists")
    folder.mkdir(parents=True)
    meta = {"id": rid, "name": name.strip(), "category": category, "os": os_family, "description": "", "parameters": []}
    (folder / "role.yaml").write_text(yaml.safe_dump(meta, sort_keys=False), encoding="utf-8")
    if os_family == "windows":
        (folder / "install.ps1").write_text("# Runs once as Administrator when the machine is built.\n$ErrorActionPreference = 'Stop'\n", encoding="utf-8")
    else:
        (folder / "install.sh").write_text("#!/bin/bash\n# Runs once as root when the machine is built.\nset -euo pipefail\nexport DEBIAN_FRONTEND=noninteractive\n", encoding="utf-8")
    register_all()
    return folder

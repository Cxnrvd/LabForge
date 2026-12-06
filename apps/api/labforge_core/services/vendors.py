"""Vendor catalog: the products the canvas can attach to a node as a role.

The static list (id, label, category, description, versions, aliases) lives in
``labforge_core/catalog/vendors.json``. Everything that depends on this install is
computed here: how many bundled templates use a vendor, how many container images
back it, and which platforms have an installer.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from labforge_core.provisioners import role_registry
from labforge_core.services import docker_roles
from labforge_core.services.template_loader import list_templates

_PATH = Path(__file__).resolve().parent.parent / "catalog" / "vendors.json"


@lru_cache(maxsize=1)
def _static() -> list[dict[str, Any]]:
    with _PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return [v for v in data if isinstance(v, dict)]


def static_vendors() -> list[dict[str, Any]]:
    return _static()


def vendor_count(hidden: int = 0) -> int:
    """Vendors the user can see: the catalog size minus the ones they hid."""
    return max(0, len(_static()) - hidden)


def list_vendors(overrides: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    # Role names used by each bundled template, so a vendor is counted once per template
    # even when a template uses both its id and one of its aliases.
    template_roles: list[set[str]] = [
        {docker_roles.parse_role(r)[0] for n in t.nodes for r in n.config.roles}
        for t in list_templates()
    ]

    specs = role_registry.all_role_specs()
    linux = {s.role_id for s in specs if s.platform == "linux"}
    windows = {s.role_id for s in specs if s.platform == "windows"}

    out: list[dict[str, Any]] = []
    for v in _static():
        keys = {v["id"], *v.get("aliases", [])}
        out.append(
            {
                **v,
                "hidden": bool((overrides or {}).get(v["id"], {}).get("hidden", False)),
                "pinned_image": (overrides or {}).get(v["id"], {}).get("pinned_image"),
                "templates": sum(1 for roles in template_roles if roles & keys),
                "images": sum(1 for k in keys if k in docker_roles.DOCKER_ROLES),
                "installers": {
                    "linux": bool(keys & linux),
                    "windows": bool(keys & windows),
                    "docker": bool(keys & set(docker_roles.DOCKER_ROLES)),
                },
            }
        )
    return out

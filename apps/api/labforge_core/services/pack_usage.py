"""Where each Vulnerability Pack is used: saved labs and bundled templates."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig
from sqlmodel import Session, select

from labforge_core.models import Lab, get_engine
from labforge_core.services.template_loader import list_templates

_LOGGER = logging.getLogger("labforge.packs.usage")


def _pack_ids(topology: LabConfig) -> set[str]:
    return {p.id for node in topology.nodes for p in (node.config.packs or [])}


def _lab_topology(lab: Lab) -> LabConfig | None:
    if not lab.workspace_path:
        return None
    path = Path(lab.workspace_path) / "topology.json"
    try:
        return LabConfig.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pack_usage() -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Map pack id to the labs and templates that attach it.

    Labs are read from each lab's saved ``topology.json``; a lab whose file is missing or
    unreadable is skipped, so one broken workspace never hides the rest.
    """
    usage: dict[str, dict[str, list[dict[str, Any]]]] = {}

    def add(pack_id: str, kind: str, row: dict[str, Any]) -> None:
        usage.setdefault(pack_id, {"labs": [], "templates": []})[kind].append(row)

    for template in list_templates():
        for pack_id in sorted(_pack_ids(template)):
            add(pack_id, "templates", {"id": template.id, "name": template.name})

    with Session(get_engine()) as session:
        labs = list(session.exec(select(Lab)))
    for lab in labs:
        topology = _lab_topology(lab)
        if topology is None:
            continue
        for pack_id in sorted(_pack_ids(topology)):
            add(pack_id, "labs", {"id": lab.id, "name": lab.name, "status": lab.status})
    return usage

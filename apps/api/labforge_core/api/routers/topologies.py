"""Topology persistence and validation endpoints."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from labforge_schema import LabConfig, ValidationResult
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from labforge_core.models import StoredTopology, TopologyVersion, get_session
from labforge_core.services import live_edit, segmentation, subnets
from labforge_core.services.validator import validate_topology

router = APIRouter(prefix="/topologies", tags=["topologies"])


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-") or "topology"


@router.post("/validate", response_model=ValidationResult)
def validate(topology: LabConfig) -> ValidationResult:
    return validate_topology(topology)


@router.post("/rules")
def firewall_rules(topology: LabConfig) -> dict:
    """What each machine accepts, and one plain line per edge, for the canvas rules overlay."""
    return segmentation.rules_view(topology)


@router.post("/subnets")
def subnet_plan(topology: LabConfig) -> dict:
    """Real-subnet zones: each one's router and gateway, and the next free address in it."""
    return {
        "zones": subnets.summary(topology),
        "free": {z.id: subnets.next_free_ip(topology, z) for z in subnets.real_zones(topology)},
        "zone_of": {n.id: (z.id if (z := subnets.zone_of(topology, n)) else None) for n in topology.nodes},
        "lab_free": subnets.lab_next_free(topology),
    }


@router.post("/renumber")
def renumber(topology: LabConfig) -> dict:
    """Fresh addresses for every machine, from the network each one sits in (routers keep theirs)."""
    return {"addresses": subnets.renumber(topology)}


@router.get("", response_model=list[dict])
def list_topologies(
    session: Annotated[Session, Depends(get_session)],
) -> list[dict]:
    rows = session.exec(select(StoredTopology).order_by(StoredTopology.updated_at.desc())).all()
    return [
        {
            "slug": row.slug,
            "name": row.name,
            "description": row.description,
            "updated_at": row.updated_at.isoformat(),
        }
        for row in rows
    ]


@router.get("/{slug}", response_model=LabConfig)
def get_topology(
    slug: str,
    session: Annotated[Session, Depends(get_session)],
) -> LabConfig:
    row = session.exec(select(StoredTopology).where(StoredTopology.slug == slug)).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"No topology with slug {slug}", "code": "not_found"},
        )
    return LabConfig.model_validate(row.payload())


@router.post("", response_model=LabConfig, status_code=status.HTTP_201_CREATED)
def upsert_topology(
    topology: LabConfig,
    session: Annotated[Session, Depends(get_session)],
) -> LabConfig:
    result = validate_topology(topology)
    if not result.valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "detail": "Topology validation failed",
                "code": "invalid_topology",
                "issues": [issue.model_dump() for issue in result.issues],
            },
        )

    slug = _slugify(topology.name)
    payload_json = topology.model_dump_json()
    row = session.exec(select(StoredTopology).where(StoredTopology.slug == slug)).first()
    previous = LabConfig.model_validate(row.payload()) if row is not None else None
    now = datetime.now(UTC)
    if row is None:
        row = StoredTopology(
            slug=slug,
            name=topology.name,
            description=topology.description,
            payload_json=payload_json,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.name = topology.name
        row.description = topology.description
        row.payload_json = payload_json
        row.updated_at = now
        session.add(row)
    _record_version(session, slug, previous, topology)
    session.commit()
    return LabConfig.model_validate(json.loads(row.payload_json))


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def delete_topology(
    slug: str,
    session: Annotated[Session, Depends(get_session)],
) -> None:
    row = session.exec(select(StoredTopology).where(StoredTopology.slug == slug)).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"No topology with slug {slug}", "code": "not_found"},
        )
    session.delete(row)
    session.commit()


MAX_VERSIONS = 50


def _record_version(session: Session, slug: str, previous: LabConfig | None, new: LabConfig) -> None:
    """Keep this save as a version unless nothing changed. The oldest unnamed ones drop off after 50."""
    if previous is not None and previous.model_dump(mode="json") == new.model_dump(mode="json"):
        return
    session.add(TopologyVersion(slug=slug, payload_json=new.model_dump_json(), summary=live_edit.summarize(previous, new)))
    session.flush()
    rows = session.exec(select(TopologyVersion).where(TopologyVersion.slug == slug).order_by(col(TopologyVersion.id).desc())).all()
    for old in [r for r in rows[MAX_VERSIONS:] if not r.label]:
        session.delete(old)


class VersionLabel(BaseModel):
    label: str = Field(max_length=80)


@router.get("/{slug}/versions")
def list_versions(slug: str, session: Annotated[Session, Depends(get_session)]) -> dict[str, list[dict]]:
    rows = session.exec(select(TopologyVersion).where(TopologyVersion.slug == slug).order_by(col(TopologyVersion.id).desc())).all()
    return {"versions": [{"id": r.id, "summary": r.summary, "label": r.label, "created_at": r.created_at.isoformat()} for r in rows]}


def _version(session: Session, slug: str, vid: int) -> TopologyVersion:
    row = session.get(TopologyVersion, vid)
    if row is None or row.slug != slug:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such version", "code": "not_found"})
    return row


@router.get("/{slug}/versions/{vid}", response_model=LabConfig)
def get_version(slug: str, vid: int, session: Annotated[Session, Depends(get_session)]) -> LabConfig:
    return LabConfig.model_validate(json.loads(_version(session, slug, vid).payload_json))


@router.get("/{slug}/versions/{vid}/diff")
def diff_version(slug: str, vid: int, session: Annotated[Session, Depends(get_session)]) -> dict:
    """What changed from this version to the lab as saved now."""
    row = _version(session, slug, vid)
    current = session.exec(select(StoredTopology).where(StoredTopology.slug == slug)).first()
    if current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": f"No topology with slug {slug}", "code": "not_found"})
    return live_edit.plan(LabConfig.model_validate(json.loads(row.payload_json)), LabConfig.model_validate(current.payload()))


@router.put("/{slug}/versions/{vid}/label")
def name_version(slug: str, vid: int, body: VersionLabel, session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    row = _version(session, slug, vid)
    row.label = body.label.strip()
    session.add(row)
    session.commit()
    return {"label": row.label}

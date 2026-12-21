"""CVE search and lookup endpoints (NVD-backed)."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Path, Query, Request, status
from labforge_schema import CVEEntry
from pydantic import BaseModel

from labforge_core.api.rate_limit import limit
from labforge_core.provisioners.cve_lookup import (
    is_fully_provisioned,
    known_cve_descriptions,
    list_known_cves,
    resolve_cve_payload,
)
from labforge_core.services.cve_client import CVEClientError, CVENotFound, get_cve, search_cves

router = APIRouter(prefix="/cves", tags=["cves"])

# A well-formed CVE id, nothing else, so a URL segment can never be more than a pack lookup key.
_CVE_ID_RE = re.compile(r"^CVE-\d{4}-\d{4,7}$")


@router.get("/search", response_model=list[CVEEntry])
@limit("cves_search", capacity=30, per_seconds=60.0)
async def search(
    request: Request,
    q: str = Query(min_length=2, description="CVE-ID or keyword"),
    limit_: int = Query(default=10, ge=1, le=50, alias="limit"),
) -> list[CVEEntry]:
    try:
        return await search_cves(q, limit=limit_)
    except CVEClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"detail": str(exc), "code": "nvd_upstream_error"},
        ) from exc


class CuratedCve(BaseModel):
    cve_id: str
    description: str
    # True when the provisioner actually leaves a vulnerable service reachable on the lab network,
    # not just notes or attacker-side tooling (see provisioners/cve_lookup.py).
    fully_provisioned: bool


@router.get("/curated", response_model=list[CuratedCve])
def curated() -> list[CuratedCve]:
    """Every CVE with a bundled provisioner script, and whether it actually stands up a vulnerable
    target or only leaves notes (a Windows CVE, which LabForge has no curated Windows provisioner
    for). Pin one of these to a node to get the real thing, not a guess."""
    descriptions = known_cve_descriptions()
    known = sorted(set(list_known_cves()))
    return [
        CuratedCve(
            cve_id=cve,
            description=descriptions.get(cve, ""),
            fully_provisioned=is_fully_provisioned(cve),
        )
        for cve in known
    ]


_COVERAGE = {"real": "real", "equivalent": "equivalent", "artifacts-only": "evidence", "notes-only": "notes"}


class CoveragePack(BaseModel):
    id: str
    title: str
    version: str
    fidelity: str
    description: str
    checks: int
    telemetry: list[str]


class CveCoverage(BaseModel):
    cve_id: str
    title: str
    # real | equivalent | evidence | notes | none
    coverage: str
    packs: list[CoveragePack]
    templates: list[str]


@router.get("/coverage", response_model=list[CveCoverage])
def coverage() -> list[CveCoverage]:
    """Every CVE LabForge knows, and how far it can be built: the best pack decides.

    Works offline. A CVE with no pack is listed as ``none`` (its build leaves a note in the README
    only). Scores come from the NVD record, so the page reads them separately.
    """
    from labforge_core.packs import get_registry
    from labforge_core.provisioners.cve_lookup import _UNPACKED_DESCRIPTIONS
    from labforge_core.services.pack_usage import pack_usage

    registry = get_registry()
    usage = pack_usage()
    rows: list[CveCoverage] = []
    for cve in sorted(set(registry.known_cves()) | set(_UNPACKED_DESCRIPTIONS)):
        packs = registry.for_cve(cve)
        rows.append(
            CveCoverage(
                cve_id=cve,
                title=packs[0].spec.title if packs else _UNPACKED_DESCRIPTIONS.get(cve, cve),
                coverage=_COVERAGE[packs[0].spec.fidelity] if packs else "none",
                packs=[
                    CoveragePack(
                        id=p.id,
                        title=p.spec.title,
                        version=p.spec.version,
                        fidelity=p.spec.fidelity,
                        description=" ".join(p.spec.description.split()),
                        checks=len(p.spec.verify),
                        telemetry=p.spec.telemetry,
                    )
                    for p in packs
                ],
                templates=sorted({t["name"] for p in packs for t in usage.get(p.id, {}).get("templates", [])}),
            )
        )
    return rows


class ScriptResponse(BaseModel):
    cve_id: str
    known: bool
    fully_provisioned: bool
    description: str
    # The curated .sh body for a fully-provisioned CVE; the honest stub comment LabForge would
    # actually write into a lab's provisioner for a notes-only or unrecognized one. Never
    # fabricated — this is exactly what a build does with this CVE, nothing is invented for display.
    script: str


@router.get("/{cve_id}/script", response_model=ScriptResponse)
def script(cve_id: str = Path(pattern=_CVE_ID_RE.pattern)) -> ScriptResponse:
    """What LabForge actually does with this CVE: the real curated script, or the honest stub /
    notes-only script it would write instead. Used by the CVE detail panel so it shows the real
    thing rather than a guess at what a provisioner might look like."""
    payload = resolve_cve_payload(cve_id)
    return ScriptResponse(
        cve_id=payload.cve_id,
        known=payload.known,
        fully_provisioned=payload.fully_provisioned,
        description=payload.description,
        script=payload.script,
    )


@router.get("/{cve_id}", response_model=CVEEntry)
@limit("cves_lookup", capacity=60, per_seconds=60.0)
async def lookup(request: Request, cve_id: str) -> CVEEntry:
    try:
        return await get_cve(cve_id)
    except CVENotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": str(exc), "code": "cve_not_found"},
        ) from exc
    except CVEClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"detail": str(exc), "code": "nvd_upstream_error"},
        ) from exc

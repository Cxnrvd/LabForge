"""Labs list extras: idle and expiry chips, keep running, template diff, lab sheet, bundles, evidence pack."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, select

from labforge_core.api.rate_limit import rate_limited
from labforge_core.api.routers.topologies import upsert_topology
from labforge_core.api.security import require_agent_token
from labforge_core.models import Lab, get_session
from labforge_core.services import lab_insights as svc
from labforge_core.services.build_runner import HaltFailed, pause_lab

router = APIRouter(prefix="/lab-insights", tags=["labs"])

_AUTH = [Depends(require_agent_token)]
_LIMIT = [*_AUTH, rate_limited("lab_bundle", capacity=10, per_seconds=60.0)]
Db = Annotated[Session, Depends(get_session)]


def _lab(session: Session, lab_id: int) -> Lab:
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": f"Lab {lab_id} not found", "code": "not_found"})
    return lab


def _ws(lab: Lab) -> Path:
    if not lab.workspace_path:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "Lab has no workspace recorded", "code": "no_workspace"})
    return Path(lab.workspace_path)


def _attachment(data: bytes, filename: str, media: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-") or "download"
    return Response(content=data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{safe}"'})


@router.get("")
def list_insights(session: Db) -> list[dict[str, Any]]:
    """One entry per lab: machines, network, template, expiry and idle countdown."""
    labs = session.exec(select(Lab).order_by(Lab.updated_at.desc()).limit(500)).all()
    return [svc.insight(lab) for lab in labs]


class IdlePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pause_after_minutes: int | None = Field(default=None, ge=1, le=10080)


@router.get("/idle-policy")
def get_idle_policy() -> dict[str, Any]:
    return svc.idle_policy()


@router.put("/idle-policy", dependencies=_AUTH)
def put_idle_policy(body: IdlePolicy) -> dict[str, Any]:
    return svc.set_idle_policy(body.pause_after_minutes)


class KeepRunning(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool = True


@router.post("/{lab_id}/keep-running", dependencies=_AUTH)
def keep_running(lab_id: int, body: KeepRunning, session: Db) -> dict[str, Any]:
    """Exempt a lab from the idle limit (or put it back under it). Starts its idle clock again."""
    lab = _lab(session, lab_id)
    svc.set_keep_running(_ws(lab), body.on)
    svc.activity.touch(lab_id)
    return svc.insight(lab)


@router.get("/{lab_id}/template-diff")
def get_template_diff(lab_id: int, session: Db) -> dict[str, Any]:
    lab = _lab(session, lab_id)
    topo = svc.load_topology(_ws(lab))
    if topo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "This lab has no saved topology", "code": "no_topology"})
    try:
        out = svc.template_diff(_ws(lab), topo)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "no_template"}) from exc
    return {**out, "lab_id": lab_id, "lab_name": lab.name}


@router.get("/{lab_id}/sheet")
def lab_sheet(lab_id: int, session: Db, hide_passwords: bool = False) -> dict[str, Any]:
    """Everything the printable lab sheet shows, from the lab's saved topology."""
    try:
        return svc.sheet_data(_lab(session, lab_id), hide_passwords)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "no_topology"}) from exc


@router.get("/{lab_id}/export-options")
def export_options(lab_id: int, session: Db) -> dict[str, Any]:
    return svc.export_options(_lab(session, lab_id))


class BundleExport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenarios: bool = True
    password: str | None = Field(default=None, min_length=1, max_length=256)


@router.post("/{lab_id}/export-bundle", dependencies=_LIMIT)
def export_bundle(lab_id: int, body: BundleExport, session: Db) -> Response:
    lab = _lab(session, lab_id)
    try:
        data = svc.build_bundle(lab, scenarios=body.scenarios, password=body.password)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "no_topology"}) from exc
    return _attachment(data, f"{lab.name}.labforge", "application/octet-stream")


@router.post("/import-bundle", dependencies=_LIMIT)
async def import_bundle(
    request: Request,
    session: Db,
    x_bundle_password: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Read a ``.labforge`` file (the request body) and save its topology on the canvas list."""
    blob = await request.body()
    try:
        topo, scenarios = svc.read_bundle(blob, x_bundle_password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail={"detail": str(exc), "code": "bad_bundle"}) from exc
    saved = upsert_topology(topo, session)
    if scenarios:
        from labforge_core.scenarios.compile import reload_scenarios, user_scenarios_dir

        folder = user_scenarios_dir()
        folder.mkdir(parents=True, exist_ok=True)
        for sid, text in scenarios.items():
            if not (folder / f"{sid}.yaml").exists():
                (folder / f"{sid}.yaml").write_text(text, encoding="utf-8")
        reload_scenarios()
    slug = re.sub(r"[^a-z0-9-]+", "-", saved.name.lower()).strip("-") or "topology"
    return {"slug": slug, "name": saved.name, "scenarios": sorted(scenarios)}


@router.get("/{lab_id}/evidence-options")
def evidence_options(lab_id: int, session: Db) -> list[dict[str, Any]]:
    return svc.evidence_options(_lab(session, lab_id))


class EvidenceExport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include: list[str] = Field(min_length=1, max_length=16)
    hash_files: bool = True


@router.post("/{lab_id}/evidence-pack", dependencies=_LIMIT)
def evidence_pack(lab_id: int, body: EvidenceExport, session: Db) -> Response:
    lab = _lab(session, lab_id)
    try:
        data = svc.build_evidence_pack(lab, body.include, body.hash_files)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "no_workspace"}) from exc
    return _attachment(data, f"{lab.name}-evidence.zip", "application/zip")


def pause_idle_lab(lab_id: int) -> None:
    """Used by the idle loop: pause one lab, ignoring a lab that cannot be paused right now."""
    from labforge_core.models import get_engine

    with Session(get_engine()) as session:
        lab = session.get(Lab, lab_id)
        if lab is None:
            return
        try:
            pause_lab(lab, session)
        except HaltFailed:
            svc.activity.touch(lab_id)  # try again after another full idle period

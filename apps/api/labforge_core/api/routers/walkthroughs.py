"""Per-lab walkthrough endpoints: fetch the story + progress, mark a step done, run its
verify check. One row per (lab, stage, step) in ``walkthrough_progress``.

A lab without a story returns an empty summary on GET so the UI can hide the panel; the
mutating endpoints 404 instead so a stale UI never writes progress for a vanished story.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi import Path as PathParam
from fastapi.responses import PlainTextResponse
from labforge_schema import LabConfig
from pydantic import BaseModel, ValidationError
from sqlmodel import Session, select

from labforge_core.api.routers.labs import _lookup_lab, _resolve_workspace
from labforge_core.api.security import require_agent_token
from labforge_core.models import Lab, WalkthroughProgress
from labforge_core.models.db import get_engine
from labforge_core.services.walkthrough import (
    _append_custody,
    current_step,
    run_verify,
    story_summary,
)

router = APIRouter(tags=["walkthroughs"])
LabId = Annotated[int, PathParam(ge=1, le=2_147_483_647)]
_AUTH = [Depends(require_agent_token)]


class StepPosition(BaseModel):
    stage_index: int
    step_index: int


def _load_lab_topology(lab: Lab) -> LabConfig | None:
    workspace: Path = _resolve_workspace(lab)
    topology_file = workspace / "topology.json"
    if not topology_file.exists():
        return None
    try:
        return LabConfig.model_validate_json(topology_file.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError):
        return None


def _progress_payload(rows: list[WalkthroughProgress]) -> list[dict]:
    return [
        {
            "stage_index": r.stage_index,
            "step_index": r.step_index,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            "verified_at": r.verified_at.isoformat() if r.verified_at else None,
            "note": r.note,
        }
        for r in rows
    ]


@router.get("/labs/{lab_id}/walkthrough", dependencies=_AUTH)
def get_walkthrough(lab_id: LabId) -> dict:
    """Return the story's steps plus the student's per-step progress. Empty payload if
    the lab has no story or no walkthrough steps."""
    lab = _lookup_lab(lab_id)
    config = _load_lab_topology(lab)
    if config is None or config.story is None or not any(s.steps for s in config.story.stages):
        return {"story": {}, "progress": []}
    with Session(get_engine()) as session:
        rows = session.exec(select(WalkthroughProgress).where(WalkthroughProgress.lab_id == lab_id)).all()
    return {"story": story_summary(config), "progress": _progress_payload(list(rows))}


@router.post("/labs/{lab_id}/walkthrough/advance", dependencies=_AUTH)
def advance(lab_id: LabId, position: StepPosition) -> dict:
    """Mark the named step completed, without running a verify check. The row's
    completed_at is set; verified_at is left alone so the UI can tell a user-marked step
    from one the lab verified itself."""
    lab = _lookup_lab(lab_id)
    config = _load_lab_topology(lab)
    if config is None or config.story is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab has no walkthrough")
    if current_step(config.story, position.stage_index, position.step_index) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Step not found")
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        row = session.exec(
            select(WalkthroughProgress)
            .where(WalkthroughProgress.lab_id == lab_id)
            .where(WalkthroughProgress.stage_index == position.stage_index)
            .where(WalkthroughProgress.step_index == position.step_index)
        ).first()
        if row is None:
            row = WalkthroughProgress(
                lab_id=lab_id,
                stage_index=position.stage_index,
                step_index=position.step_index,
                completed_at=now,
            )
            session.add(row)
        else:
            row.completed_at = now
        session.commit()
    return {"ok": True, "completed_at": now.isoformat()}


@router.post("/labs/{lab_id}/walkthrough/verify", dependencies=_AUTH)
def verify(lab_id: LabId, position: StepPosition) -> dict:
    """Run the step's verify block. On pass, write verified_at and completed_at. On
    fail, return the detail so the UI can show it; progress is not updated."""
    lab = _lookup_lab(lab_id)
    config = _load_lab_topology(lab)
    if config is None or config.story is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab has no walkthrough")
    step = current_step(config.story, position.stage_index, position.step_index)
    if step is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Step not found")
    workspace = _resolve_workspace(lab)
    result = run_verify(workspace, step)
    _append_custody(workspace, position.stage_index, position.step_index, step, result)
    if not result.ok:
        return {"ok": False, "detail": result.detail, "output": result.output}
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        row = session.exec(
            select(WalkthroughProgress)
            .where(WalkthroughProgress.lab_id == lab_id)
            .where(WalkthroughProgress.stage_index == position.stage_index)
            .where(WalkthroughProgress.step_index == position.step_index)
        ).first()
        if row is None:
            row = WalkthroughProgress(
                lab_id=lab_id,
                stage_index=position.stage_index,
                step_index=position.step_index,
                completed_at=now,
                verified_at=now,
            )
            session.add(row)
        else:
            row.completed_at = now
            row.verified_at = now
        session.commit()
    return {"ok": True, "detail": result.detail, "output": result.output}


@router.get("/labs/{lab_id}/walkthrough/chain", dependencies=_AUTH, response_class=PlainTextResponse)
def chain(lab_id: LabId) -> str:
    """Download the lab's chain-of-custody audit trail (one line per verify attempt)."""
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    chain_file = workspace / "evidence" / "chain.txt"
    if not chain_file.exists():
        return ""
    try:
        return chain_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

"""Detection coverage route."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select

from labforge_core.models import get_session
from labforge_core.models.db import Lab
from labforge_core.services import coverage

router = APIRouter(prefix="/coverage", tags=["coverage"])


@router.get("")
def get_coverage(
    session: Annotated[Session, Depends(get_session)],
    lab_id: Annotated[int | None, Query()] = None,
    scenario: Annotated[str | None, Query(max_length=80)] = None,
) -> dict[str, Any]:
    labs = [(lab.id, lab.name, Path(lab.workspace_path)) for lab in session.exec(select(Lab)).all() if lab.id is not None and lab.workspace_path]
    return coverage.build(labs, lab_id=lab_id, scenario_id=scenario)

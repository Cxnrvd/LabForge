"""VMware vmnet inspection and plan preview.

Serves two read-only routes the Monitor UI and the ``labforge-vmnet plan`` CLI call
before a build, so an operator can see which host vmnet each template network would
map onto without starting the lab.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from labforge_schema import LabConfig
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, select

from labforge_core.models import Lab, get_session
from labforge_core.services import vmnet_profile

router = APIRouter(prefix="/vmnet", tags=["vmnet"])
Db = Annotated[Session, Depends(get_session)]


class PlanRequest(BaseModel):
    """Full-validated topology plus optional user overrides."""

    model_config = ConfigDict(extra="forbid")
    topology: LabConfig
    overrides: dict[str, str] = Field(default_factory=dict)


def _reserved_vmnets(session: Session) -> dict[str, str]:
    """Which vmnets other live vmware labs are already holding. Seeded into remap."""
    return vmnet_profile.collect_reserved_vmnets(
        (row.provider, row.status, row.workspace_path, row.id) for row in session.exec(select(Lab)).all()
    )


@router.get("/host")
def host() -> dict[str, Any]:
    """Which vmnets does this computer already serve? Empty list when VMware is not installed."""
    nets = vmnet_profile.discover_host_vmnets()
    return {"vmnets": [{"name": n.name, "cidr": n.cidr, "role": n.role} for n in nets]}


@router.post("/plan")
def plan(req: PlanRequest, session: Db) -> dict[str, Any]:
    """Return the subnet-remap plan for ``topology`` against this host's vmnets.

    ``overrides`` pins a template CIDR to a named vmnet; the auto-picker is skipped for
    that leg. ``complete: false`` with an ``unmapped`` list means one or more template
    networks would hard-fail the build. The matcher also respects vmnets other live
    vmware labs on this computer are holding (read from each lab's vmnet-plan.json).
    """
    reserved = _reserved_vmnets(session)
    try:
        _rewritten, plan_ = vmnet_profile.remap_topology(
            req.topology, overrides=req.overrides or None, reserved_vmnets=reserved,
        )
    except vmnet_profile.RemapFailed as exc:
        return {"complete": False, "reserved_vmnets": reserved, **exc.plan.to_dict()}
    return {"complete": plan_.is_complete, "reserved_vmnets": reserved, **plan_.to_dict()}


@router.post("/plan/raw", include_in_schema=False)
def plan_raw(body: dict[str, Any], session: Db) -> dict[str, Any]:
    """CLI-friendly: accepts {topology, overrides?} where topology may not fully validate.

    The CLI reads whatever JSON the user pointed at and forwards it here. A schema error
    on a hand-edited template should land as a 422 the user can read, not as a cryptic
    Python stack trace from the matcher.
    """
    overrides: dict[str, str] | None = None
    if isinstance(body, dict) and "topology" in body:
        raw_topo = body.get("topology")
        raw_over = body.get("overrides") or {}
        if isinstance(raw_over, dict):
            overrides = {str(k): str(v) for k, v in raw_over.items()}
    else:
        raw_topo = body
    try:
        topology = LabConfig.model_validate(raw_topo)
    except Exception as exc:  # pydantic ValidationError, mostly
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"detail": f"Topology does not validate: {exc}", "code": "bad_topology"},
        ) from exc
    reserved = _reserved_vmnets(session)
    try:
        _rewritten, plan_ = vmnet_profile.remap_topology(
            topology, overrides=overrides, reserved_vmnets=reserved,
        )
    except vmnet_profile.RemapFailed as exc:
        return {"complete": False, "reserved_vmnets": reserved, **exc.plan.to_dict()}
    return {"complete": plan_.is_complete, "reserved_vmnets": reserved, **plan_.to_dict()}

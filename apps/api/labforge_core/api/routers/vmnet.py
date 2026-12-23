"""VMware vmnet inspection and plan preview.

Serves two read-only routes the Monitor UI and the ``labforge-vmnet plan`` CLI call
before a build, so an operator can see which host vmnet each template network would
map onto without starting the lab.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from labforge_schema import LabConfig

from labforge_core.services import vmnet_profile

router = APIRouter(prefix="/vmnet", tags=["vmnet"])


@router.get("/host")
def host() -> dict[str, Any]:
    """Which vmnets does this computer already serve? Empty list when VMware is not installed."""
    nets = vmnet_profile.discover_host_vmnets()
    return {"vmnets": [{"name": n.name, "cidr": n.cidr, "role": n.role} for n in nets]}


@router.post("/plan")
def plan(topology: LabConfig) -> dict[str, Any]:
    """Return the subnet-remap plan for ``topology`` against this host's vmnets.

    ``complete: false`` with an ``unmapped`` list means one or more template networks
    would hard-fail the build; the operator can act on that before triggering a build.
    """
    try:
        _rewritten, plan_ = vmnet_profile.remap_topology(topology)
    except vmnet_profile.RemapFailed as exc:
        return {"complete": False, **exc.plan.to_dict()}
    return {"complete": plan_.is_complete, **plan_.to_dict()}


@router.post("/plan/raw", include_in_schema=False)
def plan_raw(body: dict[str, Any]) -> dict[str, Any]:
    """CLI-friendly: accepts a topology JSON that may not pass full validation yet.

    The CLI reads whatever JSON the user pointed at and forwards it here. A schema error
    on a hand-edited template should land as a 422 the user can read, not as a cryptic
    Python stack trace from the matcher.
    """
    try:
        topology = LabConfig.model_validate(body)
    except Exception as exc:  # pydantic ValidationError, mostly
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"detail": f"Topology does not validate: {exc}", "code": "bad_topology"},
        ) from exc
    try:
        _rewritten, plan_ = vmnet_profile.remap_topology(topology)
    except vmnet_profile.RemapFailed as exc:
        return {"complete": False, **exc.plan.to_dict()}
    return {"complete": plan_.is_complete, **plan_.to_dict()}

"""One cheap call for the sidebar badges and the Home tiles."""

from __future__ import annotations

from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from labforge_core.models import Lab, get_session
from labforge_core.services import catalog_overrides, docker_runtime, images
from labforge_core.services.template_loader import list_templates
from labforge_core.services.vendors import vendor_count

router = APIRouter(tags=["summary"])


@router.get("/summary")
def summary(session: Annotated[Session, Depends(get_session)]) -> dict[str, int]:
    labs = session.exec(select(Lab.status)).all()
    images_total = images_ready = 0
    with suppress(Exception):
        if docker_runtime.docker_available():
            items = images.list_images().get("images", [])
            images_total = len(items)
            images_ready = sum(1 for i in items if i.get("status") == "ready")
    return {
        "labs_total": len(labs),
        "labs_running": sum(1 for s in labs if s in ("running", "partial")),
        "labs_failed": sum(1 for s in labs if s == "failed"),
        "templates": len(list_templates()),
        "vendors": vendor_count(catalog_overrides.hidden_count(session)),
        "images_total": images_total,
        "images_ready": images_ready,
    }

"""Prebuilt template endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from labforge_schema import LabConfig
from pydantic import BaseModel, Field

from labforge_core.schemas.api import TemplateSummary
from labforge_core.services.estimate import estimate
from labforge_core.services.template_chips import chips as template_chips
from labforge_core.services.template_loader import (
    TemplateNotFound,
    get_template,
    list_templates,
)
from labforge_core.services.template_params import apply as apply_params
from labforge_core.services.template_params import params_for
from labforge_core.settings import get_settings

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateSummary])
def list_all() -> list[TemplateSummary]:
    return [
        TemplateSummary(
            id=t.id,
            name=t.name,
            description=t.description,
            node_count=len(t.nodes),
            edge_count=len(t.edges),
            category=t.category,
            difficulty=t.difficulty,
            chips=template_chips(t),
            experimental=t.experimental,
            experimental_reason=t.experimental_reason,
        )
        for t in list_templates()
    ]


@router.get("/{template_id}", response_model=LabConfig)
def get_one(template_id: str) -> LabConfig:
    try:
        return get_template(template_id)
    except TemplateNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": str(exc), "code": "template_not_found"},
        ) from exc


class RenderRequest(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


@router.get("/{template_id}/params")
def template_params(template_id: str) -> dict[str, Any]:
    """The settings a template offers before it is used."""
    try:
        return {"params": params_for(get_template(template_id))}
    except TemplateNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "template_not_found"}) from exc


@router.post("/{template_id}/render")
def render_template(template_id: str, body: RenderRequest) -> dict[str, Any]:
    """The template with the chosen values, and what it would need on this computer."""
    try:
        base = get_template(template_id)
    except TemplateNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "template_not_found"}) from exc
    try:
        topo = apply_params(base, body.values)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"detail": str(exc), "code": "bad_value"}) from exc
    return {"topology": topo.model_dump(mode="json"), "estimate": estimate(topo, get_settings().workspace_root)}

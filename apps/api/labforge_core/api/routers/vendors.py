"""Vendor catalog endpoints, including per vendor overrides (hide, pin an image)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlmodel import Session

from labforge_core.models import get_session
from labforge_core.schemas.api import VendorEntry, VendorOverrideIn
from labforge_core.services import catalog_overrides, vendors

router = APIRouter(prefix="/vendors", tags=["vendors"])


@router.get("", response_model=list[VendorEntry])
def list_all(session: Annotated[Session, Depends(get_session)]) -> list[VendorEntry]:
    """Every vendor with its counts. Hidden ones are included and flagged, the UI decides what to show."""
    return [VendorEntry(**v) for v in vendors.list_vendors(catalog_overrides.list_all(session))]


@router.put("/{vendor_id}/override", response_model=VendorEntry)
def put_override(
    vendor_id: str, body: VendorOverrideIn, session: Annotated[Session, Depends(get_session)]
) -> VendorEntry:
    try:
        catalog_overrides.set_override(session, vendor_id, body.hidden, body.pinned_image)
    except catalog_overrides.OverrideError as exc:
        status = 404 if str(exc).startswith("unknown vendor") else 422
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    entry = next(v for v in vendors.list_vendors(catalog_overrides.list_all(session)) if v["id"] == vendor_id)
    return VendorEntry(**entry)


@router.delete("/{vendor_id}/override", status_code=204)
def delete_override(vendor_id: str, session: Annotated[Session, Depends(get_session)]) -> Response:
    catalog_overrides.clear(session, vendor_id)
    return Response(status_code=204)

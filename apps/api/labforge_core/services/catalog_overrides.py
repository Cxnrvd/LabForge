"""Per vendor catalog overrides: hide a vendor, or pin the container image its nodes use."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session, select

from labforge_core.models import CatalogOverride
from labforge_core.services import vendors

# A Docker image reference: registry/name:tag or name@sha256:digest. Nothing a shell would act on.
_IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{0,255}$")


class OverrideError(ValueError):
    """The override is not valid. The message is safe to show to the user."""


def _as_dict(row: CatalogOverride) -> dict[str, Any]:
    return {"vendor_id": row.vendor_id, "hidden": row.hidden, "pinned_image": row.pinned_image}


def list_all(session: Session) -> dict[str, dict[str, Any]]:
    return {r.vendor_id: _as_dict(r) for r in session.exec(select(CatalogOverride)).all()}


def hidden_count(session: Session) -> int:
    return sum(1 for r in session.exec(select(CatalogOverride)).all() if r.hidden)


def set_override(session: Session, vendor_id: str, hidden: bool, pinned_image: str | None) -> dict[str, Any] | None:
    """Save one vendor's override. Returns None when it was cleared (hidden off and no image)."""
    if vendor_id not in {v["id"] for v in vendors.static_vendors()}:
        raise OverrideError(f"unknown vendor: {vendor_id}")
    image = (pinned_image or "").strip() or None
    if image is not None and not _IMAGE_RE.match(image):
        raise OverrideError("image must look like name:tag or registry/name:tag, with no spaces or shell characters")
    row = session.get(CatalogOverride, vendor_id)
    if not hidden and image is None:
        if row is not None:
            session.delete(row)
            session.commit()
        return None
    if row is None:
        row = CatalogOverride(vendor_id=vendor_id)
    row.hidden = hidden
    row.pinned_image = image
    row.updated_at = datetime.now(UTC)
    session.add(row)
    session.commit()
    return _as_dict(row)


def clear(session: Session, vendor_id: str) -> None:
    row = session.get(CatalogOverride, vendor_id)
    if row is not None:
        session.delete(row)
        session.commit()

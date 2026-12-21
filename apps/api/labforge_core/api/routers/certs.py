"""The lab certificate authority: its card, the certificates it has issued, and the CA download."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from labforge_core.api.security import require_agent_token
from labforge_core.services import lab_ca

router = APIRouter(prefix="/certs", tags=["certificates"])


class IssueRequest(BaseModel):
    domain: str = Field(min_length=1, max_length=253)
    machine: str | None = Field(default=None, max_length=63)
    days: int = Field(default=365, ge=1, le=825)


@router.get("")
def overview() -> dict[str, Any]:
    return {"ca": lab_ca.ca_info(), "issued": lab_ca.issued()}


@router.post("/issue", dependencies=[Depends(require_agent_token)])
def issue(body: IssueRequest) -> dict[str, Any]:
    try:
        row = lab_ca.issue(body.domain, body.machine, body.days)
    except lab_ca.CertError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"detail": str(exc), "code": "bad_domain"}) from exc
    return {"certificate": row, "ca": lab_ca.ca_info()}


@router.get("/ca.pem")
def download_ca() -> Response:
    pem = lab_ca.ca_pem()
    if pem is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No certificate authority has been made yet. Issue a certificate first.", "code": "no_ca"})
    return Response(pem, media_type="application/x-pem-file", headers={"Content-Disposition": 'attachment; filename="labforge-lab-root-ca.pem"'})

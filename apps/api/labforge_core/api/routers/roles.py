"""The roles catalog and folder roles."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from labforge_core.services import role_files, roles_catalog

router = APIRouter(prefix="/roles", tags=["roles"])


class NewRole(BaseModel):
    name: str = Field(min_length=2, max_length=40)
    category: str = Field(max_length=20)
    os: str = Field(max_length=10)


@router.get("")
def list_roles() -> dict[str, Any]:
    role_files.register_all()
    return roles_catalog.list_roles()


@router.get("/{role_id}")
def role_detail(role_id: str) -> dict[str, Any]:
    role_files.register_all()
    found = roles_catalog.detail(role_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": f"No role called {role_id}", "code": "not_found"})
    return found


@router.post("", status_code=status.HTTP_201_CREATED)
def new_role(body: NewRole) -> dict[str, str]:
    try:
        folder = role_files.scaffold(body.name, body.category, body.os)
    except role_files.RoleFileError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "role_invalid"}) from exc
    return {"id": folder.name, "path": str(folder)}

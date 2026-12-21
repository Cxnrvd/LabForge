"""API tokens for the local API. Only a SHA-256 hash is stored; the token is shown once."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, select

from labforge_core.models import ApiToken

SCOPES: dict[str, str] = {
    "labs:read": "Read labs and their status",
    "labs:launch": "Launch, stop, pause and resume labs",
    "labs:destroy": "Delete labs",
    "scenarios:run": "Run scenarios",
}
EXPIRIES = {"30 days": 30, "90 days": 90, "Never": None}
PREFIX = "lf_live_"
MAX_TOKENS = 50


class TokenError(ValueError):
    def __init__(self, message: str, code: str = "invalid_token", status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(d: datetime | None) -> datetime | None:
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=UTC))


def scopes_of(row: ApiToken) -> list[str]:
    try:
        return [s for s in json.loads(row.scopes_json) if s in SCOPES]
    except ValueError:
        return []


def create(session: Session, name: str, scopes: list[str], expires: str) -> tuple[ApiToken, str]:
    name = name.strip()
    if not name:
        raise TokenError("Give the token a name.")
    chosen = [s for s in dict.fromkeys(scopes) if s in SCOPES]
    if not chosen:
        raise TokenError("Choose at least one scope.")
    if expires not in EXPIRIES:
        raise TokenError("Choose 30 days, 90 days or Never.")
    if len(session.exec(select(ApiToken).where(ApiToken.revoked_at == None)).all()) >= MAX_TOKENS:  # noqa: E711
        raise TokenError(f"You can have up to {MAX_TOKENS} tokens.", "too_many", 409)
    token = PREFIX + secrets.token_hex(12)
    days = EXPIRIES[expires]
    row = ApiToken(
        name=name[:120], token_hash=hash_token(token), hint=token[-4:], scopes_json=json.dumps(chosen),
        expires_at=datetime.now(UTC) + timedelta(days=days) if days else None,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row, token


def describe(row: ApiToken) -> dict[str, Any]:
    now = datetime.now(UTC)
    exp = _aware(row.expires_at)
    state = "revoked" if row.revoked_at else "expired" if exp and exp <= now else "active"
    return {
        "id": row.id, "name": row.name, "hint": row.hint, "scopes": scopes_of(row), "state": state,
        "created_at": _aware(row.created_at).isoformat() if row.created_at else None,  # type: ignore[union-attr]
        "last_used_at": _aware(row.last_used_at).isoformat() if row.last_used_at else None,  # type: ignore[union-attr]
        "expires_at": exp.isoformat() if exp else None,
    }


def required_scope(method: str, path: str) -> str | None:
    """The scope a request needs, or None when a token may not make it at all."""
    parts = [p for p in path.split("/") if p]
    if "labs" in parts:
        rest = parts[parts.index("labs") + 1 :]
        if method == "DELETE" and len(rest) == 1:
            return "labs:destroy"
        if method in ("GET", "HEAD"):
            return "labs:read"
        return "labs:launch"
    if "scenarios" in parts and method not in ("GET", "HEAD"):
        return "scenarios:run"
    if method in ("GET", "HEAD"):
        return "labs:read"
    return None


def authenticate(session: Session, token: str, method: str, path: str) -> str | None:
    """None when the token is good for this request, else the reason it is not."""
    row = session.exec(select(ApiToken).where(ApiToken.token_hash == hash_token(token))).first()
    if row is None:
        return "invalid"
    state = describe(row)["state"]
    if state != "active":
        return state
    need = required_scope(method, path)
    if need is None or need not in scopes_of(row):
        return "scope"
    row.last_used_at = datetime.now(UTC)
    session.add(row)
    session.commit()
    return None

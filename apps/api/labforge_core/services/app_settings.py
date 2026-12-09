"""Workspace settings stored in the database: profile, network and password defaults, NVD key."""

from __future__ import annotations

import ipaddress
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlmodel import Session

from labforge_core.models import AppSettings
from labforge_core.settings import get_settings

PROVIDERS = ("virtualbox", "vmware", "libvirt", "docker")

NODE_TYPES = (
    "workstation", "server", "domain_controller", "router", "firewall", "attacker",
    "target", "database", "ics_plc", "ics_hmi", "camera", "internet",
)

BUILTIN_NETWORK: dict[str, Any] = {
    "provider": "docker",
    "cidr": "192.168.56.0/24",
    "gateway": "192.168.56.1",
    "dns": ["1.1.1.1", "9.9.9.9"],
    "subnet_size": 24,
    "first_host": 10,
}

BUILTIN_FALLBACK = {"username": "vagrant", "password": "vagrant"}

# Single source of truth for the per type logins a node gets when it is dropped on the canvas.
BUILTIN_BY_TYPE: dict[str, dict[str, str]] = {
    "attacker": {"username": "kali", "password": "kali"},
    "domain_controller": {"username": "Administrator", "password": "Passw0rd!Lab"},
    "ics_plc": {"username": "operator", "password": "Plc!Lab2025"},
    "ics_hmi": {"username": "operator", "password": "Hmi!Lab2025"},
    "camera": {"username": "admin", "password": "admin"},
}

# Same rule as passwordRegex in packages/schema: nothing that can break out of a shell string.
_PASSWORD_RE = re.compile(r"^[^\"'`$;\\\r\n]+$")


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def _user(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("username must not be empty")
        return v

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        if not _PASSWORD_RE.match(v):
            raise ValueError("password must not contain shell metacharacters: \" ' ` $ ; \\ or newlines")
        return v


class CredentialDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fallback: Login = Field(default_factory=lambda: Login(**BUILTIN_FALLBACK))
    by_type: dict[str, Login] = Field(default_factory=dict)
    # When on, the canvas gives every new node its own random password instead of the default one.
    generate_strong: bool = False

    @field_validator("by_type")
    @classmethod
    def _types(cls, v: dict[str, Login]) -> dict[str, Login]:
        bad = [k for k in v if k not in NODE_TYPES]
        if bad:
            raise ValueError(f"unknown node type: {', '.join(bad)}")
        return v


class NetworkDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["virtualbox", "vmware", "libvirt", "docker"] = "docker"
    cidr: str = BUILTIN_NETWORK["cidr"]
    gateway: str = BUILTIN_NETWORK["gateway"]
    dns: list[str] = Field(default_factory=lambda: list(BUILTIN_NETWORK["dns"]), max_length=8)
    subnet_size: int = Field(default=24, ge=16, le=30)
    first_host: int = Field(default=10, ge=1, le=250)

    @field_validator("cidr")
    @classmethod
    def _cidr(cls, v: str) -> str:
        try:
            net = ipaddress.ip_network(v, strict=False)
        except ValueError as exc:
            raise ValueError("cidr is not a valid IPv4 network") from exc
        if net.version != 4:
            raise ValueError("cidr must be IPv4")
        return str(net)

    @field_validator("dns")
    @classmethod
    def _dns(cls, v: list[str]) -> list[str]:
        for item in v:
            try:
                ipaddress.IPv4Address(item)
            except ValueError as exc:
                raise ValueError(f"dns entry {item!r} is not an IPv4 address") from exc
        return v

    def check(self) -> None:
        """Cross field rules: the gateway sits inside the CIDR and subnets fit in it."""
        net = ipaddress.ip_network(self.cidr, strict=False)
        try:
            gw = ipaddress.IPv4Address(self.gateway)
        except ValueError as exc:
            raise ValueError("gateway is not an IPv4 address") from exc
        if gw not in net:
            raise ValueError("gateway must be inside the base CIDR")
        if self.subnet_size < net.prefixlen:
            raise ValueError("subnet size must be the same as or smaller than the base CIDR")


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile_name: str = Field(default="", max_length=64)
    profile_initials: str | None = Field(default=None, max_length=3)
    workspace_name: str = Field(default="My workspace", min_length=1, max_length=64)
    network_defaults: NetworkDefaults = Field(default_factory=NetworkDefaults)
    credential_defaults: CredentialDefaults = Field(default_factory=CredentialDefaults)
    # Omitted: keep. Empty string: clear. Anything else: replace.
    nvd_api_key: str | None = Field(default=None, max_length=128)


def _row(session: Session) -> AppSettings:
    row = session.get(AppSettings, 1)
    if row is None:
        now = datetime.now(UTC)
        row = AppSettings(id=1, created_at=now, updated_at=now)
        session.add(row)
        session.commit()
        session.refresh(row)
    return row


def read(session: Session) -> dict[str, Any]:
    row = _row(session)
    network = NetworkDefaults(**{**BUILTIN_NETWORK, **(row.network_defaults or {})}).model_dump()
    creds_raw = row.credential_defaults or {}
    creds = CredentialDefaults(
        fallback=Login(**(creds_raw.get("fallback") or BUILTIN_FALLBACK)),
        by_type=creds_raw.get("by_type") or {},
        generate_strong=bool(creds_raw.get("generate_strong", False)),
    ).model_dump()
    return {
        "profile_name": row.profile_name,
        "profile_initials": row.profile_initials,
        "workspace_name": row.workspace_name,
        "network_defaults": network,
        "credential_defaults": creds,
        "builtin_network_defaults": BUILTIN_NETWORK,
        "builtin_fallback": BUILTIN_FALLBACK,
        "builtin_by_type": BUILTIN_BY_TYPE,
        "nvd_key_set": bool(row.nvd_api_key or get_settings().nvd_api_key),
        "untouched": row.updated_at == row.created_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def write(session: Session, payload: SettingsUpdate) -> dict[str, Any]:
    payload.network_defaults.check()
    row = _row(session)
    row.profile_name = payload.profile_name.strip()
    row.profile_initials = (payload.profile_initials or "").strip()[:3].upper() or None
    row.workspace_name = payload.workspace_name.strip()
    row.network_defaults = payload.network_defaults.model_dump()
    row.credential_defaults = payload.credential_defaults.model_dump()
    if payload.nvd_api_key is not None:
        row.nvd_api_key = payload.nvd_api_key.strip() or None
    now = datetime.now(UTC)
    # Coarse clocks (Windows ~15 ms) can return the creation instant again; an
    # explicit save must always read as "touched".
    if now <= row.created_at.replace(tzinfo=now.tzinfo):
        now = row.created_at.replace(tzinfo=now.tzinfo) + timedelta(microseconds=1)
    row.updated_at = now
    session.add(row)
    session.commit()
    return read(session)


def nvd_api_key() -> str | None:
    """The NVD key the CVE client should use: the saved one, else LABFORGE_NVD_API_KEY."""
    from sqlmodel import Session as _Session

    from labforge_core.models import get_engine

    try:
        with _Session(get_engine()) as session:
            row = session.get(AppSettings, 1)
            if row is not None and row.nvd_api_key:
                return row.nvd_api_key
    except Exception:
        pass
    return get_settings().nvd_api_key

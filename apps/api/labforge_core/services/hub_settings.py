"""Settings kept as small JSON documents: limits and the notification matrix.

Each document has a built-in default. Only what the user saved is stored; reading merges it over
the default, so a new field never breaks an older saved document.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, select

from labforge_core.models import HubSetting

# matrix key -> (label shown in Settings, event name used by webhooks and the event list)
NOTIFICATION_EVENTS: dict[str, tuple[str, str]] = {
    "build_finished": ("Build finished", "build.finished"),
    "build_failed": ("Build failed", "build.failed"),
    "machine_down": ("Machine down", "machine.down"),
    "scenario_step": ("Scenario step reached", "scenario.step"),
    "windows_eval": ("Windows eval expiring", "windows.eval"),
    "lab_idle": ("Lab paused for idle", "lab.idle"),
}
EVENT_TO_KEY = {event: key for key, (_, event) in NOTIFICATION_EVENTS.items()}
CHANNELS = ("in_app", "desktop", "webhook", "email")

# What is emitted today. The rest are in the matrix so the choice is kept, but nothing raises them yet.
EMITTED_EVENTS = ("build.finished", "build.failed", "machine.down", "lab.idle")

_DEFAULT_MATRIX: dict[str, dict[str, bool]] = {
    "build_finished": {"in_app": True, "desktop": True, "webhook": False, "email": False},
    "build_failed": {"in_app": True, "desktop": True, "webhook": True, "email": False},
    "machine_down": {"in_app": True, "desktop": False, "webhook": True, "email": False},
    "scenario_step": {"in_app": True, "desktop": False, "webhook": False, "email": False},
    "windows_eval": {"in_app": True, "desktop": True, "webhook": False, "email": False},
    "lab_idle": {"in_app": True, "desktop": False, "webhook": False, "email": False},
}


class NotificationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    matrix: dict[str, dict[str, bool]]


class IdleLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    minutes: int = Field(default=45, ge=5, le=1440)
    # None keeps stopped labs until the user deletes them.
    delete_stopped_days: int | None = Field(default=None, ge=1, le=3650)
    exclude_lab_ids: list[int] = Field(default_factory=list, max_length=200)


class Quota(BaseModel):
    """One row of the quota table. ``None`` means no limit; 0 means none allowed."""

    model_config = ConfigDict(extra="forbid")
    max_labs: int | None = Field(default=None, ge=0, le=1000)
    max_machines: int | None = Field(default=None, ge=0, le=1000)
    max_cpu: int | None = Field(default=None, ge=0, le=4096)
    max_ram_gb: int | None = Field(default=None, ge=0, le=65536)
    max_disk_gb: int | None = Field(default=None, ge=0, le=1_000_000)


class LimitSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idle: IdleLimits = Field(default_factory=IdleLimits)
    quota: Quota = Field(default_factory=Quota)


def _load(session: Session, key: str) -> dict[str, Any]:
    row = session.get(HubSetting, key)
    if row is None:
        return {}
    try:
        data = json.loads(row.value_json)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _save(session: Session, key: str, value: dict[str, Any]) -> None:
    row = session.get(HubSetting, key) or HubSetting(key=key)
    row.value_json = json.dumps(value)
    row.updated_at = datetime.now(UTC)
    session.add(row)
    session.commit()


# ------------------------------------------------------------------ limits


def _labs_kept(session: Session) -> list[tuple[int, Path | None]]:
    from labforge_core.models import Lab

    return [(lab.id or 0, Path(lab.workspace_path) if lab.workspace_path else None) for lab in session.exec(select(Lab)).all()]


def get_limits(session: Session) -> LimitSettings:
    """Saved limits. The idle switch, minutes and excluded labs come from the idle policy the labs list uses."""
    from labforge_core.services import lab_insights

    try:
        value = LimitSettings.model_validate(_load(session, "limits"))
    except ValueError:
        value = LimitSettings()
    live = lab_insights.idle_policy()["pause_after_minutes"]
    value.idle.enabled = live is not None
    if live is not None:
        value.idle.minutes = min(max(live, 5), 1440)
    value.idle.exclude_lab_ids = [lid for lid, ws in _labs_kept(session) if lab_insights.keep_running(ws)]
    return value


def put_limits(session: Session, value: LimitSettings) -> LimitSettings:
    from labforge_core.services import lab_insights

    lab_insights.set_idle_policy(value.idle.minutes if value.idle.enabled else None)
    wanted = set(value.idle.exclude_lab_ids)
    for lid, ws in _labs_kept(session):
        if ws is not None and ws.is_dir():
            lab_insights.set_keep_running(ws, lid in wanted)
    _save(session, "limits", value.model_dump())
    return get_limits(session)


# ------------------------------------------------------------------ notifications


def default_matrix() -> dict[str, dict[str, bool]]:
    return {k: dict(v) for k, v in _DEFAULT_MATRIX.items()}


def get_matrix(session: Session) -> dict[str, dict[str, bool]]:
    matrix = default_matrix()
    saved = _load(session, "notifications").get("matrix", {})
    if isinstance(saved, dict):
        for key, row in saved.items():
            if key in matrix and isinstance(row, dict):
                for ch in CHANNELS:
                    if isinstance(row.get(ch), bool):
                        matrix[key][ch] = row[ch]
    for row in matrix.values():
        row["email"] = False  # LabForge sends nothing off this computer
    return matrix


def put_matrix(session: Session, incoming: dict[str, dict[str, bool]]) -> dict[str, dict[str, bool]]:
    unknown = [k for k in incoming if k not in NOTIFICATION_EVENTS]
    if unknown:
        raise ValueError(f"unknown event: {', '.join(unknown)}")
    matrix = get_matrix(session)
    for key, row in incoming.items():
        bad = [c for c in row if c not in CHANNELS]
        if bad:
            raise ValueError(f"unknown channel: {', '.join(bad)}")
        if row.get("email"):
            raise ValueError("Email is not available: LabForge sends nothing off this computer.")
        matrix[key].update(row)
    _save(session, "notifications", {"matrix": matrix})
    return get_matrix(session)

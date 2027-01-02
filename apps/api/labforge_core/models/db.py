"""Database engine + SQLModel models."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import JSON, Column, Text
from sqlalchemy.engine import make_url
from sqlmodel import Field, Session, SQLModel, create_engine

from labforge_core.settings import get_settings


class StoredTopology(SQLModel, table=True):
    """A persisted user topology (saved canvas)."""

    __tablename__ = "topologies"

    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(index=True, unique=True)
    name: str
    description: str = ""
    payload_json: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def payload(self) -> dict:
        return json.loads(self.payload_json)


class Lab(SQLModel, table=True):
    """A provisioned lab instance launched by the agent."""

    __tablename__ = "labs"

    id: int | None = Field(default=None, primary_key=True)
    topology_slug: str = Field(index=True)
    name: str
    provider: str = "virtualbox"
    status: str = "pending"
    workspace_path: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class LabHeartbeat(SQLModel, table=True):
    """Append-only heartbeat row posted by the agent every ~10s while a lab
    is up. The dashboard reads the most-recent row per lab for status and
    the last N rows for the activity feed."""

    __tablename__ = "lab_heartbeats"

    id: int | None = Field(default=None, primary_key=True)
    lab_id: int = Field(index=True)
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    payload_json: str = Field(sa_column=Column(Text, nullable=False))

    def payload(self) -> dict:
        return json.loads(self.payload_json)


class WalkthroughProgress(SQLModel, table=True):
    """Per-lab walkthrough state: how far the student got, when each step was verified.
    One row per (lab, stage index, step index). The absence of a row means "not started"."""

    __tablename__ = "walkthrough_progress"

    id: int | None = Field(default=None, primary_key=True)
    lab_id: int = Field(index=True)
    stage_index: int
    step_index: int
    verified_at: datetime | None = None
    completed_at: datetime | None = None
    note: str = Field(default="", sa_column=Column(Text, nullable=False))


class AppSettings(SQLModel, table=True):
    """Single-row workspace settings: profile, network and password defaults, NVD key.

    Always row id 1. ``network_defaults`` and ``credential_defaults`` hold only what the user
    changed; ``services.app_settings`` merges the built-in values on top when reading.
    """

    __tablename__ = "app_settings"

    id: int = Field(default=1, primary_key=True)
    profile_name: str = ""
    profile_initials: str | None = None
    workspace_name: str = "My workspace"
    network_defaults: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    credential_defaults: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    nvd_api_key: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CatalogOverride(SQLModel, table=True):
    """A per vendor change to the catalog: hide it, and or pin the container image its nodes use.

    One row per vendor the user changed. No row means the vendor is shown and uses its own image.
    """

    __tablename__ = "catalog_overrides"

    vendor_id: str = Field(primary_key=True, max_length=64)
    hidden: bool = False
    pinned_image: str | None = Field(default=None, max_length=256)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


@lru_cache(maxsize=1)
def get_engine():
    settings = get_settings()
    is_sqlite = settings.database_url.startswith("sqlite")
    # timeout: wait up to 30 s for a writer instead of failing at once with "database is locked".
    connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
    # The dashboard polls several endpoints (labs list, heartbeat, build/log,
    # node-log x N, wifi-scenario) every few seconds across multiple open
    # tabs. SQLAlchemy's default pool (5 + 10 overflow = 15) is sized for a
    # typical web app's DB-bound requests, not this poll volume — raised here
    # as a safety margin. The real fix for the pool actually running out
    # (QueuePool ... timed out cascading into unrelated endpoints) is that
    # slow subprocess-backed endpoints must not hold a pooled connection open
    # across a 60-90s `vagrant ssh` call; see `_lookup_lab` in
    # api/routers/labs.py. SQLite file connections are cheap, so a larger
    # pool here costs little even when unused.
    pool_kwargs = {"pool_size": 20, "max_overflow": 20} if is_sqlite else {}
    engine = create_engine(settings.database_url, echo=False, connect_args=connect_args, **pool_kwargs)
    if is_sqlite:
        _make_sqlite_folder(settings.database_url)
        _tune_sqlite(engine)
    return engine


def _make_sqlite_folder(url: str) -> None:
    """SQLite creates its file but not the folder around it. Without this, a database path in a
    folder that does not exist yet stops the API at startup with 'unable to open database file'."""
    database = make_url(url).database
    if not database or database == ":memory:" or database.startswith("file:"):
        return
    Path(database).parent.mkdir(parents=True, exist_ok=True)


def _tune_sqlite(engine) -> None:
    """Write-ahead logging lets readers and one writer work at the same time, which is what a
    dashboard polling many endpoints while heartbeats arrive needs. Without it a heartbeat write
    blocks every read and the API reports 'database is locked' under load."""
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record) -> None:
        cur = dbapi_connection.cursor()
        try:
            # This switch does not wait for another connection that is writing; it fails at once.
            # It only matters for a new database: once switched, the file stays that way.
            for left in range(50, -1, -1):
                try:
                    cur.execute("PRAGMA journal_mode=WAL")
                    break
                except sqlite3.OperationalError:
                    if not left:
                        raise
                    time.sleep(0.1)
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=30000")
        finally:
            cur.close()


def purge_lab_rows(session: Session, lab_id: int) -> None:
    """Remove everything keyed on a lab id. SQLite hands a deleted lab's id to the next lab, so
    rows left behind would show up as that lab's own history."""
    from sqlalchemy import delete

    session.exec(delete(LabHeartbeat).where(LabHeartbeat.lab_id == lab_id))  # type: ignore[call-overload,arg-type]
    session.exec(delete(EventRecord).where(EventRecord.lab_id == lab_id))  # type: ignore[call-overload,arg-type]
    session.exec(delete(WalkthroughProgress).where(WalkthroughProgress.lab_id == lab_id))  # type: ignore[call-overload,arg-type]


def create_db_and_tables() -> None:
    """Create tables. In production, run Alembic migrations instead by
    setting ``LABFORGE_USE_ALEMBIC=1`` and running ``alembic upgrade head``
    out of band — this function then becomes a no-op so create_all doesn't
    fight the migration history.
    """
    import os
    if os.environ.get("LABFORGE_USE_ALEMBIC") == "1":
        return
    SQLModel.metadata.create_all(get_engine())


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


class TopologyVersion(SQLModel, table=True):
    """One saved state of a topology, kept so an earlier one can be compared and restored."""

    __tablename__ = "topology_versions"

    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(index=True)
    payload_json: str = Field(sa_column=Column(Text, nullable=False))
    summary: str = ""
    label: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AuditEvent(SQLModel, table=True):
    """One thing someone did through the API: launched a lab, took a snapshot, injected a fault."""

    __tablename__ = "audit_events"

    id: int | None = Field(default=None, primary_key=True)
    at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    action: str = Field(index=True)
    target: str = ""
    details: str = ""
    lab_id: int | None = Field(default=None, index=True)
    source_ip: str = ""
    extra_json: str = Field(default="{}", sa_column=Column(Text, nullable=False))


class HealthRun(SQLModel, table=True):
    """One health check of one template: its checks, how long they took and why they failed."""

    __tablename__ = "health_runs"

    id: int | None = Field(default=None, primary_key=True)
    template_id: str = Field(index=True)
    template_name: str = ""
    trigger: str = "manual"
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    finished_at: datetime | None = None
    duration_s: float = 0.0
    status: str = "running"
    passed: int = 0
    total: int = 0
    reason: str = ""
    steps_json: str = Field(default="[]", sa_column=Column(Text, nullable=False))
    log: str = Field(default="", sa_column=Column(Text, nullable=False))


class HealthConfig(SQLModel, table=True):
    """When the nightly health check runs. One row."""

    __tablename__ = "health_config"

    id: int = Field(default=1, primary_key=True)
    run_at: str = "02:00"
    enabled: bool = True
    last_batch_date: str = ""


class LocalSource(SQLModel, table=True):
    """A folder on this computer that holds templates, roles, scenarios or packs.

    Only folders are supported: nothing is cloned or downloaded. ``counts_json`` is what the last
    scan found, ``signature`` what ``git`` said about the folder's last commit (when it is a repo).
    """

    __tablename__ = "local_sources"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    path: str = Field(index=True, unique=True, max_length=4096)
    enabled: bool = True
    require_signed: bool = False
    # none (not a git folder or no commit) | unsigned | signed | bad
    signature: str = "none"
    signer: str = ""
    branch: str = ""
    counts_json: str = Field(default="{}", sa_column=Column(Text, nullable=False))
    problem: str = ""
    last_sync_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ApiToken(SQLModel, table=True):
    """A token for the local API. Only a hash is kept; the token itself is shown once."""

    __tablename__ = "api_tokens"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    token_hash: str = Field(index=True, unique=True, max_length=64)
    hint: str = Field(default="", max_length=16)
    scopes_json: str = Field(default="[]", sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_used_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None


class Webhook(SQLModel, table=True):
    """A local URL that gets a POST when one of its events happens."""

    __tablename__ = "webhooks"

    id: int | None = Field(default=None, primary_key=True)
    url: str = Field(max_length=2048)
    events_json: str = Field(default="[]", sa_column=Column(Text, nullable=False))
    enabled: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WebhookDelivery(SQLModel, table=True):
    """One attempt to deliver an event to a webhook: what was sent and what came back."""

    __tablename__ = "webhook_deliveries"

    id: int | None = Field(default=None, primary_key=True)
    webhook_id: int = Field(index=True)
    at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    event: str = ""
    status: int | None = None
    ok: bool = False
    error: str = ""
    duration_ms: int = 0
    request_body: str = Field(default="", sa_column=Column(Text, nullable=False))
    response_body: str = Field(default="", sa_column=Column(Text, nullable=False))


class HubSetting(SQLModel, table=True):
    """Small settings kept as JSON by key: limits, the notification matrix, provider details."""

    __tablename__ = "hub_settings"

    key: str = Field(primary_key=True, max_length=64)
    value_json: str = Field(default="{}", sa_column=Column(Text, nullable=False))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EventRecord(SQLModel, table=True):
    """Something that happened in LabForge: a build finished, a machine went down.

    ``notify`` is true when the in-app channel was on for the event, so it shows in the bell.
    """

    __tablename__ = "event_records"

    id: int | None = Field(default=None, primary_key=True)
    at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    event: str = Field(index=True, max_length=40)
    title: str = ""
    detail: str = ""
    lab_id: int | None = None
    link: str = ""
    notify: bool = True
    read: bool = False

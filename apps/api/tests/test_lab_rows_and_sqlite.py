"""A reused lab id must not inherit the old lab's history, and SQLite must run in WAL mode."""

from __future__ import annotations

import json
import sqlite3
import threading

from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from labforge_core.models import EventRecord, Lab, LabHeartbeat, purge_lab_rows


def test_purge_removes_only_that_labs_rows():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(LabHeartbeat(lab_id=2, payload_json=json.dumps({"a": 1})))
        s.add(LabHeartbeat(lab_id=3, payload_json=json.dumps({"a": 1})))
        s.add(EventRecord(event="x", lab_id=2))
        s.add(EventRecord(event="y", lab_id=None))
        s.commit()
        purge_lab_rows(s, 2)
        s.commit()
        assert [h.lab_id for h in s.exec(select(LabHeartbeat))] == [3]
        assert [e.event for e in s.exec(select(EventRecord))] == ["y"]


def test_the_real_engine_uses_wal_and_a_busy_timeout(tmp_path, monkeypatch):
    from labforge_core.models import db
    from labforge_core.settings import get_settings

    monkeypatch.setenv("LABFORGE_DATABASE_URL", f"sqlite:///{tmp_path / 'x.db'}")
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    try:
        with db.get_engine().connect() as conn:
            assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
            assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 30000
    finally:
        db.get_engine.cache_clear()
        get_settings.cache_clear()


def test_opening_a_new_database_waits_for_another_writer(tmp_path):
    from labforge_core.models.db import _tune_sqlite

    path = tmp_path / "x.db"
    other = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    other.execute("CREATE TABLE t (x)")
    other.execute("BEGIN IMMEDIATE")
    threading.Timer(0.5, lambda: other.execute("COMMIT")).start()
    engine = create_engine(f"sqlite:///{path}")
    _tune_sqlite(engine)
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
    other.close()


def test_lab_rows_helper_ignores_labs_table():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Lab(id=5, topology_slug="a", name="A", provider="docker"))
        s.commit()
        purge_lab_rows(s, 5)
        s.commit()
        assert s.get(Lab, 5) is not None


def test_nothing_reads_the_database_after_the_app_has_stopped():
    from fastapi.testclient import TestClient

    from labforge_core.api.main import app

    ours = {"event-watcher", "health-scheduler", "idle-pause"}
    with TestClient(app):
        assert ours <= {t.name for t in threading.enumerate()}
    assert not ours & {t.name for t in threading.enumerate()}

"""Tiny tests for the three Round 9 findings."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from labforge_core.api.routers.labs import _reconcile_stale_statuses
from labforge_core.models.db import Lab
from labforge_core.services import images


def test_windows_bases_are_in_the_catalog_even_without_a_bundled_template():
    cat = images.catalog()
    for base in ("windows-10", "windows-11", "windows-server-2019", "windows-server-2022"):
        if base in images.WINDOWS_BASES:
            assert base in cat, base
            assert cat[base].kind == "windows-base"


def test_a_running_container_promotes_a_stale_stopped_lab_to_running(tmp_path, monkeypatch):
    class FakeSession:
        def __init__(self): self.committed = False
        def add(self, _): pass
        def commit(self): self.committed = True

    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / ".labforge-project").write_text("lf1-abcd-x", encoding="utf-8")

    monkeypatch.setattr("labforge_core.services.docker_runtime.running_count", lambda _: 2)
    lab = Lab(status="stopped", workspace_path=str(workspace), updated_at=datetime.now(UTC))
    session = FakeSession()
    _reconcile_stale_statuses(session, [lab])
    assert lab.status == "running" and session.committed


def test_a_building_lab_whose_sentinels_say_succeeded_moves_to_running(tmp_path, monkeypatch):
    class FakeSession:
        def __init__(self): self.committed = False
        def add(self, _): pass
        def commit(self): self.committed = True

    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setattr(
        "labforge_core.services.build_runner.read_build_status",
        lambda _: {"phase": "succeeded", "exit_code": 0, "finished_at": "now", "pid": None},
    )
    lab = Lab(status="building", workspace_path=str(workspace), updated_at=datetime.now(UTC))
    session = FakeSession()
    _reconcile_stale_statuses(session, [lab])
    assert lab.status == "running" and session.committed


def test_a_lab_with_no_workspace_is_left_alone(tmp_path):
    class FakeSession:
        def __init__(self): self.committed = False
        def add(self, _): raise AssertionError("should not add")
        def commit(self): raise AssertionError("should not commit")

    lab = Lab(status="stopped", workspace_path=str(tmp_path / "no-such"))
    _reconcile_stale_statuses(FakeSession(), [lab])
    assert lab.status == "stopped"


def test_daemon_counts_installing_windows_as_live():
    from labforge_agent import daemon

    # Fake out the compose ps so we exercise the derivation alone.
    fake_rows = [{"State": "running", "Health": "", "Service": "win", "Name": "p-win-1", "Image": "dockurr/windows:latest"}]
    from unittest.mock import patch

    with (
        patch.object(daemon, "_compose_project", return_value="p"),
        patch.object(daemon, "_windows_ready", return_value=False),
        patch.object(daemon.subprocess, "run") as run,
    ):
        run.return_value = type("P", (), {"returncode": 0, "stdout": "\n".join(__import__("json").dumps(r) for r in fake_rows), "stderr": ""})
        lab_status, vms = daemon._compose_status(Path("/tmp"))
    assert vms[0]["state"] == "installing"
    assert lab_status == "partial"

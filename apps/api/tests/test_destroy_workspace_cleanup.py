"""Workspace teardown has to clear root-owned files too.

Wazuh labs mount ./wazuh-certs into containers that write files there as
root; the samba-share role is the same shape. On Linux a non-root API
process can't delete those files with shutil.rmtree, so the folder stays,
and because lab ids are reused the next build inherits stale .ready /
.secadmin-ready markers (observed on docker-labs run 51855335284, 3 of 13
jobs). force_clean_workspace covers both cases; destroy_lab now reports
destroy_failed when it can't, and start_build refuses to build on top of
a dirty folder.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from labforge_core.services import build_runner, docker_runtime


def test_force_clean_workspace_fast_path(tmp_path: Path) -> None:
    ws = tmp_path / "lab"
    ws.mkdir()
    (ws / "a.txt").write_text("x")
    (ws / "sub").mkdir()
    (ws / "sub" / "b.txt").write_text("y")

    ok, why = docker_runtime.force_clean_workspace(ws)

    assert ok, why
    assert not ws.exists()


def test_force_clean_workspace_missing_folder_is_ok(tmp_path: Path) -> None:
    ws = tmp_path / "nope"
    ok, why = docker_runtime.force_clean_workspace(ws)
    assert ok
    assert "already" in why


def test_force_clean_workspace_falls_back_to_docker_when_rmtree_cant_finish(
    tmp_path: Path,
) -> None:
    """If rmtree leaves the folder behind, the Docker fallback runs."""
    ws = tmp_path / "wazuh-like"
    ws.mkdir()
    (ws / ".ready").write_text("root-only")

    recorded: dict[str, object] = {}

    class FakeProc:
        def __init__(self) -> None:
            self.returncode = 0
            self.stdout = ""
            self.stderr = ""

    def fake_rmtree(path, ignore_errors: bool = False) -> None:
        # Simulate the Linux root-owned case: rmtree is silent but leaves the
        # folder present with its contents intact.
        recorded["rmtree_called"] = True

    def _rm_ws_contents() -> None:
        # Direct unlink, not shutil (which is patched above).
        for entry in list(ws.rglob("*")):
            if entry.is_file() or entry.is_symlink():
                entry.unlink()
        for entry in sorted(ws.rglob("*"), key=lambda p: -len(str(p))):
            if entry.is_dir():
                entry.rmdir()
        ws.rmdir()

    def fake_run(args, *, cwd=None, timeout=30):
        recorded.setdefault("runs", []).append(args)
        if args[:3] == ["docker", "image", "ls"]:
            p = FakeProc()
            p.stdout = "busybox:latest\n"
            return p
        if args[:2] == ["docker", "run"]:
            _rm_ws_contents()
            return FakeProc()
        raise AssertionError(f"unexpected docker call: {args}")

    with patch.object(docker_runtime, "docker_available", return_value=True), \
         patch("shutil.rmtree", side_effect=fake_rmtree), \
         patch.object(docker_runtime, "_run", side_effect=fake_run):
        ok, why = docker_runtime.force_clean_workspace(ws)

    assert ok, why
    # rmtree was tried before the docker fallback.
    assert recorded.get("rmtree_called") is True
    runs = recorded.get("runs") or []
    assert any(r[:3] == ["docker", "image", "ls"] for r in runs)
    assert any(
        r[:2] == ["docker", "run"] and "--network" in r and "none" in r for r in runs
    )
    # The folder no longer exists.
    assert not ws.exists()


def test_force_clean_workspace_reports_failure_when_docker_cant_help(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "stuck"
    ws.mkdir()
    (ws / ".ready").write_text("root-only")

    def fake_rmtree(path, ignore_errors: bool = False) -> None:
        return  # leave folder as-is

    with patch.object(docker_runtime, "docker_available", return_value=False), \
         patch("shutil.rmtree", side_effect=fake_rmtree):
        ok, why = docker_runtime.force_clean_workspace(ws)

    assert not ok
    assert "docker" in why.lower()


def test_destroy_lab_raises_destroy_failed_when_cleanup_cant_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """destroy_lab must surface destroy_failed, not quietly leave the folder."""
    from sqlmodel import Session, SQLModel, create_engine

    from labforge_core.models.db import Lab

    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    ws = tmp_path / "wazuh-lab-1"
    ws.mkdir()
    (ws / ".ready").write_text("x")
    # Make it look like a Docker lab by dropping a compose file.
    (ws / "docker-compose.yml").write_text("version: '3'\n")
    (ws / ".labforge-project").write_text("lf1-aaaa-wazuh\n")

    with Session(engine) as session:
        lab = Lab(
            topology_slug="wazuh",
            name="wazuh",
            provider="docker",
            status="succeeded",
            workspace_path=str(ws),
        )
        session.add(lab)
        session.commit()
        session.refresh(lab)

        monkeypatch.setattr(
            build_runner, "read_build_status", lambda w: {"phase": "succeeded"}
        )
        monkeypatch.setattr(build_runner, "runtime_of", lambda w: "docker")
        monkeypatch.setattr(build_runner, "_stop_daemon", lambda w: None)
        monkeypatch.setattr(build_runner, "purge_lab_rows", lambda s, lab_id: None)

        class OkTeardown:
            ok = True
            error = None

        monkeypatch.setattr(
            build_runner.docker_runtime, "teardown", lambda w: OkTeardown()
        )
        monkeypatch.setattr(
            build_runner.docker_runtime,
            "force_clean_workspace",
            lambda w: (False, "root cleanup container timed out"),
        )

        with pytest.raises(build_runner.DestroyFailed) as exc_info:
            build_runner.destroy_lab(lab, session)
        assert "could not be removed" in str(exc_info.value)
        # Workspace is still there, lab is marked destroy_failed and NOT deleted.
        assert ws.exists()
        session.refresh(lab)
        assert lab.status == "destroy_failed"


def test_force_clean_is_scoped_to_the_lab_workspace(tmp_path: Path) -> None:
    """The docker run command only mounts the lab folder, with --network none."""
    ws = tmp_path / "sensitive"
    ws.mkdir()
    (ws / ".ready").write_text("x")

    recorded_args: list[list[str]] = []

    class FakeProc:
        returncode = 0
        stdout = "busybox:latest\n"
        stderr = ""

    def fake_rmtree(path, ignore_errors: bool = False) -> None:
        return

    def fake_run(args, *, cwd=None, timeout=30):
        recorded_args.append(args)
        if args[:3] == ["docker", "image", "ls"]:
            return FakeProc()
        if args[:2] == ["docker", "run"]:
            # Pretend it worked so we can inspect the arg list; delete
            # directly since shutil is patched out above.
            for entry in list(ws.rglob("*")):
                if entry.is_file() or entry.is_symlink():
                    entry.unlink()
            for entry in sorted(ws.rglob("*"), key=lambda p: -len(str(p))):
                if entry.is_dir():
                    entry.rmdir()
            if ws.exists():
                ws.rmdir()
            p = FakeProc()
            p.stdout = ""
            return p
        raise AssertionError(args)

    with patch.object(docker_runtime, "docker_available", return_value=True), \
         patch("shutil.rmtree", side_effect=fake_rmtree), \
         patch.object(docker_runtime, "_run", side_effect=fake_run):
        docker_runtime.force_clean_workspace(ws)

    run_args = next(a for a in recorded_args if a[:2] == ["docker", "run"])
    # --network none, --rm, -u 0, only one -v, mounting this workspace.
    assert "--rm" in run_args
    assert run_args[run_args.index("--network") : run_args.index("--network") + 2] == ["--network", "none"]
    assert run_args[run_args.index("-u") : run_args.index("-u") + 2] == ["-u", "0"]
    mounts = [run_args[i + 1] for i, a in enumerate(run_args) if a == "-v"]
    assert len(mounts) == 1
    assert mounts[0].startswith(str(ws.resolve()) + ":")
    # The in-container delete is scoped to /w.
    cmd_tail = run_args[run_args.index("-c") + 1]
    assert cmd_tail == "find /w -mindepth 1 -delete"

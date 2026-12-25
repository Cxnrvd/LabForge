"""Workspace teardown has to clear root-owned files, pick the right image,
wait for the daemon, and refuse paths outside the workspace root.

The three Wazuh labs on docker-labs run 51855335284 came up "partial" on
rebuild because ./wazuh-certs is mounted into containers that write there
as root; on Linux the non-root API process can't delete those files with
shutil.rmtree, so the folder stayed and the next build inherited stale
.ready / .secadmin-ready markers. force_clean_workspace covers that case;
destroy_lab now reports destroy_failed when it can't, and start_build
refuses to build on top of a dirty folder.

Follow-ups on the owner's part-A review:
- cleanup container uses one of the lab's own compose-declared images,
  not any image on the host
- refuses to touch a path outside workspace_root
- retries rmtree before falling back (Windows held-open file case)
- destroy_lab waits for the heartbeat daemon pid to exit first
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


def test_force_clean_workspace_refuses_path_outside_workspace_root(
    tmp_path: Path,
) -> None:
    ws_root = tmp_path / "workspaces"
    ws_root.mkdir()
    victim = tmp_path / "not-a-lab"
    victim.mkdir()
    (victim / "important.txt").write_text("keep me")

    ok, why = docker_runtime.force_clean_workspace(victim, workspace_root=ws_root)

    assert not ok
    assert "not inside the workspace root" in why
    assert (victim / "important.txt").exists()


def test_force_clean_workspace_rmtree_retries_before_docker_fallback(
    tmp_path: Path,
) -> None:
    """Windows: a file is briefly held open; rmtree retries and clears it."""
    ws = tmp_path / "held-open"
    ws.mkdir()
    (ws / ".labforge-agent.log").write_text("x")

    calls = {"n": 0}

    def flaky_rmtree(path, ignore_errors: bool = False) -> None:
        calls["n"] += 1
        # First two attempts: do nothing (file held open). Third: delete.
        if calls["n"] >= 3:
            for entry in list(ws.rglob("*")):
                if entry.is_file():
                    entry.unlink()
            if ws.exists():
                ws.rmdir()

    with patch("shutil.rmtree", side_effect=flaky_rmtree):
        ok, why = docker_runtime.force_clean_workspace(
            ws, rmtree_retries=5, timeout=1
        )

    assert ok, why
    assert "retries" in why
    assert not ws.exists()


def test_force_clean_workspace_uses_a_lab_image_not_any_image(
    tmp_path: Path,
) -> None:
    """Fallback must use one of the compose-declared images, not e.g. postgres."""
    ws = tmp_path / "wazuh-like"
    ws.mkdir()
    (ws / ".ready").write_text("root-only")
    (ws / "docker-compose.yml").write_text(
        "services:\n"
        "  wazuh-manager:\n"
        "    image: wazuh/wazuh-manager:4.7.3\n"
        "  wazuh-indexer:\n"
        "    image: wazuh/wazuh-indexer:4.7.3\n"
    )

    recorded: list[list[str]] = []

    class FakeProc:
        def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def fake_rmtree(path, ignore_errors: bool = False) -> None:
        return

    def fake_run(args, *, cwd=None, timeout=30):
        recorded.append(args)
        if args[:3] == ["docker", "image", "inspect"]:
            return FakeProc(returncode=0)
        if args[:2] == ["docker", "run"]:
            # Direct unlink since shutil is patched.
            for entry in list(ws.rglob("*")):
                if entry.is_file() or entry.is_symlink():
                    entry.unlink()
            for entry in sorted(ws.rglob("*"), key=lambda p: -len(str(p))):
                if entry.is_dir():
                    entry.rmdir()
            if ws.exists():
                ws.rmdir()
            return FakeProc(returncode=0)
        raise AssertionError(args)

    with patch.object(docker_runtime, "docker_available", return_value=True), \
         patch("shutil.rmtree", side_effect=fake_rmtree), \
         patch.object(docker_runtime, "_run", side_effect=fake_run):
        ok, why = docker_runtime.force_clean_workspace(ws, rmtree_retries=1, timeout=1)

    assert ok, why
    run_args = next(a for a in recorded if a[:2] == ["docker", "run"])
    # The image the fallback used is one the compose file declared.
    image = run_args[-3]  # args: ..., -v mount, image, -c, "find..."
    assert image in ("wazuh/wazuh-manager:4.7.3", "wazuh/wazuh-indexer:4.7.3")
    # Scope is correct.
    assert "--rm" in run_args
    assert run_args[run_args.index("--network") : run_args.index("--network") + 2] == ["--network", "none"]
    assert run_args[run_args.index("-u") : run_args.index("-u") + 2] == ["-u", "0"]
    mounts = [run_args[i + 1] for i, a in enumerate(run_args) if a == "-v"]
    assert len(mounts) == 1
    assert mounts[0].startswith(str(ws.resolve()) + ":")
    cmd_tail = run_args[run_args.index("-c") + 1]
    assert cmd_tail == "find /w -mindepth 1 -delete"


def test_force_clean_workspace_tries_next_image_if_first_has_no_shell(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "noshell-first"
    ws.mkdir()
    (ws / ".ready").write_text("x")
    (ws / "docker-compose.yml").write_text(
        "services:\n"
        "  a:\n"
        "    image: distroless/empty:1\n"
        "  b:\n"
        "    image: nginx:alpine\n"
    )

    attempts: list[str] = []

    class FakeProc:
        def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def fake_rmtree(path, ignore_errors: bool = False) -> None:
        return

    def fake_run(args, *, cwd=None, timeout=30):
        if args[:3] == ["docker", "image", "inspect"]:
            return FakeProc(returncode=0)
        if args[:2] == ["docker", "run"]:
            # args[-3] is the image. First (distroless) exits non-zero; second
            # (nginx:alpine) succeeds and clears the folder.
            image = args[-3]
            attempts.append(image)
            if "distroless" in image:
                return FakeProc(returncode=127, stderr='exec: "sh": executable file not found')
            # Clear it.
            for entry in list(ws.rglob("*")):
                if entry.is_file():
                    entry.unlink()
            for entry in sorted(ws.rglob("*"), key=lambda p: -len(str(p))):
                if entry.is_dir():
                    entry.rmdir()
            if ws.exists():
                ws.rmdir()
            return FakeProc(returncode=0)
        raise AssertionError(args)

    with patch.object(docker_runtime, "docker_available", return_value=True), \
         patch("shutil.rmtree", side_effect=fake_rmtree), \
         patch.object(docker_runtime, "_run", side_effect=fake_run):
        ok, why = docker_runtime.force_clean_workspace(ws, rmtree_retries=1, timeout=1)

    assert ok, why
    assert attempts[0].startswith("distroless/")
    assert attempts[1] == "nginx:alpine"


def test_force_clean_workspace_without_docker_names_blocking_file(
    tmp_path: Path,
) -> None:
    """VM labs: no Docker available. Message names what's still there."""
    ws = tmp_path / "vm-stuck"
    ws.mkdir()
    (ws / ".labforge-agent.log").write_text("x")

    def no_op_rmtree(path, ignore_errors: bool = False) -> None:
        return

    with patch.object(docker_runtime, "docker_available", return_value=False), \
         patch("shutil.rmtree", side_effect=no_op_rmtree):
        ok, why = docker_runtime.force_clean_workspace(ws, rmtree_retries=1, timeout=1)

    assert not ok
    assert ".labforge-agent.log" in why


def test_start_build_does_not_leave_a_stuck_lab_when_dirty_folder_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Items 1: the dirty-folder bailout must remove the half-created lab row."""
    from sqlmodel import Session, SQLModel, create_engine

    from labforge_core.models.db import Lab

    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    root = tmp_path / "workspaces"
    root.mkdir()

    class _Topo:
        name = "basic-ad"
        provider = type("P", (), {"value": "virtualbox"})
        network_cidr = "192.168.95.0/24"

    # The dirty folder: an older build left root-owned files here.
    workspace = root / "basic-ad-1"
    workspace.mkdir()
    (workspace / ".ready").write_text("x")

    monkeypatch.setattr(build_runner, "_slug", lambda n: "basic-ad")
    monkeypatch.setattr(build_runner, "hostenv", type("H", (), {"provider_problem": staticmethod(lambda p: None)}))
    monkeypatch.setattr(build_runner, "_live_labs_named", lambda s, slug: [])
    monkeypatch.setattr(build_runner, "purge_lab_rows", lambda s, lab_id: None)
    monkeypatch.setattr(
        build_runner.docker_runtime,
        "force_clean_workspace",
        lambda w, **kw: (False, "docker not available"),
    )

    class P:
        value = "virtualbox"

    import dataclasses

    @dataclasses.dataclass
    class Topo:
        name: str = "basic-ad"
        provider: object = P
        network_cidr: str = "192.168.95.0/24"
        nodes: list = dataclasses.field(default_factory=list)
        edges: list = dataclasses.field(default_factory=list)

    # Set provider enum used in start_build.
    monkeypatch.setattr(build_runner, "Provider", type("E", (), {"DOCKER": "docker"}))

    with Session(engine) as session:
        with pytest.raises(build_runner.BuildPrereqError):
            build_runner.start_build(
                Topo(),  # type: ignore[arg-type]
                session,
                workspace_root=root,
            )
        # No "building" lab row left behind.
        from sqlmodel import select as _select
        rows = session.exec(_select(Lab)).all()
        assert rows == [], f"stuck lab row left: {rows}"


def test_wait_for_daemon_exit_waits_until_pid_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Items 2: destroy_lab must wait for the daemon pid to exit before
    rmtreeing the folder (Windows holds .labforge-agent.log open)."""
    ws = tmp_path / "lab"
    ws.mkdir()
    (ws / build_runner.DAEMON_PID).write_text("4242\n")

    alive_calls = {"n": 0}

    def fake_alive(pid: int) -> bool:
        alive_calls["n"] += 1
        return alive_calls["n"] < 3  # alive on calls 1 and 2, gone on call 3

    monkeypatch.setattr(build_runner, "is_pid_alive", fake_alive)

    import time as _time
    start = _time.monotonic()
    build_runner._wait_for_daemon_exit(ws, timeout=2.0)
    elapsed = _time.monotonic() - start

    assert alive_calls["n"] >= 3
    assert elapsed < 2.0  # didn't hit the timeout

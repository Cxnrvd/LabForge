"""The script sent to a container must reach it with plain newlines, on every OS."""
from __future__ import annotations

import subprocess
from pathlib import Path

from labforge_core.services import docker_runtime, pack_verify


def test_docker_exec_sends_bytes_without_carriage_returns(monkeypatch, tmp_path: Path) -> None:
    seen: dict[str, object] = {}

    def fake_run(argv, **kw):
        seen["input"] = kw["input"]
        seen["text"] = kw.get("text")
        return subprocess.CompletedProcess(argv, 0, b"ok\n", b"")

    monkeypatch.setattr(docker_runtime, "read_project", lambda _w: "proj")
    monkeypatch.setattr(pack_verify.subprocess, "run", fake_run)
    proc = pack_verify._run_docker(tmp_path, "web", "echo a\necho b\n", 5)
    assert seen["input"] == b"echo a\necho b\n"
    assert not seen["text"]
    assert proc.stdout == "ok\n" and proc.returncode == 0

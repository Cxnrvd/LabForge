"""A download that breaks off is tried again; every other failure is final."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from labforge_core.services import build_runner

FAKE = """import pathlib, sys
runs = pathlib.Path("runs"); n = int(runs.read_text()) + 1 if runs.exists() else 1
runs.write_text(str(n))
if n <= int(sys.argv[1]):
    print(sys.argv[2]); sys.exit(1)
print("started")
"""


@pytest.mark.parametrize(
    ("failures", "message", "command", "code", "runs"),
    [
        (1, "failed to copy: httpReadSeeker: unexpected EOF", ["compose", "up"], "0", "2"),
        (2, "read tcp 10.0.0.2:5123->1.2.3.4:443: read: connection reset by peer", ["compose", "up"], "0", "3"),
        (9, "net/http: TLS handshake timeout", ["compose", "up"], "1", "3"),
        (1, "manifest unknown", ["compose", "up"], "1", "1"),
        (1, "dependency failed to start: container x is unhealthy", ["compose", "up"], "1", "1"),
        (1, "unexpected EOF", ["vagrant", "up"], "1", "1"),
    ],
)
def test_only_a_broken_download_is_repeated(
    tmp_path: Path, failures: int, message: str, command: list[str], code: str, runs: str
) -> None:
    (tmp_path / "fake.py").write_text(FAKE, encoding="utf-8")
    shim = tmp_path / "shim.py"
    shim.write_text(build_runner._BUILD_SHIM, encoding="utf-8")
    argv = [sys.executable, "fake.py", str(failures), message, *command]
    out = subprocess.run(
        [sys.executable, str(shim), str(tmp_path), json.dumps(argv)],
        capture_output=True, text=True, check=True, env={**os.environ, "LABFORGE_PULL_WAIT": "0"},
    ).stdout
    assert (tmp_path / ".build.exit").read_text().split()[0] == code
    assert (tmp_path / "runs").read_text() == runs
    assert out.count("a download broke off") == int(runs) - 1

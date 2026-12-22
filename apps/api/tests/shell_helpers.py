"""Helpers for tests that run shell text on this computer.

Windows rewrites newlines to CRLF when text goes through a pipe in text mode, and a POSIX shell
then fails on the carriage returns. ``run_sh`` sends bytes, so the shell sees what the test wrote.
Tests that need a real POSIX system (``/etc/hosts``, file modes) use ``needs_posix``.
"""
from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence

import pytest

needs_posix = pytest.mark.skipif(os.name == "nt", reason="runs a script that needs a POSIX system")


def run_sh(argv: Sequence[str], script: str, *, timeout: float | None = None,
           check: bool = False) -> subprocess.CompletedProcess[str]:
    raw = subprocess.run(list(argv), input=script.encode("utf-8"), capture_output=True,
                         timeout=timeout, check=check)
    return subprocess.CompletedProcess(
        raw.args, raw.returncode,
        raw.stdout.decode("utf-8", errors="replace"), raw.stderr.decode("utf-8", errors="replace"))

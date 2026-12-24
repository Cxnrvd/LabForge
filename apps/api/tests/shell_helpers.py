"""Helpers for tests that run shell text on this computer.

Windows rewrites newlines to CRLF when text goes through a pipe in text mode, and a POSIX shell
then fails on the carriage returns. ``run_sh`` sends bytes, so the shell sees what the test wrote.
Tests that need a real POSIX system (``/etc/hosts``, file modes) use ``needs_posix``.
Tests that need a working POSIX shell (``sh``/``bash``) on this host use ``needs_posix_sh``: on
Windows, the Microsoft Store WSL launcher stub at ``WindowsApps\\bash.EXE`` resolves on PATH but
cannot parse scripts correctly from stdin; those tests skip there even when ``shutil.which`` finds
something.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence

import pytest

needs_posix = pytest.mark.skipif(os.name == "nt", reason="runs a script that needs a POSIX system")


def _is_wsl_launcher_stub(path: str) -> bool:
    """The Microsoft Store WSL launcher stub sits under WindowsApps/ or System32/. It exists on
    every Windows 10/11 box but is not a real POSIX shell: `bash -n <script>` returns bogus
    syntax errors when WSL is shut down, which is what the Windows retest hit."""
    low = path.lower().replace("\\", "/")
    return "/windowsapps/" in low or low.endswith("/system32/bash.exe") or low.endswith("/system32/wsl.exe")


def working_posix_sh() -> str | None:
    """Return a POSIX shell this host can actually run, or None. Filters the Windows WSL stub."""
    candidates: list[str] = []
    for name in ("bash", "sh"):
        resolved = shutil.which(name)
        if resolved:
            candidates.append(resolved)
    # Common Git-for-Windows install path, in case it is installed but not on PATH.
    candidates.append(r"C:\Program Files\Git\bin\bash.exe")
    for path in candidates:
        if not path or _is_wsl_launcher_stub(path):
            continue
        try:
            probe = subprocess.run(
                [path, "-c", "echo ok"], capture_output=True, text=True, timeout=10
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if probe.returncode == 0 and probe.stdout.strip() == "ok":
            return path
    return None


_WORKING_SH = working_posix_sh()

needs_posix_sh = pytest.mark.skipif(
    _WORKING_SH is None,
    reason="no POSIX shell on this host (Windows without Git Bash, or WSL is down)",
)


def run_sh(argv: Sequence[str], script: str, *, timeout: float | None = None,
           check: bool = False) -> subprocess.CompletedProcess[str]:
    raw = subprocess.run(list(argv), input=script.encode("utf-8"), capture_output=True,
                         timeout=timeout, check=check)
    return subprocess.CompletedProcess(
        raw.args, raw.returncode,
        raw.stdout.decode("utf-8", errors="replace"), raw.stderr.decode("utf-8", errors="replace"))

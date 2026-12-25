"""`_vagrant_has_no_live_machines` is a delete gate.

The destroy fallback runs only when `vagrant destroy -f` already exited
non-zero. The gate then tells the caller whether what Vagrant now reports
is "really gone". On 41adc60 the function was a blacklist (bail out if
state is in {running, poweroff, aborted, saved, stopped, suspended}); any
state not in that list, including paused, not_running, gurumeditation,
stuck, unknown and empty output, let the delete go ahead. That is now an
allowlist: every machine line must be present and exactly ``not_created``.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from labforge_core.services.build_runner import _vagrant_has_no_live_machines


def _fake_result(returncode: int, stdout: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


def _patch_run(result: subprocess.CompletedProcess[str] | Exception):
    def _fake(*_a, **_kw):
        if isinstance(result, Exception):
            raise result
        return result
    return patch("labforge_core.services.build_runner._run_killtree", side_effect=_fake)


_LINE = "1700000000,{name},state,{state}"


def _status(*pairs: tuple[str, str]) -> str:
    return "\n".join(_LINE.format(name=n, state=s) for n, s in pairs)


def test_all_not_created_is_gone():
    with _patch_run(_fake_result(0, _status(("DC01", "not_created"), ("WKS01", "not_created")))):
        assert _vagrant_has_no_live_machines(Path("/w")) is True


@pytest.mark.parametrize(
    "state",
    [
        "running",
        "poweroff",
        "aborted",
        "saved",
        "stopped",
        "suspended",
        "paused",
        "not_running",
        "gurumeditation",
        "stuck",
        "inaccessible",
        "unknown",
        "",
    ],
)
def test_any_non_not_created_state_blocks_delete(state: str):
    with _patch_run(_fake_result(0, _status(("DC01", state)))):
        assert _vagrant_has_no_live_machines(Path("/w")) is False


def test_mixed_one_live_blocks_delete():
    with _patch_run(_fake_result(0, _status(("DC01", "not_created"), ("WKS01", "paused")))):
        assert _vagrant_has_no_live_machines(Path("/w")) is False


def test_empty_output_blocks_delete():
    with _patch_run(_fake_result(0, "")):
        assert _vagrant_has_no_live_machines(Path("/w")) is False


def test_vagrant_status_nonzero_blocks_delete():
    with _patch_run(_fake_result(2, _status(("DC01", "not_created")))):
        assert _vagrant_has_no_live_machines(Path("/w")) is False


def test_timeout_blocks_delete():
    with _patch_run(subprocess.TimeoutExpired(cmd="vagrant", timeout=60)):
        assert _vagrant_has_no_live_machines(Path("/w")) is False


def test_oserror_blocks_delete():
    with _patch_run(OSError("vagrant not found")):
        assert _vagrant_has_no_live_machines(Path("/w")) is False


def test_noise_lines_are_ignored_as_long_as_every_state_line_is_not_created():
    # Vagrant emits metadata/info lines too; only state lines matter.
    noisy = (
        "1700000000,ui,info,==> DC01: VM not created\n"
        + _status(("DC01", "not_created"))
        + "\n1700000000,ui,output,extra chatter\n"
        + _status(("WKS01", "not_created"))
    )
    with _patch_run(_fake_result(0, noisy)):
        assert _vagrant_has_no_live_machines(Path("/w")) is True

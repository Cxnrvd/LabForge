"""The window test must never count one of the user's own programs as LabForge's."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).parents[3] / "scripts" / "e2e" / "process_tree.js"


def _descendants(procs: list[dict], root: int) -> list[int]:
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    code = (
        "const {descendantsOf}=require(process.argv[1]);"
        "console.log(JSON.stringify([...descendantsOf(JSON.parse(process.argv[2]), Number(process.argv[3])).keys()]))"
    )
    done = subprocess.run(
        ["node", "-e", code, str(MODULE), json.dumps(procs), str(root)], capture_output=True, text=True, check=True
    )
    return sorted(json.loads(done.stdout))


def _p(pid: int, ppid: int, started: int | None = None) -> dict:
    row: dict = {"pid": pid, "ppid": ppid, "start": str(started), "cmd": ""}
    return row if started is None else {**row, "startedMs": started}


def test_an_older_program_with_a_reused_parent_number_is_not_ours():
    # 18764 was opened a day before the test by a parent whose number, 8528, our app now has.
    procs = [_p(100, 1, 5000), _p(8528, 100, 6000), _p(8600, 8528, 6000), _p(18764, 8528, 10), _p(18765, 18764, 7000)]
    assert _descendants(procs, 100) == [100, 8528, 8600]


def test_without_start_times_the_parent_number_is_enough():
    assert _descendants([_p(100, 1), _p(101, 100), _p(102, 101), _p(200, 1)], 100) == [100, 101, 102]


def test_missing_app_gives_nothing():
    assert _descendants([_p(101, 100, 5)], 100) == []

"""Vagrant stops and removes machines one after another, so the time limit follows the lab's size."""

from __future__ import annotations

import json
import subprocess

import pytest

from labforge_core.services import build_runner


@pytest.fixture
def limits(monkeypatch):
    seen = {}

    def run(argv, *, cwd=None, timeout):
        seen[argv[1]] = timeout
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(build_runner, "vagrant_available", lambda: True)
    monkeypatch.setattr(build_runner, "_run_killtree", run)
    return seen


def _lab(tmp_path, machines):
    (tmp_path / "topology.json").write_text(json.dumps({"nodes": [{}] * machines}), encoding="utf-8")
    return tmp_path


def test_every_machine_gets_its_full_shutdown_time(limits, tmp_path):
    build_runner._run_vagrant_lifecycle(_lab(tmp_path, 8), "halt")
    assert limits["halt"] >= 8 * 180


def test_a_large_lab_gets_longer_to_be_removed(limits, tmp_path):
    assert build_runner._vagrant_teardown(_lab(tmp_path, 8)) is None
    assert limits["destroy"] == 960


def test_an_unreadable_topology_still_gets_a_limit(limits, tmp_path):
    build_runner._run_vagrant_lifecycle(tmp_path, "halt")
    assert build_runner._vagrant_teardown(tmp_path) is None
    assert limits["halt"] >= 180 and limits["destroy"] == 600

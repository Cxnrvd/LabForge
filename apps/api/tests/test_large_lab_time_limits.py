"""Vagrant stops and removes machines one after another, so the time limit follows the lab's size."""

from __future__ import annotations

import json
import subprocess

import pytest
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.models import Lab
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


@pytest.mark.parametrize(("answers", "gone"), [
    (["busy", None], True),
    (["busy", "busy", "busy", None], False),
    # VMware refused once for every machine, and each time one more was gone.
    (["busy, one gone"] * 4 + [None], True),
])
def test_a_refused_destroy_is_tried_again_and_its_reason_logged(monkeypatch, tmp_path, caplog, answers, gone):
    (tmp_path / "lab").mkdir()
    ws = _lab(tmp_path / "lab", 1)
    left = list(answers)
    for n in range(5):
        (ws / f".vagrant/machines/vm{n}/vmware_desktop").mkdir(parents=True)
        (ws / f".vagrant/machines/vm{n}/vmware_desktop/id").write_text("x")

    def teardown(_ws):
        answer = left.pop(0)
        if answer and "one gone" in answer:
            next(ws.glob(".vagrant/machines/*/*/id")).unlink()
        return answer

    monkeypatch.setattr(build_runner, "_vagrant_teardown", teardown)
    monkeypatch.setattr(build_runner, "_stop_daemon", lambda _ws: None)
    monkeypatch.setattr(build_runner, "read_build_status", lambda _ws: {"phase": "succeeded"})
    monkeypatch.setattr(build_runner, "runtime_of", lambda _ws: "vagrant")
    monkeypatch.setattr(build_runner.time, "sleep", lambda _s: None)
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        lab = Lab(name="x", topology_slug="x", provider="vmware", workspace_path=str(ws), status="stopped")
        session.add(lab)
        session.commit()
        if gone:
            build_runner.destroy_lab(lab, session)
        else:
            with pytest.raises(build_runner.DestroyFailed, match="busy"):
                build_runner.destroy_lab(lab, session)
            assert lab.status == "destroy_failed"
    assert ws.exists() is not gone
    assert "busy" in caplog.text

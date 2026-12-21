"""Post-build pack checks: running, parsing, storing and partial re-runs."""

from __future__ import annotations

import subprocess

from labforge_core.services import pack_verify


def _proc(stdout: str, rc: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr=stderr)


def test_run_verify_stores_per_host_results(tmp_path, monkeypatch):
    (tmp_path / "verify").mkdir()
    (tmp_path / "verify" / "web.sh").write_text("#!/bin/sh\n")
    (tmp_path / "verify" / "db.sh").write_text("#!/bin/sh\n")
    (tmp_path / "verify" / "down.sh").write_text("#!/bin/sh\n")
    outputs = {
        "web": _proc("LFVERIFY\tp\tport\tok\topen\n"),
        "db": _proc("LFVERIFY\tp\tversion\tfail\twrong version\nLFVERIFY\tp\tport\tok\topen\n"),
        "down": _proc("", rc=1, stderr="service \"down\" is not running"),
    }
    seen: list[str] = []

    def fake(workspace, host, script, timeout):
        seen.append(host)
        return outputs[host]

    monkeypatch.setattr(pack_verify, "_run_docker", fake)
    result = pack_verify.run_verify(tmp_path, use_docker=True)
    assert result["hosts"]["web"]["status"] == "ok"
    assert result["hosts"]["db"]["status"] == "failed"
    assert result["hosts"]["down"]["status"] == "error"
    assert "not running" in result["hosts"]["down"]["error"]
    assert pack_verify.read_verify(tmp_path) == result

    # Re-running one host keeps the others' last results.
    outputs["db"] = _proc("LFVERIFY\tp\tversion\tok\tfixed\n")
    seen.clear()
    again = pack_verify.run_verify(tmp_path, use_docker=True, hostnames=["db"])
    assert seen == ["db"]
    assert again["hosts"]["db"]["status"] == "ok"
    assert again["hosts"]["web"]["status"] == "ok"


def test_run_verify_reports_a_timeout(tmp_path, monkeypatch):
    (tmp_path / "verify").mkdir()
    (tmp_path / "verify" / "slow.sh").write_text("#!/bin/sh\n")

    def slow(workspace, host, script, timeout):
        raise subprocess.TimeoutExpired(cmd="x", timeout=timeout)

    monkeypatch.setattr(pack_verify, "_run_vm", slow)
    result = pack_verify.run_verify(tmp_path, use_docker=False, timeout=5)
    assert result["hosts"]["slow"]["status"] == "error"
    assert "5s" in result["hosts"]["slow"]["error"]


def test_no_verify_folder_means_no_results(tmp_path):
    assert pack_verify.run_verify(tmp_path, use_docker=True)["hosts"] == {}


def test_one_check_run_replaces_only_that_check_and_keeps_times(tmp_path, monkeypatch):
    (tmp_path / "verify").mkdir()
    (tmp_path / "verify" / "db.sh").write_text("#!/bin/sh\n")
    first = "LFVERIFY\tp\tport\tok\t10\t1\topen\nLFVERIFY\tp\tversion\tfail\t3000\t3\twrong\n"
    scripts: list[str] = []

    def fake(workspace, host, script, timeout):
        scripts.append(script)
        return _proc(first if len(scripts) == 1 else "LFVERIFY\tp\tversion\tok\t20\t1\tfixed\n")

    monkeypatch.setattr(pack_verify, "_run_docker", fake)
    pack_verify.run_verify(tmp_path, use_docker=True)
    again = pack_verify.run_verify(tmp_path, use_docker=True, hostnames=["db"], only=("p", "version"))
    assert "LF_ONLY=" in scripts[1] and "version" in scripts[1].splitlines()[0]
    checks = {c["check"]: c for c in again["hosts"]["db"]["checks"]}
    assert checks["version"]["status"] == "ok" and checks["port"]["status"] == "ok"
    assert again["hosts"]["db"]["status"] == "ok"
    assert all("ran_at" in c for c in checks.values())
    assert isinstance(again["hosts"]["db"]["took_ms"], int)


def test_pack_summary_lists_the_check_names_before_any_run():
    from labforge_core.packs.render import (
        verify_script,  # noqa: F401  (same expansion the script uses)
    )
    from tests.test_packs import _topology

    topo = _topology("docker", packs=[{"id": "cve-2021-41773"}])
    rows = pack_verify.pack_summary(topo)["target"]
    assert rows[0]["checks"] == len(rows[0]["check_names"]) > 0
    assert all(isinstance(n, str) and n for n in rows[0]["check_names"])
    assert pack_verify.machine_info(topo)["target"]["windows"] is False

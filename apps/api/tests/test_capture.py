"""Packet capture: filter checks, the command that runs, and the pcap kept as evidence."""

from __future__ import annotations

import subprocess

import pytest

from labforge_core.services import capture, evidence_store, machine_ops


def _proc(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


def test_filters_are_checked():
    assert capture.check_filter(" tcp port 80 and host 10.0.0.5 ") == "tcp port 80 and host 10.0.0.5"
    for bad in ("tcp; rm -rf /", "host `id`", "port 80 'x'", "$(x)", "a\nb", "x" * 201):
        with pytest.raises(machine_ops.MachineOpError):
            capture.check_filter(bad)


def test_capture_runs_tcpdump_and_keeps_the_pcap(tmp_path, monkeypatch):
    seen = {}

    def fake_run(ws, host, script, *, use_docker, timeout):
        seen["script"], seen["timeout"] = script, timeout
        return _proc()

    monkeypatch.setattr(machine_ops, "_run", fake_run)
    monkeypatch.setattr(machine_ops, "download", lambda ws, host, path, *, use_docker: b"\xd4\xc3\xb2\xa1pcap")
    rec = capture.capture(tmp_path, "web", "tcp port 80", 5, use_docker=True, peer="db")
    assert "timeout 5 tcpdump" in seen["script"] and "'tcp port 80'" in seen["script"] and seen["timeout"] == 35
    assert rec["kind"] == "capture" and rec["file"].endswith("-web-capture.pcap") and "edge to db" in rec["note"]
    assert evidence_store.list_items(tmp_path, kind="capture")[0]["id"] == rec["id"]
    assert evidence_store.read(tmp_path, rec["id"])[1].startswith(b"\xd4\xc3")


def test_limits_and_failures(tmp_path, monkeypatch):
    for secs in (0, 61):
        with pytest.raises(machine_ops.MachineOpError):
            capture.capture(tmp_path, "web", "", secs, use_docker=True)
    monkeypatch.setattr(machine_ops, "_run", lambda *a, **k: _proc(127, err="tcpdump is not installed on this machine"))
    with pytest.raises(machine_ops.MachineOpError, match="not installed"):
        capture.capture(tmp_path, "web", "", 3, use_docker=True)
    assert evidence_store.list_items(tmp_path) == []
    with pytest.raises(machine_ops.MachineOpError):
        evidence_store.collect(tmp_path, "web", "capture", use_docker=True)

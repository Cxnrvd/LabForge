"""Terminal recordings: asciicast output, the size cap, and reading one back."""

from __future__ import annotations

import json

import pytest

from labforge_core.services import console, evidence_store, machine_ops


def test_recorder_writes_asciicast_v2_with_output_only():
    t = iter([0.0, 0.5, 2.0, 3.25])
    rec = console.Recorder(30, 100, clock=lambda: next(t))
    assert not rec
    rec.output(b"$ ls\r\n")
    rec.output(b"")
    rec.output("é\r\n".encode())
    lines = rec.to_bytes().decode().splitlines()
    assert json.loads(lines[0])["version"] == 2 and json.loads(lines[0])["width"] == 100
    assert json.loads(lines[1]) == [0.5, "o", "$ ls\r\n"] and json.loads(lines[2])[1:] == ["o", "é\r\n"]
    assert rec.duration == 2.0 and rec


def test_recorder_stops_at_the_size_cap():
    rec = console.Recorder()
    rec.MAX_BYTES = 10
    rec.output(b"123456")
    rec.output(b"123456")
    rec.output(b"1")
    assert rec.full and len(rec._events) == 1


def test_parse_cast_round_trip_and_bad_input(tmp_path):
    rec = console.Recorder()
    rec.output(b"hi")
    got = console.parse_cast(rec.to_bytes())
    assert got["width"] == 80 and [e[2] for e in got["events"]] == ["hi"]  # type: ignore[union-attr]
    with pytest.raises(machine_ops.MachineOpError):
        console.parse_cast(b"not json")


def test_recording_is_kept_as_evidence_and_cannot_be_collected(tmp_path):
    rec = evidence_store.add(tmp_path, "web", "recording", "Terminal recording", "session.cast", b"{}\n", extra={"note": "5 s"})
    assert evidence_store.list_items(tmp_path, kind="recording")[0]["id"] == rec["id"]
    with pytest.raises(machine_ops.MachineOpError):
        evidence_store.collect(tmp_path, "web", "recording", use_docker=True)

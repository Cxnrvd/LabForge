"""Snapshot comparison: manifest parsing, the diff, and the Docker calls made."""

from __future__ import annotations

import subprocess

import pytest

from labforge_core.services import machine_ops, snapshot_diff, snapshots

H1, H2, H3 = "a" * 64, "b" * 64, "c" * 64


def _out(files, passwd):
    return "".join(f"{h}  {p}\n" for p, h in files.items()) + "---PASSWD---\n" + passwd


def test_manifest_and_diff():
    m = snapshot_diff.parse_manifest(f"{H1}  /etc/a\nbad line\n{H2}  /tmp/b c\n")
    assert m == {"/etc/a": H1, "/tmp/b c": H2}
    d = snapshot_diff.diff_manifests({"/a": H1, "/b": H1, "/c": H1}, {"/a": H1, "/b": H2, "/d": H3})
    assert d == {"added": ["/d"], "removed": ["/c"], "modified": ["/b"]}


def test_compare_reads_both_sides_and_finds_new_accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshots, "_project", lambda ws: "proj")
    calls = []

    def fake_docker(ws, args, *, timeout=120):
        calls.append(args)
        return subprocess.CompletedProcess([], 0, _out({"/etc/a": H1}, "root:x:0:0\n"), "")

    monkeypatch.setattr(snapshots, "_docker", fake_docker)
    monkeypatch.setattr(machine_ops, "_run", lambda ws, h, s, *, use_docker, timeout: subprocess.CompletedProcess([], 0, _out({"/etc/a": H2, "/tmp/x": H3}, "root:x:0:0\nbackdoor:x:1000:1000\n"), ""))
    res = snapshot_diff.compare(tmp_path, "web", "before", "current", use_docker=True)
    assert calls[0][:5] == ["run", "--rm", "--network", "none", "--entrypoint"] and calls[0][5:6] == ["sh"]
    assert res["files"] == {"added": ["/tmp/x"], "removed": [], "modified": ["/etc/a"]}
    assert res["users"]["added"] == ["backdoor"] and res["summary"]["users_added"] == 1
    assert snapshot_diff.ioc_list(res) == "file /tmp/x\nfile /etc/a\nuser backdoor\n"


def test_refusals(tmp_path):
    with pytest.raises(machine_ops.MachineOpError, match="Docker"):
        snapshot_diff.compare(tmp_path, "web", "a", "b", use_docker=False)
    with pytest.raises(machine_ops.MachineOpError, match="different"):
        snapshot_diff.compare(tmp_path, "web", "a", "a", use_docker=True)
    with pytest.raises(machine_ops.MachineOpError):
        snapshot_diff.compare(tmp_path, "web", "bad name;", "current", use_docker=True)

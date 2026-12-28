"""VMware machines start without a window when Windows would refuse to open it."""

from __future__ import annotations

import ctypes
import json
import sys
from types import SimpleNamespace

import pytest
from labforge_schema import LabConfig

from labforge_core.services import generator, hostenv
from labforge_core.settings import get_settings

VMWARE_EXE = r"C:\Program Files (x86)\VMware\VMware Workstation\vmware.exe"


class _Key(list):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _windows(monkeypatch, user=None, machine=None, admin=False):
    hives = {1: user, 2: machine}

    def open_key(hive, path):
        assert path == r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
        if hives[hive] is None:
            raise FileNotFoundError(path)
        return _Key(hives[hive])

    fake = SimpleNamespace(
        HKEY_CURRENT_USER=1,
        HKEY_LOCAL_MACHINE=2,
        OpenKey=open_key,
        QueryInfoKey=lambda key: (0, len(key), 0),
        EnumValue=lambda key, i: (*key[i], 1),
    )
    shell = SimpleNamespace(shell32=SimpleNamespace(IsUserAnAdmin=lambda: int(admin)))
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(ctypes, "windll", shell, raising=False)
    monkeypatch.setattr(hostenv, "is_windows", lambda: True)


@pytest.mark.parametrize(
    ("setup", "expected"),
    [
        ({"user": [(VMWARE_EXE, "~ RUNASADMIN")]}, True),
        ({"machine": [(VMWARE_EXE, "~ RUNASADMIN")]}, True),
        ({"user": [(VMWARE_EXE, "~ RUNASADMIN")], "admin": True}, False),
        ({"user": [(VMWARE_EXE, "~ HIGHDPIAWARE")]}, False),
        ({"user": [(r"C:\Other\notvmware.exe", "~ RUNASADMIN")]}, False),
        ({}, False),
    ],
)
def test_reads_the_windows_setting(monkeypatch, setup, expected):
    _windows(monkeypatch, **setup)
    assert hostenv.vmware_window_needs_admin() is expected


def test_other_systems_are_never_affected(monkeypatch):
    monkeypatch.setattr(hostenv, "is_windows", lambda: False)
    assert hostenv.vmware_window_needs_admin() is False


@pytest.mark.parametrize(("blocked", "line"), [(False, "v.gui = true"), (True, "v.gui = false")])
def test_vagrantfile_follows_it(monkeypatch, blocked, line):
    monkeypatch.setattr(hostenv, "vmware_window_needs_admin", lambda: blocked)
    raw = json.loads((get_settings().templates_dir / "edge-breach-to-ransom.json").read_text(encoding="utf-8"))
    text = generator.generate_artifacts(LabConfig.model_validate(raw.get("topology", raw))).vagrantfile
    found = {row.strip() for row in text.splitlines() if row.strip().startswith("v.gui")}
    assert found == {line}

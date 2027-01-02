"""Cleaning deleted LabForge machines out of VMware's own list. The files look like the real ones."""

from __future__ import annotations

import pytest

from labforge_core.services import build_runner, vmware_list

ROOT = "C:\\LabForge\\workspaces"


def _vmx(lab: str, name: str, root: str = ROOT) -> str:
    return f"{root}\\{lab}\\.vagrant\\machines\\{name}\\vmware_desktop\\0a1b-2c\\ubuntu-22.04-amd64.vmx"


OWN = "D:\\My VMs\\Kali\\Kali.vmx"
OWN_GONE = "D:\\My VMs\\Old\\Old.vmx"
OTHER_VAGRANT = _vmx("project", "web", "D:\\code")
DEAD_1, DEAD_2, ALIVE = _vmx("toddycat-4", "siem"), _vmx("toddycat-4", "DC01"), _vmx("toddycat-3", "siem")
UNPLUGGED = _vmx("old-lab-1", "kali", "L:\\labs")
MACHINES = [
    (DEAD_1, "labforge-toddycat-siem"), (OWN, "Kali"), (OWN_GONE, "Old"), (DEAD_2, "labforge-toddycat-DC01"),
    (OTHER_VAGRANT, "web"), (ALIVE, "labforge-toddycat-siem"), (UNPLUGGED, "labforge-old-lab-kali"), ("folder1", "My folder"),
]


@pytest.fixture
def vmware(tmp_path, monkeypatch):
    folder = tmp_path / "VMware"
    folder.mkdir()
    lines = ['.encoding = "UTF-8"']
    for n, (vmx, name) in enumerate(MACHINES, 1):
        lines += [f'vmlist{n}.config = "{vmx}"', f'vmlist{n}.DisplayName = "{name}"', f'vmlist{n}.ParentID = "0"',
                  f'vmlist{n}.ItemID = "{n}"', f'vmlist{n}.State = "normal"']
    for n, (vmx, _) in enumerate(MACHINES[:-1]):
        lines += [f'index{n}.field0.name = "guest"', f'index{n}.hostID = "localhost"', f'index{n}.id = "{vmx}"', f'index{n}.field.count = "1"']
    lines.append(f'index.count = "{len(MACHINES) - 1}"')
    (folder / "inventory.vmls").write_bytes(("\r\n".join(lines) + "\r\n").encode())
    tabs = ["", DEAD_1, OWN, DEAD_2, DEAD_1]
    prefs = ['.encoding = "UTF-8"', 'pref.ws.session.window.count = "1"', f'pref.ws.session.window0.tab.count = "{len(tabs)}"']
    for n, vmx in enumerate(tabs):
        prefs += [f'pref.ws.session.window0.tab{n}.file = "{vmx}"', f'pref.ws.session.window0.tab{n}.focused = "{"TRUE" if n == 3 else "FALSE"}"']
    prefs.append('pref.ws.session.window0.maximized = "TRUE"')
    (folder / "preferences.ini").write_bytes(("\r\n".join(prefs) + "\r\n").encode())
    there = {"c:\\", "d:\\", OWN.lower(), ALIVE.lower()}
    monkeypatch.setattr(vmware_list, "_folder", lambda: folder)
    monkeypatch.setattr(vmware_list, "_exists", lambda p: p.lower() in there)
    monkeypatch.setattr(vmware_list, "_is_open", lambda: False)
    return folder


def test_only_deleted_labforge_machines_go(vmware):
    assert vmware_list.report() == {"supported": True, "open": False, "total": 7, "dead": 2}
    assert vmware_list.clean()["removed"] == 2
    raw = (vmware / "inventory.vmls").read_bytes()
    assert raw.endswith(b"\r\n") and b"\n" not in raw.replace(b"\r\n", b"")
    lines = raw.decode().splitlines()
    kept = [OWN, OWN_GONE, OTHER_VAGRANT, ALIVE, UNPLUGGED, "folder1"]
    assert list(vmware_list._values(lines, "vmlist", "config").items()) == [(str(n), v) for n, v in enumerate(kept, 1)]
    # The number inside VMware's own folders stays with its machine.
    assert list(vmware_list._values(lines, "vmlist", "ItemID").values()) == ["2", "3", "5", "6", "7", "8"]
    assert list(vmware_list._values(lines, "index", "id").items()) == [(str(n), v) for n, v in enumerate(kept[:-1])]
    assert lines[0] == '.encoding = "UTF-8"' and lines[-1] == 'index.count = "5"'


def test_their_tabs_go_too_and_one_tab_keeps_the_focus(vmware):
    vmware_list.clean()
    lines = (vmware / "preferences.ini").read_text().splitlines()
    tab = "pref.ws.session.window0.tab"
    assert vmware_list._values(lines, tab, "file") == {"0": "", "1": OWN}
    assert vmware_list._values(lines, tab, "focused") == {"0": "TRUE", "1": "FALSE"}
    assert f'{tab}.count = "2"' in lines and 'pref.ws.session.window0.maximized = "TRUE"' in lines


def test_the_old_files_are_kept_and_a_second_run_changes_nothing(vmware):
    before = (vmware / "inventory.vmls").read_bytes()
    vmware_list.clean()
    copies = list(vmware.glob("inventory.vmls.labforge-backup-*"))
    assert [c.read_bytes() for c in copies] == [before]
    after = {p.name: p.read_bytes() for p in vmware.iterdir()}
    assert vmware_list.clean()["removed"] == 0
    assert {p.name: p.read_bytes() for p in vmware.iterdir()} == after


def test_nothing_is_written_while_vmware_is_open(vmware, monkeypatch):
    monkeypatch.setattr(vmware_list, "_is_open", lambda: True)
    before = {p.name: p.read_bytes() for p in vmware.iterdir()}
    with pytest.raises(vmware_list.VmwareListError, match="close VMware"):
        vmware_list.clean()
    assert {p.name: p.read_bytes() for p in vmware.iterdir()} == before


def test_no_answer_about_open_windows_counts_as_open(monkeypatch):
    monkeypatch.setattr(vmware_list.hostenv, "_run", lambda *a, **k: None)
    assert vmware_list._is_open()


def test_a_computer_without_vmware_has_nothing_to_show(monkeypatch):
    monkeypatch.setattr(vmware_list, "_folder", lambda: None)
    assert vmware_list.report()["supported"] is False
    with pytest.raises(vmware_list.VmwareListError):
        vmware_list.clean()


def test_the_vmware_error_says_what_to_do():
    lines = build_runner._with_hints(["Stdout: Error: There was an error in communication"])
    assert len(lines) == 2 and "Settings > Providers" in lines[1]


def test_starting_labforge_cleans_up_when_vmware_is_closed(vmware):
    vmware_list.clean_at_start()
    assert vmware_list.report()["dead"] == 0


def test_starting_labforge_leaves_an_open_vmware_alone(vmware, monkeypatch):
    monkeypatch.setattr(vmware_list, "_is_open", lambda: True)
    before = {p.name: p.read_bytes() for p in vmware.iterdir()}
    vmware_list.clean_at_start()
    assert {p.name: p.read_bytes() for p in vmware.iterdir()} == before


def test_a_list_that_cannot_be_read_does_not_stop_the_start(vmware):
    (vmware / "inventory.vmls").write_bytes(b'.encoding = "UTF-8"\r\n\xff\xfe')
    vmware_list.clean_at_start()


def test_the_api_runs_it_at_start(monkeypatch):
    import threading

    from fastapi.testclient import TestClient

    from labforge_core.api.main import app

    ran = threading.Event()
    monkeypatch.setattr(vmware_list, "clean_at_start", ran.set)
    with TestClient(app):
        assert ran.wait(5)


def test_empty_places_are_not_counted_and_stay(vmware):
    path = vmware / "inventory.vmls"
    path.write_bytes(path.read_bytes() + b'vmlist9.config = ""\r\nvmlist10.config = ""\r\n')
    assert vmware_list.report()["total"] == 7
    vmware_list.clean()
    assert vmware_list.report()["total"] == 5
    lines = path.read_text().splitlines()
    assert list(vmware_list._values(lines, "vmlist", "config").values())[-2:] == ["", ""]

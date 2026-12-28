"""Regression for `_vagrant_up_argv`'s retry on the known vagrant-vmware-desktop
boot-SSH flake.

Reproduced live this session: `siem`'s `vagrant up` hit "The SSH connection
was unexpectedly closed by the remote end... Configuring network adapters
within the VM" and exited non-zero, while every VM (including `siem`) was
actually running moments later per `vmrun list`. `_vagrant_up_argv` builds a
self-contained script (run by the generic build shim, not this test process)
that watches for that exact signature and retries `vagrant up <host>` for
just the affected machine.

This test executes the generated script's source directly (not as a real
subprocess) with `subprocess.Popen`/`subprocess.call` swapped out for fakes,
so it exercises the exact logic shipped to production without needing a
real `vagrant` binary.
"""

from __future__ import annotations

import sys
import types

import pytest

from labforge_core.services import build_runner


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setenv("LABFORGE_VAGRANT_WAIT", "0")


class _FakeProc:
    def __init__(self, lines: list[str], returncode: int) -> None:
        self.stdout = iter(lines)
        self.returncode = returncode

    def wait(self) -> int:
        return self.returncode


def _run_script(script: str, popen, on_call=None) -> int:
    fake_subprocess = types.SimpleNamespace(
        Popen=popen,
        call=(lambda a, **k: (on_call(a) if on_call else None) or 0),
        PIPE=-1,
        STDOUT=-2,
    )
    ns: dict[str, object] = {"__name__": "__vagrant_up_argv_test__"}
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **kw):
        if name == "subprocess":
            return fake_subprocess
        return real_import(name, *a, **kw)

    builtins.__import__ = fake_import
    try:
        with pytest.raises(SystemExit) as exc:
            exec(compile(script, "<vagrant_up_argv>", "exec"), ns)
    finally:
        builtins.__import__ = real_import
    code = exc.value.code
    assert isinstance(code, int)
    return code


def test_retries_only_the_host_that_hit_the_known_flake():
    calls: list[list[str]] = []
    responses = [
        _FakeProc(
            [
                "==> siem: Configuring network adapters within the VM...\n",
                "The SSH connection was unexpectedly closed by the remote end.\n",
            ],
            1,
        ),
        _FakeProc(["==> siem: Machine booted and ready!\n"], 0),
        _FakeProc(["==> siem: Machine already provisioned.\n"], 0),
    ]

    def fake_popen(argv, **kw):
        calls.append(list(argv))
        return responses.pop(0)

    argv = build_runner._vagrant_up_argv(["vagrant", "up"], recover_hosts=[])
    assert argv[0] == sys.executable
    rc = _run_script(argv[2], fake_popen)

    assert rc == 0
    assert calls == [["vagrant", "up"], ["vagrant", "up", "siem"], ["vagrant", "up"]]


NOT_READY = (
    "The provider for this Vagrant-managed machine is reporting that it\n",
    "is not yet ready for SSH. Depending on your provider this can carry\n",
)


def test_a_machine_lost_before_its_setup_is_set_up_and_the_others_follow():
    # Seen on VMware for Windows: splunk01 booted, its script never started, ENDPOINT01 was never made.
    calls: list[list[str]] = []
    responses = [
        _FakeProc(["==> kali: done\n", "==> splunk01: Running provisioner: shell...\n", *NOT_READY], 1),
        _FakeProc(["==> splunk01: LabForge provisioner complete\n"], 0),
        _FakeProc(["==> ENDPOINT01: Machine booted and ready!\n"], 0),
    ]

    def fake_popen(argv, **kw):
        calls.append(list(argv))
        return responses.pop(0)

    base = ["vagrant", "up", "--provider", "vmware_desktop", "--no-parallel"]
    assert _run_script(build_runner._vagrant_up_argv(base)[2], fake_popen) == 0
    assert calls == [base, ["vagrant", "up", "splunk01", "--provision"], base]


def test_a_failure_of_the_other_machines_is_not_hidden():
    responses = [
        _FakeProc(["==> splunk01: Running provisioner: shell...\n", *NOT_READY], 1),
        _FakeProc([], 0),
        _FakeProc(["==> ENDPOINT01: some other real error\n"], 1),
    ]
    assert _run_script(build_runner._vagrant_up_argv()[2], lambda argv, **kw: responses.pop(0)) == 1


def test_a_machine_that_stays_lost_fails_the_build():
    calls: list[list[str]] = []

    def fake_popen(argv, **kw):
        calls.append(list(argv))
        return _FakeProc(["==> splunk01: Running provisioner: shell...\n", *NOT_READY], 1)

    assert _run_script(build_runner._vagrant_up_argv()[2], fake_popen) == 1
    assert len(calls) == 3


def test_unrelated_failure_is_not_retried():
    calls: list[list[str]] = []
    responses = [_FakeProc(["==> ap-target: some other real error\n"], 1)]

    def fake_popen(argv, **kw):
        calls.append(list(argv))
        return responses.pop(0)

    argv = build_runner._vagrant_up_argv(["vagrant", "up"], recover_hosts=[])
    rc = _run_script(argv[2], fake_popen)

    assert rc == 1
    assert calls == [["vagrant", "up"]]  # no retry attempted


def test_recover_hosts_are_provisioned_after_a_clean_up():
    responses = [_FakeProc(["==> ap-second: Machine booted and ready!\n"], 0)]
    provisioned: list[list[str]] = []

    def fake_popen(argv, **kw):
        return responses.pop(0)

    argv = build_runner._vagrant_up_argv(["vagrant", "up"], recover_hosts=["ap-second"])
    rc = _run_script(argv[2], fake_popen, on_call=lambda a: provisioned.append(list(a)))

    assert rc == 0
    assert provisioned == [["vagrant", "provision", "ap-second", "--provision-with", "usb-radio-recover"]]


FROZEN = ["==> WKS01: Waiting for machine to boot. This may take a few minutes...\n",
          "    WKS01: WinRM transport: plaintext\n",
          "Timed out while waiting for the machine to boot. This means that\n"]


def _frozen_build(responses, base=None):
    ups, others = [], []

    def fake_popen(argv, **kw):
        ups.append(argv)
        return responses.pop(0)

    rc = _run_script(build_runner._vagrant_up_argv(base)[2], fake_popen, others.append)
    return rc, ups, others


def test_a_machine_that_froze_in_its_first_start_is_made_again_and_the_others_follow(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    done = tmp_path / ".vagrant" / "machines" / "DC01" / "vmware_desktop"
    done.mkdir(parents=True)
    (done / "action_provision").write_text("1.5:x")
    base = ["vagrant", "up", "--provider", "vmware_desktop", "--no-parallel"]
    rc, ups, others = _frozen_build([_FakeProc(FROZEN, 1), _FakeProc([], 0), _FakeProc([], 0)], base)
    assert rc == 0
    assert others == [["vagrant", "destroy", "-f", "WKS01"]]
    assert ups == [base, ["vagrant", "up", "--provider", "vmware_desktop", "WKS01"], base]


def test_a_machine_that_was_ever_set_up_is_never_deleted(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    done = tmp_path / ".vagrant" / "machines" / "WKS01" / "vmware_desktop"
    done.mkdir(parents=True)
    (done / "action_provision").write_text("1.5:x")
    assert _frozen_build([_FakeProc(FROZEN, 1)]) == (1, [["vagrant", "up"]], [])


def test_a_machine_that_freezes_twice_fails_the_build(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rc, ups, others = _frozen_build([_FakeProc(FROZEN, 1), _FakeProc(FROZEN, 1)])
    assert rc == 1 and len(ups) == 2 and len(others) == 1


def test_a_machine_made_again_can_still_hit_the_known_flake(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    lost = ["==> WKS01: Machine booted and ready!\n", "The machine is not yet ready for SSH.\n"]
    rc, ups, _ = _frozen_build([_FakeProc(FROZEN, 1), _FakeProc(lost, 1), _FakeProc([], 0), _FakeProc([], 0)])
    assert rc == 0
    assert ups[2] == ["vagrant", "up", "WKS01", "--provision"]

import subprocess
import threading
import time

import pytest
from labforge_schema import Provider

from labforge_core.services import hostenv


def _status(**kw):
    base = {"vagrant_version": "2.4.9", "vmware_vmrun": "vmrun", "vmware_plugin": True}
    return {**base, **kw}


def test_vmware_blocked_when_utility_is_down() -> None:
    problem = hostenv.provider_problem(Provider.VMWARE, _status(vmware_utility=False))
    assert problem is not None and problem[0] == "vmware_utility_down"


def test_vmware_ok_when_utility_is_up_or_unknown() -> None:
    assert hostenv.provider_problem(Provider.VMWARE, _status(vmware_utility=True)) is None
    assert hostenv.provider_problem(Provider.VMWARE, _status()) is None


def _vagrant(monkeypatch, *answers):
    """vagrant answers one after another; None is no answer in time."""
    left = list(answers)
    calls = []

    def run(args, timeout=15):
        if args[0] != "vagrant":
            return None
        calls.append(args)
        text = left.pop(0)
        if text is None:
            return None
        code, out = text
        return subprocess.CompletedProcess(args, code, out, "")

    monkeypatch.setattr(hostenv, "_run", run)
    monkeypatch.setattr(hostenv.shutil, "which", lambda name: name)
    monkeypatch.setattr(hostenv, "vmrun_path", lambda: "vmrun")
    monkeypatch.setattr(hostenv, "vmware_utility_running", lambda: True)
    return calls


LIST = (0, "vagrant-vmware-desktop (3.0.5, global)\n")
VERSION = (0, "Vagrant 2.4.9\n")


@pytest.mark.parametrize("first", [None, (1, "")])
def test_a_plugin_list_that_got_no_answer_is_asked_for_again(monkeypatch, first) -> None:
    calls = _vagrant(monkeypatch, first, LIST, VERSION)
    status = hostenv._vm_runtime_status_uncached()
    assert status["vmware_plugin"] is True
    assert len(calls) == 3
    assert hostenv.provider_problem(Provider.VMWARE, status) is None


def test_a_slow_vagrant_is_not_called_missing(monkeypatch) -> None:
    # wifi-lab, 28 December: the plugin was installed, but a build was refused because it was "missing".
    _vagrant(monkeypatch, None, None, None)
    status = hostenv._vm_runtime_status_uncached()
    assert status["vmware_plugin"] is None
    assert status["vagrant_version"] == "unknown"
    assert hostenv.provider_problem(Provider.VMWARE, status) is None


def test_a_plugin_that_is_not_in_the_list_is_still_missing(monkeypatch) -> None:
    _vagrant(monkeypatch, (0, "No plugins installed.\n"), VERSION)
    status = hostenv._vm_runtime_status_uncached()
    problem = hostenv.provider_problem(Provider.VMWARE, status)
    assert problem is not None and problem[0] == "vmware_plugin_missing"


def test_many_questions_at_once_start_one_probe(monkeypatch) -> None:
    probes = []

    def slow_probe():
        probes.append(1)
        time.sleep(0.3)
        return {"vagrant_version": "2.4.9"}

    monkeypatch.setattr(hostenv, "_vm_runtime_status_uncached", slow_probe)
    monkeypatch.setattr(hostenv, "_VM_STATUS_TTL", 0.2)  # shorter than the probe itself
    hostenv.reset_vm_status_cache()
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(hostenv.vm_runtime_status())) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    hostenv.reset_vm_status_cache()
    assert len(probes) == 1
    assert answers == [{"vagrant_version": "2.4.9"}] * 6

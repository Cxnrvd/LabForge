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

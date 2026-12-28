"""Start order: waves, loops, validator and Compose."""

from __future__ import annotations

from labforge_core.services import startup_order
from labforge_core.services.compose_generator import render
from labforge_core.services.template_loader import get_template
from labforge_core.services.validator import validate_topology


def _lab(after: dict[str, list[str]], wait: str = "up"):
    t = get_template("basic-ad").model_copy(deep=True)
    for n in t.nodes:
        n.config.start_after = after.get(n.config.hostname, [])
        n.config.start_wait = wait  # type: ignore[assignment]
    return t


def test_waves_put_waiters_after_what_they_wait_for():
    t = _lab({"WKS01": ["DC01"], "WKS02": ["DC01", "WKS01"]})
    w, loop = startup_order.waves(t)
    assert loop is None
    where = {h: i for i, wave in enumerate(w) for h in wave}
    assert where["DC01"] < where["WKS01"] < where["WKS02"]
    assert len(w) == 3


def test_loop_is_found_and_described():
    t = _lab({"WKS01": ["DC01"], "DC01": ["WKS01"]})
    _, loop = startup_order.waves(t)
    assert loop and loop[0] == loop[-1]
    res = validate_topology(t)
    msgs = [i.message for i in res.issues if i.field == "start_after"]
    assert not res.valid and msgs and "Start order loops" in msgs[0] and "Remove one of them." in msgs[0]


def test_unknown_and_self_waits_are_errors():
    t = _lab({"WKS01": ["nobody", "WKS01"]})
    msgs = [i.message for i in validate_topology(t).issues if i.field == "start_after"]
    assert any("not in this lab" in m for m in msgs) and any("itself" in m for m in msgs)


def test_no_waits_is_one_wave_and_no_issues():
    t = _lab({})
    assert len(startup_order.waves(t)[0]) == 1
    assert not [i for i in validate_topology(t).issues if i.field == "start_after"]


def test_compose_adds_depends_on():
    t = _lab({"WKS01": ["kali"]})
    t.provider = type(t.provider)("docker")
    text = render(t).compose_yaml
    assert "depends_on:" in text and "condition: service_started" in text


def _vagrant(after, wait="up", delay=None):
    from labforge_core.services.generator import generate_artifacts

    t = _lab(after, wait)
    if delay is not None:
        for n in t.nodes:
            n.config.start_delay_seconds = delay
    return generate_artifacts(t).vagrantfile


def _defined(text: str) -> list[str]:
    import re

    return re.findall(r'config\.vm\.define "([^"]+)"', text)


def test_vagrantfile_defines_machines_in_start_order():
    text = _vagrant({"DC01": ["WKS01"]})
    names = _defined(text)
    assert names.index("WKS01") < names.index("DC01")


def test_vagrantfile_without_order_has_no_trigger():
    assert "seconds before starting" not in _vagrant({})


def test_vagrantfile_delay_adds_trigger_only_for_waiters():
    text = _vagrant({"WKS01": ["DC01"]}, wait="delay", delay=45)
    assert text.count("seconds before starting") == 1
    assert "sleep 45" in text
    assert text.index("sleep 45") > text.index('config.vm.define "WKS01"')


def test_vagrantfile_up_wait_has_no_sleep():
    assert "seconds before starting" not in _vagrant({"WKS01": ["DC01"]}, wait="up")

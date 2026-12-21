"""The simulated plant: automatic control, forced values, alarms and catch-up."""

from __future__ import annotations

import pytest

from labforge_core.services import plant
from labforge_core.services.machine_ops import MachineOpError


def test_auto_mode_keeps_the_level_in_band(tmp_path):
    s = plant.initial(0)
    levels = []
    for _ in range(3000):
        plant.step(s)
        levels.append(s["level"])
    assert min(levels) > 35 and max(levels) < 65
    assert plant.readings(s)["alarms"] == [] and not plant.readings(s)["under_attack"]


def test_forcing_the_valve_shut_with_the_pump_on_raises_alarms(tmp_path):
    plant.state(tmp_path, now=1000)
    r = plant.command(tmp_path, pump=True, valve=0, source="attacker", now=1000)
    assert r["under_attack"] and r["forced_by"] == "attacker"
    r = plant.state(tmp_path, now=1000 + 200)
    assert r["level"] >= 85 and "Tank level high" in r["alarms"] and r["pump"] is True
    r = plant.state(tmp_path, now=1000 + 400)
    assert r["level"] == 100 and "Pressure high" in r["alarms"]


def test_draining_gives_low_level_and_reset_restores_control(tmp_path):
    plant.state(tmp_path, now=0)
    plant.command(tmp_path, pump=False, valve=100, now=0)
    assert "Tank level low" in plant.state(tmp_path, now=300)["alarms"]
    r = plant.reset(tmp_path, now=300)
    assert r["mode"] == "auto" and r["level"] == 50 and not r["alarms"]


def test_bad_commands_and_catch_up_limit(tmp_path):
    for kw in ({"pump": None, "valve": None}, {"pump": True, "valve": 101}, {"pump": True, "valve": -1}):
        with pytest.raises(MachineOpError):
            plant.command(tmp_path, **kw)
    plant.state(tmp_path, now=0)
    plant.command(tmp_path, pump=True, valve=0, now=0)
    assert plant.state(tmp_path, now=10**7)["level"] == 100  # a long gap does not loop forever

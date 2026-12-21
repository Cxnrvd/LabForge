"""A small simulated plant for OT labs: one tank, a pump that fills it and a valve that drains it.

This runs inside the API and advances with the clock; it is not connected to a real controller.
In automatic mode a simple controller keeps the level between 40 and 60 percent. Taking manual
control (what an attacker who reaches the controller would do) lets the pump and valve be forced,
and the readings and alarms move accordingly. State is kept in ``plant.json`` in the lab folder.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from labforge_core.services.machine_ops import MachineOpError

LEVEL_LOW, LEVEL_HIGH, PRESSURE_HIGH = 15.0, 85.0, 2.4
MAX_CATCH_UP = 3600
_FILE = "plant.json"


def initial(now: float) -> dict[str, Any]:
    return {"t": now, "level": 50.0, "pump": True, "valve": 40.0, "mode": "auto", "forced_by": None}


def step(s: dict[str, Any], dt: float = 1.0) -> None:
    if s["mode"] == "auto":
        if s["level"] < 40:
            s["pump"] = True
        elif s["level"] > 60:
            s["pump"] = False
        s["valve"] = 40.0
    inflow = 0.5 if s["pump"] else 0.0
    outflow = 0.5 * float(s["valve"]) / 100.0 * (0.4 + s["level"] / 100.0)
    s["level"] = max(0.0, min(100.0, s["level"] + (inflow - outflow) * dt))


def readings(s: dict[str, Any]) -> dict[str, Any]:
    outflow = 0.5 * float(s["valve"]) / 100.0 * (0.4 + s["level"] / 100.0) * 60
    pressure = 1.0 + s["level"] / 100.0 * 1.5 + (0.3 if s["pump"] else 0.0)
    alarms = []
    if s["level"] >= LEVEL_HIGH:
        alarms.append("Tank level high")
    if s["level"] <= LEVEL_LOW:
        alarms.append("Tank level low")
    if pressure >= PRESSURE_HIGH:
        alarms.append("Pressure high")
    return {"level": round(s["level"], 1), "flow": round(outflow, 1), "pressure": round(pressure, 2),
            "pump": bool(s["pump"]), "valve": round(float(s["valve"])), "mode": s["mode"],
            "alarms": alarms, "under_attack": s["mode"] == "manual", "forced_by": s.get("forced_by")}


def _path(workspace: Path) -> Path:
    return workspace / _FILE


def load(workspace: Path, now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    try:
        s = json.loads(_path(workspace).read_text(encoding="utf-8"))
        if not isinstance(s, dict) or "level" not in s:
            raise ValueError
    except (OSError, ValueError):
        s = initial(now)
    elapsed = max(0.0, min(now - float(s["t"]), MAX_CATCH_UP))
    for _ in range(int(elapsed)):
        step(s)
    s["t"] = now
    return s


def save(workspace: Path, s: dict[str, Any]) -> None:
    _path(workspace).write_text(json.dumps(s), encoding="utf-8")


def state(workspace: Path, now: float | None = None) -> dict[str, Any]:
    s = load(workspace, now)
    save(workspace, s)
    return readings(s)


def command(workspace: Path, *, pump: bool | None, valve: float | None, source: str = "operator", now: float | None = None) -> dict[str, Any]:
    """Take manual control and set the pump and/or valve."""
    if valve is not None and not 0 <= valve <= 100:
        raise MachineOpError("The valve opens from 0 to 100 percent")
    if pump is None and valve is None:
        raise MachineOpError("Say what to change: the pump or the valve")
    s = load(workspace, now)
    s["mode"], s["forced_by"] = "manual", source[:40]
    if pump is not None:
        s["pump"] = pump
    if valve is not None:
        s["valve"] = float(valve)
    save(workspace, s)
    return readings(s)


def reset(workspace: Path, now: float | None = None) -> dict[str, Any]:
    s = initial(time.time() if now is None else now)
    save(workspace, s)
    return readings(s)

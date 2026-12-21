"""Air-gapped mode: no downloads and no NVD calls, builds use only what the mirror holds.

The switch lives in the config folder (next to the saved workspace choice), not in the
database, so it works on databases created before it existed.
"""

from __future__ import annotations

import json
from typing import Any

from labforge_core.services.workspace import config_dir

CONFIG_NAME = "air-gapped.json"


class AirGapped(RuntimeError):
    """A network action was blocked because air-gapped mode is on."""


def _path():
    return config_dir() / CONFIG_NAME


def is_air_gapped() -> bool:
    try:
        data: Any = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("enabled") is True


def set_air_gapped(enabled: bool) -> None:
    target = _path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"enabled": bool(enabled)}), encoding="utf-8")
    tmp.replace(target)


def require_network(what: str) -> None:
    """Raise when air-gapped mode is on. ``what`` names the blocked action for the message."""
    if is_air_gapped():
        raise AirGapped(f"{what} is blocked because air-gapped mode is on")

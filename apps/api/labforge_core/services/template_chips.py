"""Short labels for a template card, worked out from what the template contains."""

from __future__ import annotations

from labforge_schema import LabConfig

from labforge_core.services.template_guide import has_guide
from labforge_core.services.template_params import params_for

LARGE_GB = 32


def chips(t: LabConfig) -> list[str]:
    out: list[str] = []
    nodes = [n for n in t.nodes if n.type.value != "internet"]
    if sum(n.config.memory_mb for n in nodes) >= LARGE_GB * 1024:
        out.append("Large")
    if params_for(t):
        out.append("Parameters")
    if has_guide(t.id):
        out.append("Guided")
    if t.provider.value == "docker":
        out.append("Docker")
    text = " ".join([*(r for n in nodes for r in n.config.roles), *(n.config.hostname for n in nodes)]).lower()
    if "wazuh" in text:
        out.append("Wazuh")
    if any(n.type.value in ("ics_plc", "ics_hmi") for n in nodes):
        out.append("OT")
    return out

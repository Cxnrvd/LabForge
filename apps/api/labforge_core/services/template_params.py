"""Template parameters: change a template's size before it is used.

Offered per template from what it contains, so nothing is promised that cannot be done:
the number of workstations (copies of the first one, each with its own name and address)
and whether the attacker machine is included.
"""

from __future__ import annotations

import ipaddress
import re
import uuid
from typing import Any

from labforge_schema import LabConfig

MAX_WORKSTATIONS = 20


def _of_type(t: LabConfig, kind: str) -> list[Any]:
    return [n for n in t.nodes if n.type.value == kind]


def params_for(t: LabConfig) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ws = _of_type(t, "workstation")
    if ws:
        out.append({"id": "workstations", "label": "Number of workstations", "kind": "number",
                    "min": 1, "max": MAX_WORKSTATIONS, "default": len(ws), "hint": f"1 to {MAX_WORKSTATIONS}"})
    if _of_type(t, "attacker"):
        out.append({"id": "attacker", "label": "Include attacker", "kind": "boolean", "default": True, "hint": ""})
    return out


def _next_name(base: str, taken: set[str]) -> str:
    m = re.match(r"^(.*?)(\d*)$", base)
    stem, digits = (m.group(1), m.group(2)) if m else (base, "")
    width = max(len(digits), 2)
    n = int(digits or 0)
    while True:
        n += 1
        cand = f"{stem}{n:0{width}d}"
        if cand.lower() not in taken:
            return cand


def _free_ip(t: LabConfig, used: set[str]) -> str:
    net = ipaddress.ip_network(t.network_cidr, strict=False)
    hosts = list(net.hosts())
    for h in hosts[99:] + hosts[:99]:
        if str(h) not in used:
            return str(h)
    raise ValueError("no free address left in the lab network")


def apply(t: LabConfig, values: dict[str, Any]) -> LabConfig:
    """A copy of the template with the chosen values. Raises ValueError on a value out of range."""
    declared = {p["id"]: p for p in params_for(t)}
    for k in values:
        if k not in declared:
            raise ValueError(f"this template has no setting called {k!r}")
    out = t.model_copy(deep=True)
    if "attacker" in values and values["attacker"] is False:
        gone = {n.id for n in _of_type(out, "attacker")}
        out.nodes = [n for n in out.nodes if n.id not in gone]
        out.edges = [e for e in out.edges if e.source not in gone and e.target not in gone]
    if "workstations" in values:
        want = values["workstations"]
        if not isinstance(want, int) or isinstance(want, bool) or not 1 <= want <= MAX_WORKSTATIONS:
            raise ValueError(f"number of workstations must be 1 to {MAX_WORKSTATIONS}")
        ws = _of_type(out, "workstation")
        if want < len(ws):
            gone = {n.id for n in ws[want:]}
            out.nodes = [n for n in out.nodes if n.id not in gone]
            out.edges = [e for e in out.edges if e.source not in gone and e.target not in gone]
        elif want > len(ws):
            model = ws[0]
            taken = {n.config.hostname.lower() for n in out.nodes}
            used = {n.config.ip for n in out.nodes}
            model_edges = [e for e in out.edges if model.id in (e.source, e.target)]
            name = ws[-1].config.hostname
            for i in range(want - len(ws)):
                name = _next_name(name, taken)
                taken.add(name.lower())
                ip = _free_ip(out, used)
                used.add(ip)
                nid = name.lower()
                copy = model.model_copy(deep=True)
                copy.id = nid
                copy.label = name
                copy.config.hostname = name
                copy.config.ip = ip
                copy.position = type(model.position)(x=model.position.x, y=model.position.y + 120 * (len(ws) + i))
                out.nodes.append(copy)
                for e in model_edges:
                    c = e.model_copy(deep=True)
                    c.id = f"e-{uuid.uuid4().hex[:8]}"
                    if c.source == model.id:
                        c.source = nid
                    else:
                        c.target = nid
                    out.edges.append(c)
    return LabConfig.model_validate(out.model_dump(mode="json"))

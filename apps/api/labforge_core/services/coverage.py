"""Detection coverage: which ATT&CK techniques were tried, and whether the SIEM caught them.

Evidence comes from Atomic runs (each is checked against the Wazuh alerts of its lab). Techniques named
by the bundled scenarios and the Atomic library are listed too, as "not run" until a test covers them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from labforge_core.scenarios.attack import tactic_of
from labforge_core.scenarios.compile import get_scenarios
from labforge_core.services import atomics

TACTICS: list[tuple[str, str]] = [
    ("recon", "Reconnaissance"), ("resdev", "Resource development"), ("initial", "Initial access"),
    ("exec", "Execution"), ("persist", "Persistence"), ("privesc", "Privilege escalation"),
    ("evasion", "Defense evasion"), ("cred", "Credential access"), ("disc", "Discovery"),
    ("lateral", "Lateral movement"), ("collect", "Collection"), ("c2", "Command and control"),
    ("exfil", "Exfiltration"), ("impact", "Impact"),
]


def _entry(technique: str) -> dict[str, Any]:
    return {"technique": technique, "name": "", "status": "not-run", "scenarios": [], "tests": [], "rules": [], "runs": 0, "last_run": None, "why": None}


def build(labs: list[tuple[int, str, Path]], *, lab_id: int | None = None, scenario_id: str | None = None) -> dict[str, Any]:
    """``labs`` are ``(id, name, workspace)``. The matrix keeps only the techniques that fit the filters."""
    techs: dict[str, dict[str, Any]] = {}

    def get(t: str) -> dict[str, Any]:
        return techs.setdefault(t, _entry(t))

    scenarios = get_scenarios().all()
    for spec in scenarios:
        if scenario_id and spec.id != scenario_id:
            continue
        for step in spec.steps:
            if step.technique:
                e = get(step.technique)
                row = {"id": spec.id, "title": spec.title, "step": step.name}
                if row not in e["scenarios"]:
                    e["scenarios"].append(row)
    if not scenario_id:
        for t in atomics.load_catalog():
            get(t["technique"])["name"] = t.get("technique_name") or ""

    for lid, lname, workspace in labs:
        if lab_id is not None and lid != lab_id:
            continue
        for run in atomics.recorded_history(workspace):
            tech = str(run.get("technique", ""))
            if not tech:
                continue
            e = get(tech)
            e["name"] = e["name"] or str(run.get("name", ""))
            state = (run.get("detection") or {}).get("state")
            e["runs"] += 1
            e["last_run"] = max(e["last_run"] or 0, float(run.get("started", 0)))
            name = str(run.get("name", ""))
            if name and name not in e["tests"]:
                e["tests"].append(name)
            if state == "detected":
                e["status"] = "detected"
                for a in (run.get("detection") or {}).get("alerts", []):
                    rule = {"lab": lname, "rule_id": a.get("rule_id"), "description": a.get("description"), "level": a.get("level")}
                    if rule not in e["rules"]:
                        e["rules"].append(rule)
            elif state == "not-detected" and e["status"] != "detected":
                e["status"] = "missed"
                e["why"] = (run.get("detection") or {}).get("why")

    columns = []
    for tid, label in TACTICS:
        rows = sorted((e for e in techs.values() if tactic_of(e["technique"]) == tid), key=lambda e: e["technique"])
        if rows:
            columns.append({"id": tid, "label": label, "techniques": rows})
    other = sorted((e for e in techs.values() if tactic_of(e["technique"]) is None), key=lambda e: e["technique"])
    if other:
        columns.append({"id": "other", "label": "Other", "techniques": other})
    counts = {s: sum(1 for e in techs.values() if e["status"] == s) for s in ("detected", "missed", "not-run")}
    return {
        "columns": columns,
        "counts": counts,
        "scenarios": [{"id": s.id, "title": s.title} for s in scenarios],
        "labs": [{"id": lid, "name": lname} for lid, lname, _ in labs],
    }

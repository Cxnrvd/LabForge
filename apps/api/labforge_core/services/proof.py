"""One pass/fail answer for "is this lab really what I asked for?".

Joins three things the lab already knows: whether each container is up and healthy, whether each
Vulnerability Pack's own checks pass inside the machine (version, config, listening port), and the
SIEM agent when the lab has one. The checks are the read-only ones packs ship. Nothing is exploited.
"""

from __future__ import annotations

from typing import Any

VERDICTS = ("proven", "partly", "not_proven", "nothing_to_check")


def build(
    *,
    health: dict[str, Any] | None,
    verify: dict[str, Any] | None,
    packs: dict[str, list[dict[str, Any]]],
    agents: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Pure function over results already collected, so it is easy to test."""
    containers = {s["service"]: s for s in (health or {}).get("services", [])}
    results = (verify or {}).get("hosts", {})
    hosts = sorted(set(containers) | set(results) | set(packs))
    machines: list[dict[str, Any]] = []
    for host in hosts:
        c = containers.get(host)
        r = results.get(host)
        checks = (r or {}).get("checks", [])
        failed = [{"pack": x["pack"], "check": x["check"], "detail": x.get("detail", "")} for x in checks if x["status"] != "ok"]
        if r is None:
            state = "unchecked" if packs.get(host) else "no_packs"
        elif r["status"] == "error":
            state = "error"
        else:
            state = "failed" if failed else "ok"
        up = c is None or c["status"] == "ready"
        machines.append({
            "hostname": host,
            "container": c["status"] if c else None,
            "container_message": c["message"] if c else None,
            "packs": [p["id"] if isinstance(p, dict) and "id" in p else str(p) for p in packs.get(host, [])],
            "checks_ok": len(checks) - len(failed), "checks_total": len(checks),
            "failed": failed, "error": (r or {}).get("error"),
            "state": state if up else ("failed" if state in ("ok", "unchecked", "no_packs") else state),
            "up": up,
        })
    checkable = [m for m in machines if m["packs"]]
    problems = [m for m in machines if not m["up"] or m["state"] in ("failed", "error")]
    unchecked = [m for m in checkable if m["state"] == "unchecked"]
    siem = agents or []
    bad_agents = [a for a in siem if str(a.get("status", "")).lower() not in ("active", "active/local")]
    if not machines or (not checkable and not siem and not problems):
        verdict = "nothing_to_check"
        summary = "This lab has no packs with checks, so there is nothing to prove beyond the machines being up."
        if machines and all(m["up"] for m in machines):
            summary = "Every machine is up. This lab has no packs with checks, so nothing more can be proven."
    elif problems or bad_agents:
        verdict = "not_proven" if len(problems) + len(bad_agents) >= max(1, len(machines) // 2) else "partly"
        parts = []
        if problems:
            parts.append(f"{len(problems)} machine{'s' if len(problems) != 1 else ''} not as built ({', '.join(m['hostname'] for m in problems)})")
        if bad_agents:
            parts.append(f"SIEM agent not active ({', '.join(str(a.get('name')) for a in bad_agents)})")
        summary = "; ".join(parts) + "."
    elif unchecked:
        verdict, summary = "partly", f"Checks have not run yet on {', '.join(m['hostname'] for m in unchecked)}."
    else:
        verdict = "proven"
        total = sum(m["checks_total"] for m in machines)
        if not checkable and siem:
            summary = (f"Every machine is up and {len(siem)} SIEM agent{'s are' if len(siem) != 1 else ' is'} active. "
                       "This lab has no pack checks, so nothing more can be proven.")
            return {"verdict": verdict, "summary": summary, "machines": machines, "agents": siem}
        summary = f"All {total} checks passed on {len(checkable)} machine{'s' if len(checkable) != 1 else ''}, and every machine is up."
    return {"verdict": verdict, "summary": summary, "machines": machines, "agents": siem}

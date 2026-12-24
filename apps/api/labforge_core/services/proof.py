"""One pass/fail answer for "is this lab really what I asked for?".

Joins three things the lab already knows: whether each container is up and healthy, whether each
Vulnerability Pack's own checks pass inside the machine (version, config, listening port), and the
SIEM agent when the lab has one. The checks are the read-only ones packs ship. Nothing is exploited.
"""

from __future__ import annotations

from typing import Any

VERDICTS = ("proven", "partly", "not_proven", "nothing_to_check")


_LEVEL_RANK = {None: 0, "port_open": 1, "version_confirmed": 2, "exploit_confirmed": 3}
_LEVEL_WORD = {
    "port_open": "a port is open",
    "version_confirmed": "the service is confirmed",
    "exploit_confirmed": "the exploit is confirmed",
}


def build(
    *,
    health: dict[str, Any] | None,
    verify: dict[str, Any] | None,
    packs: dict[str, list[dict[str, Any]]],
    agents: list[dict[str, Any]] | None = None,
    levels: dict[tuple[str, str], str] | None = None,
) -> dict[str, Any]:
    """Pure function over results already collected, so it is easy to test.

    ``levels`` maps (pack id, check name) to the evidence a passing check
    gives (C-b): ``port_open``, ``version_confirmed`` or
    ``exploit_confirmed``. When given, a machine whose only passing evidence
    is an open port is not counted as proven. When omitted, grading is
    skipped and the verdict is unchanged.
    """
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
        # Strongest evidence among this machine's passing checks (C-b).
        proof_level: str | None = None
        if levels is not None:
            passed = [(x["pack"], x["check"]) for x in checks if x["status"] == "ok"]
            for key in passed:
                lvl = levels.get(key)
                if _LEVEL_RANK.get(lvl, 0) > _LEVEL_RANK.get(proof_level, 0):
                    proof_level = lvl
        machines.append({
            "hostname": host,
            "container": c["status"] if c else None,
            "container_message": c["message"] if c else None,
            # pack_summary() rows key the id as "pack_id"; keep "id" as a
            # fallback so a hand-built row still resolves rather than being
            # stringified (which never matched the graded pack ids below).
            "packs": [(p.get("pack_id") or p.get("id") or str(p)) if isinstance(p, dict) else str(p) for p in packs.get(host, [])],
            "checks_ok": len(checks) - len(failed), "checks_total": len(checks),
            "failed": failed, "error": (r or {}).get("error"),
            "state": state if up else ("failed" if state in ("ok", "unchecked", "no_packs") else state),
            "up": up,
            "proof_level": proof_level,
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
        # Every machine is up and every check passed. But "proven" is earned only
        # when EVERY pack on EVERY machine has at least one passing check that
        # confirms the real software (version_confirmed or better). A machine's
        # single strongest piece of evidence is not enough: a pack that ships no
        # checks, a passing check of unknown strength, or a pack whose only pass
        # is an open port each fall short — even when another pack on the same
        # machine is fully confirmed (C-b, retest item 5).
        weak_machines: list[str] = []
        if levels is not None:
            need = _LEVEL_RANK["version_confirmed"]
            for m in checkable:
                host_checks = (results.get(m["hostname"]) or {}).get("checks", [])
                best: dict[str, int] = {}
                for x in host_checks:
                    if x["status"] != "ok":
                        continue
                    rank = _LEVEL_RANK.get(levels.get((x["pack"], x["check"])), 0)
                    best[x["pack"]] = max(best.get(x["pack"], 0), rank)
                if any(best.get(pack_id, 0) < need for pack_id in m["packs"]):
                    weak_machines.append(m["hostname"])
        if weak_machines:
            verdict = "partly"
            names = ", ".join(weak_machines)
            summary = (
                f"Every machine is up and every check passed, but on {names} not every pack "
                "confirms the real software is there: a check shows only that a port is open, "
                "is of unknown strength, or the pack ships no checks at all. That is not proof."
            )
        else:
            verdict = "proven"
            total = sum(m["checks_total"] for m in machines)
            if not checkable and siem:
                summary = (f"Every machine is up and {len(siem)} SIEM agent{'s are' if len(siem) != 1 else ' is'} active. "
                           "This lab has no pack checks, so nothing more can be proven.")
                return {"verdict": verdict, "summary": summary, "machines": machines, "agents": siem}
            summary = f"All {total} checks passed on {len(checkable)} machine{'s' if len(checkable) != 1 else ''}, and every machine is up."
    return {"verdict": verdict, "summary": summary, "machines": machines, "agents": siem}

"""Atomic tests: small attacker actions you run on one machine to see if your detection notices.

Tests are read from the Atomic Red Team file layout (``<technique>/<technique>.yaml``): the
bundled folder first, then any folders in ``LABFORGE_ATOMIC_DIRS``. A run executes the test's
command in the machine, can run its cleanup, and then looks in the lab's Wazuh manager for an
alert on that machine that names the same technique. Runs are kept in ``atomic-history.json``.
"""

from __future__ import annotations

import json
import re
import shlex
import time
import uuid
from pathlib import Path
from typing import Any

import yaml

from labforge_core.services import machine_ops
from labforge_core.services.machine_ops import MachineOpError, check_hostname
from labforge_core.settings import get_settings

BUNDLED = Path(__file__).resolve().parent.parent / "atomics" / "library"
_HISTORY = "atomic-history.json"
_MAX_HISTORY = 100
_OUTPUT_LIMIT = 8000
# Alerts take a little while to arrive, so "not detected" is only said after this long.
DETECTION_WAIT_SECONDS = 60
# A run is checked for detection for this long after it started.
DETECTION_WINDOW_SECONDS = 600
_TECH_RE = re.compile(r"^T\d{4}(\.\d{3})?$")
_ARG_RE = re.compile(r"#\{([A-Za-z0-9_]+)\}")
_SAFE_VALUE = re.compile(r"^[A-Za-z0-9 _./:@=,+%-]{0,200}$")


def _dirs() -> list[Path]:
    return [BUNDLED, *get_settings().atomic_dirs]


def load_catalog() -> list[dict[str, Any]]:
    """Every test, as dicts: id (``T1033#1``), technique, technique_name, name, description, platforms, inputs."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in _dirs():
        if not root.is_dir():
            continue
        for folder in sorted(root.iterdir()):
            file = folder / f"{folder.name}.yaml"
            if not _TECH_RE.match(folder.name) or not file.is_file() or folder.name in seen:
                continue
            try:
                doc = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError):
                continue
            seen.add(folder.name)
            for i, t in enumerate(doc.get("atomic_tests") or [], start=1):
                ex = t.get("executor") or {}
                if not isinstance(t, dict) or not ex.get("command"):
                    continue
                args = t.get("input_arguments") or {}
                out.append({
                    "id": f"{folder.name}#{i}",
                    "technique": folder.name,
                    "technique_name": str(doc.get("display_name") or folder.name),
                    "name": str(t.get("name") or f"Test {i}"),
                    "description": str(t.get("description") or "").strip(),
                    "platforms": [str(p).lower() for p in t.get("supported_platforms") or []],
                    # Wazuh rule ids that count as detection even when the alert carries no MITRE tag
                    # (the manager only tags alerts once its MITRE database has loaded).
                    "wazuh_rules": [str(x) for x in t.get("wazuh_rules") or []],
                    "executor": str(ex.get("name") or "sh"),
                    "elevation": bool(ex.get("elevation_required")),
                    "inputs": [{"name": k, "description": str((v or {}).get("description") or ""),
                                "default": str((v or {}).get("default") if (v or {}).get("default") is not None else "")}
                               for k, v in args.items()],
                    "command": str(ex["command"]),
                    "cleanup": str(ex.get("cleanup_command") or ""),
                })
    return out


def search(platform: str, query: str = "") -> list[dict[str, Any]]:
    q = query.strip().lower()
    rows = [t for t in load_catalog() if platform in t["platforms"]]
    if q:
        rows = [t for t in rows if q in t["technique"].lower() or q in t["name"].lower() or q in t["technique_name"].lower()]
    return rows


def find(test_id: str) -> dict[str, Any]:
    for t in load_catalog():
        if t["id"] == test_id:
            return t
    raise MachineOpError(f"There is no Atomic test {test_id!r}")


def render(test: dict[str, Any], values: dict[str, str] | None, *, cleanup: bool = False) -> str:
    """The command with ``#{name}`` filled from the values, else the test's defaults."""
    values = values or {}
    defaults = {i["name"]: i["default"] for i in test["inputs"]}
    for key, val in values.items():
        if key not in defaults:
            raise MachineOpError(f"{key!r} is not an input of this test")
        if not _SAFE_VALUE.match(val):
            raise MachineOpError(f"The value for {key} has characters that are not allowed")
    merged = {**defaults, **values}
    text = test["cleanup"] if cleanup else test["command"]
    return _ARG_RE.sub(lambda m: shlex.quote(merged[m.group(1)]) if m.group(1) in merged and " " in merged[m.group(1)] else merged.get(m.group(1), m.group(0)), text)


# ---------------------------------------------------------------- history


def _load_history(workspace: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads((workspace / _HISTORY).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_history(workspace: Path, rows: list[dict[str, Any]]) -> None:
    (workspace / _HISTORY).write_text(json.dumps(rows[:_MAX_HISTORY], indent=2), encoding="utf-8")


# ---------------------------------------------------------------- running


def run(workspace: Path, hostname: str, test_id: str, values: dict[str, str] | None, *, cleanup: bool, use_docker: bool) -> dict[str, Any]:
    check_hostname(hostname)
    test = find(test_id)
    if test["executor"] not in ("sh", "bash"):
        raise MachineOpError("Only shell tests (sh and bash) can run for now. Windows tests need a Windows machine")
    script = render(test, values)
    wrapped = script if test["executor"] == "sh" else f"bash -c {shlex.quote(script)}"
    started = time.time()
    proc = machine_ops._run(workspace, hostname, wrapped + "\n", use_docker=use_docker, timeout=120)
    output = ((proc.stdout or "") + (proc.stderr or ""))[-_OUTPUT_LIMIT:]
    cleaned: bool | None = None
    if cleanup and test["cleanup"]:
        clean = machine_ops._run(workspace, hostname, render(test, values, cleanup=True) + "\n", use_docker=use_docker, timeout=60)
        cleaned = clean.returncode == 0
    record: dict[str, Any] = {
        "id": uuid.uuid4().hex[:8], "host": hostname, "test_id": test_id, "technique": test["technique"],
        "name": test["name"], "command": script, "exit_code": proc.returncode, "output": output,
        "cleaned_up": cleaned, "started": started, "wazuh_rules": test.get("wazuh_rules", []), "detection": {"state": "waiting", "alerts": []},
    }
    history = _load_history(workspace)
    _save_history(workspace, [record, *history])
    return record


# ---------------------------------------------------------------- detection


def parse_alerts(text: str) -> list[dict[str, Any]]:
    """Wazuh ``alerts.json`` lines into {time, agent, rule_id, description, level, mitre}."""
    out: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            a = json.loads(line)
        except ValueError:
            continue
        rule = a.get("rule") or {}
        stamp = _epoch(str(a.get("timestamp") or ""))
        if stamp is None or not rule.get("id"):
            continue
        out.append({
            "time": stamp, "agent": str((a.get("agent") or {}).get("name") or ""), "rule_id": str(rule["id"]),
            "description": str(rule.get("description") or ""), "level": int(rule.get("level") or 0),
            "mitre": [str(x) for x in ((rule.get("mitre") or {}).get("id") or [])],
        })
    return out


def _epoch(stamp: str) -> float | None:
    from datetime import datetime

    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%S.%f%z").timestamp()
    except ValueError:
        try:
            return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None


def judge(record: dict[str, Any], alerts: list[dict[str, Any]], *, now: float,
          agents: dict[str, str] | None = None) -> dict[str, Any]:
    """Detected when an alert on that machine, after the run began, names the test's technique."""
    start = float(record["started"]) - 5
    base = record["technique"].split(".")[0]
    mine = [a for a in alerts if a["agent"] == record["host"] and a["time"] >= start]
    rules = {str(x) for x in record.get("wazuh_rules") or []}
    hits = [a for a in mine
            if any(m == record["technique"] or m.split(".")[0] == base for m in a["mitre"])
            or str(a["rule_id"]) in rules]
    if hits:
        shown = sorted(hits, key=lambda a: -a["level"])[:5]
        return {"state": "detected", "alerts": [{k: a[k] for k in ("rule_id", "description", "level")} for a in shown], "other_alerts": len(mine) - len(hits)}
    if now - float(record["started"]) < DETECTION_WAIT_SECONDS:
        return {"state": "waiting", "alerts": [], "other_alerts": len(mine)}
    why = explain_miss(record, alerts, agents)
    return {"state": "not-detected", "alerts": [], "other_alerts": len(mine), "why": why}


def parse_agents(text: str) -> dict[str, str]:
    """``agent_control -l`` output into ``{agent name: "active" | "never connected" | ...}``."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"\s*ID:\s*\d+,\s*Name:\s*([^,]+),.*?,\s*([A-Za-z /]+?)\s*$", line)
        if m:
            out[m.group(1).strip()] = m.group(2).strip().lower().split("/")[0]
    return out


def siem_agents(workspace: Path, *, use_docker: bool = True) -> list[dict[str, str]]:
    """Agents the Wazuh manager knows, as ``[{"name", "status"}]``. Empty when the lab has no manager
    or it cannot be asked. The manager itself is left out."""
    manager = wazuh_host(workspace)
    if manager is None:
        return []
    try:
        proc = machine_ops._run(workspace, manager, "/var/ossec/bin/agent_control -l 2>/dev/null\n", use_docker=use_docker, timeout=30)
    except MachineOpError:
        return []
    if proc.returncode != 0:
        return []
    return [{"name": n, "status": st} for n, st in parse_agents(proc.stdout or "").items() if not n.endswith("(server)")]


def explain_miss(record: dict[str, Any], alerts: list[dict[str, Any]],
                 agents: dict[str, str] | None = None) -> dict[str, str]:
    """Why a test shows as not detected: ``{"cause": code, "message": plain words}``."""
    host = str(record["host"])
    technique = str(record["technique"])
    start = float(record["started"]) - 5
    if agents is not None and host not in agents:
        return {"cause": "agent_missing", "message": f"{host} is not registered with the Wazuh manager, so it cannot send alerts. Check that the Wazuh agent is installed on it and enrolled."}
    if agents is not None and agents.get(host) not in (None, "active"):
        return {"cause": "agent_offline", "message": f"The Wazuh agent on {host} is {agents[host]}, so no alerts can arrive from it. Check the manager's agent list."}
    if not alerts:
        return {"cause": "no_alerts", "message": "The manager has recorded no alerts at all. Check that Wazuh is running and that agents are connected."}
    from_host = [a for a in alerts if a["agent"] == host]
    if not from_host:
        return {"cause": "agent_silent", "message": f"The manager has alerts, but none from {host}. Its agent is probably not connected."}
    after = [a for a in from_host if a["time"] >= start]
    if not after:
        return {"cause": "host_quiet", "message": f"{host} has sent alerts before, but none since the test started. Wazuh's default rules probably do not cover this command, so it raised nothing. Try a technique that writes to the auth or system log, or add a rule for it."}
    return {"cause": "no_rule_match", "message": f"The agent works ({len(after)} alerts from {host} since the test), but none name {technique}. The test ran, and your rules do not cover it."}


def wazuh_host(workspace: Path) -> str | None:
    """The machine that runs the Wazuh manager, from the lab's topology."""
    try:
        data = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for node in data.get("nodes", []):
        cfg = node.get("config") or {}
        if "wazuh-manager" in (cfg.get("roles") or []) and cfg.get("hostname"):
            return str(cfg["hostname"])
    return None


def history(workspace: Path, hostname: str | None, *, use_docker: bool, now: float | None = None) -> list[dict[str, Any]]:
    """Past runs, newest first. Runs still inside the detection window are checked again."""
    t = time.time() if now is None else now
    rows = _load_history(workspace)
    pending = [r for r in rows if r.get("detection", {}).get("state") in ("waiting", "not-detected")
               and t - float(r["started"]) < DETECTION_WINDOW_SECONDS]
    if pending:
        manager = wazuh_host(workspace)
        if manager is None:
            for r in pending:
                r["detection"] = {"state": "no-source", "alerts": [], "other_alerts": 0}
        else:
            try:
                proc = machine_ops._run(workspace, manager, "tail -n 5000 /var/ossec/logs/alerts/alerts.json 2>/dev/null\n",
                                        use_docker=use_docker, timeout=30)
                alerts = parse_alerts(proc.stdout or "") if proc.returncode == 0 else []
            except MachineOpError:
                alerts = []
            agents: dict[str, str] | None = None
            if any(t - float(r["started"]) >= DETECTION_WAIT_SECONDS for r in pending):
                try:
                    ap = machine_ops._run(workspace, manager, "/var/ossec/bin/agent_control -l 2>/dev/null\n",
                                          use_docker=use_docker, timeout=30)
                    if ap.returncode == 0 and (ap.stdout or "").strip():
                        agents = parse_agents(ap.stdout)
                except MachineOpError:
                    agents = None
            for r in pending:
                r["detection"] = judge(r, alerts, now=t, agents=agents)
        _save_history(workspace, rows)
    return [r for r in rows if hostname is None or r["host"] == hostname]


def detection_events(workspace: Path, *, use_docker: bool, limit: int = 10) -> list[dict[str, Any]]:
    """Recent Wazuh alerts of level 7 and up, shaped like lab events. Empty when there is no manager."""
    from datetime import UTC, datetime

    manager = wazuh_host(workspace)
    if manager is None:
        return []
    try:
        proc = machine_ops._run(workspace, manager, "tail -n 2000 /var/ossec/logs/alerts/alerts.json 2>/dev/null\n",
                                use_docker=use_docker, timeout=20)
    except MachineOpError:
        return []
    alerts = [a for a in parse_alerts(proc.stdout or "") if a["level"] >= 7]
    return [{"at": datetime.fromtimestamp(a["time"], UTC).isoformat(), "kind": "detection", "machine": manager,
             "title": f"Detection on {manager}", "detail": f"{a['description']} (rule {a['rule_id']}, {a['agent']})"}
            for a in alerts[-limit:]][::-1]


def topology_hosts(workspace: Path) -> list[str]:
    """Hostnames of the lab's machines, from its topology file."""
    try:
        data = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(n["config"]["hostname"]) for n in data.get("nodes", []) if (n.get("config") or {}).get("hostname")]


def recorded_history(workspace: Path) -> list[dict[str, Any]]:
    """Past runs as they were last saved, without asking the SIEM again."""
    return _load_history(workspace)

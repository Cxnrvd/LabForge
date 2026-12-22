"""Per-container health for a running Docker lab, with how long slow roles usually take.

The lab status ("building", "partial") is one word. People need to see which container is still
starting, which one is stuck, and whether a ten minute wait is normal for it.
"""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labforge_core.services import docker_runtime

# (words that must all appear in the service name) -> (usual minutes low, high, note)
_SLOW: list[tuple[tuple[str, ...], tuple[int, int]]] = [
    (("wazuh", "dashboard"), (2, 5)),
    (("wazuh", "indexer"), (1, 3)),
    (("wazuh", "manager"), (2, 5)),
    (("elasticsearch",), (2, 5)),
    (("kibana",), (3, 8)),
    (("splunk",), (3, 8)),
    (("win",), (20, 60)),  # dockur/windows reports 5.3 GB for Server 2019; download, OOBE and first-boot bring the usual run to about 20 to 60 minutes
]


def usual_minutes(service: str) -> tuple[int, int] | None:
    name = service.lower()
    for words, span in _SLOW:
        if all(w in name for w in words):
            return span
    return None


def _started_at(ids: list[str]) -> dict[str, datetime]:
    if not ids:
        return {}
    try:
        proc = docker_runtime._run(["docker", "inspect", "-f", "{{.Id}} {{.State.StartedAt}}", *ids], timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    out: dict[str, datetime] = {}
    for line in proc.stdout.splitlines():
        cid, _, stamp = line.partition(" ")
        try:
            out[cid[:12]] = datetime.fromisoformat(stamp.strip().replace("Z", "+00:00").split(".")[0] + "+00:00")
        except ValueError:
            continue
    return out


def _tail(workspace: Path, service: str, lines: int = 4) -> list[str]:
    project = docker_runtime.read_project(workspace)
    if not project:
        return []
    try:
        proc = docker_runtime._run(
            ["docker", "compose", "-p", project, "logs", "--no-color", "--tail", str(lines), service],
            cwd=workspace, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [ln.split("|", 1)[-1].strip() for ln in proc.stdout.splitlines() if ln.strip()][-lines:]


def verdict(state: str, health: str, elapsed_min: float | None, usual: tuple[int, int] | None) -> tuple[str, str]:
    """``(status, message)``: status is ready, starting, slow, unhealthy, stopped or paused."""
    if state == "paused":
        return "paused", "Paused"
    if state in ("exited", "dead", "created"):
        return "stopped", "Not running"
    if state != "running":
        return "starting", f"Container is {state}"
    if health == "unhealthy":
        return "unhealthy", "Its health check is failing"
    if health == "starting":
        if usual and elapsed_min is not None and elapsed_min > usual[1] * 1.5:
            return "slow", f"Still starting after {int(elapsed_min)} min, longer than the usual {usual[0]} to {usual[1]}"
        if usual:
            return "starting", f"Still starting. This usually takes {usual[0]} to {usual[1]} minutes"
        return "starting", "Still starting"
    return "ready", "Healthy" if health == "healthy" else "Running"


def detail(workspace: Path, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    rows = docker_runtime.ps(workspace)
    ids = [r["id"] for r in rows if r.get("id")]
    started = _started_at(ids)
    services: list[dict[str, Any]] = []
    for r in rows:
        began = started.get((r.get("id") or "")[:12])
        elapsed = (now - began).total_seconds() / 60 if began and r["state"] == "running" else None
        usual = usual_minutes(r["service"])
        status, message = verdict(r["state"], r["health"], elapsed, usual)
        item: dict[str, Any] = {
            "service": r["service"], "state": r["state"], "health": r["health"] or None,
            "status": status, "message": message,
            "elapsed_min": round(elapsed, 1) if elapsed is not None else None,
            "usual_min": list(usual) if usual else None,
            "remaining_min": (max(0, round(usual[1] - elapsed, 1)) if usual and elapsed is not None
                              and status in ("starting", "slow") else None),
            "logs": _tail(workspace, r["service"]) if status in ("starting", "slow", "unhealthy") else [],
        }
        services.append(item)
    order = {"unhealthy": 0, "slow": 1, "starting": 2, "stopped": 3, "paused": 4, "ready": 5}
    services.sort(key=lambda s: (order.get(s["status"], 9), s["service"]))
    counts: dict[str, int] = {}
    for s in services:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    return {"services": services, "counts": counts}

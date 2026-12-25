"""Nightly health checks: every template is checked on this computer, and the result is kept.

A check of one template has three kinds of step, all run locally and none of them starting a machine:

1. the topology validates (the same rules the Validation page applies);
2. the lab files generate (the Docker Compose bundle or the Vagrantfile);
3. every image or box the template needs is already on this computer.

``total`` counts the individual checks (one for each of the first two steps, one for each image), so
"7/8" means one image is missing. A check that did not start before the template's time budget ran
out counts as timed out, and the template shows as slow.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from labforge_core.models import get_engine
from labforge_core.models.db import HealthConfig, HealthRun
from labforge_core.services import images, template_loader
from labforge_core.services.validator import validate_topology

_LOG = logging.getLogger("labforge.health")

HISTORY_NIGHTS = 14
TEMPLATE_BUDGET_S = 120.0
SLOW_AFTER_S = 300.0
KEEP_RUNS_PER_TEMPLATE = 60

_lock = threading.Lock()
_batch: dict[str, Any] | None = None

# Swapped by tests.
_now: Callable[[], datetime] = lambda: datetime.now(UTC)  # noqa: E731


class HealthError(RuntimeError):
    def __init__(self, message: str, code: str, status: int = 400) -> None:
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


# ---- config ----


def _config(session: Session) -> HealthConfig:
    row = session.get(HealthConfig, 1)
    if row is None:
        row = HealthConfig(id=1)
        session.add(row)
        session.commit()
        session.refresh(row)
    return row


def parse_time(value: str) -> str:
    try:
        h, m = value.split(":")
        hh, mm = int(h), int(m)
    except ValueError as exc:
        raise HealthError("Use a time like 02:00.", "bad_time") from exc
    if not (0 <= hh <= 23 and 0 <= mm <= 59) or len(m) != 2:
        raise HealthError("Use a time like 02:00.", "bad_time")
    return f"{hh:02d}:{mm:02d}"


def set_schedule(session: Session, run_at: str, enabled: bool) -> dict[str, Any]:
    row = _config(session)
    row.run_at = parse_time(run_at)
    row.enabled = enabled
    session.add(row)
    session.commit()
    return {"run_at": row.run_at, "enabled": row.enabled}


# ---- one template ----


def _step(name: str, ok: bool, started: float, detail: str = "", skipped: bool = False) -> dict[str, Any]:
    return {
        "name": name,
        "state": "skipped" if skipped else ("done" if ok else "fail"),
        "detail": detail,
        "seconds": round(time.monotonic() - started, 2),
    }


def _short(items: list[str], limit: int = 2) -> str:
    return ", ".join(items[:limit]) + (f" and {len(items) - limit} more" if len(items) > limit else "")


def check_template(template_id: str) -> dict[str, Any]:
    """Run the checks for one template. Returns steps, counts, a status and the first failure reason."""
    began = time.monotonic()
    deadline = began + TEMPLATE_BUDGET_S
    steps: list[dict[str, Any]] = []
    log: list[str] = []
    passed = total = timed_out = 0
    reasons: list[str] = []

    def say(text: str) -> None:
        log.append(f"{_now().astimezone().strftime('%H:%M:%S')} {text}")

    try:
        topology = template_loader.get_template(template_id)
    except Exception as exc:  # unreadable file, bad schema
        say(f"error: {exc}")
        return {
            "name": template_id, "steps": [_step("Read the template", False, began, str(exc))],
            "passed": 0, "total": 1, "status": "failing", "reason": f"Template could not be read: {exc}",
            "log": "\n".join(log), "seconds": time.monotonic() - began,
        }

    # 1. validation
    t0 = time.monotonic()
    total += 1
    result = validate_topology(topology)
    errors = [i for i in result.issues if getattr(i.severity, "value", i.severity) == "error"]
    if errors:
        msg = f"{len(errors)} validation error{'s' if len(errors) != 1 else ''}: {errors[0].message}"
        steps.append(_step("Check the topology", False, t0, msg))
        reasons.append(msg)
        say(f"error: {msg}")
    else:
        passed += 1
        steps.append(_step("Check the topology", True, t0, "No errors"))
        say("Topology has no validation errors")

    # 2. generate files
    t0 = time.monotonic()
    total += 1
    if time.monotonic() > deadline:
        timed_out += 1
        steps.append(_step("Generate lab files", False, t0, "Timed out", skipped=True))
    else:
        try:
            if topology.provider.value == "docker":
                from labforge_core.services.compose_generator import render

                render(topology, publish="none", project="lf-health")
            else:
                from labforge_core.services.generator import generate_artifacts

                generate_artifacts(topology)
            passed += 1
            steps.append(_step("Generate lab files", True, t0, "Files generated"))
            say("Lab files generated")
        except Exception as exc:
            msg = f"Lab files could not be generated: {exc}"
            steps.append(_step("Generate lab files", False, t0, msg))
            reasons.append(msg)
            say(f"error: {msg}")

    # 3. images
    t0 = time.monotonic()
    try:
        needs = images.topology_images(topology)
    except Exception as exc:
        total += 1
        msg = f"Images could not be listed: {exc}"
        steps.append(_step("Check images", False, t0, msg))
        reasons.append(msg)
        say(f"error: {msg}")
        needs = []
    docker_down = topology.provider.value == "docker" and bool(needs) and not images.engine_up()
    missing: list[str] = []
    for need in needs:
        total += 1
        if docker_down:
            continue
        if time.monotonic() > deadline:
            timed_out += 1
            continue
        ids = need.get("ids") or []
        ok = bool(ids) and all(images.is_present(i) for i in ids)
        if ok:
            passed += 1
            say(f"{need['label']} is on this computer")
        else:
            missing.append(need["label"])
            say(f"error: {need['label']} is not on this computer")
    if needs:
        if docker_down:
            msg = "Docker is not running"
            steps.append(_step("Check images", False, t0, msg))
            reasons.append(msg)
            say(f"error: {msg}")
        elif timed_out:
            msg = f"{timed_out} check{'s' if timed_out != 1 else ''} timed out"
            steps.append(_step("Check images", False, t0, msg))
            reasons.append(msg)
        elif missing:
            msg = f"Not on this computer: {_short(missing)}"
            steps.append(_step("Check images", False, t0, msg))
            reasons.append(msg)
        else:
            steps.append(_step("Check images", True, t0, f"{len(needs)} image{'s' if len(needs) != 1 else ''} ready"))
    elif not steps or steps[-1]["name"] != "Check images":
        steps.append(_step("Check images", True, t0, "Nothing to download"))

    elapsed = time.monotonic() - began
    failed = passed < total
    if failed and timed_out and not (missing or docker_down or any("validation" in r or "generated" in r for r in reasons)):
        status = "slow"
    elif failed:
        status = "failing"
    elif elapsed > SLOW_AFTER_S:
        status = "slow"
    else:
        status = "healthy"
    return {
        "name": topology.name, "steps": steps, "passed": passed, "total": total, "status": status,
        "reason": reasons[0] if reasons else "", "log": "\n".join(log), "seconds": elapsed,
    }


def run_template(template_id: str, trigger: str = "manual") -> int:
    """Check one template and store the result. Returns the run id."""
    with Session(get_engine()) as session:
        run = HealthRun(template_id=template_id, trigger=trigger, started_at=_now())
        session.add(run)
        session.commit()
        session.refresh(run)
        run_id = int(run.id or 0)
    try:
        out = check_template(template_id)
    except Exception as exc:  # never leave a run stuck at "running"
        _LOG.warning("health_check_crashed", extra={"template": template_id, "error": str(exc)})
        out = {"name": template_id, "steps": [], "passed": 0, "total": 1, "status": "failing",
               "reason": f"The check stopped: {exc}", "log": f"error: {exc}", "seconds": 0.0}
    with Session(get_engine()) as session:
        done = session.get(HealthRun, run_id)
        assert done is not None
        done.template_name = out["name"]
        done.finished_at = _now()
        done.duration_s = float(out["seconds"])
        done.status = out["status"]
        done.passed = out["passed"]
        done.total = out["total"]
        done.reason = out["reason"][:500]
        done.steps_json = json.dumps(out["steps"])
        done.log = out["log"]
        session.add(done)
        session.commit()
        _prune(session, template_id)
    return run_id


def _prune(session: Session, template_id: str) -> None:
    rows = session.exec(
        select(HealthRun).where(HealthRun.template_id == template_id).order_by(col(HealthRun.started_at).desc())
    ).all()
    for old in rows[KEEP_RUNS_PER_TEMPLATE:]:
        session.delete(old)
    session.commit()


# ---- batches ----


def template_ids() -> list[str]:
    return list(template_loader._template_index().keys())


def batch_state() -> dict[str, Any]:
    with _lock:
        return dict(_batch) if _batch else {"running": False}


def start_batch(trigger: str, only: str | None = None, *, wait: bool = False) -> dict[str, Any]:
    """Run all templates (or one) in a background thread. Only one batch runs at a time."""
    global _batch
    ids = [only] if only else template_ids()
    if only and only not in template_ids():
        raise HealthError("No such template.", "not_found", 404)
    with _lock:
        if _batch and _batch.get("running"):
            raise HealthError("A health check is already running.", "already_running", 409)
        _batch = {"running": True, "trigger": trigger, "total": len(ids), "done": 0, "current": None,
                  "started_at": _now().isoformat()}

    def work() -> None:
        global _batch
        try:
            for tid in ids:
                with _lock:
                    if _batch is not None:
                        _batch["current"] = tid
                run_template(tid, trigger)
                with _lock:
                    if _batch is not None:
                        _batch["done"] += 1
        finally:
            with _lock:
                _batch = {"running": False}

    th = threading.Thread(target=work, name="health-checks", daemon=True)
    th.start()
    if wait:
        th.join()
    return batch_state()


def _due(cfg: HealthConfig, now: datetime) -> bool:
    if not cfg.enabled:
        return False
    local = now.astimezone()
    today = local.strftime("%Y-%m-%d")
    return cfg.last_batch_date != today and local.strftime("%H:%M") >= cfg.run_at


def tick() -> bool:
    """Start tonight's batch when its time has come. Returns whether one started.

    Claims tonight's slot (commits ``last_batch_date = today`` to the config
    row) BEFORE spawning the background batch thread. Two reasons:

    1. In production, two threads can enter ``tick`` at the same moment
       (the in-process scheduler loop + a manual trigger, or two workers).
       Claiming first means at most one scheduled batch per calendar day;
       the loser's ``_due`` check against the just-written ``last_batch_date``
       returns False. start_batch's own ``_lock`` protects against the
       same-instant window where both still race past ``_due``: the first
       in flips ``_batch["running"]``; the second raises ``already_running``
       and returns False.
    2. In tests, the config row and the batch's HealthRun writes share one
       SQLite connection (``StaticPool`` + ``check_same_thread=False``).
       If the config commit races with ``run_template``'s HealthRun inserts
       from the batch thread, SQLAlchemy can raise ``StaleDataError``
       (seen 3 of 40 runs on CI). Commit the config first, then spawn the
       thread: the thread's writes happen serially after, on the same
       connection, and there is nothing to race with.
    """
    with Session(get_engine()) as session:
        cfg = _config(session)
        if not _due(cfg, _now()):
            return False
        cfg.last_batch_date = _now().astimezone().strftime("%Y-%m-%d")
        session.add(cfg)
        session.commit()
    try:
        start_batch("scheduled")
    except HealthError:
        # Someone else is already running tonight's batch. The slot is
        # claimed; we simply are not the thread that will do the work.
        return False
    return True


def scheduler_loop(stop: threading.Event, every_s: float = 30.0) -> None:
    from labforge_core.services import telemetry

    telemetry.heartbeat("Health checks")
    while not stop.wait(every_s):
        telemetry.heartbeat("Health checks")
        try:
            tick()
        except Exception as exc:
            _LOG.warning("health_tick_failed", extra={"error": str(exc)})


def next_run(cfg: HealthConfig, now: datetime) -> str | None:
    if not cfg.enabled:
        return None
    local = now.astimezone()
    h, m = (int(x) for x in cfg.run_at.split(":"))
    nxt = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if nxt <= local or cfg.last_batch_date == local.strftime("%Y-%m-%d"):
        nxt += timedelta(days=1)
    return nxt.isoformat()


# ---- reads ----


def _iso(d: datetime | None) -> str | None:
    if d is None:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).isoformat()


def run_row(r: HealthRun, *, detail: bool = False) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": r.id, "template_id": r.template_id, "template_name": r.template_name or r.template_id,
        "trigger": r.trigger, "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at),
        "duration_s": round(r.duration_s, 1), "status": r.status, "passed": r.passed, "total": r.total,
        "reason": r.reason,
    }
    if detail:
        row["steps"] = json.loads(r.steps_json or "[]")
        row["log"] = r.log
    return row


def overview(session: Session) -> dict[str, Any]:
    cfg = _config(session)
    now = _now()
    rows: list[dict[str, Any]] = []
    for tid in template_ids():
        try:
            name = template_loader.get_template(tid).name
        except Exception:
            name = tid
        runs = session.exec(
            select(HealthRun).where(HealthRun.template_id == tid, HealthRun.status != "running")
            .order_by(col(HealthRun.started_at).desc()).limit(HISTORY_NIGHTS)
        ).all()
        last = runs[0] if runs else None
        rows.append({
            "template_id": tid,
            "template_name": last.template_name if last and last.template_name else name,
            "last": run_row(last) if last else None,
            "history": [r.status for r in reversed(runs)],
        })
    checked = [r for r in rows if r["last"]]
    return {
        "schedule": {"run_at": cfg.run_at, "enabled": cfg.enabled, "next_run": next_run(cfg, now)},
        "batch": batch_state(),
        "healthy": sum(1 for r in checked if r["last"]["status"] == "healthy"),
        "checked": len(checked),
        "templates": rows,
    }


def runs_for(session: Session, template_id: str, limit: int = 14) -> list[dict[str, Any]]:
    rows = session.exec(
        select(HealthRun).where(HealthRun.template_id == template_id)
        .order_by(col(HealthRun.started_at).desc()).limit(limit)
    ).all()
    return [run_row(r) for r in rows]


def reconcile() -> int:
    """Runs left at "running" by a stopped API are marked as stopped."""
    n = 0
    with Session(get_engine()) as session:
        for r in session.exec(select(HealthRun).where(HealthRun.status == "running")).all():
            r.status, r.reason, r.finished_at = "failing", "The check stopped before it finished", _now()
            session.add(r)
            n += 1
        session.commit()
    return n

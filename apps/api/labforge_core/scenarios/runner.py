"""Run a compiled scenario against a lab, step by step on its timeline, in a background thread.

State lives in the lab workspace, so the monitor can read it at any time:

- ``.labforge-scenario.json``: progress (what participants may see: no answers);
- ``.labforge-scenario-key.json``: the answer key and the full compiled plan (instructor only).

One run per lab at a time. A run whose thread is gone (the API restarted) reads as
``interrupted``; starting again replaces it.
"""

from __future__ import annotations

import contextlib
import json
import logging
import random
import re
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labforge_core.scenarios.compile import CompiledScenario, CompiledStep, grade
from labforge_core.services import pack_verify

_LOGGER = logging.getLogger("labforge.scenarios")

STATE_FILE = ".labforge-scenario.json"
KEY_FILE = ".labforge-scenario-key.json"
ANSWERS_FILE = ".labforge-scenario-answers.json"
_OUTPUT_TAIL = 2000

_lock = threading.Lock()
_runs: dict[str, _Run] = {}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class ScenarioBusy(Exception):
    pass


Executor = Callable[[Path, str, str, bool, int], subprocess.CompletedProcess[str]]


def _default_exec(workspace: Path, host: str, script: str, use_docker: bool, timeout: int) -> subprocess.CompletedProcess[str]:
    return pack_verify.run_in_machine(workspace, host, script, use_docker=use_docker, timeout=timeout)


class RunOptions:
    """What the person starting a run chose besides the scenario: all optional."""

    def __init__(self, *, pause_on_fail: bool = False, noise: str | None = None,
                 lab_time: str | None = None):
        self.pause_on_fail = pause_on_fail
        # None = off, else "low" | "medium" | "high"
        self.noise = noise
        # ISO time to set the machines' clocks to before the first step; None = leave them.
        self.lab_time = lab_time

    def to_dict(self) -> dict[str, Any]:
        return {"pause_on_fail": self.pause_on_fail, "noise": self.noise, "lab_time": self.lab_time}


_NOISE_EVERY = {"low": 60.0, "medium": 20.0, "high": 8.0}
_NOISE_LINES = (
    'getent hosts example.com >/dev/null 2>&1; logger -t labforge-noise "dns lookup example.com"',
    'curl -s -m 3 -o /dev/null http://localhost/ >/dev/null 2>&1; logger -t labforge-noise "local web request"',
    'logger -t labforge-noise "user session opened for user office"',
    'logger -t labforge-noise "scheduled job finished"',
    'ls /tmp >/dev/null 2>&1; logger -t labforge-noise "file access in /tmp"',
)


class _Run:
    def __init__(self, workspace: Path, compiled: CompiledScenario, *, use_docker: bool,
                 time_scale: float, executor: Executor, options: RunOptions | None = None):
        self.workspace = workspace
        self.compiled = compiled
        self.use_docker = use_docker
        self.time_scale = time_scale
        self.executor = executor
        self.options = options or RunOptions()
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.skip_event = threading.Event()
        # Set by retry/resume while the run is held on a failed step.
        self.hold_action: str | None = None
        self.hold_changed = threading.Event()
        self.shift = 0.0  # seconds the timeline has moved (pauses push it later, skips pull it earlier)
        self.thread = threading.Thread(target=self._main, name=f"scenario-{workspace.name}", daemon=True)
        self.noise_thread = threading.Thread(target=self._noise_main, name=f"noise-{workspace.name}", daemon=True)
        self.state: dict[str, Any] = {
            **compiled.public(),
            "status": "running",
            "paused_reason": None,
            "time_scale": time_scale,
            "started_at": _now(),
            "finished_at": None,
            "error": None,
            "options": self.options.to_dict(),
            "notes": [],
            "injects": [],
            "results": [
                {"index": s.index, "status": "pending", "started_at": None, "finished_at": None,
                 "output": "", "error": None, "attempts": 0}
                for s in compiled.steps
            ],
        }

    # -------------------------------------------------------------- state

    def save(self) -> None:
        tmp = self.workspace / (STATE_FILE + ".tmp")
        tmp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
        for attempt in range(8):
            try:
                tmp.replace(self.workspace / STATE_FILE)
                return
            except PermissionError:
                # Windows refuses the swap while a reader (the status poll) has the file open.
                if attempt == 7:
                    raise
                time.sleep(0.05 * (attempt + 1))

    # -------------------------------------------------------------- execution

    def _execute(self, step: CompiledStep) -> tuple[bool, str, str | None]:
        if step.action == "inject":
            self.state["injects"].append({"at": _now(), "text": step.detail})
            return True, step.detail, None
        if step.action == "verify":
            assert step.host is not None
            result = pack_verify.run_verify(self.workspace, use_docker=self.use_docker, hostnames=[step.host])
            host = result["hosts"].get(step.host) or {"status": "error", "checks": [], "error": "no checks for this machine"}
            lines = [f"{c['status']}: {c['check']}" for c in host["checks"]]
            return host["status"] == "ok", "\n".join(lines), host.get("error")
        assert step.host is not None and step.script is not None
        try:
            proc = self.executor(self.workspace, step.host, step.script, self.use_docker, step.timeout + 15)
        except subprocess.TimeoutExpired:
            return False, "", f"did not finish within {step.timeout}s"
        except OSError as exc:
            return False, "", str(exc)
        output = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if proc.returncode != 0:
            return False, output, f"exit {proc.returncode}"
        if step.expect_regex and not re.search(step.expect_regex, output):
            return False, output, f"output does not match /{step.expect_regex}/"
        return True, output, None

    # -------------------------------------------------------------- timeline control

    def _set_status(self, status: str, reason: str | None = None) -> None:
        self.state.update(status=status, paused_reason=reason)
        self.save()

    def _wait_due(self, at: float, t0: float) -> bool:
        """Wait for a step's moment. False if the run was stopped. Pauses hold the clock; a skip ends the wait."""
        while True:
            if self.stop_event.is_set():
                return False
            if self.skip_event.is_set():
                self.skip_event.clear()
                self.shift -= max(0.0, t0 + at * self.time_scale + self.shift - time.monotonic())
                return True
            if self.pause_event.is_set():
                self._set_status("paused", "user")
                began = time.monotonic()
                while self.pause_event.is_set() and not self.stop_event.is_set() and not self.skip_event.is_set():
                    self.stop_event.wait(0.05)
                self.shift += time.monotonic() - began
                if not self.stop_event.is_set():
                    self._set_status("running")
                continue
            remaining = t0 + at * self.time_scale + self.shift - time.monotonic()
            if remaining <= 0:
                return True
            self.stop_event.wait(min(remaining, 0.05))

    def _hold_on_failure(self, step: CompiledStep, error: str | None) -> str:
        """Pause on a failed step until told to retry or move on. Returns "retry", "skip" or "stop"."""
        self.hold_action = None
        self.hold_changed.clear()
        self.state["error"] = f"step {step.index + 1} ({step.name}) failed: {error}"
        self._set_status("paused", "step_failed")
        began = time.monotonic()
        while not self.stop_event.is_set():
            if self.hold_changed.wait(0.05):
                break
        self.shift += time.monotonic() - began
        action = "stop" if self.stop_event.is_set() else (self.hold_action or "skip")
        self.state["error"] = None
        self._set_status("running")
        return action

    def _run_step(self, step: CompiledStep) -> bool:
        """Run one step (with retries when held). False when the run must end."""
        row = self.state["results"][step.index]
        while True:
            row.update(status="running", started_at=_now(), attempts=row["attempts"] + 1)
            self.save()
            ok, output, error = self._execute(step)
            row.update(status="ok" if ok else "failed", finished_at=_now(), output=output[-_OUTPUT_TAIL:], error=error)
            self.save()
            if ok or step.continue_on_error:
                return True
            if not self.options.pause_on_fail:
                self.state.update(status="failed", error=f"step {step.index + 1} ({step.name}) failed: {error}")
                return False
            action = self._hold_on_failure(step, error)
            if action == "retry":
                continue
            return action == "skip"

    def _main(self) -> None:
        t0 = time.monotonic()
        try:
            self._set_clock()
            if self.options.noise:
                self.noise_thread.start()
            for step in self.compiled.steps:
                if not self._wait_due(step.at, t0):
                    break
                if not self._run_step(step):
                    break
            else:
                self.state["status"] = "done"
            if self.stop_event.is_set():
                self.state["status"] = "stopped"
        except Exception as exc:  # never leave a run stuck at "running"
            _LOGGER.exception("scenario_run_crashed")
            self.state.update(status="failed", error=f"runner error: {exc}")
        finally:
            self.stop_event.set()  # ends the noise thread too
            for row in self.state["results"]:
                if row["status"] == "pending":
                    row["status"] = "skipped"
            self.state["finished_at"] = _now()
            self.state["paused_reason"] = None
            self.save()

    # -------------------------------------------------------------- lab clock and background noise

    def _hosts(self) -> list[str]:
        return sorted({h["hostname"] for h in self.compiled.hosts.values()})

    def _set_clock(self) -> None:
        """Set each machine's clock to the chosen lab time, so logs match the briefing."""
        when = self.options.lab_time
        if not when:
            return
        try:
            epoch = int(datetime.fromisoformat(when).timestamp())
        except ValueError:
            self.state["notes"].append(f"Lab time {when!r} was not understood; clocks left as they are.")
            return
        script = f"timedatectl set-ntp false >/dev/null 2>&1; date -u -s @{epoch} >/dev/null && echo set"
        for host in self._hosts():
            try:
                proc = self.executor(self.workspace, host, script, self.use_docker, 30)
                ok = proc.returncode == 0
            except (subprocess.TimeoutExpired, OSError):
                ok = False
            self.state["notes"].append(f"Clock on {host} set to {when}." if ok else f"Could not set the clock on {host}.")
        self.save()

    def _noise_main(self) -> None:
        """Harmless background activity (lookups, local requests, log lines) so the attack is not alone in the logs."""
        every = _NOISE_EVERY[self.options.noise or "medium"]
        rng = random.Random(self.compiled.seed)
        # Attackers make their own traffic; everything else gets background activity.
        hosts = sorted({h["hostname"] for slot, h in self.compiled.hosts.items() if slot != "attacker"})
        while not self.stop_event.wait(every):
            if self.pause_event.is_set():
                continue
            for host in hosts:
                # Best effort: a machine that cannot take the noise just stays quiet.
                with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                    self.executor(self.workspace, host, rng.choice(_NOISE_LINES), self.use_docker, 20)


def start_run(workspace: Path, compiled: CompiledScenario, *, use_docker: bool, time_scale: float = 1.0,
              executor: Executor | None = None, options: RunOptions | None = None) -> dict[str, Any]:
    key = str(workspace.resolve())
    with _lock:
        current = _runs.get(key)
        if current and current.thread.is_alive():
            raise ScenarioBusy(f"scenario {current.compiled.scenario_id} is already running in this lab")
        run = _Run(workspace, compiled, use_docker=use_docker, time_scale=time_scale,
                   executor=executor or _default_exec, options=options)
        (workspace / KEY_FILE).write_text(json.dumps(compiled.to_dict(), indent=2), encoding="utf-8")
        (workspace / ANSWERS_FILE).unlink(missing_ok=True)
        run.save()
        _runs[key] = run
        run.thread.start()
        return dict(run.state)


def _live(workspace: Path) -> _Run | None:
    run = _runs.get(str(workspace.resolve()))
    return run if run and run.thread.is_alive() else None


def stop_run(workspace: Path, wait: float = 5.0) -> dict[str, Any] | None:
    run = _live(workspace)
    if run:
        run.stop_event.set()
        run.thread.join(timeout=wait)
    return read_state(workspace)


def control_run(workspace: Path, action: str) -> dict[str, Any] | None:
    """pause, resume, skip (run the next step now) or retry (run the failed step again)."""
    run = _live(workspace)
    if run is None:
        raise ScenarioBusy("no scenario is running in this lab")
    if action == "pause":
        run.pause_event.set()
    elif action == "resume":
        if run.state.get("paused_reason") == "step_failed":
            run.hold_action = "skip"
            run.hold_changed.set()
        run.pause_event.clear()
    elif action == "skip":
        if run.state.get("paused_reason") == "step_failed":
            run.hold_action = "skip"
            run.hold_changed.set()
        else:
            run.pause_event.clear()
            run.skip_event.set()
    elif action == "retry":
        if run.state.get("paused_reason") != "step_failed":
            raise ScenarioBusy("no step is waiting to be retried")
        run.hold_action = "retry"
        run.hold_changed.set()
    else:
        raise ValueError(f"unknown action {action!r}")
    time.sleep(0.15)  # let the run thread record the new state
    return read_state(workspace)


def read_state(workspace: Path) -> dict[str, Any] | None:
    path = workspace / STATE_FILE
    try:
        state: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if state.get("status") in ("running", "paused"):
        run = _runs.get(str(workspace.resolve()))
        if not run or not run.thread.is_alive():
            state["status"] = "interrupted"
    return state


def read_key(workspace: Path) -> dict[str, Any] | None:
    try:
        key: dict[str, Any] = json.loads((workspace / KEY_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return key


def debrief(workspace: Path) -> dict[str, Any] | None:
    """Answer key + the ground-truth timeline (what actually ran, when, where, and how it went)."""
    key = read_key(workspace)
    if key is None:
        return None
    state = read_state(workspace) or {}
    results = {r["index"]: r for r in state.get("results", [])}
    timeline = []
    for step in key["steps"]:
        r = results.get(step["index"], {})
        timeline.append({
            "index": step["index"], "name": step["name"], "at": step["at"], "host": step["host"],
            "action": step["action"], "detail": step["detail"], "technique": step["technique"],
            "status": r.get("status", "pending"), "started_at": r.get("started_at"),
            "finished_at": r.get("finished_at"),
        })
    saved = read_answers(workspace)
    found = []
    score = total = 0
    for q in key["questions"]:
        a = saved.get(q["id"])
        total += q["points"]
        score += q["points"] if a and a["correct"] else 0
        found.append({"id": q["id"], "text": q["text"], "points": q["points"], "given": a["given"] if a else None,
                      "correct": bool(a and a["correct"]), "at": a["at"] if a else None})
    duration = None
    try:
        if state.get("started_at") and state.get("finished_at"):
            duration = int((datetime.fromisoformat(state["finished_at"]) - datetime.fromisoformat(state["started_at"])).total_seconds())
    except ValueError:
        pass
    return {
        "scenario_id": key["scenario_id"], "title": key["title"], "seed": key["seed"],
        "status": state.get("status"), "started_at": state.get("started_at"),
        "finished_at": state.get("finished_at"), "duration_seconds": duration,
        "options": state.get("options"), "notes": state.get("notes", []),
        "hosts": key["hosts"], "values": key["values"], "timeline": timeline,
        "questions": key["questions"], "debrief": key["debrief"],
        "answers": found, "score": score, "total": total,
    }


def grade_answers(workspace: Path, answers: dict[str, str]) -> dict[str, Any] | None:
    """Mark answers, remember each one with the time it was last changed, and add a hint to wrong ones."""
    key = read_key(workspace)
    if key is None:
        return None
    result = grade(key["questions"], answers)
    try:
        saved: dict[str, Any] = json.loads((workspace / ANSWERS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    hints = {q["id"]: q.get("hint") or "" for q in key["questions"]}
    now = _now()
    for row in result["questions"]:
        before = saved.get(row["id"])
        if row["given"].strip() and (not before or before["given"] != row["given"]):
            saved[row["id"]] = {"given": row["given"], "correct": row["correct"], "at": now}
        elif before and not row["given"].strip():
            saved.pop(row["id"], None)
        row["at"] = (saved.get(row["id"]) or {}).get("at")
        row["hint"] = "" if row["correct"] or not row["given"].strip() else hints.get(row["id"], "")
    (workspace / ANSWERS_FILE).write_text(json.dumps(saved, indent=2), encoding="utf-8")
    return result


def read_answers(workspace: Path) -> dict[str, Any]:
    try:
        return dict(json.loads((workspace / ANSWERS_FILE).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}

def debrief_markdown(data: dict[str, Any]) -> str:
    lines = [f"# Debrief: {data['title']}", "", f"Seed {data['seed']} · run {data.get('status') or 'not started'}"
             + (f" · started {data['started_at']}" if data.get("started_at") else ""), ""]
    lines += ["## Machines", ""] + [f"- **{slot}**: {h['hostname']} ({h['ip']})" for slot, h in data["hosts"].items()]
    lines += ["", "## What happened", "", "| # | When | Machine | Step | Technique | Result |", "|---|---|---|---|---|---|"]
    for t in data["timeline"]:
        when = t["started_at"] or f"+{t['at']}s"
        lines.append(f"| {t['index'] + 1} | {when} | {t['host'] or '-'} | {t['name']} | {t['technique'] or ''} | {t['status']} |")
    if data["questions"]:
        lines += ["", "## Answer key", ""]
        for q in data["questions"]:
            lines.append(f"- **{q['text']}** {q['answer']} ({q['points']} pt)")
    given = [a for a in data.get("answers", []) if a["given"]]
    if given:
        lines += ["", f"## What the team answered ({data['score']} of {data['total']} points)", ""]
        for a in given:
            lines.append(f"- {a['text']} **{a['given']}** ({'correct' if a['correct'] else 'wrong'}, {a['at'] or 'n/a'})")
    opts = data.get("options") or {}
    if opts.get("noise"):
        lines += ["", f"Background activity ran at {opts['noise']} level. Its log lines are tagged `labforge-noise`."]
    for note in data.get("notes", []):
        lines.append(f"- {note}")
    if data.get("debrief"):
        lines += ["", "## Notes", "", data["debrief"]]
    return "\n".join(lines) + "\n"

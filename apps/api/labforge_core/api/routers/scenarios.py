"""Scenarios: the catalog, and running one against a lab (preview, start, stop, debrief, grade)."""

from __future__ import annotations

import random
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi import Path as PathParam
from fastapi.responses import PlainTextResponse
from labforge_schema import LabConfig
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlmodel import Session, select

from labforge_core.api.rate_limit import rate_limited
from labforge_core.api.routers.labs import _lookup_lab, _resolve_workspace
from labforge_core.api.security import require_agent_token
from labforge_core.models import Lab, get_session
from labforge_core.scenarios import (
    ScenarioError,
    compile_scenario,
    get_scenarios,
    reload_scenarios,
    runner,
)
from labforge_core.scenarios.attack import tactic_of
from labforge_core.scenarios.compile import user_scenarios_dir
from labforge_core.scenarios.model import ScenarioSpec

router = APIRouter(tags=["scenarios"])
LabId = Annotated[int, PathParam(ge=1, le=2_147_483_647)]
_AUTH = [Depends(require_agent_token)]
_START_LIMIT = [*_AUTH, rate_limited("scenario_start", capacity=10, per_seconds=60.0)]


def _slot_text(spec: ScenarioSpec, slot_name: str) -> str:
    """One line on what a slot needs: "apache-2.4.49", "a SIEM", "an attacker"."""
    s = spec.slots[slot_name]
    if s.pack:
        return s.pack
    if s.role:
        return f"role {s.role}"
    if s.types:
        return "a " + " or ".join(t.value.replace("_", " ") for t in s.types)
    return f"a {s.os_family} machine" if s.os_family else "any machine"


def _cves(spec: ScenarioSpec) -> list[str]:
    """CVEs the scenario is about, from the packs its slots ask for."""
    from labforge_core.packs import get_registry

    out: list[str] = []
    reg = get_registry()
    for s in spec.slots.values():
        if s.pack and s.pack in reg.packs:
            out += [c for c in reg.packs[s.pack].spec.cves if c not in out]
    return out


def _summary(spec: ScenarioSpec) -> dict[str, Any]:
    reg = get_scenarios()
    tactics: list[str] = []
    for step in spec.steps:
        t = tactic_of(step.technique)
        if t and t not in tactics:
            tactics.append(t)
    return {
        "id": spec.id,
        "title": spec.title,
        "description": spec.description.strip(),
        "difficulty": spec.difficulty,
        "tags": spec.tags,
        "duration_seconds": spec.duration_seconds,
        "slots": {k: v.model_dump(mode="json") for k, v in spec.slots.items()},
        "steps": len(spec.steps),
        "questions": len(spec.questions),
        "points": sum(q.points for q in spec.questions),
        "techniques": sorted({s.technique for s in spec.steps if s.technique}),
        "tactics": tactics,
        "cves": _cves(spec),
        "needs": [{"slot": k, "text": _slot_text(spec, k)} for k in spec.slots],
        "source": reg.sources.get(spec.id, "bundled"),
        "needs_windows": any(s.os_family == "windows" for s in spec.slots.values()),
    }


@router.get("/scenarios")
def list_scenarios() -> dict[str, Any]:
    reg = get_scenarios()
    return {"scenarios": [_summary(s) for s in reg.all()], "invalid": reg.errors}


@router.post("/scenarios/reload", dependencies=_AUTH)
def reload() -> dict[str, Any]:
    reg = reload_scenarios()
    return {"count": len(reg.scenarios), "invalid": reg.errors}


_BLOCKS: list[dict[str, Any]] = [
    {"id": "exec", "title": "Run a command on a machine", "group": "Execute",
     "description": "A step that runs one shell command on a machine in the lab.", "needs": ["command"]},
    {"id": "http", "title": "Send an HTTP request", "group": "Execute",
     "description": "One request from a source machine to a target.", "needs": ["url"]},
    {"id": "send_mail", "title": "Send an email", "group": "Execute",
     "description": "Deliver a message to the lab's mail server.", "needs": ["server", "to", "subject"]},
    {"id": "write_file", "title": "Plant a file", "group": "Seed",
     "description": "Put a named file at a path before or during the run.", "needs": ["path", "content"]},
    {"id": "decoy", "title": "Add a decoy", "group": "Decoy",
     "description": "A harmless trace that looks suspicious. The debrief labels it.", "needs": ["path", "content"]},
    {"id": "wait_for", "title": "Wait for a condition", "group": "Timing",
     "description": "Hold the run until a command succeeds, or give up after the timeout.", "needs": ["command"]},
    {"id": "verify", "title": "Check a machine's packs", "group": "Verify",
     "description": "Run the pack checks on a machine and fail the step if any fail.", "needs": []},
    {"id": "inject", "title": "Send a message to participants", "group": "Timing",
     "description": "A note shown to participants at this moment, such as a new alert.", "needs": ["text"]},
    {"id": "question", "title": "Ask a question", "group": "Question",
     "description": "A question worth points, with an answer worked out from the run's seed.", "needs": []},
]


@router.get("/scenarios/blocks")
def blocks() -> dict[str, Any]:
    """The kinds of step a scenario is built from, as the file format defines them."""
    return {"blocks": _BLOCKS}


class ImportRequest(BaseModel):
    yaml: str = Field(min_length=1, max_length=200_000)
    # Only check it and say what it would add; keep nothing.
    dry_run: bool = False


@router.post("/scenarios/import", dependencies=_AUTH)
def import_scenario(req: ImportRequest) -> dict[str, Any]:
    """Check a scenario file and, unless ``dry_run``, keep it in the library."""
    try:
        data = yaml.safe_load(req.yaml)
    except yaml.YAMLError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail={"detail": f"That is not valid YAML: {str(exc).splitlines()[0]}", "code": "bad_yaml"}) from exc
    try:
        spec = ScenarioSpec.model_validate(data)
    except ValidationError as exc:
        problems = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()][:12]
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail={"detail": "That scenario file has problems", "code": "bad_scenario", "problems": problems}) from exc
    reg = get_scenarios()
    if reg.sources.get(spec.id) == "bundled":
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"detail": f"{spec.id} is a bundled scenario; give yours another id", "code": "bundled_id"})
    replaces = spec.id in reg.scenarios
    if not req.dry_run:
        folder = user_scenarios_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{spec.id}.yaml").write_text(req.yaml, encoding="utf-8")
        reload_scenarios()
    return {"scenario": _summary(spec) | {"source": "imported"}, "replaces": replaces, "saved": not req.dry_run}


class SpecBody(BaseModel):
    spec: dict[str, Any]


def _problems(exc: ValidationError) -> list[str]:
    return [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()][:12]


@router.post("/scenarios/validate")
def validate_scenario(body: SpecBody) -> dict[str, Any]:
    """Check a scenario built in the editor. Returns problems, or the file as YAML."""
    try:
        spec = ScenarioSpec.model_validate(body.spec)
    except ValidationError as exc:
        return {"valid": False, "problems": _problems(exc), "yaml": None}
    text = yaml.safe_dump(spec.model_dump(mode="json", by_alias=True, exclude_defaults=True), sort_keys=False, allow_unicode=True)
    return {"valid": True, "problems": [], "yaml": text, "duration_seconds": spec.duration_seconds}


@router.post("/scenarios/save", dependencies=_AUTH)
def save_scenario(body: SpecBody) -> dict[str, Any]:
    """Keep a scenario built in the editor in the library."""
    result = validate_scenario(body)
    if not result["valid"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail={"detail": "That scenario has problems", "code": "bad_scenario", "problems": result["problems"]})
    return import_scenario(ImportRequest(yaml=result["yaml"]))


@router.get("/scenarios/{scenario_id}/spec")
def scenario_spec(scenario_id: str) -> dict[str, Any]:
    """The scenario as the editor edits it (the file format, as JSON)."""
    try:
        spec = get_scenarios().get(scenario_id)
    except ScenarioError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "unknown_scenario"}) from exc
    return {"spec": spec.model_dump(mode="json", by_alias=True), "source": get_scenarios().sources.get(scenario_id, "bundled")}


@router.delete("/scenarios/{scenario_id}", dependencies=_AUTH, status_code=status.HTTP_204_NO_CONTENT)
def remove_scenario(scenario_id: Annotated[str, PathParam(pattern="^[a-z0-9][a-z0-9-]{0,62}$")]) -> None:
    """Remove an imported scenario. Bundled ones cannot be removed."""
    reg = get_scenarios()
    if scenario_id not in reg.scenarios:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such scenario", "code": "unknown_scenario"})
    if reg.sources.get(scenario_id) != "imported":
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": "Bundled scenarios cannot be removed", "code": "bundled"})
    (user_scenarios_dir() / f"{scenario_id}.yaml").unlink(missing_ok=True)
    reload_scenarios()


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: str) -> dict[str, Any]:
    """Everything the library drawer shows. Answers are the templates, for the instructor's "Show answers"."""
    try:
        spec = get_scenarios().get(scenario_id)
    except ScenarioError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "unknown_scenario"}) from exc
    out = _summary(spec)
    out["timeline"] = [{"at": s.at, "name": s.name, "host": s.host, "action": s.do} for s in spec.steps]
    out["step_list"] = [
        {"at": s.at, "name": s.name, "host": s.host, "action": s.do, "technique": s.technique,
         "tactic": tactic_of(s.technique), "command": _step_command(s)}
        for s in spec.steps
    ]
    out["question_list"] = [{"id": q.id, "text": q.text, "points": q.points, "answer": q.answer, "hint": q.hint}
                            for q in spec.questions]
    out["slot_list"] = [{"slot": k, "description": v.description, "needs": _slot_text(spec, k),
                         "types": [t.value for t in v.types], "pack": v.pack, "role": v.role, "os_family": v.os_family}
                        for k, v in spec.slots.items()]
    out["param_list"] = [{"name": k, "kind": p.type, "description": p.description} for k, p in spec.params.items()]
    out["briefing"] = spec.briefing.strip()
    return out


def _step_command(step: Any) -> str:
    """The instructor's view of what a step does, with the template as written."""
    w = step.with_
    for key in ("command", "url", "text"):
        if key in w:
            return str(w[key]).strip()
    if "path" in w:
        return f"write {w['path']}"
    if step.do == "send_mail":
        return f"mail to {w.get('to', '')}: {w.get('subject', '')}"
    return ""


@router.get("/scenarios/{scenario_id}/fit")
def fit(scenario_id: str, session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    """For each saved lab: can this scenario's parts be filled there, and by which machines."""
    try:
        spec = get_scenarios().get(scenario_id)
    except ScenarioError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "unknown_scenario"}) from exc
    rows = []
    for lab in session.exec(select(Lab)):
        topology = None
        if lab.workspace_path:
            try:
                topology = LabConfig.model_validate_json((Path(lab.workspace_path) / "topology.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                topology = None
        row: dict[str, Any] = {"id": lab.id, "name": lab.name, "provider": lab.provider, "status": lab.status,
                               "machines": len(topology.nodes) if topology else 0}
        if topology is None or not topology.nodes:
            row |= {"fit": "none", "message": "Has no machines yet"}
        else:
            try:
                compiled = compile_scenario(spec, topology, 1)
                row |= {"fit": "ok", "hosts": sorted({h["hostname"] for h in compiled.hosts.values()})}
            except ScenarioError as exc:
                row |= {"fit": "missing", "message": exc.problems[0] if exc.problems else "Parts cannot be filled"}
        rows.append(row)
    return {"labs": rows}


# ------------------------------------------------------------------ per lab


class RunRequest(BaseModel):
    scenario: str = Field(min_length=1, max_length=64)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    # slot -> hostname, to pick a machine yourself instead of the automatic choice
    bindings: dict[str, str] = Field(default_factory=dict)
    # 1.0 = the scenario's own timing; 0.1 runs ten times faster (rehearsals).
    time_scale: float = Field(default=1.0, ge=0.0, le=10.0)
    # Hold on a failed step instead of ending the run, until it is retried or skipped.
    pause_on_fail: bool = False
    # Harmless background activity on the machines: None = off.
    noise: Literal["low", "medium", "high"] | None = None
    # Set the machines' clocks to this time (ISO 8601) before the first step. VM labs only.
    lab_time: str | None = Field(default=None, max_length=40)

    @field_validator("lab_time")
    @classmethod
    def _lab_time_parses(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        try:
            datetime.fromisoformat(v)
        except ValueError as exc:
            raise ValueError("lab_time must be an ISO 8601 date and time, like 2026-03-03T09:14") from exc
        return v


def _lab_context(lab_id: int) -> tuple[Any, Path, LabConfig]:
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    try:
        topology = LabConfig.model_validate_json((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail={"detail": f"Lab {lab_id} has no readable topology.json", "code": "no_topology"}) from exc
    return lab, workspace, topology


def _compile(req: RunRequest, topology: LabConfig) -> Any:
    seed = req.seed if req.seed is not None else random.SystemRandom().randint(1, 999_999)
    try:
        spec = get_scenarios().get(req.scenario)
        return compile_scenario(spec, topology, seed, req.bindings)
    except ScenarioError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail={"detail": str(exc), "code": "scenario_error", "problems": exc.problems}) from exc


@router.post("/labs/{lab_id}/scenario/preview")
def preview(lab_id: LabId, req: RunRequest) -> dict[str, Any]:
    """Which machine fills each slot, the timeline and the values this seed draws, without running anything.

    The values are the instructor's setup view (names the run will plant); answers are never included.
    """
    _, _, topology = _lab_context(lab_id)
    compiled = _compile(req, topology)
    spec = get_scenarios().get(req.scenario)
    out = dict(compiled.public())
    out["seeded"] = [{"name": k, "description": p.description, "value": compiled.values.get(k, "")}
                     for k, p in spec.params.items()]
    return out


@router.post("/labs/{lab_id}/scenario/start", dependencies=_START_LIMIT)
def start(lab_id: LabId, req: RunRequest) -> dict[str, Any]:
    lab, workspace, topology = _lab_context(lab_id)
    if lab.status not in ("running", "partial"):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"detail": f"Lab is {lab.status}; start it before running a scenario",
                                    "code": "lab_not_running"})
    if req.lab_time and lab.provider == "docker":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail={"detail": "Docker machines share this computer's clock, so a fixed lab time needs a VM lab",
                                    "code": "lab_time_needs_vms"})
    compiled = _compile(req, topology)
    options = runner.RunOptions(pause_on_fail=req.pause_on_fail, noise=req.noise, lab_time=req.lab_time)
    try:
        return runner.start_run(workspace, compiled, use_docker=lab.provider == "docker",
                                time_scale=req.time_scale, options=options)
    except runner.ScenarioBusy as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "scenario_running"}) from exc


@router.post("/labs/{lab_id}/scenario/stop", dependencies=_AUTH)
def stop(lab_id: LabId) -> dict[str, Any] | None:
    _, workspace, _ = _lab_context(lab_id)
    return runner.stop_run(workspace)


@router.get("/labs/{lab_id}/scenario")
def state(lab_id: LabId) -> dict[str, Any]:
    """Progress of the lab's current or last run. No answers: safe to show participants."""
    lab = _lookup_lab(lab_id)
    return {"run": runner.read_state(_resolve_workspace(lab))}


@router.get("/labs/{lab_id}/scenario/debrief", dependencies=_AUTH)
def debrief(lab_id: LabId, fmt: str = Query(default="json", pattern="^(json|markdown)$")) -> Any:
    """Instructor view: answer key, seeded values and the ground-truth timeline."""
    lab = _lookup_lab(lab_id)
    data = runner.debrief(_resolve_workspace(lab))
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No scenario has run in this lab", "code": "no_run"})
    if fmt == "markdown":
        return PlainTextResponse(runner.debrief_markdown(data), media_type="text/markdown")
    return data


class GradeRequest(BaseModel):
    answers: dict[str, Annotated[str, Field(max_length=500)]] = Field(default_factory=dict, max_length=100)


@router.post("/labs/{lab_id}/scenario/grade")
def grade(lab_id: LabId, req: GradeRequest) -> dict[str, Any]:
    """Mark a team's answers. Returns which are right and the score, never the expected answers."""
    lab = _lookup_lab(lab_id)
    result = runner.grade_answers(_resolve_workspace(lab), req.answers)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No scenario has run in this lab", "code": "no_run"})
    return result


@router.post("/labs/{lab_id}/scenario/{action}", dependencies=_AUTH)
def control(lab_id: LabId, action: Annotated[str, PathParam(pattern="^(pause|resume|skip|retry)$")]) -> dict[str, Any] | None:
    """Pause or resume the run, run the next step now, or retry the step that failed."""
    _, workspace, _ = _lab_context(lab_id)
    try:
        return runner.control_run(workspace, action)
    except runner.ScenarioBusy as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "scenario_not_running"}) from exc



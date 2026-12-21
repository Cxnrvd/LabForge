"""Load scenarios, bind their slots to lab machines, and compile them into concrete steps.

Everything here is a pure function of (scenario, topology, seed, slot overrides): the same
inputs give the same scripts, the same values and the same answer key, byte for byte.
"""

from __future__ import annotations

import base64
import random
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from labforge_schema import LabConfig, TopologyNode
from pydantic import ValidationError

from labforge_core.packs import PackError
from labforge_core.packs.render import bash_q, is_windows_node, plan_node, render_text
from labforge_core.scenarios.model import ScenarioSpec, SeedParam, Step, parse_offset
from labforge_core.settings import get_settings

LIBRARY_DIR = Path(__file__).parent / "library"

# Small fixed word lists: seeded picks from these make per-team values look natural.
_WORDS = (
    "atlas", "beacon", "cobalt", "delta", "ember", "falcon", "garnet", "harbor", "indigo",
    "juniper", "kestrel", "lumen", "meridian", "nimbus", "onyx", "pylon", "quartz", "raven",
    "sable", "tundra", "umber", "vector", "willow", "xenon", "yarrow", "zephyr",
)
_FIRST = (
    "amina", "brian", "chloe", "david", "esther", "faith", "george", "hassan", "irene", "james",
    "kevin", "linda", "moses", "naomi", "oscar", "peter", "grace", "rose", "samuel", "tracy",
)
_SURNAMES = (
    "achieng", "banda", "cheruiyot", "diallo", "eze", "farah", "gitau", "hassan", "ibrahim",
    "juma", "kamau", "langat", "mwangi", "njoroge", "odhiambo", "phiri", "quaye", "rotich",
)


class ScenarioError(Exception):
    """The scenario cannot be compiled for this lab (problems listed in ``problems``)."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ registry


@dataclass
class ScenarioRegistry:
    scenarios: dict[str, ScenarioSpec] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    # id -> "bundled" or "imported"
    sources: dict[str, str] = field(default_factory=dict)

    def get(self, scenario_id: str) -> ScenarioSpec:
        try:
            return self.scenarios[scenario_id]
        except KeyError:
            raise ScenarioError([f"unknown scenario {scenario_id!r}"]) from None

    def all(self) -> list[ScenarioSpec]:
        return [self.scenarios[k] for k in sorted(self.scenarios)]


def user_scenarios_dir() -> Path:
    """Where imported scenarios are kept: the config folder, so they survive an update."""
    from labforge_core.services.workspace import config_dir

    return config_dir() / "scenarios"


def load_registry(roots: list[Path] | None = None) -> ScenarioRegistry:
    reg = ScenarioRegistry()
    folders = roots if roots is not None else [LIBRARY_DIR, *get_settings().scenario_dirs, user_scenarios_dir()]
    for root in folders:
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.yaml")):
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
                spec = ScenarioSpec.model_validate(data)
            except (OSError, yaml.YAMLError, ValidationError) as exc:
                reg.errors[path.stem] = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
                continue
            if spec.id != path.stem:
                reg.errors[path.stem] = f"id {spec.id!r} does not match the file name"
                continue
            if spec.id in reg.scenarios and root != LIBRARY_DIR and reg.sources.get(spec.id) == "bundled":
                continue  # a bundled scenario keeps its id: an imported one cannot replace it
            reg.scenarios[spec.id] = spec
            reg.sources[spec.id] = "bundled" if root == LIBRARY_DIR else "imported"
    return reg


@lru_cache(maxsize=1)
def get_scenarios() -> ScenarioRegistry:
    return load_registry()


def reload_scenarios() -> ScenarioRegistry:
    get_scenarios.cache_clear()
    return get_scenarios()


# ------------------------------------------------------------------ seeding


def _draw(rng: random.Random, spec: SeedParam) -> str:
    if spec.type == "choice":
        value = rng.choice(spec.values)
    elif spec.type == "hex":
        value = "".join(rng.choice("0123456789abcdef") for _ in range(spec.length))
    elif spec.type == "int":
        value = str(rng.randint(spec.min, spec.max))
    elif spec.type == "word":
        value = rng.choice(_WORDS)
    elif spec.type == "first_name":
        value = rng.choice(_FIRST)
    elif spec.type == "surname":
        value = rng.choice(_SURNAMES)
    else:  # test_ip: RFC 5737 documentation ranges, never routable
        net = rng.choice(("192.0.2", "198.51.100", "203.0.113"))
        value = f"{net}.{rng.randint(10, 250)}"
    return f"{spec.prefix}{value}{spec.suffix}"


def seed_values(spec: ScenarioSpec, seed: int) -> dict[str, str]:
    # A string seed is hashed with SHA-512 by `random`, so this is stable across processes.
    rng = random.Random(f"{spec.id}:{seed}")
    return {name: _draw(rng, p) for name, p in sorted(spec.params.items())}


# ------------------------------------------------------------------ binding


def _node_packs(node: TopologyNode, topology: LabConfig) -> set[str]:
    try:
        plan = plan_node(node, topology)
    except PackError:
        return set()
    ids: set[str] = set()
    for use in plan.uses:
        ids.update(use.pack.chain)  # a CVE pack also counts as the product it extends
    return ids


def _fits(slot_name: str, spec: ScenarioSpec, node: TopologyNode, topology: LabConfig) -> str | None:
    """None when the node can fill the slot, else why not."""
    slot = spec.slots[slot_name]
    if slot.types and node.type not in slot.types:
        return f"is a {node.type.value}, needs {', '.join(t.value for t in slot.types)}"
    windows = is_windows_node(node)
    if slot.os_family == "linux" and windows:
        return "runs Windows, needs Linux"
    if slot.os_family == "windows" and not windows:
        return "needs Windows"
    if slot.role and not any(r.split("@", 1)[0] == slot.role for r in node.config.roles):
        return f"lacks role {slot.role}"
    if slot.pack and slot.pack not in _node_packs(node, topology):
        return f"does not run pack {slot.pack}"
    return None


def bind_slots(spec: ScenarioSpec, topology: LabConfig,
               overrides: Mapping[str, str] | None = None) -> dict[str, TopologyNode]:
    """Slot -> node. Overrides (slot -> hostname) win; the rest take the first free match by hostname."""
    overrides = dict(overrides or {})
    problems: list[str] = []
    by_host = {n.config.hostname: n for n in topology.nodes}
    nodes = sorted(topology.nodes, key=lambda n: n.config.hostname)
    bound: dict[str, TopologyNode] = {}
    for slot in overrides:
        if slot not in spec.slots:
            problems.append(f"unknown slot {slot!r}")
    for slot in spec.slots:
        if slot in overrides:
            node = by_host.get(overrides[slot])
            if node is None:
                problems.append(f"{slot}: no machine named {overrides[slot]!r}")
                continue
            why = _fits(slot, spec, node, topology)
            if why:
                problems.append(f"{slot}: {node.config.hostname} {why}")
                continue
            bound[slot] = node
    used = {n.id for n in bound.values()}
    for slot in spec.slots:
        if slot in bound or slot in overrides:
            continue
        pick = next((n for n in nodes if n.id not in used and _fits(slot, spec, n, topology) is None), None)
        if pick is None:
            s = spec.slots[slot]
            wants = [f"type {'/'.join(t.value for t in s.types)}" if s.types else "",
                     f"pack {s.pack}" if s.pack else "", f"role {s.role}" if s.role else "",
                     s.os_family or ""]
            problems.append(f"{slot}: no free machine with {', '.join(w for w in wants if w) or 'a match'}")
            continue
        bound[slot] = pick
        used.add(pick.id)
    if problems:
        raise ScenarioError(problems)
    return bound


# ------------------------------------------------------------------ compiling


@dataclass(frozen=True)
class CompiledStep:
    index: int
    name: str
    at: int
    action: str
    slot: str | None
    host: str | None
    detail: str
    script: str | None
    expect_regex: str | None
    continue_on_error: bool
    timeout: int
    technique: str | None


@dataclass(frozen=True)
class CompiledQuestion:
    id: str
    text: str
    answer: str
    accept: tuple[str, ...]
    points: int
    hint: str


@dataclass(frozen=True)
class CompiledScenario:
    scenario_id: str
    title: str
    seed: int
    hosts: dict[str, dict[str, str]]
    values: dict[str, str]
    steps: tuple[CompiledStep, ...]
    questions: tuple[CompiledQuestion, ...]
    briefing: str
    debrief: str

    def public(self) -> dict[str, Any]:
        """What participants may see before and during a run: no answers, no seeded values."""
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "seed": self.seed,
            "hosts": {k: {"hostname": v["hostname"], "ip": v["ip"]} for k, v in self.hosts.items()},
            "briefing": self.briefing,
            "steps": [{"index": s.index, "name": s.name, "at": s.at, "action": s.action,
                       "host": s.host} for s in self.steps],
            "questions": [{"id": q.id, "text": q.text, "points": q.points, "hint": q.hint}
                          for q in self.questions],
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _host_ctx(node: TopologyNode) -> dict[str, str]:
    return {
        "hostname": node.config.hostname,
        "ip": node.config.ip,
        "os": node.config.os.value,
        "label": node.label or node.config.hostname,
        "username": node.config.credentials.username,
        "password": node.config.credentials.password,
    }


def _r(text: Any, ctx: Mapping[str, Any]) -> str:
    return render_text(str(text), ctx)


def _b64_write(path: str, data: bytes, mode: str) -> str:
    enc = base64.b64encode(data).decode()
    return (f"mkdir -p \"$(dirname {bash_q(path)})\" && echo {enc} | base64 -d > {bash_q(path)} "
            f"&& chmod {bash_q(mode)} {bash_q(path)} && echo wrote {bash_q(path)} '({len(data)} bytes)'")


_NEED_CURL = 'command -v curl >/dev/null 2>&1 || { echo "curl is not installed on this machine"; exit 127; }\n'


def _compile_step(i: int, step: Step, spec: ScenarioSpec, ctx: dict[str, Any],
                  bound: Mapping[str, TopologyNode], seed: int) -> CompiledStep:
    w = step.with_
    node = bound.get(step.host) if step.host else None
    script: str | None = None
    if node is not None and is_windows_node(node) and step.do not in ("inject", "verify"):
        raise ScenarioError([f"step {step.name!r}: {node.config.hostname} runs Windows; "
                             "steps can only run on Linux machines and containers for now"])
    if step.do == "exec":
        script = _r(w["command"], ctx)
        detail = script.strip().splitlines()[0][:160] if script.strip() else ""
    elif step.do == "http":
        url = _r(w["url"], ctx)
        method = _r(w.get("method", "GET"), ctx).upper()
        args = ["curl", "-s", "-k", "-m", str(min(step.timeout, 120)), "-o", "/tmp/.lf-step.out",
                "-w", "'%{http_code}\\n'", "-X", bash_q(method)]
        if w.get("raw_path"):
            args.append("--path-as-is")
        if "user_agent" in w:
            args += ["-A", bash_q(_r(w["user_agent"], ctx))]
        for k, v in (w.get("headers") or {}).items():
            args += ["-H", bash_q(f"{_r(k, ctx)}: {_r(v, ctx)}")]
        if "data" in w:
            args += ["--data-binary", bash_q(_r(w["data"], ctx))]
        args.append(bash_q(url))
        script = _NEED_CURL + " ".join(args) + "\nhead -c 4000 /tmp/.lf-step.out 2>/dev/null; rm -f /tmp/.lf-step.out\n"
        detail = f"{method} {url}"
    elif step.do in ("write_file", "decoy"):
        path = _r(w["path"], ctx)
        content = _r(w["content"], ctx)
        script = _b64_write(path, content.encode(), _r(w.get("mode", "0644"), ctx)) + "\n"
        detail = f"write {path}" if step.do == "write_file" else f"decoy: write {path} (harmless)"
    elif step.do == "send_mail":
        server = _host_ctx(bound[str(w["server"])])
        port = int(_r(w.get("port", 1025), ctx))
        sender = _r(w.get("from", f"no-reply@{topology_domain(ctx)}"), ctx)
        to = _r(w["to"], ctx)
        msg = "\r\n".join([
            f"From: {sender}", f"To: {to}", f"Subject: {_r(w['subject'], ctx)}",
            f"Message-ID: <{spec.id}.{seed}.{i}@labforge.lab>", "MIME-Version: 1.0",
            "Content-Type: text/plain; charset=utf-8", "", _r(w.get("body", ""), ctx), "",
        ])
        smtp = f"smtp://{server['ip']}:{port}"
        script = (
            _b64_write("/tmp/.lf-mail.eml", msg.encode(), "0600") + " >/dev/null\n"
            + "if command -v curl >/dev/null 2>&1; then\n"
            + f"  curl -sS -m 30 {bash_q(smtp)} --mail-from {bash_q(sender)} --mail-rcpt {bash_q(to)} "
            + "-T /tmp/.lf-mail.eml && echo delivered\n"
            + "else\n"
            + "  python3 -c 'import smtplib,sys; s=smtplib.SMTP(sys.argv[1], int(sys.argv[2]), timeout=30); "
            + "s.sendmail(sys.argv[3], [sys.argv[4]], open(\"/tmp/.lf-mail.eml\",\"rb\").read()); print(\"delivered\")' "
            + f"{bash_q(server['ip'])} {port} {bash_q(sender)} {bash_q(to)}\n"
            + "fi\nrc=$?; rm -f /tmp/.lf-mail.eml; exit $rc\n"
        )
        detail = f"mail to {to} via {server['hostname']}"
    elif step.do == "inject":
        detail = _r(w["text"], ctx)
    elif step.do == "verify":
        detail = "run pack checks"
    else:  # wait_for
        cmd = _r(w["command"], ctx)
        interval = int(w.get("interval", 5))
        script = (
            f"_end=$(( $(date +%s) + {step.timeout} ))\n"
            f"until sh -c {bash_q(cmd)}; do\n"
            f"  [ \"$(date +%s)\" -ge \"$_end\" ] && {{ echo 'still not true after {step.timeout}s'; exit 1; }}\n"
            f"  sleep {interval}\ndone\n"
        )
        detail = f"wait until: {cmd[:120]}"
    return CompiledStep(
        index=i, name=_r(step.name, ctx), at=parse_offset(step.at), action=step.do,
        slot=step.host, host=node.config.hostname if node else None, detail=detail, script=script,
        expect_regex=_r(step.expect_regex, ctx) if step.expect_regex else None,
        continue_on_error=step.continue_on_error, timeout=step.timeout, technique=step.technique,
    )


def topology_domain(ctx: Mapping[str, Any]) -> str:
    return f"{re.sub(r'[^a-z0-9-]+', '-', str(ctx['lab']['name']).lower()).strip('-') or 'lab'}.lab"


def compile_scenario(spec: ScenarioSpec, topology: LabConfig, seed: int,
                     overrides: Mapping[str, str] | None = None) -> CompiledScenario:
    bound = bind_slots(spec, topology, overrides)
    values = seed_values(spec, seed)
    hosts = {slot: _host_ctx(node) for slot, node in bound.items()}
    ctx: dict[str, Any] = {
        **hosts, "hosts": hosts, "params": values, **values, "seed": seed,
        "lab": {"name": topology.name, "cidr": topology.network_cidr},
    }
    ctx["lab"]["domain"] = topology_domain(ctx)
    problems: list[str] = []
    steps: list[CompiledStep] = []
    for i, step in enumerate(spec.steps):
        try:
            steps.append(_compile_step(i, step, spec, ctx, bound, seed))
        except ScenarioError as exc:
            problems.extend(exc.problems)
        except Exception as exc:  # template errors name the step
            problems.append(f"step {step.name!r}: {exc}")
    questions: list[CompiledQuestion] = []
    for q in spec.questions:
        try:
            questions.append(CompiledQuestion(
                id=q.id, text=_r(q.text, ctx), answer=_r(q.answer, ctx).strip(),
                accept=tuple(_r(a, ctx) for a in q.accept), points=q.points, hint=_r(q.hint, ctx),
            ))
        except Exception as exc:
            problems.append(f"question {q.id}: {exc}")
    if problems:
        raise ScenarioError(problems)
    return CompiledScenario(
        scenario_id=spec.id, title=spec.title, seed=seed, hosts=hosts, values=values,
        steps=tuple(steps), questions=tuple(questions),
        briefing=_r(spec.briefing, ctx).strip(), debrief=_r(spec.debrief, ctx).strip(),
    )


# ------------------------------------------------------------------ grading


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().strip("\"'`").casefold())


def grade(questions: list[dict[str, Any]], answers: Mapping[str, str]) -> dict[str, Any]:
    """Mark answers against the key. Exact (normalised) match or any ``accept`` pattern."""
    rows = []
    score = total = 0
    for q in questions:
        given = str(answers.get(q["id"], "") or "")
        ok = bool(given.strip()) and (
            _norm(given) == _norm(q["answer"])
            or any(re.fullmatch(p, given.strip(), re.IGNORECASE) for p in q.get("accept") or [])
        )
        total += q["points"]
        score += q["points"] if ok else 0
        rows.append({"id": q["id"], "given": given, "correct": ok, "points": q["points"] if ok else 0})
    return {"score": score, "total": total, "questions": rows}

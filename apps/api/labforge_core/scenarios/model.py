"""Scenario file format: a timed, deterministic playbook run against a built lab.

A scenario names the machines it needs as *slots* (attacker, web server, ...), draws per-run
values from a seed (user names, file names, tokens), and lists timed *steps*, each one plain
shell run inside a lab machine. Its *questions* have answers computed from the same seed and
bindings, so two teams on different seeds get different answers from the same story.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from labforge_schema import NodeType
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_ID_RE = r"^[a-z0-9][a-z0-9._-]{0,63}$"
_NAME_RE = r"^[a-z][a-z0-9_]{0,31}$"
_AT_RE = re.compile(r"^\+?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


def parse_offset(text: str) -> int:
    """``+2m30s`` / ``+90`` / ``+1h`` -> seconds from the start of the run."""
    m = _AT_RE.match(text.strip())
    if not m or not any(m.groups()):
        raise ValueError(f"bad time offset {text!r} (use +90s, +2m, +1m30s, +1h)")
    h, mins, s = (int(g) if g else 0 for g in m.groups())
    return h * 3600 + mins * 60 + s


class SeedParam(_Strict):
    """A value drawn from the run's seed, the same every time for the same seed."""

    type: Literal["choice", "hex", "int", "word", "first_name", "surname", "test_ip"]
    # choice: pick one of these (templates allowed for nothing: plain strings only)
    values: list[str] = Field(default_factory=list)
    # hex: number of hex digits
    length: int = Field(default=8, ge=1, le=64)
    # int: inclusive range
    min: int = 0
    max: int = 100
    prefix: str = Field(default="", max_length=32)
    suffix: str = Field(default="", max_length=32)
    description: str = ""

    @model_validator(mode="after")
    def _check(self) -> SeedParam:
        if self.type == "choice" and not self.values:
            raise ValueError("a choice param needs 'values'")
        if self.type == "int" and self.min > self.max:
            raise ValueError("int param: min is above max")
        return self


class Slot(_Strict):
    """A machine the scenario needs. A node fills it when it matches every given selector."""

    description: str = ""
    types: list[NodeType] = Field(default_factory=list)
    pack: str | None = None
    role: str | None = None
    os_family: Literal["linux", "windows"] | None = None


Action = Literal["exec", "http", "write_file", "decoy", "send_mail", "inject", "verify", "wait_for"]


class Step(_Strict):
    at: str
    name: str = Field(min_length=1, max_length=120)
    # The slot whose machine runs the step (named "host" because YAML reads a bare "on" as true).
    host: str | None = None
    do: Action
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")
    # exec / http / wait_for: the step fails unless the output matches.
    expect_regex: str | None = None
    continue_on_error: bool = False
    timeout: int = Field(default=60, ge=1, le=900)
    # Shown to participants on the monitor only after the run (ground truth), never during it.
    technique: str | None = Field(default=None, pattern=r"^T\d{4}(\.\d{3})?$")

    @field_validator("at")
    @classmethod
    def _at(cls, v: str) -> str:
        parse_offset(v)
        return v

    @model_validator(mode="after")
    def _fields(self) -> Step:
        need: dict[str, tuple[str, ...]] = {
            "exec": ("command",),
            "http": ("url",),
            "write_file": ("path", "content"),
            "decoy": ("path", "content"),
            "send_mail": ("server", "to", "subject"),
            "inject": ("text",),
            "verify": (),
            "wait_for": ("command",),
        }
        missing = [k for k in need[self.do] if k not in self.with_]
        if missing:
            raise ValueError(f"step {self.name!r}: '{self.do}' needs with.{', with.'.join(missing)}")
        if self.do != "inject" and not self.host:
            raise ValueError(f"step {self.name!r}: '{self.do}' needs 'host' (which slot runs it)")
        return self


class Question(_Strict):
    id: str = Field(pattern=_NAME_RE)
    text: str = Field(min_length=1)
    # Template rendered with the run's params and hosts: the expected answer.
    answer: str = Field(min_length=1)
    # Extra accepted answers: regular expressions (also templates), matched case-insensitively.
    accept: list[str] = Field(default_factory=list)
    points: int = Field(default=1, ge=0, le=100)
    hint: str = ""


class ScenarioSpec(_Strict):
    id: str = Field(pattern=_ID_RE)
    title: str = Field(min_length=1, max_length=160)
    description: str = ""
    difficulty: Literal["intro", "intermediate", "advanced"] = "intro"
    tags: list[str] = Field(default_factory=list)
    slots: dict[str, Slot] = Field(min_length=1)
    params: dict[str, SeedParam] = Field(default_factory=dict)
    steps: list[Step] = Field(min_length=1)
    questions: list[Question] = Field(default_factory=list)
    briefing: str = ""
    debrief: str = ""

    @model_validator(mode="after")
    def _refs(self) -> ScenarioSpec:
        for name in [*self.slots, *self.params]:
            if not re.match(_NAME_RE, name):
                raise ValueError(f"slot/param name {name!r} must be lower_snake_case")
        reserved = {"lab", "seed", "hosts", "params"} & (set(self.slots) | set(self.params))
        if reserved:
            raise ValueError(f"reserved names cannot be slots or params: {sorted(reserved)}")
        clash = set(self.slots) & set(self.params)
        if clash:
            raise ValueError(f"names used as both slot and param: {sorted(clash)}")
        for step in self.steps:
            if step.host and step.host not in self.slots:
                raise ValueError(f"step {step.name!r} runs on unknown slot {step.host!r}")
            server = step.with_.get("server")
            if step.do == "send_mail" and server not in self.slots:
                raise ValueError(f"step {step.name!r}: with.server must name a slot")
        ids = [q.id for q in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError("question ids must be unique")
        offsets = [parse_offset(s.at) for s in self.steps]
        if offsets != sorted(offsets):
            raise ValueError("steps must be listed in time order")
        return self

    @property
    def duration_seconds(self) -> int:
        return max(parse_offset(s.at) for s in self.steps)

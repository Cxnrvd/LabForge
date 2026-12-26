"""The ``pack.yaml`` format.

A Vulnerability Pack is a pinned, parameterised software state for one machine: a product at a
version (``kind: product``), a CVE (``kind: cve``, usually ``extends`` a product pack with fixed
params), a misconfiguration (``kind: misconfig``) or a telemetry/tooling baseline
(``kind: baseline``). Everything a pack does is declared here so plain code can check it:
which platforms it supports, what it installs (pinned artifacts with checksums), what must be
true elsewhere in the lab, what it exposes, and how to verify the result after the build.
"""

from __future__ import annotations

from typing import Any, Literal

from labforge_schema import AttackTag, NodeType, OsType
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PackKind = Literal["product", "cve", "misconfig", "baseline", "lure"]

# real           the actual vulnerable software/version runs
# equivalent     a patched product is configured into the same exposed state
# artifacts-only only the evidence (logs, files) is produced
# notes-only     nothing on the target is changed; the pack documents what a real exercise needs
Fidelity = Literal["real", "equivalent", "artifacts-only", "notes-only"]

ParamType = Literal["str", "int", "bool", "enum", "version", "secret", "list"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ParamSpec(_Strict):
    type: ParamType = "str"
    description: str = ""
    default: Any = None
    # enum: the allowed values. version: the installable versions (also what CPE matching uses).
    values: list[Any] = Field(default_factory=list)
    # secret only: take the default from the node, e.g. "credentials.password".
    default_from: Literal["credentials.password", "credentials.username"] | None = None
    # list only: field name -> scalar type of each item (items are small dicts).
    items: dict[str, Literal["str", "int", "bool", "version"]] = Field(default_factory=dict)
    max_items: int = Field(default=16, ge=1, le=64)
    required: bool = False

    @model_validator(mode="after")
    def _check(self) -> ParamSpec:
        if self.type == "enum" and not self.values:
            raise ValueError("an enum param needs 'values'")
        if self.type == "list" and not self.items:
            raise ValueError("a list param needs 'items'")
        if self.default_from and self.type != "secret":
            raise ValueError("'default_from' is only for secret params")
        return self


class CpeMatch(_Strict):
    """What this pack can install, for matching NVD CPE ranges (vendor:product:version)."""

    vendor: str = Field(min_length=1)
    product: str = Field(min_length=1)
    # The param that holds the version. Its spec's ``values`` are the installable versions.
    version_param: str = Field(min_length=1)


class Exposure(_Strict):
    port: int = Field(ge=1, le=65535)
    proto: Literal["tcp", "udp", "http", "https", "ssh", "smb", "rdp", "ldap", "dns", "smtp", "imap"] = "tcp"
    path: str = "/"
    label: str = ""


class Requirements(_Strict):
    roles_in_lab: list[str] = Field(default_factory=list)
    node_types_in_lab: list[NodeType] = Field(default_factory=list)
    packs_on_node: list[str] = Field(default_factory=list)
    # The attacker must be able to reach the exposed ports (checked over edges when the
    # topology has edges; skipped for edge-less flat labs).
    reachable_from_attacker: bool = True


class Healthcheck(_Strict):
    test: str
    interval: int = 5
    retries: int = 30
    start: int = 10


class DockerPlatform(_Strict):
    # Exactly one of image / build. Both are Jinja-rendered with the pack context.
    image: str | None = None
    # Directory inside the pack holding a Dockerfile (``Dockerfile`` or ``Dockerfile.j2``).
    build: str | None = None
    ports: list[int] = Field(default_factory=list)
    environment: dict[str, str] = Field(default_factory=dict)
    command: list[str] | None = None
    healthcheck: Healthcheck | None = None
    cap_add: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_source(self) -> DockerPlatform:
        if bool(self.image) == bool(self.build):
            raise ValueError("docker platform needs exactly one of 'image' or 'build'")
        return self


class ScriptPlatform(_Strict):
    os: list[OsType] = Field(default_factory=list)
    # File inside the pack. ``*.j2`` files are Jinja-rendered; anything else is used verbatim.
    script: str


class Platforms(_Strict):
    docker: DockerPlatform | None = None
    linux: ScriptPlatform | None = None
    windows: ScriptPlatform | None = None


CheckType = Literal["http", "tcp", "file", "command", "service", "win_fact"]

# How strong the evidence a passing check gives is (C-b). Read-only pack
# checks never exploit anything, so EXPLOIT is defined for completeness but
# not reachable here. "Proven" is earned only at VERSION or above; a bare
# open port is not proof that the real software is there.
PORT_OPEN = "port_open"
VERSION_CONFIRMED = "version_confirmed"
EXPLOIT_CONFIRMED = "exploit_confirmed"
PROOF_LEVEL_RANK = {None: 0, PORT_OPEN: 1, VERSION_CONFIRMED: 2, EXPLOIT_CONFIRMED: 3}


class VerifyCheck(_Strict):
    """One post-build check, run inside the machine itself (no exploitation, read-only)."""

    type: CheckType
    name: str = ""
    # http
    url: str | None = None
    expect_status: int | None = None
    expect_body_regex: str | None = None
    # tcp
    port: int | None = Field(default=None, ge=1, le=65535)
    # file
    path: str | None = None
    expect_regex: str | None = None
    # command
    command: str | None = None
    # service
    service: str | None = None
    # win_fact: a read-only field of the Windows guest's report (see services/windows_report.py).
    # ``fact`` is one of: build, ubr, hotfix_missing, hotfix_present, nla_enabled, rdp_disabled,
    # rdp_port_listening, netlogon_full_secure_channel, firewall_profile_enabled.
    fact: str | None = None
    value: str | int | bool | None = None
    # Expand once per item of a list param; the item is ``item`` in the templates.
    for_each: str | None = None
    timeout: int = Field(default=10, ge=1, le=120)

    @model_validator(mode="after")
    def _fields_for_type(self) -> VerifyCheck:
        need = {
            "http": ("url",),
            "tcp": ("port",),
            "file": ("path",),
            "command": ("command",),
            "service": ("service",),
            "win_fact": ("fact",),
        }[self.type]
        for key in need:
            if getattr(self, key) in (None, ""):
                raise ValueError(f"a {self.type} check needs '{key}'")
        return self

    @property
    def proof_level(self) -> str:
        """The evidence level a pass gives (C-b). A bare TCP port, or an HTTP
        URL that only has to answer, proves only that something listens
        (``port_open``). A check that inspects the response, a file's
        contents, a command's output, a named service or a Windows fact
        confirms the real software is there (``version_confirmed``)."""
        if self.type == "tcp":
            return PORT_OPEN
        if self.type == "http" and self.expect_status is None and not self.expect_body_regex:
            return PORT_OPEN
        if self.type == "command" and not self.expect_regex:
            return PORT_OPEN
        return VERSION_CONFIRMED


class Extends(_Strict):
    pack: str
    # Fixed param values for the base pack. A child's own ``params`` may still override specs.
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class PackSpec(_Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")
    version: str = "1.0.0"
    kind: PackKind
    title: str = Field(min_length=1, max_length=160)
    description: str = ""
    cves: list[str] = Field(default_factory=list)
    fidelity: Fidelity = "real"
    extends: Extends | None = None
    params: dict[str, ParamSpec] = Field(default_factory=dict)
    matches: list[CpeMatch] = Field(default_factory=list)
    exposes: list[Exposure] = Field(default_factory=list)
    # Artifact names (Jinja templates over params) that must be in the lock file.
    artifacts: list[str] = Field(default_factory=list)
    requires: Requirements = Field(default_factory=Requirements)
    # Roles that, when on the same node, block the vulnerable state (a WAF, a patch role...).
    requires_absent: list[str] = Field(default_factory=list)
    # Roles that already provide this exact state (a dedicated Docker role, say): the pack is
    # then satisfied and installs nothing itself.
    provided_by_roles: list[str] = Field(default_factory=list)
    attack_tags: list[AttackTag] = Field(default_factory=list)
    # What defenders will be able to see (log paths, event IDs, indexes).
    telemetry: list[str] = Field(default_factory=list)
    platforms: Platforms = Field(default_factory=Platforms)
    verify: list[VerifyCheck] = Field(default_factory=list)
    # A checks-only pack: no install step, no side-car container, no platform
    # declaration. The pack rides on top of a role or service another part of
    # the lab already brought up; its verify checks run inside that service's
    # container via `docker compose exec`. Used for PROVEN checks on labs
    # whose work happens inside a role-built container (frr, splunk ...).
    check_only: bool = False
    # Shown in the README and the UI: how to use the machine once it's up.
    notes: str = ""
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_only_consistency(self) -> PackSpec:
        if not self.check_only:
            return self
        if not self.verify:
            raise ValueError(
                "check_only pack has no verify checks; it would prove nothing"
            )
        plats = self.platforms
        if plats.docker is not None or plats.linux is not None or plats.windows is not None:
            raise ValueError(
                "check_only pack cannot declare platforms.docker / .linux / .windows; "
                "it rides on top of a role's container"
            )
        return self

    @field_validator("cves")
    @classmethod
    def _upper(cls, v: list[str]) -> list[str]:
        import re

        out = []
        for cve in v:
            if not re.match(r"^CVE-\d{4}-\d{4,7}$", cve, re.IGNORECASE):
                raise ValueError(f"invalid CVE id {cve!r}")
            out.append(cve.upper())
        return out


__all__ = [
    "CpeMatch",
    "DockerPlatform",
    "Exposure",
    "Extends",
    "Fidelity",
    "Healthcheck",
    "PackKind",
    "PackSpec",
    "ParamSpec",
    "Platforms",
    "Requirements",
    "ScriptPlatform",
    "VerifyCheck",
]

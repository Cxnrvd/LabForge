"""Turn a node's packs (and the CVEs that resolve to packs) into install blocks, Docker
services and post-build check scripts.

Pure functions of (pack files, params, node, topology): rendering the same lab twice gives
byte-identical output, which the tests check.
"""

from __future__ import annotations

import hashlib
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from jinja2.sandbox import SandboxedEnvironment
from labforge_schema import LabConfig, NodeType, OsType, Provider, TopologyNode

from labforge_core.packs.artifacts import Artifact, is_mirrored, load_lock, lookup, mirror_path
from labforge_core.packs.model import VerifyCheck
from labforge_core.packs.params import resolve_params
from labforge_core.packs.registry import Pack, PackError, PackRegistry, get_registry

_WINDOWS = {OsType.WINDOWS_10, OsType.WINDOWS_11, OsType.WINDOWS_SERVER_2019, OsType.WINDOWS_SERVER_2022}

# Where mirrored artifacts land inside a machine (uploaded by a Vagrant file provisioner).
GUEST_ARTIFACT_DIR_LINUX = "/tmp/labforge-artifacts"
GUEST_ARTIFACT_DIR_WINDOWS = "C:/labforge-artifacts"


def bash_q(value: object) -> str:
    return shlex.quote("" if value is None else str(value))


def ps_q(value: object) -> str:
    s = "" if value is None else str(value)
    return "'" + s.replace("'", "''") + "'"


def _env() -> Environment:
    # Sandboxed: pack templates may come from an extra pack folder, not just this repo.
    env = SandboxedEnvironment(
        undefined=StrictUndefined, keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True,
        autoescape=False,
    )
    env.filters["bash_q"] = bash_q
    env.filters["ps_q"] = ps_q
    return env


_ENV = _env()


def render_text(text: str, context: Mapping[str, Any]) -> str:
    return _ENV.from_string(text).render(**context)


def is_windows_node(node: TopologyNode) -> bool:
    return node.config.os in _WINDOWS


# ------------------------------------------------------------------ planning


@dataclass(frozen=True)
class PackUse:
    """One pack applied to one node, with its params already validated."""

    pack: Pack
    params: dict[str, Any]
    # "pack" when listed in node.config.packs, "cve" when it came from node.config.cves.
    source: str
    cve: str | None = None
    # A role on the node already provides this state; the pack then installs nothing.
    satisfied_by_role: str | None = None
    artifact_names: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return f"pack {self.pack.id}" + (f" ({self.cve})" if self.cve else "")


@dataclass
class NodePlan:
    uses: list[PackUse] = field(default_factory=list)
    # CVEs on the node that no pack covers (stub comment as before).
    unresolved_cves: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _role_names(node: TopologyNode) -> set[str]:
    return {r.split("@", 1)[0] for r in node.config.roles}


def _artifact_names(pack: Pack, context: Mapping[str, Any]) -> tuple[str, ...]:
    # One template may expand to several names (a loop over a list param), whitespace-separated.
    names: list[str] = []
    for tmpl in pack.spec.artifacts:
        names.extend(render_text(tmpl, context).split())
    return tuple(dict.fromkeys(names))


def base_context(node: TopologyNode, topology: LabConfig, pack: Pack, params: dict[str, Any],
                 endpoints: Mapping[str, str] | None = None) -> dict[str, Any]:
    return {
        "node": node,
        "topology": topology,
        "params": params,
        "pack": pack.spec,
        "endpoints": dict(endpoints or {}),
        "self_ip": "127.0.0.1",
    }


def plan_node(node: TopologyNode, topology: LabConfig, registry: PackRegistry | None = None,
              provider: Provider | None = None) -> NodePlan:
    """Which packs this node runs. ``provider`` overrides the topology's (the compose target
    renders any topology as Docker)."""
    registry = registry or get_registry()
    provider = provider or topology.provider
    plan = NodePlan()
    host = node.config.hostname
    roles = _role_names(node)
    covered: set[str] = set()

    def add(pack: Pack, given: dict[str, Any] | None, source: str, cve: str | None) -> None:
        if not pack.supports(node.config.os, provider):
            where = "Docker" if provider is Provider.DOCKER else node.config.os.value
            plan.errors.append(f"{host}: pack {pack.id} does not support {where}")
            return
        try:
            params = resolve_params(pack, given, node)
        except PackError as exc:
            plan.errors.append(f"{host}: {exc}")
            return
        provided = next((r for r in pack.spec.provided_by_roles if r in roles), None)
        ctx = base_context(node, topology, pack, params)
        try:
            names = () if provided else _artifact_names(pack, ctx)
        except Exception as exc:  # template error in the pack itself
            plan.errors.append(f"{host}: pack {pack.id}: bad artifacts template: {exc}")
            return
        if names:
            from labforge_core.services.air_gap import is_air_gapped

            if is_air_gapped():
                pinned = load_lock()
                for name in names:
                    art = pinned.get(name)
                    if art is None or not is_mirrored(art):
                        plan.errors.append(
                            f"{host}: pack {pack.id} needs {name}, which is not in the mirror, "
                            "and air-gapped mode blocks downloads"
                        )
        blockers = sorted(roles & set(pack.spec.requires_absent))
        if blockers:
            plan.warnings.append(
                f"{host}: role(s) {', '.join(blockers)} block pack {pack.id}; it is installed but "
                "may not be exploitable"
            )
        if pack.spec.fidelity == "notes-only":
            what = ", ".join(pack.spec.cves) or pack.id
            plan.warnings.append(f"{host}: {what} is notes only ({pack.spec.title}) — nothing vulnerable was set up")
        plan.uses.append(PackUse(pack, params, source, cve, provided, names))
        covered.update(pack.spec.cves)

    for ref in node.config.packs:
        try:
            pack = registry.get(ref.id)
        except PackError as exc:
            plan.errors.append(f"{host}: {exc}")
            continue
        add(pack, ref.params, "pack", None)

    for cve in node.config.cves:
        if cve in covered:
            continue
        candidates = [p for p in registry.for_cve(cve) if p.supports(node.config.os, provider)]
        if not candidates:
            plan.unresolved_cves.append(cve)
            continue
        add(candidates[0], None, "cve", cve)
    return plan


def plan_topology(topology: LabConfig, registry: PackRegistry | None = None,
                  provider: Provider | None = None) -> dict[str, NodePlan]:
    registry = registry or get_registry()
    return {
        n.id: plan_node(n, topology, registry, provider)
        for n in topology.nodes
        if n.type != NodeType.INTERNET
    }


# ------------------------------------------------------------------ VM scripts

_BASH_FETCH = r"""
lf_artifact() {
    # lf_artifact NAME DEST SHA256 URL...: mirrored copy first, then each pinned URL; sha256 checked.
    _n="$1"; _d="$2"; _s="$3"; shift 3
    mkdir -p "$(dirname "$_d")"
    if [ -f "/tmp/labforge-artifacts/$_n" ]; then
        cp "/tmp/labforge-artifacts/$_n" "$_d"
    else
        for _u in "$@"; do
            if command -v curl >/dev/null 2>&1; then
                curl -fsSL --retry 3 -o "$_d" "$_u" && break
            else
                wget -q -O "$_d" "$_u" && break
            fi
            echo "[!] could not download $_n from $_u"
        done
    fi
    if ! echo "$_s  $_d" | sha256sum -c - >/dev/null 2>&1; then
        echo "[!] checksum mismatch for $_n — refusing to use it"
        rm -f "$_d"
        return 1
    fi
}
""".strip("\n")

_PS_FETCH = r"""
function LF-Artifact([string]$Name, [string]$Dest, [string]$Sha, [string]$Url) {
    $local = Join-Path 'C:/labforge-artifacts' $Name
    New-Item -ItemType Directory -Force -Path (Split-Path $Dest) | Out-Null
    if (Test-Path $local) { Copy-Item $local $Dest -Force }
    else { Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Dest }
    $got = (Get-FileHash -Algorithm SHA256 $Dest).Hash.ToLower()
    if ($got -ne $Sha) { Remove-Item $Dest -Force; throw "checksum mismatch for $Name" }
}
""".strip("\n")


def _script_context(use: PackUse, node: TopologyNode, topology: LabConfig,
                    endpoints: Mapping[str, str], lock: dict[str, Artifact], windows: bool) -> dict[str, Any]:
    ctx = base_context(node, topology, use.pack, use.params, endpoints)

    def artifact(name: str) -> dict[str, Any]:
        if name not in use.artifact_names:
            raise PackError(f"pack {use.pack.id}: artifact {name!r} is used but not listed in 'artifacts'")
        art = lookup(name, lock)
        return {"name": art.name, "url": art.url, "sha256": art.sha256}

    def fetch(name: str, dest: str) -> str:
        art = artifact(name)
        urls = " ".join(bash_q(url) for url in (art["url"], *lookup(name, lock).other_urls))
        if windows:
            return f"LF-Artifact {ps_q(art['name'])} {ps_q(dest)} {ps_q(art['sha256'])} {ps_q(art['url'])}"
        return f"lf_artifact {bash_q(art['name'])} {bash_q(dest)} {bash_q(art['sha256'])} {urls}"

    ctx["artifact"] = artifact
    ctx["fetch"] = fetch
    return ctx


def _pack_env(pack: Pack) -> Environment:
    """Like the shared env, but ``{% include %}`` resolves inside the pack (and its bases)."""
    env = _env()
    env.loader = FileSystemLoader([str(d) for d in pack.dirs])
    return env


def _read_template(pack: Pack, rel: str, context: Mapping[str, Any]) -> str:
    path = pack.file(rel)
    if path.suffix != ".j2":
        return path.read_text(encoding="utf-8")
    return _pack_env(pack).from_string(path.read_text(encoding="utf-8")).render(**context)


def install_block(use: PackUse, node: TopologyNode, topology: LabConfig,
                  endpoints: Mapping[str, str], lock: dict[str, Artifact] | None = None) -> dict[str, str]:
    """The ``install_blocks`` entry for one pack, same shape as a role block."""
    windows = is_windows_node(node)
    spec = use.pack.spec
    label = use.pack.id + (f" ({use.cve})" if use.cve else "")
    description = f"{spec.title} [{spec.fidelity}]"
    if spec.check_only:
        # Check-only packs don't install anything; the verify checks run
        # inside the role's container via compose exec. Keep an entry so
        # the pack shows up in the install log.
        msg = f"{use.pack.id}: check-only; nothing to install (checks run inside the role's container)."
        body = f"Write-Host {ps_q(msg)}\n" if windows else f"echo {bash_q(msg)}\n"
        return {"label": label, "version": spec.version, "description": description, "body": body}
    if use.satisfied_by_role:
        msg = f"{use.pack.id}: provided by role '{use.satisfied_by_role}' on this machine; nothing to do."
        body = f"Write-Host {ps_q(msg)}\n" if windows else f"echo {bash_q(msg)}\n"
        return {"label": label, "version": spec.version, "description": description, "body": body}
    plat = spec.platforms.windows if windows else spec.platforms.linux
    if plat is None:
        raise PackError(f"pack {use.pack.id} has no {'windows' if windows else 'linux'} platform")
    lock = lock if lock is not None else load_lock()
    ctx = _script_context(use, node, topology, endpoints, lock, windows)
    script = _read_template(use.pack, plat.script, ctx)
    prelude = _PS_FETCH if windows else _BASH_FETCH
    body = f"{prelude}\n{script}" if use.artifact_names else script
    return {"label": label, "version": spec.version, "description": description, "body": body}


def vm_artifact_files(plans: Mapping[str, NodePlan], lock: dict[str, Artifact] | None = None) -> dict[str, list[str]]:
    """node id -> mirrored artifact names to upload before provisioning."""
    lock = lock if lock is not None else load_lock()
    out: dict[str, list[str]] = {}
    for node_id, plan in plans.items():
        names: list[str] = []
        for use in plan.uses:
            for name in use.artifact_names:
                art = lock.get(name)
                if art is not None and is_mirrored(art):
                    names.append(name)
        if names:
            out[node_id] = sorted(set(names))
    return out


# ------------------------------------------------------------------ Docker

_SH_FETCH = r"""#!/bin/sh
# lf-fetch.sh NAME DEST SHA256 URL — used inside pack Dockerfiles.
set -eu
n="$1"; d="$2"; s="$3"; u="$4"
mkdir -p "$(dirname "$d")"
if [ -f "/tmp/labforge/artifacts/$n" ]; then
    cp "/tmp/labforge/artifacts/$n" "$d"
elif command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 3 -o "$d" "$u"
else
    wget -q -O "$d" "$u"
fi
echo "$s  $d" | sha256sum -c - >/dev/null || { echo "checksum mismatch for $n" >&2; rm -f "$d"; exit 1; }
"""


@dataclass(frozen=True)
class DockerPackService:
    """What the compose generator needs to run a pack as a node's container."""

    pack_id: str
    image: str | None
    build_dir: str | None
    files: dict[str, bytes]
    ports: tuple[int, ...]
    environment: dict[str, str]
    command: tuple[str, ...] | None
    healthcheck: dict[str, object] | None
    cap_add: tuple[str, ...]


def docker_service(use: PackUse, node: TopologyNode, topology: LabConfig,
                   lock: dict[str, Artifact] | None = None) -> DockerPackService:
    spec = use.pack.spec
    plat = spec.platforms.docker
    if plat is None:
        raise PackError(f"pack {use.pack.id} has no docker platform")
    lock = lock if lock is not None else load_lock()
    ctx = base_context(node, topology, use.pack, use.params)

    def artifact(name: str) -> dict[str, Any]:
        if name not in use.artifact_names:
            raise PackError(f"pack {use.pack.id}: artifact {name!r} is used but not listed in 'artifacts'")
        art = lookup(name, lock)
        return {"name": art.name, "url": art.url, "sha256": art.sha256}

    def fetch(name: str, dest: str) -> str:
        art = artifact(name)
        return (f"sh /tmp/labforge/lf-fetch.sh {bash_q(art['name'])} {bash_q(dest)} "
                f"{bash_q(art['sha256'])} {bash_q(art['url'])}")

    ctx["artifact"] = artifact
    ctx["fetch"] = fetch

    files: dict[str, bytes] = {}
    build_dir: str | None = None
    image: str | None = None
    if plat.build:
        src_root = use.pack.file(plat.build)
        if not src_root.is_dir():
            raise PackError(f"pack {use.pack.id}: docker build {plat.build!r} is not a directory")
        rendered: dict[str, bytes] = {}
        for path in sorted(src_root.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            rel = path.relative_to(src_root).as_posix()
            if path.suffix == ".j2":
                text = _pack_env(use.pack).from_string(path.read_text(encoding="utf-8")).render(**ctx)
                rendered[rel[:-3]] = text.encode()
            else:
                data = path.read_bytes()
                # A script whose first line is "#!...\r" fails with "no such file or directory" inside Linux.
                # A Windows checkout can add the CR, so scripts always go into the image with LF endings.
                if data.startswith(b"#!") or path.suffix in {".sh", ".cgi", ".pl"}:
                    data = data.replace(b"\r\n", b"\n")
                rendered[rel] = data
        rendered[".labforge/lf-fetch.sh"] = _SH_FETCH.encode()
        for name in use.artifact_names:
            art = lock.get(name)
            if art is not None and is_mirrored(art):
                rendered[f".labforge/artifacts/{name}"] = mirror_path(name).read_bytes()
            else:
                rendered.setdefault(".labforge/artifacts/.keep", b"")
        rendered.setdefault(".labforge/artifacts/.keep", b"")
        # One build context per (pack, params): two nodes with the same pack and params share it.
        digest = hashlib.sha256()
        for rel in sorted(rendered):
            if rel.startswith(".labforge/artifacts/"):
                continue  # mirrored or not, the image content is the same (sha256-checked)
            digest.update(rel.encode() + b"\0" + rendered[rel] + b"\0")
        build_dir = f"pack-{use.pack.id}-{digest.hexdigest()[:10]}"
        files = {f"build/{build_dir}/{rel}": data for rel, data in rendered.items()}
    else:
        image = render_text(plat.image or "", ctx).strip()

    env = {k: render_text(v, ctx) for k, v in plat.environment.items()}
    command = tuple(render_text(c, ctx) for c in plat.command) if plat.command else None
    hc = None
    if plat.healthcheck:
        hc = {
            "test": ["CMD-SHELL", render_text(plat.healthcheck.test, ctx)],
            "interval": f"{plat.healthcheck.interval}s",
            "timeout": "5s",
            "retries": plat.healthcheck.retries,
            "start_period": f"{plat.healthcheck.start}s",
        }
    return DockerPackService(
        pack_id=use.pack.id,
        image=image,
        build_dir=build_dir,
        files=files,
        ports=tuple(plat.ports),
        environment=env,
        command=command,
        healthcheck=hc,
        cap_add=tuple(plat.cap_add),
    )


# ------------------------------------------------------------------ verify

VERIFY_MARK = "LFVERIFY"


def _expand_checks(use: PackUse) -> list[tuple[VerifyCheck, dict[str, Any]]]:
    out: list[tuple[VerifyCheck, dict[str, Any]]] = []
    for check in use.pack.spec.verify:
        if check.for_each:
            items = use.params.get(check.for_each)
            if not isinstance(items, list):
                raise PackError(f"pack {use.pack.id}: for_each {check.for_each!r} is not a list param")
            out.extend((check, {"item": item}) for item in items)
        else:
            out.append((check, {}))
    return out


def _bash_check(check: VerifyCheck, ctx: Mapping[str, Any], pack_id: str, index: int) -> str:
    def r(value: str | None) -> str:
        return render_text(value or "", ctx)

    name = r(check.name) or f"{check.type} #{index + 1}"
    q = bash_q
    t = check.timeout
    head = f"lf_check {q(pack_id)} {q(name)}"
    if check.type == "win_fact":
        # Not run from inside the machine. The host-side runner reads the report service instead.
        return f"true  # win_fact {q(pack_id)} {q(name)} runs on the host"
    if check.type == "http":
        status = check.expect_status if check.expect_status is not None else 0
        return f"{head} lf_http {q(r(check.url))} {status} {q(r(check.expect_body_regex))} {t}"
    if check.type == "tcp":
        return f"{head} lf_tcp {check.port} {t}"
    if check.type == "file":
        return f"{head} lf_file {q(r(check.path))} {q(r(check.expect_regex))}"
    if check.type == "command":
        return f"{head} lf_cmd {q(r(check.command))} {q(r(check.expect_regex))} {t}"
    return f"{head} lf_service {q(r(check.service))}"



def check_names(node: TopologyNode, topology: LabConfig, use: PackUse) -> list[str]:
    """The names of this pack's checks on this node, as the verify script reports them."""
    out: list[str] = []
    windows = is_windows_node(node)
    for i, (check, extra) in enumerate(_expand_checks(use)):
        if windows and check.type != "win_fact":
            continue
        if not windows and check.type == "win_fact":
            continue
        ctx = {**base_context(node, topology, use.pack, use.params), **extra}
        out.append(render_text(check.name or "", ctx) or f"{check.type} #{i + 1}")
    return out


def check_levels(node: TopologyNode, topology: LabConfig, use: PackUse) -> dict[str, str]:
    """{check name -> proof level} for this pack on this node (C-b), keyed the
    same way check_names reports them, so proof can grade each result."""
    out: dict[str, str] = {}
    windows = is_windows_node(node)
    for i, (check, extra) in enumerate(_expand_checks(use)):
        if windows and check.type != "win_fact":
            continue
        if not windows and check.type == "win_fact":
            continue
        ctx = {**base_context(node, topology, use.pack, use.params), **extra}
        name = render_text(check.name or "", ctx) or f"{check.type} #{i + 1}"
        out[name] = check.proof_level
    return out


def win_fact_checks(node: TopologyNode, topology: LabConfig, uses: list[PackUse]) -> list[dict[str, object]]:
    """The Windows report checks on this node, flattened for the host-side runner."""
    if not is_windows_node(node):
        return []
    rows: list[dict[str, object]] = []
    for use in uses:
        for i, (check, extra) in enumerate(_expand_checks(use)):
            if check.type != "win_fact":
                continue
            ctx = {**base_context(node, topology, use.pack, use.params), **extra}
            name = render_text(check.name or "", ctx) or f"win_fact #{i + 1}"
            rows.append({
                "pack": use.pack.id,
                "check": name,
                "fact": render_text(check.fact or "", ctx),
                "value": check.value,
                "expect_regex": render_text(check.expect_regex or "", ctx) if check.expect_regex else None,
            })
    return rows

_BASH_VERIFY_LIB = r"""#!/bin/sh
# LabForge post-build checks. Read-only: nothing here exploits or changes the machine.
# Output: one line per check, LFVERIFY<TAB>pack<TAB>check<TAB>ok|fail<TAB>ms<TAB>tries<TAB>detail
# A failing check is tried up to 3 times, 1 s apart.
LF_FAILS=0
lf_timeout() {
    # lf_timeout SECONDS CMD...: coreutils timeout when the machine has it, else run plainly.
    _t="$1"; shift
    if command -v timeout >/dev/null 2>&1; then timeout "$_t" "$@"; else "$@"; fi
}
lf_now() {
    # Nanoseconds where the machine can say so, else whole seconds.
    _n=$(date +%s%N 2>/dev/null)
    case "$_n" in ""|*N*) _n=$(( $(date +%s) * 1000000000 )) ;; esac
    echo "$_n"
}
lf_check() {
    _p="$1"; _c="$2"; shift 2
    # LF_ONLY="pack<TAB>check" runs just that one check.
    if [ -n "${LF_ONLY:-}" ] && [ "$LF_ONLY" != "$(printf '%s\t%s' "$_p" "$_c")" ]; then return 0; fi
    _t0=$(lf_now); _try=0; _ok=0
    while [ "$_try" -lt 3 ]; do
        _try=$((_try + 1))
        if _d=$("$@" 2>&1); then _ok=1; break; fi
        [ "$_try" -lt 3 ] && sleep 1
    done
    _ms=$(( ($(lf_now) - _t0) / 1000000 ))
    if [ "$_ok" = 1 ]; then
        printf 'LFVERIFY\t%s\t%s\tok\t%s\t%s\t%s\n' "$_p" "$_c" "$_ms" "$_try" "$(printf '%s\n' "$_d" | head -c 200 | tr '\t\n' '  ')"
    else
        LF_FAILS=$((LF_FAILS + 1))
        printf 'LFVERIFY\t%s\t%s\tfail\t%s\t%s\t%s\n' "$_p" "$_c" "$_ms" "$_try" "$(printf '%s\n' "$_d" | head -c 200 | tr '\t\n' '  ')"
    fi
}
lf_http() {
    _url="$1"; _want="$2"; _re="$3"; _t="$4"; _b=$(mktemp)
    if command -v curl >/dev/null 2>&1; then
        _code=$(curl -s -k -m "$_t" -o "$_b" -w '%{http_code}' "$_url" || echo 000)
    elif command -v wget >/dev/null 2>&1; then
        _code=$(wget -q -T "$_t" -O "$_b" -S "$_url" 2>&1 | awk '/HTTP\//{c=$2} END{print c+0}')
    else
        _code=$(python3 -c 'import sys,urllib.request as u
try:
    r=u.urlopen(sys.argv[1],timeout=int(sys.argv[3])); open(sys.argv[2],"wb").write(r.read()); print(r.status)
except u.HTTPError as e: print(e.code)
except Exception: print(0)' "$_url" "$_b" "$_t")
    fi
    if [ "$_want" != "0" ] && [ "$_code" != "$_want" ]; then echo "HTTP $_code, expected $_want"; rm -f "$_b"; return 1; fi
    if [ "$_want" = "0" ] && { [ "$_code" -lt 200 ] || [ "$_code" -ge 400 ]; }; then echo "HTTP $_code"; rm -f "$_b"; return 1; fi
    if [ -n "$_re" ] && ! grep -Eq -- "$_re" "$_b"; then echo "HTTP $_code, body does not match /$_re/"; rm -f "$_b"; return 1; fi
    rm -f "$_b"; echo "HTTP $_code"
}
lf_tcp() {
    if command -v bash >/dev/null 2>&1; then
        lf_timeout "$2" bash -c "</dev/tcp/127.0.0.1/$1" 2>/dev/null && { echo "port $1 open"; return 0; }
    fi
    if command -v nc >/dev/null 2>&1; then nc -z -w "$2" 127.0.0.1 "$1" >/dev/null 2>&1 && { echo "port $1 open"; return 0; }; fi
    echo "port $1 closed"; return 1
}
lf_file() {
    [ -e "$1" ] || { echo "$1 missing"; return 1; }
    if [ -n "$2" ] && ! grep -Eq -- "$2" "$1"; then printf '%s\n' "$1 does not match /$2/"; return 1; fi
    echo "$1 ok"
}
lf_cmd() {
    _o=$(lf_timeout "$3" sh -c "$1" 2>&1); _rc=$?
    [ "$_rc" -eq 0 ] || { printf '%s\n' "exit $_rc: $_o"; return 1; }
    # printf, because echo in dash turns "LAB\alice" into a bell character and "lice".
    if [ -n "$2" ] && ! printf '%s\n' "$_o" | grep -Eq -- "$2"; then printf '%s\n' "output does not match /$2/: $_o"; return 1; fi
    printf '%s\n' "$_o"
}
lf_service() {
    if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "$1" 2>/dev/null; then echo "$1 active"; return 0; fi
    if pgrep -x "$1" >/dev/null 2>&1 || pidof "$1" >/dev/null 2>&1; then echo "$1 running"; return 0; fi
    echo "$1 not running"; return 1
}
"""


def verify_script(node: TopologyNode, topology: LabConfig, uses: list[PackUse]) -> str | None:
    """A sh script that runs every check of every pack on this node, or None if none have checks.

    Windows nodes get no script yet (checks run over WinRM later); their packs report
    'unverified'.
    """
    if is_windows_node(node):
        return None
    lines: list[str] = []
    for use in uses:
        for i, (check, extra) in enumerate(_expand_checks(use)):
            ctx = {**base_context(node, topology, use.pack, use.params), **extra}
            lines.append(_bash_check(check, ctx, use.pack.id, i))
    if not lines:
        return None
    return _BASH_VERIFY_LIB + "\n" + "\n".join(lines) + "\nexit 0\n"


_LINE = re.compile(r"^LFVERIFY\t([^\t]*)\t([^\t]*)\t(ok|fail)(?:\t(\d+)\t(\d+))?\t?(.*)$")


def parse_verify_output(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for line in text.splitlines():
        m = _LINE.match(line.rstrip("\r"))
        if m:
            out.append({
                "pack": m.group(1), "check": m.group(2), "status": m.group(3),
                "ms": int(m.group(4)) if m.group(4) is not None else None,
                "tries": int(m.group(5)) if m.group(5) is not None else None,
                "detail": m.group(6).strip(),
            })
    return out


__all__ = [
    "GUEST_ARTIFACT_DIR_LINUX",
    "GUEST_ARTIFACT_DIR_WINDOWS",
    "DockerPackService",
    "NodePlan",
    "PackUse",
    "check_names",
    "docker_service",
    "install_block",
    "is_windows_node",
    "parse_verify_output",
    "plan_node",
    "plan_topology",
    "verify_script",
    "vm_artifact_files",
    "win_fact_checks",
]


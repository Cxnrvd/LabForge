"""Render every pack against a throwaway node to catch broken packs before a build does.

Used by ``python -m labforge_core.packs check`` and by the test suite.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Any

from labforge_schema import LabConfig, OsType, Provider

from labforge_core.packs.artifacts import load_lock
from labforge_core.packs.params import installable_versions, resolve_params
from labforge_core.packs.registry import Pack, PackError, PackRegistry, get_registry
from labforge_core.packs.render import (
    _artifact_names,
    base_context,
    docker_service,
    install_block,
    plan_node,
    verify_script,
)


def sample_topology(pack: Pack, provider: Provider, os: OsType, params: dict[str, Any] | None = None) -> LabConfig:
    return LabConfig.model_validate({
        "name": "packcheck",
        "network_cidr": "10.99.0.0/24",
        "provider": provider.value,
        "nodes": [{
            "id": "n1", "type": "target", "label": "target",
            "position": {"x": 0, "y": 0},
            "config": {
                "os": os.value, "ip": "10.99.0.10", "hostname": "target",
                "credentials": {"username": "labuser", "password": "LabPass123!"},
                "packs": [{"id": pack.id, "params": params or {}}],
            },
        }],
    })


def _targets(pack: Pack) -> Iterator[tuple[Provider, OsType]]:
    p = pack.spec.platforms
    if p.docker:
        yield Provider.DOCKER, OsType.UBUNTU_2204
    if p.linux:
        yield Provider.VIRTUALBOX, (p.linux.os[0] if p.linux.os else OsType.UBUNTU_2204)
    if p.windows:
        yield Provider.VIRTUALBOX, (p.windows.os[0] if p.windows.os else OsType.WINDOWS_SERVER_2019)
    if pack.spec.check_only and not (p.docker or p.linux or p.windows):
        # Exercised as a Docker attach in a selftest topology; the lab provider
        # at build time is still the template's own.
        yield Provider.DOCKER, OsType.UBUNTU_2204


def _param_variants(pack: Pack) -> list[dict[str, Any]]:
    """Default params, plus one variant per installable version a CPE match can pick."""
    variants: list[dict[str, Any]] = [{}]
    for m in pack.spec.matches:
        if m.version_param in pack.fixed:
            continue
        for version in installable_versions(pack, m.version_param):
            variants.append({m.version_param: version})
    return variants


def check_pack(pack: Pack) -> list[str]:
    problems: list[str] = []
    lock = load_lock()
    # check_only packs have no platform on purpose; their verify checks run
    # inside a role's container via compose exec.
    if not any(_targets(pack)) and not pack.spec.check_only:
        problems.append(f"{pack.id}: no platform (docker, linux or windows) declared")
    for provider, os in _targets(pack):
        for params in _param_variants(pack):
            topo = sample_topology(pack, provider, os, params)
            node = topo.nodes[0]
            plan = plan_node(node, topo)
            problems += [f"{pack.id}: {e}" for e in plan.errors]
            for use in plan.uses:
                for name in use.artifact_names:
                    if name not in lock:
                        problems.append(f"{pack.id}: artifact {name!r} is not in artifacts.lock.json")
                try:
                    if use.pack.spec.check_only:
                        # No side-car container, no install: render the install
                        # body (so the message path is covered) and the verify
                        # script, which is the whole point.
                        install_block(use, node, topo, {}, lock)
                    elif provider is Provider.DOCKER:
                        docker_service(use, node, topo, lock)
                    else:
                        install_block(use, node, topo, {}, lock)
                    verify_script(node, topo, [use])
                except Exception as exc:
                    problems.append(f"{pack.id} ({provider.value}/{os.value}, {params}): {exc}")
    for check in pack.spec.verify:
        if check.for_each and check.for_each not in pack.spec.params:
            problems.append(f"{pack.id}: verify for_each {check.for_each!r} is not a param")
    if pack.spec.kind == "cve" and not pack.spec.cves:
        problems.append(f"{pack.id}: kind cve but no 'cves' listed")
    # Checks run over sh (container exec or SSH), so Windows-only packs cannot have them yet.
    checkable = pack.spec.platforms.docker is not None or pack.spec.platforms.linux is not None
    if pack.spec.fidelity in ("real", "equivalent") and checkable and not pack.spec.verify:
        problems.append(f"{pack.id}: fidelity {pack.spec.fidelity} but no verify checks")
    return list(dict.fromkeys(problems))


def check_all(registry: PackRegistry | None = None) -> list[str]:
    registry = registry or get_registry()
    problems = [f"{pid}: {err}" for pid, err in sorted(registry.errors.items())]
    for pack in registry.all():
        problems += check_pack(pack)
    return problems


def artifacts_needed(pack_ids: Iterable[str] | None = None, registry: PackRegistry | None = None) -> set[str]:
    registry = registry or get_registry()
    packs = registry.all() if pack_ids is None else [registry.get(p) for p in pack_ids]
    names: set[str] = set()
    for pack in packs:
        for provider, os in _targets(pack):
            for params in _param_variants(pack):
                topo = sample_topology(pack, provider, os, params)
                node = topo.nodes[0]
                try:
                    values = resolve_params(pack, params, node)
                except PackError:
                    continue
                names.update(_artifact_names(pack, base_context(node, topo, pack, values)))
    return names

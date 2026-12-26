"""check_only pack type: no install, no side-car, verify runs via compose exec.

Used for PROVEN checks on labs whose work happens inside a role-built
container (frr, splunk, k8s, ...). The pack ships verify checks only; the
install step is a one-liner echo, and no container is added to the Compose
project. The verify script still ends up in the artifact's verify_scripts
map and runs the same way role-container checks already run (pack_verify
._run_docker uses `docker compose exec`).
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest
from labforge_schema import Provider

from labforge_core.packs.model import PackSpec
from labforge_core.packs.registry import PackRegistry, get_registry
from labforge_core.packs.render import plan_node, verify_script
from labforge_core.packs.selftest import check_pack
from labforge_core.services import compose_generator
from labforge_core.services import proof as proof_svc

_PACK_YAML = dedent(
    """
    id: frr-router-proven
    kind: baseline
    title: FRRouting answers
    description: test pack
    fidelity: real
    check_only: true
    verify:
      - type: command
        name: vtysh version
        command: 'vtysh -c "show version"'
        expect_regex: FRRouting
    """
).strip() + "\n"


def _write_pack(root: Path, yaml_text: str = _PACK_YAML) -> PackRegistry:
    pack_dir = root / "frr-router-proven"
    pack_dir.mkdir()
    (pack_dir / "pack.yaml").write_text(yaml_text)
    return PackRegistry([root])


def _mini_topology(pack_id: str, hostname: str = "rtr", role: str = "frr") -> dict:
    return {
        "id": "t1",
        "name": "t1",
        "description": "",
        "network_cidr": "10.70.0.0/24",
        "provider": "docker",
        "version": "1.0",
        "zones": [],
        "dns": {"zones": [], "records": [], "point_all_at_lab_dns": False},
        "edges": [],
        "nodes": [
            {
                "id": "n1",
                "type": "router",
                "label": "r",
                "position": {"x": 0, "y": 0},
                "config": {
                    "os": "ubuntu_2204",
                    "ip": "10.70.0.10",
                    "hostname": hostname,
                    "cves": [],
                    "roles": [role],
                    "memory_mb": 384,
                    "cpus": 1,
                    "credentials": {"username": "root", "password": "LabPass123!"},
                    "packs": [{"id": pack_id}],
                },
            }
        ],
    }


# --- model-level validation ---


def test_check_only_without_verify_is_rejected() -> None:
    with pytest.raises(ValueError, match="no verify checks"):
        PackSpec.model_validate({
            "id": "bad",
            "kind": "baseline",
            "title": "bad",
            "check_only": True,
            "verify": [],
        })


def test_check_only_with_a_platform_is_rejected() -> None:
    with pytest.raises(ValueError, match="cannot declare platforms"):
        PackSpec.model_validate({
            "id": "bad",
            "kind": "baseline",
            "title": "bad",
            "check_only": True,
            "verify": [{"type": "tcp", "name": "x", "port": 8080}],
            "platforms": {"docker": {"image": "busybox"}},
        })


# --- selftest ---


def test_check_only_pack_passes_selftest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reg = _write_pack(tmp_path)
    # `get_registry` is imported into render + selftest by name, so patch there.
    from labforge_core.packs import render as render_mod
    from labforge_core.packs import selftest as selftest_mod
    monkeypatch.setattr(render_mod, "get_registry", lambda: reg)
    monkeypatch.setattr(selftest_mod, "get_registry", lambda: reg)
    pack = reg.get("frr-router-proven")
    assert check_pack(pack) == []


# --- plan_node ---


def test_plan_node_attaches_check_only_pack_to_docker_node(tmp_path: Path) -> None:
    from labforge_schema.topology import LabConfig

    reg = _write_pack(tmp_path)
    topo = LabConfig.model_validate(_mini_topology("frr-router-proven"))
    plan = plan_node(topo.nodes[0], topo, registry=reg, provider=Provider.DOCKER)

    assert not plan.errors, plan.errors
    assert len(plan.uses) == 1
    use = plan.uses[0]
    assert use.pack.id == "frr-router-proven"
    # Not treated as "satisfied by role": that would skip the verify script.
    assert use.satisfied_by_role is None


# --- verify script ---


def test_verify_script_is_written_for_check_only_pack(tmp_path: Path) -> None:
    from labforge_schema.topology import LabConfig

    reg = _write_pack(tmp_path)
    topo = LabConfig.model_validate(_mini_topology("frr-router-proven"))
    plan = plan_node(topo.nodes[0], topo, registry=reg, provider=Provider.DOCKER)

    script = verify_script(topo.nodes[0], topo, plan.uses)
    assert script is not None
    # The lf_cmd helper runs the command and checks the regex.
    assert "lf_cmd" in script
    assert 'vtysh -c "show version"' in script


# --- compose: no extra container ---


def test_compose_generator_does_not_start_a_container_for_a_check_only_pack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from labforge_schema.topology import LabConfig

    from labforge_core.packs import render as render_mod

    reg = _write_pack(tmp_path)
    # plan_topology / plan_node use the name `get_registry` from render.py
    # (imported by name, not as a module attr).
    monkeypatch.setattr(render_mod, "get_registry", lambda: reg)
    topo = LabConfig.model_validate(_mini_topology("frr-router-proven"))

    artifacts = compose_generator.render(topo)
    import yaml
    doc = yaml.safe_load(artifacts.compose_yaml)
    services = (doc or {}).get("services") or {}
    assert "frr-router-proven" not in services
    assert "rtr" in artifacts.verify_scripts
    assert 'vtysh -c "show version"' in artifacts.verify_scripts["rtr"]


# --- proof.build: proven when the check passes, drops when it fails ---


def _proof_inputs(status: str, detail: str = "") -> tuple:
    packs = {"rtr": [{"id": "frr-router-proven"}]}
    levels = {("frr-router-proven", "vtysh version"): "version_confirmed"}
    health = {"services": [{"service": "rtr", "status": "ready", "message": "running"}]}
    verify = {
        "hosts": {
            "rtr": {
                "status": "ok",
                "checks": [
                    {
                        "pack": "frr-router-proven",
                        "check": "vtysh version",
                        "status": status,
                        "detail": detail,
                    }
                ],
                "error": None,
            }
        }
    }
    return health, verify, packs, levels


def test_proof_proven_when_check_only_pack_passes() -> None:
    health, verify, packs, levels = _proof_inputs("ok")
    out = proof_svc.build(health=health, verify=verify, packs=packs, levels=levels)
    assert out["verdict"] == "proven", out


def test_proof_not_proven_when_check_only_pack_fails() -> None:
    health, verify, packs, levels = _proof_inputs("fail", detail="exit 1: zebra not running")
    out = proof_svc.build(health=health, verify=verify, packs=packs, levels=levels)
    assert out["verdict"] in ("partly", "not_proven"), out
    bad = next(m for m in out["machines"] if m["hostname"] == "rtr")
    assert bad["failed"] and bad["failed"][0]["check"] == "vtysh version"


def test_pack_patterns_only_use_what_grep_understands() -> None:
    # Checks on Linux machines run through `grep -E`, which has no (?i), (?s) or lookaheads.
    for pack in get_registry().all():
        for check in pack.spec.verify:
            assert "(?" not in (check.expect_regex or ""), f"{pack.id}: {check.name}"

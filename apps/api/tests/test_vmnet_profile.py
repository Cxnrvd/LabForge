"""Subnet-remapper unit tests.

Drives :mod:`labforge_core.services.vmnet_profile` against the ``apps/api/tests/fixtures/vmnet``
sample configs. Nothing here touches a real VMware install; fixtures are selected via the
``LABFORGE_VMNET_CONF_DIR`` env var the service respects for tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from labforge_schema import LabConfig
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api.routers import vmnet as vmnet_router
from labforge_core.models import Lab, get_session
from labforge_core.services import vmnet_profile

FIXTURES = Path(__file__).parent / "fixtures" / "vmnet"


def _topology(network: str, extra_zone: str | None = None) -> dict[str, object]:
    """Minimum valid LabConfig dict with one node on ``network`` and optional second zone."""
    base = network.split("/")[0].rsplit(".", 1)[0]
    nodes = [
        {
            "id": "n1",
            "label": "attacker",
            "type": "workstation",
            "config": {
                "os": "ubuntu_2204",
                "ip": f"{base}.10",
                "hostname": "attacker",
                "memory_mb": 2048,
                "cpus": 2,
                "credentials": {"username": "labadmin", "password": "LabForgeTest1"},
            },
            "position": {"x": 0, "y": 0},
        }
    ]
    doc: dict[str, object] = {
        "name": "Test lab",
        "network_cidr": network,
        "provider": "vmware",
        "nodes": nodes,
    }
    if extra_zone:
        zone_base = extra_zone.split("/")[0].rsplit(".", 1)[0]
        doc["zones"] = [{
            "id": "z1", "label": "dmz", "cidr": extra_zone,
            "shape": "rectangle",
            "position": {"x": 0, "y": 0},
            "size": {"width": 400, "height": 240},
        }]
        nodes[0]["config"]["interfaces"] = [{"zone_id": "z1", "ip": f"{zone_base}.10"}]  # type: ignore[index]
    return doc


def _with_fixture(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.setenv("LABFORGE_VMNET_CONF_DIR", str(FIXTURES / name))


def test_default_install_exact_match_is_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    topo = LabConfig.model_validate(_topology("192.168.95.0/24"))
    out, plan = vmnet_profile.remap_topology(topo)
    assert plan.is_complete
    assert [m.host_vmnet for m in plan.mappings] == ["vmnet1"]
    assert out.network_cidr == "192.168.95.0/24"
    assert out.nodes[0].config.ip == "192.168.95.10"


def test_default_install_remaps_mismatched_cidr(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    out, plan = vmnet_profile.remap_topology(topo)
    assert plan.is_complete
    # Host-only wins, so vmnet1 at 192.168.95.0/24.
    assert plan.mappings[0].host_vmnet == "vmnet1"
    assert out.network_cidr == "192.168.95.0/24"
    assert out.nodes[0].config.ip == "192.168.95.10"


def test_extra_hostonly_prefers_matching_existing(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "extra-hostonly")
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    out, plan = vmnet_profile.remap_topology(topo)
    # vmnet2 already covers 192.168.150.0/24, so remap is a no-op.
    assert out.network_cidr == "192.168.150.0/24"
    assert plan.mappings[0].host_vmnet == "vmnet2"


def test_two_networks_pick_two_distinct_vmnets(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "extra-hostonly")
    topo = LabConfig.model_validate(_topology("10.10.10.0/24", extra_zone="10.20.20.0/24"))
    _out, plan = vmnet_profile.remap_topology(topo)
    chosen = {m.host_vmnet for m in plan.mappings}
    assert len(chosen) == 2
    assert chosen <= {"vmnet1", "vmnet2", "vmnet8"}


def test_hard_fail_when_prefix_does_not_match_any_vmnet(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    topo = LabConfig.model_validate(_topology("10.42.0.0/16"))
    with pytest.raises(vmnet_profile.RemapFailed) as exc:
        vmnet_profile.remap_topology(topo)
    assert "10.42.0.0/16" in str(exc.value)
    assert exc.value.plan.unmapped == ("10.42.0.0/16",)


def test_non_vmware_provider_is_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "ten-dot")
    doc = _topology("192.168.150.0/24")
    doc["provider"] = "docker"
    topo = LabConfig.model_validate(doc)
    out, plan = vmnet_profile.remap_topology(topo)
    assert out is topo
    assert plan.mappings == ()


def test_no_vmware_install_detected_is_noop(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LABFORGE_VMNET_CONF_DIR", str(tmp_path))
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    out, plan = vmnet_profile.remap_topology(topo)
    assert out is topo
    assert plan.mappings == ()


def test_write_plan_file(tmp_path: Path) -> None:
    plan = vmnet_profile.RemapPlan(
        mappings=(vmnet_profile.NetworkMap("192.168.150.0/24", "192.168.95.0/24", "vmnet1", "host-only"),),
    )
    out = vmnet_profile.write_plan_file(plan, tmp_path)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["mappings"][0]["host_vmnet"] == "vmnet1"
    assert data["unmapped"] == []


@pytest.fixture
def vmnet_client() -> TestClient:
    """TestClient with an empty in-memory SQLite, no live labs on it."""
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    app = FastAPI()
    app.include_router(vmnet_router.router, prefix="/api/v1")

    def _session():
        with Session(eng) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    client = TestClient(app)
    client.__engine__ = eng  # type: ignore[attr-defined]
    return client


def _seed_live_lab(client: TestClient, workspace: Path, lab_id: int = 7) -> None:
    """Drop a live vmware lab row + its vmnet-plan.json so the collector sees occupancy."""
    plan = vmnet_profile.RemapPlan(
        mappings=(vmnet_profile.NetworkMap("192.168.150.0/24", "192.168.95.0/24", "vmnet1", "host-only"),),
    )
    workspace.mkdir(parents=True, exist_ok=True)
    vmnet_profile.write_plan_file(plan, workspace)
    with Session(client.__engine__) as s:  # type: ignore[attr-defined]
        s.add(Lab(
            id=lab_id, topology_slug="other", name="Other", provider="vmware",
            status="running", workspace_path=str(workspace),
        ))
        s.commit()


def test_api_plan_raw_remaps(vmnet_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    r = vmnet_client.post("/api/v1/vmnet/plan/raw", json=_topology("192.168.150.0/24"))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["complete"] is True
    assert data["mappings"][0]["host_vmnet"] == "vmnet1"


def test_api_plan_raw_accepts_overrides_envelope(vmnet_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "extra-hostonly")
    body = {"topology": _topology("192.168.150.0/24"), "overrides": {"192.168.150.0/24": "vmnet1"}}
    r = vmnet_client.post("/api/v1/vmnet/plan/raw", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["mappings"][0]["host_vmnet"] == "vmnet1"


def test_api_plan_raw_returns_incomplete_on_hard_fail(vmnet_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    r = vmnet_client.post("/api/v1/vmnet/plan/raw", json=_topology("10.42.0.0/16"))
    assert r.status_code == 200
    data = r.json()
    assert data["complete"] is False
    assert data["unmapped"] == ["10.42.0.0/16"]


def test_api_plan_raw_rejects_bad_topology(vmnet_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    r = vmnet_client.post("/api/v1/vmnet/plan/raw", json={"not": "a topology"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "bad_topology"


def test_api_host_lists_vmnets(vmnet_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    r = vmnet_client.get("/api/v1/vmnet/host")
    assert r.status_code == 200
    names = [n["name"] for n in r.json()["vmnets"]]
    assert "vmnet1" in names and "vmnet8" in names


def test_override_pins_cidr_to_named_vmnet(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "extra-hostonly")
    # vmnet2 already covers 192.168.150.0/24 so the auto-picker would use it. Override
    # to vmnet1 and the plan should rewrite the IP onto 192.168.95.x instead.
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    out, plan = vmnet_profile.remap_topology(topo, overrides={"192.168.150.0/24": "vmnet1"})
    assert plan.is_complete
    assert plan.mappings[0].host_vmnet == "vmnet1"
    assert out.network_cidr == "192.168.95.0/24"


def test_override_names_unknown_vmnet_is_hard_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "default-install")
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    with pytest.raises(vmnet_profile.RemapFailed) as exc:
        vmnet_profile.remap_topology(topo, overrides={"192.168.150.0/24": "vmnet42"})
    assert any("vmnet42" in w for w in exc.value.plan.warnings)
    assert exc.value.plan.unmapped == ("192.168.150.0/24",)


def test_override_prefix_mismatch_is_hard_fail(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "vmnetdhcp.conf").write_text(
        "# VMnet1\nsubnet 192.168.95.0 netmask 255.255.255.0 { range 192.168.95.128 192.168.95.254; }\n"
        "# VMnet2\nsubnet 10.0.0.0 netmask 255.255.0.0 { range 10.0.0.1 10.0.255.254; }\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LABFORGE_VMNET_CONF_DIR", str(tmp_path))
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    with pytest.raises(vmnet_profile.RemapFailed) as exc:
        vmnet_profile.remap_topology(topo, overrides={"192.168.150.0/24": "vmnet2"})
    # vmnet2 is /16, the template is /24, so prefix lengths do not match.
    assert any("prefix lengths" in w for w in exc.value.plan.warnings)


def test_reserved_vmnets_skip_auto_pick(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "extra-hostonly")
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    out, plan = vmnet_profile.remap_topology(
        topo, reserved_vmnets={"vmnet2": "lab 7"}
    )
    # vmnet2 (the exact-match host-only) is held by lab 7, so the auto-picker falls to
    # vmnet1 instead and the IPs get rewritten onto 192.168.95.x.
    assert plan.is_complete
    assert plan.mappings[0].host_vmnet == "vmnet1"
    assert out.network_cidr == "192.168.95.0/24"


def test_reserved_vmnets_block_override_with_label(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_fixture(monkeypatch, "extra-hostonly")
    topo = LabConfig.model_validate(_topology("192.168.150.0/24"))
    with pytest.raises(vmnet_profile.RemapFailed) as exc:
        vmnet_profile.remap_topology(
            topo, overrides={"192.168.150.0/24": "vmnet1"}, reserved_vmnets={"vmnet1": "lab 4"},
        )
    assert any("lab 4" in w for w in exc.value.plan.warnings)


def test_api_plan_marks_vmnet_held_by_other_lab(vmnet_client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _with_fixture(monkeypatch, "extra-hostonly")
    _seed_live_lab(vmnet_client, tmp_path / "ws", lab_id=7)
    body = {"topology": _topology("192.168.150.0/24"), "overrides": {"192.168.150.0/24": "vmnet1"}}
    r = vmnet_client.post("/api/v1/vmnet/plan/raw", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["complete"] is False
    assert data["reserved_vmnets"] == {"vmnet1": "lab 7"}


def test_dhcp_parser_names_subnets_without_comment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Workstation 17+ ships vmnetdhcp.conf with no `# VMnet N` comments; number them."""
    (tmp_path / "vmnetdhcp.conf").write_text(
        "# Virtual ethernet segment 1\n"
        "subnet 192.168.95.0 netmask 255.255.255.0 { range 192.168.95.128 192.168.95.254; }\n"
        "\n"
        "subnet 10.250.50.0 netmask 255.255.255.0 { range 10.250.50.128 10.250.50.254; }\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LABFORGE_VMNET_CONF_DIR", str(tmp_path))
    nets = vmnet_profile.discover_host_vmnets("win32")
    names = [n.name for n in nets]
    assert names == ["vmnet1", "vmnet2"]


def test_write_plan_creates_missing_workspace(tmp_path: Path) -> None:
    missing = tmp_path / "does" / "not" / "exist"
    plan = vmnet_profile.RemapPlan(
        mappings=(vmnet_profile.NetworkMap("192.168.150.0/24", "192.168.95.0/24", "vmnet1", "host-only"),),
    )
    vmnet_profile.write_plan_file(plan, missing)
    assert (missing / "vmnet-plan.json").is_file()

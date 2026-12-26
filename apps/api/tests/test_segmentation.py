"""Edges as firewall rules (``enforce_edges``)."""

from __future__ import annotations

import io
import shutil
import zipfile

import pytest
from labforge_schema import LabConfig

from labforge_core.services import segmentation
from labforge_core.services.generator import generate_zip
from labforge_core.services.validator import validate_topology
from tests.shell_helpers import run_sh


def _node(i: str, t: str, h: str, ip: str, os: str = "ubuntu_2204") -> dict:
    return {"id": i, "type": t, "label": h, "position": {"x": 0, "y": 0},
            "config": {"os": os, "ip": ip, "hostname": h,
                       "credentials": {"username": "vagrant", "password": "vagrant"}}}


def _topo(**over) -> LabConfig:
    data = {
        "name": "Seg", "network_cidr": "10.9.0.0/24", "provider": "virtualbox", "enforce_edges": True,
        "nodes": [_node("a", "attacker", "kali", "10.9.0.5", "kali_rolling"),
                  _node("w", "server", "web", "10.9.0.10"),
                  _node("d", "database", "db", "10.9.0.20"),
                  _node("ws", "workstation", "ws01", "10.9.0.30", "windows_10")],
        "edges": [{"id": "e1", "source": "a", "target": "w", "protocol": "http"},
                  {"id": "e2", "source": "w", "target": "d", "protocol": "mysql"},
                  {"id": "e3", "source": "a", "target": "d", "protocol": "ssh", "rule": "deny"},
                  {"id": "e4", "source": "ws", "target": "w", "protocol": "https", "bidirectional": True},
                  {"id": "e5", "source": "a", "target": "ws", "protocol": "rdp"},
                  {"id": "e6", "source": "a", "target": "ws", "protocol": "custom", "port": 8443}],
    }
    data.update(over)
    return LabConfig.model_validate(data)


def _by_host(topo: LabConfig, host: str):
    return next(n for n in topo.nodes if n.config.hostname == host)


def test_old_topologies_default_to_not_enforced():
    topo = _topo()
    data = topo.model_dump(mode="json")
    data.pop("enforce_edges")
    assert LabConfig.model_validate(data).enforce_edges is False


def test_inbound_rules_follow_edges_direction_and_deny():
    topo = _topo()
    rules = {h: segmentation.inbound_rules(topo, _by_host(topo, h)) for h in ("web", "db", "ws01")}
    assert [r.describe() for r in rules["web"]] == [
        "allow tcp/80 from kali (10.9.0.5)", "allow tcp/443 from ws01 (10.9.0.30)"]
    # Deny rules come first.
    assert [r.describe() for r in rules["db"]] == [
        "deny tcp/22 from kali (10.9.0.5)", "allow tcp/3306 from web (10.9.0.10)"]
    ws = {r.describe() for r in rules["ws01"]}
    assert "allow tcp/443 from web (10.9.0.10)" in ws  # bidirectional edge
    assert {"allow tcp/8443 from kali (10.9.0.5)", "allow udp/8443 from kali (10.9.0.5)"} <= ws


def test_explicit_port_replaces_the_protocol_port_and_extras_add():
    topo = _topo(edges=[{"id": "e", "source": "a", "target": "w", "protocol": "http", "port": 8080,
                         "extra_protocols": ["ssh"]}])
    got = [r.describe() for r in segmentation.inbound_rules(topo, _by_host(topo, "web"))]
    assert got == ["allow tcp/8080 from kali (10.9.0.5)", "allow tcp/22 from kali (10.9.0.5)"]


def test_attackers_and_docker_labs_are_not_filtered():
    topo = _topo()
    assert not segmentation.applies_to(topo, _by_host(topo, "kali"))
    assert segmentation.applies_to(topo, _by_host(topo, "db"))
    assert not segmentation.applies_to(_topo(enforce_edges=False), _by_host(topo, "db"))
    docker = _topo(provider="docker")
    assert not segmentation.applies_to(docker, _by_host(docker, "db"))


def test_linux_script_drops_lab_traffic_but_keeps_host_and_management():
    topo = _topo()
    script = segmentation.linux_script(topo, _by_host(topo, "db"))
    assert "-s 10.9.0.1/32 -j RETURN" in script  # this computer on the host-only network
    assert "-s 10.9.0.5/32 -p tcp --dport 22 -j DROP" in script
    assert "-s 10.9.0.10/32 -p tcp --dport 3306 -j RETURN" in script
    assert script.index("--dport 22 -j DROP") < script.index("--dport 3306 -j RETURN")
    assert script.rstrip().splitlines()[-1].startswith("echo")
    # Only traffic from the lab network is dropped (the NAT management network is untouched).
    assert "-s 10.9.0.0/24 -j DROP" in script
    assert "-j DROP\n" not in script.replace("-s 10.9.0.0/24 -j DROP", "")  # no blanket drop
    if shutil.which("sh"):
        run_sh(["sh", "-n"], script, check=True)


def test_host_address_skipped_when_a_node_uses_it():
    topo = _topo(network_cidr="10.9.0.0/24")
    assert segmentation.host_address(topo) == "10.9.0.1"
    data = topo.model_dump(mode="json")
    data["nodes"][1]["config"]["ip"] = "10.9.0.1"
    assert segmentation.host_address(LabConfig.model_validate(data)) is None


def test_windows_script_blocks_unknown_peers_and_keeps_outside_traffic():
    topo = _topo()
    script = segmentation.windows_script(topo, _by_host(topo, "ws01"))
    assert "Set-NetFirewallProfile" in script and "-Enabled True" in script
    block = next(line for line in script.splitlines() if "without an edge" in line)
    # Trusted peers (kali, web), the machine itself and this computer are not in the block list.
    for ip in ("10.9.0.5/32", "10.9.0.10/32", "10.9.0.30/32", "10.9.0.1/32"):
        assert ip not in block
    import ipaddress
    ranges = [ipaddress.ip_network(x) for x in block.split("@(")[1].split(")")[0].replace("'", "").split(", ")]
    assert any(ipaddress.ip_address("10.9.0.20") in r for r in ranges)  # db has no edge to ws01
    outside = next(line for line in script.splitlines() if "outside the lab" in line)
    assert "'0.0.0.0/5'" in outside and "10.9.0.0/24" not in outside
    assert "-Protocol TCP -LocalPort 3389" in script


def test_windows_deny_edge_is_a_narrow_block():
    topo = _topo(edges=[{"id": "x", "source": "a", "target": "ws", "protocol": "rdp"},
                        {"id": "y", "source": "a", "target": "ws", "protocol": "smb", "rule": "deny"}])
    script = segmentation.windows_script(topo, _by_host(topo, "ws01"))
    assert "-Action Block -Profile Any -RemoteAddress '10.9.0.5' -Protocol TCP -LocalPort 445" in script
    assert "-Action Allow -Profile Any -RemoteAddress '10.9.0.5' -Protocol TCP -LocalPort 3389" in script


def test_generated_bundle_includes_rules_and_readme_section():
    topo = _topo()
    with zipfile.ZipFile(io.BytesIO(generate_zip(topo))) as zf:
        names = zf.namelist()
        db = zf.read(next(n for n in names if n.endswith("provision_db.sh"))).decode()
        kali = zf.read(next(n for n in names if n.endswith("provision_kali.sh"))).decode()
        ws = zf.read(next(n for n in names if n.endswith("provision_ws01.ps1"))).decode()
        readme = zf.read(next(n for n in names if n.endswith("README.md"))).decode()
    assert "labforge-firewall.sh" in db
    assert "LABFORGE-IN" not in kali
    assert "LabForge segmentation" in ws
    assert "## Segmentation" in readme and "**db**" in readme and "**kali**" not in readme


def test_bundle_unchanged_when_not_enforced():
    with zipfile.ZipFile(io.BytesIO(generate_zip(_topo(enforce_edges=False)))) as zf:
        text = "".join(zf.read(n).decode(errors="ignore") for n in zf.namelist())
    assert "LABFORGE-IN" not in text and "## Segmentation" not in text


@pytest.mark.parametrize("provider", ["virtualbox", "docker"])
def test_validator_warnings(provider):
    edges = [{"id": "e1", "source": "a", "target": "w", "protocol": "http"},
             {"id": "e2", "source": "ws", "target": "dc", "protocol": "kerberos"}]
    nodes = [_node("a", "attacker", "kali", "10.9.0.5", "kali_rolling"),
             _node("w", "server", "web", "10.9.0.10"),
             _node("d", "database", "db", "10.9.0.20"),
             _node("ws", "workstation", "ws01", "10.9.0.30", "windows_10"),
             _node("dc", "domain_controller", "dc01", "10.9.0.40", "windows_server_2019")]
    topo = _topo(provider=provider, nodes=nodes, edges=edges)
    issues = [i for i in validate_topology(topo).issues if i.field == "enforce_edges"]
    text = " ".join(i.message for i in issues)
    if provider == "docker":
        assert len(issues) == 1 and "only enforced on VM labs" in text
        return
    assert "db: no edge leads to it" in text
    assert "dc01: domain members need many ports" in text
    assert "kali" not in text
    assert all(i.severity == "warning" for i in issues)


def test_rules_view_lists_machines_edges_and_attacker_open():
    view = segmentation.rules_view(_topo())
    machines = {m["hostname"]: m for m in view["machines"]}
    assert machines["kali"]["state"] == "open"
    assert machines["web"]["state"] == "enforced"
    assert machines["web"]["accepts"] == [
        {"what": "tcp/80", "from": ["kali"]}, {"what": "tcp/443", "from": ["ws01"]}]
    assert machines["db"]["blocks"] == [{"what": "tcp/22", "from": ["kali"]}]
    assert machines["kali"]["accepts"] == []
    assert view["edges"]["e2"] == "db accepts tcp/3306 from web"
    assert view["edges"]["e3"] == "db blocks tcp/22 from kali"


def test_rules_view_flags_machines_with_nothing_allowed_and_off_states():
    view = segmentation.rules_view(_topo())
    assert {m["hostname"]: m["nothing_allowed"] for m in view["machines"]}["ws01"] is False
    lonely = _topo(edges=[])
    assert all(m["nothing_allowed"] for m in segmentation.rules_view(lonely)["machines"] if m["state"] == "enforced")
    assert {m["state"] for m in segmentation.rules_view(_topo(enforce_edges=False))["machines"]} == {"off"}
    assert {m["state"] for m in segmentation.rules_view(_topo(provider="docker"))["machines"]} == {"off"}


def test_rules_endpoint_returns_the_view():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from labforge_core.api.routers import topologies

    app = FastAPI()
    app.include_router(topologies.router, prefix="/api/v1")
    res = TestClient(app).post("/api/v1/topologies/rules", json=_topo().model_dump(mode="json"))
    assert res.status_code == 200
    assert res.json()["edges"]["e1"] == "web accepts tcp/80 from kali"


def test_windows_opens_only_the_allowed_port_to_a_peer():
    # Windows brings rules that open other ports to everyone, so these need blocking by name.
    topo = _topo(edges=[{"id": "x", "source": "a", "target": "ws", "protocol": "smb"},
                        {"id": "y", "source": "w", "target": "ws", "protocol": "custom"}])
    rest = [line for line in segmentation.windows_script(topo, _by_host(topo, "ws01")).splitlines()
            if "nothing else from" in line]
    assert len(rest) == 3 and all("-RemoteAddress '10.9.0.5'" in line for line in rest)
    assert "-Protocol TCP -LocalPort @('0-444', '446-65535')" in rest[0]
    assert "-Protocol UDP -LocalPort @('0-65535')" in rest[1]
    assert "-Protocol ICMPv4" in rest[2]

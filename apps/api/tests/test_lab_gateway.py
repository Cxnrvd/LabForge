"""Bring your own machine: the gateway container, its key, its connection info and what breaks it."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from labforge_schema import LabConfig
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from labforge_core.api.routers import host as host_router
from labforge_core.api.routers import labs as labs_router
from labforge_core.models import Lab, get_session
from labforge_core.services import (
    build_runner,
    compose_generator,
    lab_gateway,
    segmentation,
    vmnet_profile,
)
from labforge_core.services.build_runner import BuildPrereqError
from labforge_core.services.generator import generate_artifacts
from labforge_core.services.lab_gateway import GatewayError, GatewayOptions
from labforge_core.services.template_loader import get_template, list_templates

_, PUB = lab_gateway.generate_keypair()


def _opts(**kw) -> GatewayOptions:
    return GatewayOptions(enabled=True, public_key=PUB, **kw)


# ------------------------------------------------------------------ keys


def test_generated_keypair_is_a_valid_openssh_pair():
    private, public = lab_gateway.generate_keypair()
    assert private.startswith("-----BEGIN OPENSSH PRIVATE KEY-----") and private.endswith("\n")
    assert "\r" not in private
    assert lab_gateway.clean_public_key(public).startswith("ssh-ed25519 ")


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "hello world",
        f'command="touch /tmp/x" {PUB}',  # an option in front would run a command on login
        'from="*" ' + PUB,
        PUB + "\n" + PUB,  # two keys
        "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----",
        "ssh-ed25519",
        "ssh-ed25519 not-base64-at-all",
    ],
)
def test_bad_public_keys_are_refused_with_a_reason(bad):
    with pytest.raises(GatewayError):
        lab_gateway.clean_public_key(bad)


def test_a_pasted_key_loses_its_comment_and_trailing_options_cannot_sneak_in():
    cleaned = lab_gateway.clean_public_key(PUB + " kali@my-vm")
    assert cleaned == " ".join(PUB.split()[:2])
    assert "\n" not in cleaned


# ------------------------------------------------------------------ options and addresses


@pytest.mark.parametrize("bind", ["loopback", "all", "192.168.150.1", " 10.0.0.5 "])
def test_bind_values_accepted(bind):
    assert GatewayOptions(enabled=True, bind=bind).bind in ("loopback", "all", "192.168.150.1", "10.0.0.5")


@pytest.mark.parametrize("bind", ["", "0.0.0.0", "999.1.1.1", "localhost", "169.254.1.1", "224.0.0.1", "192.168.1.0/24"])
def test_bind_values_refused(bind):
    with pytest.raises(ValueError):
        GatewayOptions(enabled=True, bind=bind)


def test_an_address_that_is_not_on_this_computer_is_refused_with_advice(monkeypatch):
    monkeypatch.setattr(lab_gateway, "host_addresses", lambda: [{"ip": "10.0.0.5", "interface": "eth0", "kind": "lan", "label": "x"}])
    lab_gateway.check_bind("10.0.0.5")
    lab_gateway.check_bind("loopback")
    with pytest.raises(GatewayError, match="not an address of this computer"):
        lab_gateway.check_bind("192.168.150.1")


def test_adapters_are_labelled_and_vmware_comes_first(monkeypatch):
    import socket
    from collections import namedtuple

    A = namedtuple("A", "family address")
    monkeypatch.setattr("psutil.net_if_addrs", lambda: {
        "Ethernet": [A(socket.AF_INET, "192.168.1.20")],
        "vEthernet (WSL)": [A(socket.AF_INET, "172.20.0.1")],
        "VMware Network Adapter VMnet8": [A(socket.AF_INET, "192.168.150.1"), A(socket.AF_INET6, "fe80::1")],
        "lo": [A(socket.AF_INET, "127.0.0.1")],
        "Wi-Fi": [A(socket.AF_INET, "169.254.9.9")],
    })
    rows = lab_gateway.host_addresses()
    assert [r["kind"] for r in rows] == ["vmware", "lan", "docker"]
    assert rows[0]["ip"] == "192.168.150.1"


# ------------------------------------------------------------------ compose


def test_the_gateway_is_one_published_ssh_port_on_the_lab_network(two_node_topology):
    art = compose_generator.render(two_node_topology, own_machine=_opts(bind="192.168.150.1"))
    doc = yaml.safe_load(art.compose_yaml)
    svc = doc["services"]["labgw"]
    assert svc["ports"] == ["192.168.150.1:2222:22"]
    taken = {s["networks"]["labforge"]["ipv4_address"] for n, s in doc["services"].items() if n != "labgw"}
    assert svc["networks"]["labforge"]["ipv4_address"] not in taken | {"192.168.56.20", "192.168.56.10", "192.168.56.1"}
    assert art.extra_files["build/labgw/authorized_keys"].decode().strip() == PUB
    sshd = art.extra_files["build/labgw/sshd_config"].decode()
    assert "PasswordAuthentication no" in sshd and "AllowUsers labgw" in sshd
    info = json.loads(art.extra_files[lab_gateway.INFO_FILE])
    assert info["port"] == 2222 and info["subnet"] == "192.168.56.0/24" and info["bind"] == "192.168.150.1"


def test_default_bind_is_this_computer_only(two_node_topology):
    doc = yaml.safe_load(compose_generator.render(two_node_topology, own_machine=_opts()).compose_yaml)
    assert doc["services"]["labgw"]["ports"] == ["127.0.0.1:2222:22"]


def test_all_adapters_warns_loudly(two_node_topology):
    art = compose_generator.render(two_node_topology, own_machine=_opts(bind="all"))
    assert any("every network adapter" in w for w in art.warnings)


def test_off_by_default_and_when_disabled(two_node_topology):
    for opts in (None, GatewayOptions(enabled=False, public_key=PUB)):
        art = compose_generator.render(two_node_topology, own_machine=opts)
        assert "labgw" not in yaml.safe_load(art.compose_yaml)["services"]
        assert lab_gateway.INFO_FILE not in art.extra_files


def test_a_busy_port_moves_to_the_next_free_one_and_none_free_is_a_clear_error(two_node_topology):
    art = compose_generator.render(two_node_topology, own_machine=_opts(), port_free=lambda p: p != 2222)
    assert json.loads(art.extra_files[lab_gateway.INFO_FILE])["port"] == 2223
    with pytest.raises(GatewayError, match="No free port"):
        compose_generator.render(two_node_topology, own_machine=_opts(), port_free=lambda p: False)


def test_the_gateway_does_not_take_the_lab_dns_address():
    topo = LabConfig.model_validate({
        "name": "dns-lab", "network_cidr": "10.50.0.0/24", "provider": "docker", "edges": [],
        "dns": {"zones": [{"id": "z1", "domain": "corp.test"}], "records": []},
        "nodes": [{"id": "a", "type": "server", "label": "a", "position": {"x": 0, "y": 0},
                   "config": {"os": "ubuntu_2204", "ip": "10.50.0.10", "hostname": "a",
                              "credentials": {"username": "u", "password": "LabPass123!"}, "packs": [], "cves": []}}],
    })
    doc = yaml.safe_load(compose_generator.render(topo, own_machine=_opts()).compose_yaml)
    ips = [s["networks"]["labforge"]["ipv4_address"] for s in doc["services"].values() if "networks" in s and isinstance(s["networks"], dict)]
    assert len(ips) == len(set(ips)) and "labdns" in doc["services"] and "labgw" in doc["services"]


def test_a_full_network_leaves_the_gateway_out_with_an_error_not_a_bad_compose_file():
    nodes = [{"id": f"n{i}", "type": "server", "label": f"h{i}", "position": {"x": 0, "y": 0},
              "config": {"os": "ubuntu_2204", "ip": f"10.60.0.{i + 2}", "hostname": f"h{i}",
                         "credentials": {"username": "u", "password": "LabPass123!"}, "packs": [], "cves": []}} for i in range(2)]
    topo = LabConfig.model_validate({"name": "tiny", "network_cidr": "10.60.0.0/30", "provider": "docker", "edges": [], "nodes": nodes})
    with pytest.raises(GatewayError, match="no free address"):
        compose_generator.render(topo, own_machine=_opts())


def test_an_internal_only_lab_cannot_have_a_gateway_and_says_so(two_node_topology, monkeypatch):
    # An analysis role makes the network internal-only. Fake that, since it is decided deep in render.
    topo = two_node_topology.model_copy(deep=True)
    topo.nodes[0].config.roles = ["malware-analysis"]
    art = compose_generator.render(topo, own_machine=_opts())
    assert art.isolated
    assert "labgw" not in yaml.safe_load(art.compose_yaml)["services"]
    assert any("internal-only" in w and "gateway" in w for w in art.warnings)


def test_publish_none_still_publishes_the_gateway_port_but_says_so(two_node_topology):
    art = compose_generator.render(two_node_topology, publish="none", own_machine=_opts())
    assert "labgw" in yaml.safe_load(art.compose_yaml)["services"]
    assert any("not published, but the gateway port is" in w for w in art.warnings)


# ------------------------------------------------------------------ build runner


def test_a_vm_lab_needs_no_key_and_no_address():
    own = build_runner._prepare_own_machine(GatewayOptions(enabled=True, bind="10.1.1.1"), use_docker=False)
    assert own is not None and own.public_key is None


def test_bad_key_or_address_is_caught_before_a_lab_exists(monkeypatch):
    monkeypatch.setattr(lab_gateway, "host_addresses", lambda: [])
    with pytest.raises(BuildPrereqError) as e:
        build_runner._prepare_own_machine(GatewayOptions(enabled=True, bind="10.1.1.1"), use_docker=True)
    assert e.value.code == "gateway_invalid"
    with pytest.raises(BuildPrereqError) as e2:
        build_runner._prepare_own_machine(GatewayOptions(enabled=True, public_key="nonsense"), use_docker=True)
    assert e2.value.code == "gateway_invalid"
    assert build_runner._prepare_own_machine(GatewayOptions(enabled=False, bind="10.9.9.9"), use_docker=True) is None


def test_the_bundle_writes_a_generated_key_with_unix_line_ends(two_node_topology, tmp_path):
    ws = tmp_path / "ws"
    build_runner._write_docker_bundle(
        two_node_topology, ws, project="lf1-two", publish="loopback", own_machine=GatewayOptions(enabled=True)
    )
    key = lab_gateway.key_path(ws)
    raw = key.read_bytes()
    assert raw.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----") and b"\r" not in raw
    if os.name != "nt":
        assert stat.S_IMODE(key.stat().st_mode) == 0o600
    info = json.loads((ws / lab_gateway.INFO_FILE).read_text())
    assert info["key_generated"] is True
    # The public half the container trusts is the half of this very key.
    pub = (ws / "build/labgw/authorized_keys").read_text().strip()
    assert pub.startswith("ssh-ed25519 ")


def test_a_pasted_key_means_no_private_key_is_stored(two_node_topology, tmp_path):
    ws = tmp_path / "ws"
    build_runner._write_docker_bundle(two_node_topology, ws, project="lf1-two", publish="loopback", own_machine=_opts())
    assert not lab_gateway.key_path(ws).exists()
    assert json.loads((ws / lab_gateway.INFO_FILE).read_text())["key_generated"] is False


# ------------------------------------------------------------------ connection info and routes


def _workspace(tmp_path, *, generated=True, bind="192.168.150.1"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / lab_gateway.INFO_FILE).write_text(json.dumps({
        "user": "labgw", "bind": bind, "bind_ip": bind, "port": 2222, "gateway_ip": "10.77.0.250",
        "subnet": "10.77.0.0/24", "key_generated": generated}))
    (tmp_path / "hosts").write_text("10.77.0.10\tweb\n10.77.0.5\tkali\n")
    if generated:
        lab_gateway.key_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
        lab_gateway.key_path(tmp_path).write_bytes(b"KEY\n")
    return tmp_path


def test_connect_info_gives_runnable_commands_and_honest_limits(tmp_path):
    info = lab_gateway.connect_info(_workspace(tmp_path))
    assert info is not None
    assert info["commands"]["sshuttle"].startswith("sshuttle -r labgw@192.168.150.1:2222")
    assert info["commands"]["sshuttle"].endswith("10.77.0.0/24")
    assert "-p 2222" in info["commands"]["test"] and "~/labforge_gateway_key" in info["commands"]["test"]
    assert info["hosts"] == ["10.77.0.10\tweb", "10.77.0.5\tkali"]
    assert info["reachable"] is False and info["from_a_vm"] is True and info["has_key"] is True
    assert any("nmap -sT -Pn" in x for x in info["limits"])


def test_connect_info_with_a_pasted_key_points_at_the_users_own_key(tmp_path):
    info = lab_gateway.connect_info(_workspace(tmp_path, generated=False))
    assert info is not None and info["has_key"] is False
    assert "<path to your private key>" in info["commands"]["test"] and info["commands"]["key"] is None


def test_this_computer_only_is_flagged_as_not_reachable_from_a_vm(tmp_path):
    info = lab_gateway.connect_info(_workspace(tmp_path, bind="loopback"))
    assert info is not None and info["from_a_vm"] is False and info["address"] == "127.0.0.1"


def test_a_lab_without_a_gateway_has_no_info(tmp_path):
    assert lab_gateway.connect_info(tmp_path) is None


@pytest.fixture
def client(tmp_path):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    with_gw = _workspace(tmp_path / "gw")
    (tmp_path / "plain").mkdir()
    session.add(Lab(id=1, topology_slug="a", name="A", provider="docker", workspace_path=str(with_gw)))
    session.add(Lab(id=2, topology_slug="b", name="B", provider="docker", workspace_path=str(tmp_path / "plain")))
    session.commit()
    app = FastAPI()
    app.include_router(labs_router.router, prefix="/api/v1")
    app.include_router(host_router.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: session
    return TestClient(app)


def test_routes_info_key_and_missing(client):
    assert client.get("/api/v1/labs/1/gateway").json()["port"] == 2222
    r = client.get("/api/v1/labs/1/gateway/key")
    assert r.status_code == 200 and r.text == "KEY\n" and "attachment" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/api/v1/labs/2/gateway").json()["detail"]["code"] == "no_gateway"
    assert client.get("/api/v1/labs/2/gateway/key").status_code == 404
    assert client.get("/api/v1/labs/99/gateway").status_code == 404
    assert "addresses" in client.get("/api/v1/host/addresses").json()


def test_a_network_that_overlaps_the_lab_subnet_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(lab_gateway, "host_addresses", lambda: [
        {"ip": "10.77.0.1", "interface": "vmnet8", "kind": "vmware", "label": "VMware network"},
        {"ip": "192.168.1.5", "interface": "en0", "kind": "lan", "label": "Your network"}])
    info = lab_gateway.connect_info(_workspace(tmp_path))
    assert info is not None and info["clashes"] == ["10.77.0.1 (VMware network)"]


# ------------------------------------------------------------------ labs with a firewall or routers


def _render_template(name: str):
    artifacts = compose_generator.render(lab_gateway.replace_attacker(get_template(name)), own_machine=_opts())
    return artifacts, yaml.safe_load(artifacts.compose_yaml)["services"]


def test_behind_a_zone_firewall_your_machine_stands_where_the_attacker_stands():
    artifacts, services = _render_template("wind-farm-lab")
    gateway = services[lab_gateway.SERVICE]
    assert "kali" not in services and "kali" not in artifacts.fallback_notes
    assert gateway["networks"] == {"zone-10-86-0-0": {"ipv4_address": "10.86.0.100"}}
    assert gateway["environment"] == {"LABFORGE_ROUTE": "10.86.0.0/16 via 10.86.0.1", "LABFORGE_GATEWAY": "10.86.0.1"}
    before = yaml.safe_load(compose_generator.render(get_template("wind-farm-lab")).compose_yaml)["services"]
    assert services["fw-grid"]["environment"] == before["fw-grid"]["environment"]  # not one rule more or less
    assert json.loads(artifacts.extra_files[lab_gateway.INFO_FILE])["gateway_ip"] == "10.86.0.100"
    assert "windfarm-zones-closed" in artifacts.verify_scripts[lab_gateway.SERVICE]


def test_without_your_machine_the_firewall_rules_do_not_change():
    services = yaml.safe_load(compose_generator.render(get_template("wind-farm-lab")).compose_yaml)["services"]
    assert lab_gateway.SERVICE not in services
    assert len(services["fw-grid"]["environment"]["LABFORGE_FIREWALL_ALLOW"].split()) == 6


def test_with_wan_routers_the_gateway_knows_the_way_to_the_other_branches():
    _, services = _render_template("wan-sim")
    assert services[lab_gateway.SERVICE]["environment"]["LABFORGE_ROUTE"] == "10.120.0.0/16 via 10.120.1.1"


def test_the_lab_can_connect_back(tmp_path):
    info = lab_gateway.connect_info(_workspace(tmp_path))
    assert "-R 0.0.0.0:4444:127.0.0.1:4444" in info["commands"]["receive"]
    assert "GatewayPorts clientspecified" in lab_gateway._SSHD_CONFIG


# ------------------------------------------------------------------ VM labs


def _vm_workspace(path, name: str):
    path.mkdir(exist_ok=True)
    (path / "topology.json").write_text(get_template(name).model_dump_json())
    return path


def test_every_vm_lab_offers_a_free_address(tmp_path):
    for topology in (t for t in list_templates() if t.provider.value != "docker"):
        info = lab_gateway.vm_connect_info(_vm_workspace(tmp_path / topology.id, topology.id))
        assert info is not None and info["hosts"], topology.id
        taken = {str(n.config.ip) for n in topology.nodes}
        assert topology.enforce_edges or info["address"] not in taken, topology.id


def test_a_vm_lab_names_the_vmware_network_and_follows_a_remap(tmp_path):
    ws = _vm_workspace(tmp_path / "t", "toddycat-lab")
    text = (ws / "topology.json").read_text().replace("10.84.60.", "192.168.95.")
    (ws / "topology.json").write_text(text)
    vmnet_profile.write_plan_file(vmnet_profile.RemapPlan(mappings=(
        vmnet_profile.NetworkMap("10.84.60.0/24", "192.168.95.0/24", "vmnet1", "host-only"),)), ws)
    info = lab_gateway.vm_connect_info(ws)
    assert info["network"] == "VMnet1" and info["address"] == "192.168.95.127"
    assert "192.168.95.127/24" in info["commands"]["join"]
    assert "-ServerAddresses 192.168.95.10;" in info["commands"]["windows_domain"]
    assert "192.168.95.10\tDC01.labforge.local DC01" in info["hosts"]


def test_the_vmware_network_is_found_from_this_computers_adapters(tmp_path, monkeypatch):
    monkeypatch.setattr(lab_gateway, "host_addresses", lambda: [
        {"ip": "10.84.60.1", "interface": "VMware Network Adapter VMnet3", "kind": "vmware", "label": "x"}])
    assert lab_gateway.vm_connect_info(_vm_workspace(tmp_path / "t", "toddycat-lab"))["network"] == "VMnet3"
    monkeypatch.setattr(lab_gateway, "host_addresses", lambda: [])
    assert lab_gateway.vm_connect_info(tmp_path / "t")["network"] is None


def test_where_edges_are_rules_your_machine_takes_the_attackers_place(tmp_path):
    info = lab_gateway.vm_connect_info(_vm_workspace(tmp_path / "r", "red-team-range"))
    assert info["address"] == "10.84.30.100" and "Shut kali down first" in info["notes"][0]


def test_a_vm_lab_without_a_readable_plan_has_no_panel(tmp_path):
    assert lab_gateway.vm_connect_info(tmp_path) is None
    (tmp_path / "topology.json").write_text("{broken")
    assert lab_gateway.vm_connect_info(tmp_path) is None


# ------------------------------------------------------------------ the lab's own attacker is left out


def test_every_lab_with_an_attacker_is_built_without_it():
    for topology in list_templates():
        attackers = [n for n in topology.nodes if n.type.value == "attacker"]
        out = lab_gateway.replace_attacker(topology)
        if not attackers:
            assert out == topology, topology.id
            continue
        name = attackers[0].config.hostname
        if topology.provider.value == "docker":
            services = yaml.safe_load(compose_generator.render(out, own_machine=_opts()).compose_yaml)["services"]
            assert name not in services, topology.id
            attached = next(iter(services[lab_gateway.SERVICE]["networks"].values()))
            assert attached["ipv4_address"] == attackers[0].config.ip, topology.id
            assert name not in str([s.get("depends_on") for s in services.values()]), topology.id
        else:
            lines = generate_artifacts(out).vagrantfile.splitlines()
            assert not [x for x in lines if f'"{name}"' in x and not x.startswith("#")], topology.id
            assert f'"{name}"' in generate_artifacts(topology).vagrantfile, topology.id


def test_the_wifi_lab_takes_your_own_kali(tmp_path):
    out = lab_gateway.replace_attacker(get_template("wifi-lab"))
    vagrantfile = generate_artifacts(out).vagrantfile
    assert "0x0e8d" not in vagrantfile  # its adapter is free for your machine
    assert "0x0bda" in vagrantfile and "0x007a" in vagrantfile  # the access points keep theirs
    (tmp_path / "topology.json").write_text(out.model_dump_json())
    lab_gateway.write_vm_checks(out, tmp_path)
    info = lab_gateway.vm_connect_info(tmp_path)
    assert info["wifi"] and info["address"] == "10.71.0.10" and info["has_checks"]
    for tool in ("aircrack-ng", "hcxdumptool", "hcxtools", "mdk4", "eaphammer", "hostapd-wpe"):
        assert tool in info["commands"]["wifi_tools"]


def test_the_vm_firewall_rules_still_know_the_attackers_address():
    topology = get_template("red-team-range")
    fw = next(n for n in topology.nodes if n.config.hostname == "fw01")
    out = lab_gateway.replace_attacker(topology)
    assert segmentation.inbound_rules(out, fw) == segmentation.inbound_rules(topology, fw)
    assert any(r.peer_ip == "10.84.30.100" for r in segmentation.inbound_rules(out, fw))


def test_the_panel_of_a_vm_lab_without_its_attacker(tmp_path):
    out = lab_gateway.replace_attacker(get_template("fake-captcha-lab"))
    (tmp_path / "topology.json").write_text(out.model_dump_json())
    lab_gateway.write_vm_checks(out, tmp_path)
    info = lab_gateway.vm_connect_info(tmp_path)
    assert info["replaced"] == "kali" and info["address"] == "10.84.30.66" and info["has_checks"]
    assert not any("kali" in h for h in info["hosts"])
    assert any("news-reader.example" in n for n in info["notes"])


def test_the_checks_script_runs_and_counts(tmp_path):
    topology = get_template("toddycat-lab")
    kali = next(n for n in topology.nodes if n.config.hostname == "kali")
    out = lab_gateway.replace_attacker(topology)
    lab_gateway.write_vm_checks(out, tmp_path)
    script = tmp_path / lab_gateway.CHECKS_FILE
    assert b"\r" not in script.read_bytes()
    # A stand-in for the real tool, so that the first checks pass and the others do not.
    tool = tmp_path / "bin" / "nxc"
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\necho '[+] labforge.local\\\\alice'\n")
    tool.chmod(0o755)
    if os.name == "nt":
        pytest.skip("needs bash")
    done = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=120, check=False,
                          env={**os.environ, "PATH": f"{tool.parent}:{os.environ['PATH']}"})
    assert "[ok]   The domain accepts alice" in done.stdout, done.stdout + done.stderr
    assert "1 of 8 checks passed" in done.stdout and done.returncode == 1
    assert len(kali.config.packs) == 1


def test_the_checks_script_names_a_missing_program(tmp_path):
    lab_gateway.write_vm_checks(lab_gateway.replace_attacker(get_template("pam-backdoor-lab")), tmp_path)
    if os.name == "nt":
        pytest.skip("needs bash")
    empty = tmp_path / "bin"
    empty.mkdir()
    done = subprocess.run([shutil.which("bash") or "bash", str(tmp_path / lab_gateway.CHECKS_FILE)], capture_output=True,
                          text=True, timeout=30, check=False, env={"PATH": str(empty)})
    assert "sudo apt install -y sshpass\n" in done.stdout and done.returncode == 2
    assert "checks passed" not in done.stdout


def test_the_checks_do_not_need_one_kind_of_netcat(tmp_path):
    """Kali's own nc does not know -N, so a check that runs on your machine must not use it."""
    lab_gateway.write_vm_checks(lab_gateway.replace_attacker(get_template("bank-heist-lab")), tmp_path)
    script = (tmp_path / lab_gateway.CHECKS_FILE).read_text()
    assert "nc -N" not in script and "/dev/tcp/atm-switch/8583" in script


def test_the_names_command_replaces_the_names_of_an_earlier_lab(tmp_path):
    command = lab_gateway._names_command(["10.0.0.10\tDC01.labforge.local DC01"])
    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1 localhost\n10.9.9.9 old # labforge\n")
    if os.name == "nt":
        pytest.skip("needs bash")
    subprocess.run(["bash", "-c", command.replace("sudo ", "").replace("/etc/hosts", str(hosts))], check=True, capture_output=True)
    assert hosts.read_text() == "127.0.0.1 localhost\n10.0.0.10 DC01.labforge.local DC01 # labforge\n"


def test_the_checks_can_be_downloaded(client, tmp_path):
    assert client.get("/api/v1/labs/2/gateway/checks").json()["detail"]["code"] == "no_checks"
    lab_gateway.write_vm_checks(lab_gateway.replace_attacker(get_template("toddycat-lab")), tmp_path / "plain")
    assert client.get("/api/v1/labs/2/gateway/checks").text.startswith("#!/bin/bash")

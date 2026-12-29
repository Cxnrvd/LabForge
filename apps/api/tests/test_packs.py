"""Vulnerability Packs: loading, params, rendering, generators, validation, CVE resolution."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from labforge_schema import LabConfig

from labforge_core.api.routers import packs as packs_router
from labforge_core.packs import PackError, get_registry
from labforge_core.packs import artifacts as pack_artifacts
from labforge_core.packs import render as pack_render
from labforge_core.packs.params import resolve_params
from labforge_core.packs.registry import PackRegistry
from labforge_core.packs.render import (
    check_levels,
    check_names,
    docker_service,
    install_block,
    parse_verify_output,
    plan_node,
    verify_script,
)
from labforge_core.packs.resolve import CpeRange, cpe_ranges, suggest, version_key
from labforge_core.packs.selftest import artifacts_needed, check_all
from labforge_core.services.compose_generator import build_bundle
from labforge_core.services.generator import generate_artifacts, generate_zip
from labforge_core.services.validator import validate_topology
from tests.shell_helpers import needs_posix, run_sh


def _topology(provider: str = "docker", *, packs=None, cves=None, os: str = "ubuntu_2204",
              extra_nodes=None, edges=None, roles=None) -> LabConfig:
    nodes = [{
        "id": "t1", "type": "target", "label": "target", "position": {"x": 0, "y": 0},
        "config": {
            "os": os, "ip": "10.77.0.10", "hostname": "target",
            "credentials": {"username": "labuser", "password": "LabPass123!"},
            "packs": packs or [], "cves": cves or [], "roles": roles or [],
        },
    }]
    nodes += extra_nodes or []
    return LabConfig.model_validate({
        "name": "pack test", "network_cidr": "10.77.0.0/24", "provider": provider,
        "nodes": nodes, "edges": edges or [],
    })


def _attacker(node_id: str = "a1", ip: str = "10.77.0.5") -> dict:
    return {
        "id": node_id, "type": "attacker", "label": "kali", "position": {"x": 0, "y": 0},
        "config": {"os": "kali_rolling", "ip": ip, "hostname": "kali",
                   "credentials": {"username": "kali", "password": "kali"}},
    }


# ------------------------------------------------------------------ library health


def test_every_bundled_pack_loads_and_renders_cleanly():
    assert get_registry().errors == {}
    assert check_all() == []


def test_every_artifact_a_pack_uses_is_pinned_with_https_and_sha256():
    lock = pack_artifacts.load_lock()
    needed = artifacts_needed()
    assert needed, "packs should pin at least one artifact"
    assert needed <= set(lock), f"not in artifacts.lock.json: {sorted(needed - set(lock))}"
    for art in lock.values():
        assert art.url.startswith("https://")
        assert len(art.sha256) == 64


def test_every_real_pack_has_post_build_checks():
    for pack in get_registry().all():
        windows_only = pack.spec.platforms.docker is None and pack.spec.platforms.linux is None
        if pack.spec.fidelity in ("real", "equivalent") and not windows_only:
            assert pack.spec.verify, pack.id


def test_the_cves_the_templates_ship_resolve_to_real_packs():
    reg = get_registry()
    for cve in ("CVE-2021-44228", "CVE-2017-5638", "CVE-2014-0160", "CVE-2014-6271", "CVE-2022-22965"):
        packs = reg.for_cve(cve)
        assert packs and packs[0].spec.fidelity == "real", cve


# ------------------------------------------------------------------ params


def test_cve_pack_pins_its_vulnerable_version_and_refuses_an_override():
    pack = get_registry().get("cve-2020-25213")
    values = resolve_params(pack, {})
    assert values["core_version"] == "5.5.1"
    assert values["plugins"] == [{"slug": "wp-file-manager", "version": "6.0"}]
    with pytest.raises(PackError, match="fixed"):
        resolve_params(pack, {"core_version": "5.8.1"})


def test_params_are_validated_against_the_spec():
    pack = get_registry().get("wordpress")
    with pytest.raises(PackError, match="unknown params"):
        resolve_params(pack, {"nope": 1})
    with pytest.raises(PackError, match="not one this pack can install"):
        resolve_params(pack, {"core_version": "4.0"})
    with pytest.raises(PackError, match="only letters"):
        resolve_params(pack, {"site_title": "x; rm -rf /"})
    with pytest.raises(PackError, match="missing"):
        resolve_params(pack, {"plugins": [{"slug": "a"}]})
    with pytest.raises(PackError, match="not a version"):
        resolve_params(pack, {"plugins": [{"slug": "a", "version": "$(id)"}]})


def test_secret_param_defaults_to_the_node_password():
    topo = _topology(packs=[{"id": "wordpress"}])
    values = resolve_params(get_registry().get("wordpress"), {}, topo.nodes[0])
    assert values["admin_pass"] == "LabPass123!"


def test_extends_merges_checks_and_keeps_the_base_files():
    pack = get_registry().get("cve-2020-25213")
    names = [c.name for c in pack.spec.verify]
    assert "login page answers" in names  # from wordpress
    assert "elFinder connector is reachable without login" in names  # its own
    assert pack.chain == ("cve-2020-25213", "wordpress")
    assert pack.file("docker/Dockerfile.j2").exists()


def test_pack_files_cannot_escape_the_pack_folder():
    pack = get_registry().get("wordpress")
    with pytest.raises(PackError, match="escapes"):
        pack.file("../cve-2020-25213/pack.yaml")


# ------------------------------------------------------------------ registry from disk


def _write_pack(root: Path, pack_id: str, spec: dict, files: dict[str, str] | None = None) -> None:
    folder = root / pack_id
    folder.mkdir(parents=True)
    (folder / "pack.yaml").write_text(yaml.safe_dump({"id": pack_id, **spec}))
    for rel, text in (files or {}).items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text)


def test_registry_reports_bad_packs_without_failing_the_rest(tmp_path):
    _write_pack(tmp_path, "good", {"kind": "misconfig", "title": "Good",
                                   "platforms": {"linux": {"script": "i.sh"}}}, {"i.sh": "true\n"})
    _write_pack(tmp_path, "bad", {"kind": "nonsense", "title": "Bad"})
    _write_pack(tmp_path, "loop-a", {"kind": "cve", "title": "A", "extends": {"pack": "loop-b"}})
    _write_pack(tmp_path, "loop-b", {"kind": "cve", "title": "B", "extends": {"pack": "loop-a"}})
    (tmp_path / "wrongname").mkdir()
    (tmp_path / "wrongname" / "pack.yaml").write_text("id: other\nkind: baseline\ntitle: x\n")
    reg = PackRegistry([tmp_path])
    assert set(reg.packs) == {"good"}
    assert {"bad", "loop-a", "loop-b", "other"} <= set(reg.errors)
    assert "cycle" in reg.errors["loop-a"] or "cycle" in reg.errors["loop-b"]


def test_pack_templates_run_sandboxed(tmp_path):
    _write_pack(tmp_path, "evil", {"kind": "misconfig", "title": "Evil",
                                   "platforms": {"linux": {"script": "i.sh.j2"}}},
                {"i.sh.j2": "{{ node.__class__.__mro__[1].__subclasses__() }}\n"})
    reg = PackRegistry([tmp_path])
    topo = _topology("virtualbox", packs=[{"id": "evil"}])
    plan = plan_node(topo.nodes[0], topo, reg)
    with pytest.raises(Exception, match=r"unsafe|not safely|access"):
        install_block(plan.uses[0], topo.nodes[0], topo, {}, {})


# ------------------------------------------------------------------ planning


def test_a_cve_resolves_to_the_pack_for_the_provider():
    docker = _topology("docker", cves=["CVE-2021-44228"])
    vm = _topology("virtualbox", cves=["CVE-2021-44228"])
    assert [u.pack.id for u in plan_node(docker.nodes[0], docker).uses] == ["cve-2021-44228"]
    assert [u.pack.id for u in plan_node(vm.nodes[0], vm).uses] == ["cve-2021-44228"]
    # Struts' own pack has no Docker platform, but the imported Vulhub one does, so Docker resolves it.
    struts = _topology("docker", cves=["CVE-2017-5638"])
    plan = plan_node(struts.nodes[0], struts)
    assert [u.pack.id for u in plan.uses] == ["vulhub-struts2-s2-045"] and plan.unresolved_cves == []
    # A CVE with no pack anywhere stays unresolved (stub + warning).
    unknown = _topology("docker", cves=["CVE-2099-12345"])
    plan = plan_node(unknown.nodes[0], unknown)
    assert plan.uses == [] and plan.unresolved_cves == ["CVE-2099-12345"]


def test_an_explicit_pack_that_does_not_fit_the_provider_is_an_error():
    topo = _topology("virtualbox", packs=[{"id": "wordpress"}])
    plan = plan_node(topo.nodes[0], topo)
    assert plan.errors and "does not support" in plan.errors[0]


def test_a_cve_already_covered_by_an_explicit_pack_is_not_installed_twice():
    topo = _topology("docker", packs=[{"id": "cve-2021-41773"}], cves=["CVE-2021-41773"])
    assert [u.pack.id for u in plan_node(topo.nodes[0], topo).uses] == ["cve-2021-41773"]


def test_a_role_that_provides_the_state_satisfies_the_pack():
    topo = _topology("docker", cves=["CVE-2021-44228"], roles=["log4shell-target"])
    (use,) = plan_node(topo.nodes[0], topo).uses
    assert use.satisfied_by_role == "log4shell-target"
    assert use.artifact_names == ()


def test_checks_still_run_when_a_role_provides_the_state():
    topo = _topology("docker", cves=["CVE-2021-44228"], roles=["log4shell-target"])
    (use,) = plan_node(topo.nodes[0], topo).uses
    script = verify_script(topo.nodes[0], topo, [use])
    names = check_names(topo.nodes[0], topo, use)
    assert script and names
    assert set(check_levels(topo.nodes[0], topo, use)) == set(names)


# ------------------------------------------------------------------ rendering


def test_rendering_is_deterministic():
    topo = _topology("docker", packs=[{"id": "cve-2020-25213"}])
    node = topo.nodes[0]
    (use,) = plan_node(node, topo).uses
    a, b = docker_service(use, node, topo), docker_service(use, node, topo)
    assert a == b
    vm = _topology("virtualbox", packs=[{"id": "cve-2022-22965"}])
    (vuse,) = plan_node(vm.nodes[0], vm).uses
    assert install_block(vuse, vm.nodes[0], vm, {}) == install_block(vuse, vm.nodes[0], vm, {})


def test_vm_install_block_downloads_through_the_checksummed_helper():
    topo = _topology("virtualbox", packs=[{"id": "cve-2022-22965"}])
    (use,) = plan_node(topo.nodes[0], topo).uses
    body = install_block(use, topo.nodes[0], topo, {})["body"]
    lock = pack_artifacts.load_lock()
    assert "lf_artifact()" in body
    assert lock["spring-beans-5.3.17.jar"].sha256 in body
    assert "class GreetingController" in body  # {% include %} pulled the app source in
    assert "wget" not in body.split("lf_artifact()")[1].split("}\n", 1)[1]


def test_docker_pack_build_context_has_the_fetch_helper_and_pinned_base():
    topo = _topology("docker", packs=[{"id": "cve-2021-41773"}])
    (use,) = plan_node(topo.nodes[0], topo).uses
    svc = docker_service(use, topo.nodes[0], topo)
    dockerfile = svc.files[f"build/{svc.build_dir}/Dockerfile"].decode()
    assert "FROM httpd:2.4.49@sha256:" in dockerfile
    assert "Require all granted" in dockerfile
    assert "cgid_module" in dockerfile
    assert f"build/{svc.build_dir}/.labforge/lf-fetch.sh" in svc.files


def test_verify_script_quotes_values_and_expands_list_params():
    topo = _topology("docker", packs=[{"id": "cve-2020-25213"}])
    (use,) = plan_node(topo.nodes[0], topo).uses
    script = verify_script(topo.nodes[0], topo, [use])
    assert script is not None
    assert "plugin wp-file-manager is 6.0" in script
    assert "lf_http http://127.0.0.1/wp-content/plugins/wp-file-manager/lib/php/connector.minimal.php" in script


def test_verify_output_parsing():
    out = (
        "noise\nLFVERIFY\tp\tport open\tok\tport 80 open\n"
        "LFVERIFY\tp\tversion\tfail\twrong\n"
        "LFVERIFY\tp\tcgi\tok\t412\t1\tHTTP 200\n"
        "LFVERIFY\tp\tapi\tfail\t3050\t3\t12 refused\n"
    )
    base = {"pack": "p"}
    assert parse_verify_output(out) == [
        {**base, "check": "port open", "status": "ok", "ms": None, "tries": None, "detail": "port 80 open"},
        {**base, "check": "version", "status": "fail", "ms": None, "tries": None, "detail": "wrong"},
        {**base, "check": "cgi", "status": "ok", "ms": 412, "tries": 1, "detail": "HTTP 200"},
        {**base, "check": "api", "status": "fail", "ms": 3050, "tries": 3, "detail": "12 refused"},
    ]


@needs_posix
def test_verify_script_times_retries_and_filters_for_real(tmp_path):
    """Run the check library under sh: format, three tries on a failure, and LF_ONLY."""
    from labforge_core.packs.render import _BASH_VERIFY_LIB

    body = (
        _BASH_VERIFY_LIB
        + "\nlf_check p 'passes' lf_file /etc/hosts ''\n"
        + "lf_check p 'fails' lf_file /no/such/file ''\n"
    )
    run = lambda env: run_sh(["sh", "-s"], env + body, timeout=30)  # noqa: E731
    rows = parse_verify_output(run("").stdout)
    assert [(r["check"], r["status"], r["tries"]) for r in rows] == [("passes", "ok", 1), ("fails", "fail", 3)]
    assert all(isinstance(r["ms"], int) for r in rows)
    only = parse_verify_output(run("LF_ONLY='p\tpasses'\nexport LF_ONLY\n").stdout)
    assert [r["check"] for r in only] == ["passes"]


# ------------------------------------------------------------------ generators


def test_vagrant_lab_with_a_cve_gets_the_pack_and_a_check_script():
    topo = _topology("virtualbox", cves=["CVE-2021-44228"])
    art = generate_artifacts(topo)
    script = art.provisioner_scripts["provision_target.sh"]
    assert "begin role: " in script and "cve-2021-44228 (CVE-2021-44228)" in script
    assert "no curated provisioner" not in script
    assert "target" in art.verify_scripts
    assert "lf_tcp 8080" in art.verify_scripts["target"]


def test_mirrored_artifacts_are_uploaded_before_provisioning(monkeypatch, tmp_path):
    fake = tmp_path / "x"
    fake.write_bytes(b"x")
    monkeypatch.setattr(pack_render, "is_mirrored", lambda art, deep=False: True)
    monkeypatch.setattr("labforge_core.services.generator.mirror_path", lambda name: fake)
    topo = _topology("virtualbox", cves=["CVE-2014-6271"])
    art = generate_artifacts(topo)
    assert 'source: "artifacts/bash-4.2.tar.gz", destination: "/tmp/labforge-artifacts/bash-4.2.tar.gz"' in art.vagrantfile
    assert art.vagrantfile.index("labforge-artifacts") < art.vagrantfile.index("provision_target.sh")
    assert art.artifact_files == {"artifacts/bash-4.2.tar.gz": fake}
    with zipfile.ZipFile(io.BytesIO(generate_zip(topo))) as zf:
        assert "artifacts/bash-4.2.tar.gz" in zf.namelist()
        assert "verify/target.sh" in zf.namelist()


def test_unknown_cve_still_gets_a_stub_and_a_warning():
    topo = _topology("virtualbox", cves=["CVE-1999-9999"])
    art = generate_artifacts(topo)
    assert "no curated provisioner is bundled" in art.provisioner_scripts["provision_target.sh"]
    assert any("CVE-1999-9999" in w for w in art.warnings)


def test_compose_lab_runs_the_pack_as_the_node_container():
    topo = _topology("docker", packs=[{"id": "cve-2020-25213"}])
    files, art = build_bundle(topo)
    compose = yaml.safe_load(files["docker-compose.yml"])
    svc = compose["services"]["target"]
    assert svc["build"]["context"].startswith("./build/pack-cve-2020-25213-")
    assert svc["ports"] == [f"127.0.0.1:{art.published_ports['target'][0][0]}:80"]
    assert "healthcheck" in svc
    assert "verify/target.sh" in files
    env = files["env/target.env"]
    assert "WP_ACTIVE_PLUGINS" in env and "wp-file-manager" in env
    dockerfile = next(v for k, v in files.items() if k.endswith("/Dockerfile"))
    assert b"wp-plugin-wp-file-manager-6.0.zip" in dockerfile


def test_compose_log4shell_template_keeps_its_role_when_the_cve_is_also_listed():
    topo = _topology("docker", cves=["CVE-2021-44228"], roles=["log4shell-target"])
    files, art = build_bundle(topo)
    compose = yaml.safe_load(files["docker-compose.yml"])
    assert compose["services"]["target"]["build"]["context"] == "./build/log4shell-target"
    assert not any("ignored" in w for w in art.warnings)


def test_generators_refuse_a_pack_with_bad_params():
    topo = _topology("docker", packs=[{"id": "wordpress", "params": {"core_version": "1.0"}}])
    with pytest.raises(PackError):
        build_bundle(topo)


# ------------------------------------------------------------------ validation


def test_validator_reports_pack_errors_and_reachability():
    bad = _topology("virtualbox", packs=[{"id": "wordpress"}])
    result = validate_topology(bad)
    assert not result.valid
    assert any(i.field == "packs" and "does not support" in i.message for i in result.issues)

    unreachable = _topology(
        "docker", packs=[{"id": "cve-2021-41773"}],
        extra_nodes=[_attacker(), {**_attacker("a2", "10.77.0.6"), "config": {
            **_attacker()["config"], "ip": "10.77.0.6", "hostname": "kali2"}}],
        edges=[{"id": "e1", "source": "a1", "target": "a2"}],
    )
    issues = validate_topology(unreachable).issues
    reach = [i for i in issues if "no attacker node can reach" in i.message]
    assert reach and reach[0].fix is not None
    assert (reach[0].fix.kind, reach[0].fix.source, reach[0].fix.target, reach[0].fix.port) == ("add_edge", "a1", "t1", 80)
    assert reach[0].fix.label == "Add edge from kali"

    linked = _topology(
        "docker", packs=[{"id": "cve-2021-41773"}], extra_nodes=[_attacker()],
        edges=[{"id": "e1", "source": "a1", "target": "t1", "protocol": "http"}],
    )
    assert not any("no attacker node can reach" in i.message for i in validate_topology(linked).issues)

    denied = _topology(
        "docker", packs=[{"id": "cve-2021-41773"}], extra_nodes=[_attacker()],
        edges=[{"id": "e1", "source": "a1", "target": "t1", "rule": "deny"}],
    )
    assert any("no attacker node can reach" in i.message for i in validate_topology(denied).issues)


# ------------------------------------------------------------------ CVE -> pack


def test_version_ordering():
    assert version_key("2.4.10") > version_key("2.4.9")
    assert version_key("1.0") > version_key("1.0rc1")
    assert version_key("1.0.1") > version_key("1.0")


def test_cpe_range_bounds():
    rng = CpeRange("apache", "http_server", exact="*", start_incl="2.4.0", end_excl="2.4.50")
    assert rng.contains("2.4.49") and not rng.contains("2.4.50")
    assert CpeRange("a", "b", exact="2.4.49").contains("2.4.49")
    assert not CpeRange("a", "b", exact="*").contains("2.4.49")  # unbounded: too vague to act on


_NVD_WORDPRESS = {
    "id": "CVE-2022-21661",
    "configurations": [{"nodes": [{"operator": "OR", "negate": False, "cpeMatch": [{
        "vulnerable": True,
        "criteria": "cpe:2.3:a:wordpress:wordpress:*:*:*:*:*:*:*:*",
        "versionStartIncluding": "3.7.0",
        "versionEndExcluding": "5.8.3",
    }]}]}],
}


def test_cpe_suggestion_picks_the_newest_vulnerable_installable_version():
    assert len(cpe_ranges(_NVD_WORDPRESS)) == 1
    (s,) = suggest("CVE-2022-21661", _NVD_WORDPRESS)
    assert s.pack_id == "wordpress" and s.how == "cpe"
    assert s.params == {"core_version": "5.8.1"}


def test_exact_suggestions_come_first_and_work_offline():
    rows = suggest("CVE-2021-42013")
    assert rows[0].pack_id == "cve-2021-42013" and rows[0].how == "exact"


# ------------------------------------------------------------------ API


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(packs_router.router, prefix="/api/v1")
    return TestClient(app)


def test_packs_api_lists_and_describes_packs():
    client = _client()
    body = client.get("/api/v1/packs", params={"q": "log4"}).json()
    ids = [p["id"] for p in body["packs"]]
    assert "cve-2021-44228" in ids and all("log4" in p["id"] or "log4" in p["title"].lower() or "log4" in p["description"].lower() for p in body["packs"])
    detail = client.get("/api/v1/packs/cve-2020-25213").json()
    assert "core_version" not in detail["params"]  # fixed by the CVE pack
    assert detail["fixed"]["core_version"] == "5.5.1"
    assert detail["verify"]
    assert client.get("/api/v1/packs/nope").status_code == 404


def test_suggest_api_validates_and_works_offline():
    client = _client()
    assert client.get("/api/v1/packs/suggest", params={"cve": "CVE-nope-1"}).status_code == 400
    body = client.get("/api/v1/packs/suggest", params={"cve": "CVE-2021-44228", "online": "false"}).json()
    assert body["suggestions"][0]["pack_id"] == "cve-2021-44228"
    assert body["nvd_checked"] is False


def test_missing_role_offers_an_add_role_fix(tmp_path, monkeypatch):
    _write_pack(tmp_path, "needs-wazuh", {
        "kind": "misconfig", "title": "Needs Wazuh",
        "requires": {"roles_in_lab": ["wazuh-manager"]},
        "platforms": {"docker": {"build": "docker", "ports": [80]}},
    })
    reg = PackRegistry([tmp_path])
    monkeypatch.setattr("labforge_core.packs.render.get_registry", lambda: reg)
    issues = validate_topology(_topology("docker", packs=[{"id": "needs-wazuh"}])).issues
    needs = [i for i in issues if "needs a node with role" in i.message]
    assert needs and needs[0].fix is not None
    assert (needs[0].fix.kind, needs[0].fix.role, needs[0].fix.label) == ("add_role", "wazuh-manager", "Add role")


@needs_posix
def test_a_pinned_file_comes_from_the_second_address_when_the_first_does_not_answer(tmp_path):
    import hashlib
    import subprocess

    from labforge_core.packs.render import _BASH_FETCH

    lock = pack_artifacts.load_lock()
    assert all(lock[f"apache-tomcat-{v}.tar.gz"].other_urls for v in ("7.0.99", "9.0.62"))
    good = hashlib.sha256(b"file").hexdigest()
    curl = 'curl() { for u; do :; done; case "$u" in *first*) return 35 ;; *) printf file > "$5" ;; esac; }'
    dest = tmp_path / "out"
    for sha, code in ((good, 0), ("0" * 64, 1)):
        body = f"set -e\n{_BASH_FETCH}\n{curl}\nlf_artifact x.tgz {dest} {sha} https://first/x https://second/x"
        assert subprocess.run(["bash", "-c", body], capture_output=True).returncode == code
        assert dest.exists() is (code == 0)

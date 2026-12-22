"""The built-in Vulhub packs: every image pinned by digest, every pack names a CVE, none broken."""

from __future__ import annotations

import re

from labforge_core.packs import get_registry

_PINNED = re.compile(r"^[a-z0-9._/-]+@sha256:[0-9a-f]{64}$")


def _vulhub():
    return [p for p in get_registry().all() if p.id.startswith("vulhub-")]


def test_the_library_is_much_bigger_than_the_hand_built_packs():
    assert len(_vulhub()) >= 150
    assert len(get_registry().known_cves()) >= 150


def test_the_registry_loads_without_errors():
    assert not get_registry().errors


def test_every_vulhub_image_is_pinned_by_digest():
    bad = []
    for p in _vulhub():
        docker = p.spec.platforms.docker
        if docker.image:
            ok = bool(_PINNED.match(docker.image))
        else:
            dockerfile = p.file("docker/Dockerfile")
            first = next((ln for ln in dockerfile.read_text().splitlines() if ln.startswith("FROM ")), "")
            ok = bool(_PINNED.match(first[5:].strip()))
        if not ok:
            bad.append(p.id)
    assert bad == []


def test_every_vulhub_pack_names_a_cve_a_port_and_a_check():
    for p in _vulhub():
        assert p.spec.cves, p.id
        assert p.spec.platforms.docker and p.spec.platforms.docker.ports, p.id
        assert p.spec.verify, p.id
        assert "Vulhub" in p.spec.notes, p.id


def test_a_cve_with_a_vulhub_pack_becomes_a_real_container_not_a_stub():
    from labforge_core.services.compose_generator import render
    from tests.test_packs import _topology

    topo = _topology("docker", cves=["CVE-2015-5254"])
    doc = render(topo).compose_yaml
    assert "vulhub/activemq@sha256:" in doc


def test_docker_build_warns_about_a_cve_with_no_pack():
    from labforge_core.services import compose_generator
    from tests.test_packs import _topology
    topo = _topology("docker", cves=["CVE-2099-12345"])
    warnings = compose_generator.render(topo).warnings
    assert any("CVE-2099-12345" in w and "no pack" in w for w in warnings)


def test_install_tag_is_stable_and_short(tmp_path):
    from labforge_core.services import docker_runtime
    first = docker_runtime.install_tag(tmp_path)
    assert len(first) == 4 and docker_runtime.install_tag(tmp_path) == first


def test_detectable_atomics_exist_with_cleanup_and_wazuh_techniques():
    from labforge_core.services import atomics
    wanted = {"T1110.001#1": "T1110.001", "T1078#1": "T1078", "T1136.001#1": "T1136.001",
              "T1548.003#1": "T1548.003", "T1531#1": "T1531", "T1565.001#1": "T1565.001"}
    for test_id, technique in wanted.items():
        test = atomics.find(test_id)
        assert test["technique"] == technique and test["cleanup"], test_id


def test_a_wazuh_rule_tagged_with_the_parent_technique_counts_as_detected():
    from labforge_core.services import atomics
    rec = {"host": "victim", "technique": "T1136.001", "started": 1000.0}
    alert = {"time": 1010.0, "agent": "victim", "rule_id": "5902", "description": "New user added", "level": 8, "mitre": ["T1136"]}
    assert atomics.judge(rec, [alert], now=1100.0)["state"] == "detected"


def test_packs_with_mounted_files_build_from_the_pinned_image_plus_a_copy():
    from labforge_core.packs import get_registry
    reg = get_registry()
    for pid in ("vulhub-bash-cve-2014-6271", "vulhub-nginx-cve-2017-7529", "vulhub-php-cve-2012-1823"):
        pack = reg.get(pid)
        assert pack.spec.platforms.docker.build == "docker"
        text = pack.file("docker/Dockerfile").read_text()
        assert "@sha256:" in text.splitlines()[1] and "COPY " in text


def test_best_known_vulhub_packs_check_the_vulnerable_version():
    from labforge_core.packs import get_registry
    reg = get_registry()
    for pid in ("vulhub-struts2-s2-045", "vulhub-redis-cve-2022-0543", "vulhub-grafana-cve-2021-43798", "vulhub-jenkins-cve-2024-23897"):
        kinds = [c.type for c in reg.get(pid).spec.verify]
        assert "tcp" in kinds and "command" in kinds, pid


def test_zerologon_has_a_pinned_samba_stand_in_labelled_equivalent():
    from labforge_core.packs import get_registry
    reg = get_registry()
    pack = reg.get("zerologon-samba")
    assert pack.spec.fidelity == "equivalent" and "CVE-2020-1472" in pack.spec.cves
    assert pack.spec.platforms.docker.build == "docker"
    assert next(p.id for p in reg.for_cve("CVE-2020-1472")) == "zerologon-samba"


def test_scripts_in_pack_build_files_always_get_lf_line_endings(monkeypatch):
    import pathlib

    from labforge_core.packs.render import docker_service, plan_node
    from tests.test_packs import _topology

    real = pathlib.Path.read_bytes

    def crlf(self):
        data = real(self)
        return data.replace(b"\n", b"\r\n") if self.suffix == ".cgi" else data

    monkeypatch.setattr(pathlib.Path, "read_bytes", crlf)
    topo = _topology("docker", packs=[{"id": "vulhub-bash-cve-2014-6271"}])
    (use,) = plan_node(topo.nodes[0], topo).uses
    svc = docker_service(use, topo.nodes[0], topo)
    cgi = [v for k, v in svc.files.items() if k.endswith(".cgi")]
    assert cgi and all(b"\r" not in c for c in cgi)

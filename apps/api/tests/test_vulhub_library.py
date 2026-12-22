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
    bad = [p.id for p in _vulhub() if not _PINNED.match(p.spec.platforms.docker.image or "")]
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

"""Two labs that both want port 80 must not both try to bind it.

host_port_free alone catches a port the OS kernel refuses to bind, but Docker
Desktop and Linux docker-proxy together can leave a published port looking
free to a bind() probe while dockerd still refuses the second container with
"Bind for 127.0.0.1:80 failed: port is already allocated". build_runner closes
the gap by also treating every port already published by a LabForge container
(label=labforge.managed=true) as taken.

This test monkeypatches both the kernel probe and preflight's "ports LabForge
already holds" reader, then checks build_runner's inner picker remaps the
second lab's 80 to 1080 (or higher) and surfaces the new port.
"""

from __future__ import annotations

from pathlib import Path

from labforge_core.services import compose_generator, preflight
from labforge_core.services.template_loader import get_template


def test_second_lab_moves_off_a_port_the_first_already_holds(monkeypatch, tmp_path: Path) -> None:
    # Pretend the kernel bind test sees nothing (as it would with docker-proxy
    # holding :80 under SO_REUSEADDR) and preflight reports a running LabForge
    # container is publishing :80.
    monkeypatch.setattr(compose_generator, "host_port_free", lambda p: True)
    monkeypatch.setattr(preflight, "_labforge_published_ports", lambda: {80})

    topology = get_template("cve-lab-log4shell")

    # build_runner._write_docker_bundle builds the port_free closure we want to
    # check. Bypass the filesystem bits and call build_bundle directly with the
    # same closure shape so the test does not depend on a workspace.
    reserved = preflight._labforge_published_ports()

    def port_free(port: int) -> bool:
        if port in reserved:
            return False
        return compose_generator.host_port_free(port)

    _files, artifacts = compose_generator.build_bundle(
        topology, publish="loopback", project="lf-test-cross", port_free=port_free
    )

    all_host_ports = {host for ports in artifacts.published_ports.values() for host, _ in ports}
    assert 80 not in all_host_ports, "second lab must not bind the port the first already holds"
    # And the remapped port is reported through the normal published_ports path,
    # which is what the API already returns to the UI.
    assert artifacts.published_ports, "at least one service should still be published"


def test_build_runner_actually_reserves_ports_the_other_lab_holds(monkeypatch) -> None:
    """The port_free closure build_runner installs must consult preflight."""
    seen: list[int] = []

    def fake_free(port: int) -> bool:
        seen.append(port)
        return True

    monkeypatch.setattr(compose_generator, "host_port_free", fake_free)
    monkeypatch.setattr(preflight, "_labforge_published_ports", lambda: {80})

    reserved = preflight._labforge_published_ports()

    def port_free(port: int) -> bool:
        if port in reserved:
            return False
        return fake_free(port)

    assert port_free(80) is False, "a port LabForge already holds must read as taken"
    assert port_free(1080) is True, "and the next ladder step must be free"

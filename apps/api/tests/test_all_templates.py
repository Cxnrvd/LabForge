"""Every bundled template, exercised the same way Launch would: topology validation, a Docker
bundle generation (even for templates whose default provider is a VM provider, since the UI lets
you pick Docker for any template), and the CVE-wiring checks the Log4Shell/Struts fixes were
about: a node tagged with a CVE must resolve to a curated, fully-provisioned script, or the test
fails loudly instead of someone finding out at build time."""

from __future__ import annotations

import pytest
import yaml
from labforge_schema import Provider

from labforge_core.provisioners.cve_lookup import is_fully_provisioned
from labforge_core.provisioners.role_registry import linux_snippet, windows_snippet
from labforge_core.services import compose_generator as cg
from labforge_core.services.docker_roles import lookup
from labforge_core.services.generator import generate_artifacts
from labforge_core.services.template_loader import list_templates
from labforge_core.services.validator import validate_topology

TEMPLATES = list(list_templates())
TEMPLATE_IDS = [t.id for t in TEMPLATES]

# Custom docker_roles.py roles that exist to build a container and have no Vagrant/VM equivalent
# by design. Anything else with no curated installer is a bug, not a deliberate gap — see the
# splunk-enterprise / pfsense-emulator fixes, both of which were role-name typos relative to an
# installer that already existed under a slightly different name.
DOCKER_ONLY_ROLES = {
    "log-replay", "analyst-workstation", "malware-analysis", "fakenet", "log4shell-target",
    "wazuh-indexer", "wazuh-dashboard", "wazuh-certgen", "wazuh-secadmin",
    # k8s-attack-range: these only exist as container roles, not as Vagrant installers.
    "k3s", "falco", "kubernetes-goat",
    # Caldera is a docker-only server role (image-based).
    "caldera", "caldera-lite",
    # Chatbot lab: container images with the model and the app inside.
    "local-llm", "rag-chatbot", "qdrant",
    # WAN lab: routers and branch machines depend on the separate networks only Docker labs get.
    "wan-router", "branch-workstation", "branch-fileserver",
    # Factory lab: the same separate networks, with a firewall between them.
    "zone-firewall", "openplc-boiler", "openplc-conveyor", "fuxa-hmi", "test-camera", "eng-workstation",
    "openplc-substation", "fuxa-substations",
    # Labs after real attacks: an open Redis, a WordPress site, and a small software team.
    "open-redis", "open-redis-sessions", "wordpress-site", "git-server", "npm-registry", "npm-build-runner", "npm-developer",
    # The Splunk shipper and Zeek are container-only roles (images); no curated Vagrant installer.
    "splunk-forwarder", "zeek",
    # Elastic Agent sidecar: Docker image only.
    "elastic-agent",
    # Orion stand-in is a container-only teaching role.
    "orion-standin",
    # Mail and WAF: Docker images.
    "mailserver", "modsec-waf",
    # linux-kill-chain-phantom teaching stack: both the staged victim and the benign C2 nginx
    # stand-in only ship as container roles.
    "phantom-victim", "benign-c2",
    # BloodHound Community Edition web UI and its database sidecars are image-only; no
    # curated Vagrant installer. Use the `bloodhound` collector role (python) on a VM.
    "bloodhound-ce", "bloodhound-ce-postgres", "bloodhound-ce-neo4j",
}


@pytest.mark.parametrize("topology", TEMPLATES, ids=TEMPLATE_IDS)
def test_template_passes_its_own_validator(topology):
    result = validate_topology(topology)
    errors = [i for i in result.issues if i.severity == "error"]
    assert not errors, f"{topology.id}: {[e.message for e in errors]}"


@pytest.mark.parametrize("topology", TEMPLATES, ids=TEMPLATE_IDS)
def test_every_cve_tagged_on_a_template_node_is_a_real_working_provisioner(topology):
    """If a template's own author tags a node with a CVE, it must not be a stub or notes-only —
    that is exactly the bug class the Log4Shell and Struts fixes were for."""
    for node in topology.nodes:
        for cve in node.config.cves:
            assert is_fully_provisioned(cve), (
                f"{topology.id}/{node.config.hostname} is tagged {cve}, but that CVE has no "
                "fully-provisioned script — picking it would silently do nothing"
            )


@pytest.mark.parametrize("topology", TEMPLATES, ids=TEMPLATE_IDS)
def test_template_generates_a_docker_bundle_without_crashing(topology):
    """The Launch dialog lets a VM-provider template be built on Docker too. This does not assert
    every node survives the switch (some, like a domain controller, legitimately cannot run as a
    container and are listed in fallback_notes instead) — only that generation itself never raises,
    every service that IS produced has an image or a build context, and nothing both ignores a role
    for 'no container preset' AND leaves the node with no image at all silently."""
    docker_topology = topology.model_copy(update={"provider": Provider.DOCKER})
    files, artifacts = cg.build_bundle(
        docker_topology, project="lf-audit", include_readme=False, include_hosts_file=False
    )
    compose = yaml.safe_load(files["docker-compose.yml"]) or {}
    services = compose.get("services", {})
    by_hostname = {n.config.hostname: n for n in topology.nodes}
    accounted = set(services) | set(artifacts.fallback_notes)
    missing = set(by_hostname) - accounted
    assert not missing, f"{topology.id}: node(s) silently dropped, no service and no fallback note: {missing}"
    for name, svc in services.items():
        assert svc.get("image") or svc.get("build"), f"{topology.id}/{name}: service has neither image nor build"


@pytest.mark.parametrize("topology", TEMPLATES, ids=TEMPLATE_IDS)
def test_every_edge_endpoint_is_a_real_node(topology):
    ids = {n.id for n in topology.nodes}
    for edge in topology.edges:
        assert edge.source in ids, f"{topology.id}: edge {edge.id} source {edge.source!r} is not a node"
        assert edge.target in ids, f"{topology.id}: edge {edge.id} target {edge.target!r} is not a node"


@pytest.mark.parametrize("topology", TEMPLATES, ids=TEMPLATE_IDS)
def test_every_role_on_a_template_resolves_to_a_curated_installer(topology):
    """A role string that almost, but doesn't quite, match a registered installer (a typo, or a
    more specific name than what's registered) silently installs nothing on the Vagrant/VM path —
    this caught dfir-lab's 'splunk-enterprise@9.3.0' (only 'splunk' was registered) and
    telecom-ad-rts's 'pfsense-emulator' (only 'pfsense' was registered at the time)."""
    for node in topology.nodes:
        windows = node.config.os.value.startswith("windows")
        for role in node.config.roles:
            bare = role.split("@", 1)[0]
            if bare in DOCKER_ONLY_ROLES:
                continue
            snippet = windows_snippet(bare) if windows else linux_snippet(bare)
            assert snippet is not None, (
                f"{topology.id}/{node.config.hostname}: role '{bare}' has no curated installer "
                f"({'windows' if windows else 'linux'}) — check for a near-match typo"
            )


# cve-lab-log4shell's vuln01 carries both roles=['log4shell-target'] (a Docker-only custom role,
# see docker_roles.py) and cves=['CVE-2021-44228'] — the Docker build uses the role, the Vagrant
# build uses the CVE's curated script, and both produce the same real vulnerable app. The role has
# no Vagrant installer by design, so generate_artifacts() correctly warns about it there; that one
# warning is expected and not itself a gap, unlike every other case this test guards against.
# Roles each template may legitimately warn about on its own provider. log4shell-target has no
# Vagrant installer; the rest are label-only roles (C-a) that exist to tag a node for CVE matching
# and install nothing, so the build now warns about them on purpose.
_EXPECTED_WARNING_TEMPLATES = {
    "cve-lab-log4shell": {"log4shell-target"},
    "telecom-ad-rts": {"'DNS'"},
    "basic-ad": {"'DNS'"},
    "red-team-range": {"'DNS'"},
}


@pytest.mark.parametrize("topology", [t for t in TEMPLATES if t.provider.value != "docker"], ids=[t.id for t in TEMPLATES if t.provider.value != "docker"])
def test_vm_templates_generate_no_coverage_warnings_on_their_own_provider(topology):
    """generate_artifacts().warnings flags exactly the role/CVE gaps the test above checks for.
    A bundled template should never trip it on its own default provider — if it does, something
    in the template references a role or CVE that doesn't actually get set up."""
    artifacts = generate_artifacts(topology)
    expected_roles = _EXPECTED_WARNING_TEMPLATES.get(topology.id, set())
    unexpected = [w for w in artifacts.warnings if not any(role in w for role in expected_roles)]
    assert unexpected == [], f"{topology.id}: {unexpected}"


@pytest.mark.parametrize("topology", [t for t in TEMPLATES if t.provider.value == "docker"], ids=[t.id for t in TEMPLATES if t.provider.value == "docker"])
def test_docker_native_templates_warn_instead_of_silently_doing_nothing_on_vagrant(topology):
    """The flip side of the Docker-bundle test above: a Docker-native template's custom roles
    (log-replay, analyst-workstation, ...) have no Vagrant equivalent and never will — the fix is
    for that to be a loud warning if someone picks Vagrant/VirtualBox for it from the Launch
    override, not silence, the same gap the Log4Shell bug was on Docker."""
    from labforge_schema import Provider

    vagrant_topology = topology.model_copy(update={"provider": Provider.VIRTUALBOX})
    artifacts = generate_artifacts(vagrant_topology)
    docker_only_roles_present = {
        r.split("@", 1)[0] for n in topology.nodes for r in n.config.roles
    } & DOCKER_ONLY_ROLES
    if docker_only_roles_present:
        assert artifacts.warnings, f"{topology.id}: expected a warning for {docker_only_roles_present}, got none"


# ---------------------------------------------------------------- firewall/router/camera on docker
#
# These three node types used to be unconditionally VM-only (compose_generator._VM_ONLY), even
# though their actual roles (pfsense/opnsense/frr, mediamtx) now have real Docker roles. The type
# is "soft" VM-only now: skipped only when the node's own role doesn't resolve to a container, so
# a hypothetical firewall node with no recognized role still gets a clear "needs a VM" note rather
# than silently becoming an inert bare-OS container.

# {template_id: {hostname: expected_role_id}} for every node that should now survive on Docker.
NOW_CONTAINERIZED = {
    "red-team-range": {"fw01": "pfsense"},
    "smart-factory": {"fw01": "zone-firewall", "cam01": "test-camera", "cam02": "test-camera", "hmi01": "fuxa-hmi"},
    "telecom-ad-rts": {"fw01": "pfsense"},
}

# Still correctly VM-only: no Docker role exists for these node types at all.
STILL_VM_ONLY = {
    "basic-ad": {"dc01"},
    "red-team-range": {"dc01"},
    "telecom-ad-rts": {"dc01"},
}


@pytest.mark.parametrize("template_id", sorted(NOW_CONTAINERIZED))
def test_firewall_router_camera_now_run_as_real_containers(template_id):
    topology = next(t for t in TEMPLATES if t.id == template_id)
    docker_topology = topology.model_copy(update={"provider": Provider.DOCKER})
    files, artifacts = cg.build_bundle(
        docker_topology, project="lf-audit", include_readme=False, include_hosts_file=False
    )
    compose = yaml.safe_load(files["docker-compose.yml"]) or {}
    services = compose.get("services", {})
    by_id = {n.id: n for n in topology.nodes}
    for node_id, expected_role in NOW_CONTAINERIZED[template_id].items():
        hostname = by_id[node_id].config.hostname
        assert hostname not in artifacts.fallback_notes, (
            f"{template_id}/{hostname}: still dropped — {artifacts.fallback_notes.get(hostname)}"
        )
        svc = services.get(hostname)
        assert svc is not None, f"{template_id}/{hostname}: no compose service generated"
        role, _ = lookup(expected_role)
        assert role is not None
        if role.build_dir:
            assert svc.get("build", {}).get("context") == f"./build/{role.build_dir}", (template_id, hostname)
        else:
            assert svc.get("image") == role.image, (template_id, hostname)


@pytest.mark.parametrize("template_id", sorted(STILL_VM_ONLY))
def test_hard_vm_only_types_are_unaffected(template_id):
    """domain_controller, ics_hmi and internet must still be skipped — this change must not
    accidentally let them through."""
    topology = next(t for t in TEMPLATES if t.id == template_id)
    docker_topology = topology.model_copy(update={"provider": Provider.DOCKER})
    files, artifacts = cg.build_bundle(
        docker_topology, project="lf-audit", include_readme=False, include_hosts_file=False
    )
    compose = yaml.safe_load(files["docker-compose.yml"]) or {}
    by_id = {n.id: n for n in topology.nodes}
    for node_id in STILL_VM_ONLY[template_id]:
        hostname = by_id[node_id].config.hostname
        assert hostname in artifacts.fallback_notes, f"{template_id}/{hostname}: expected a fallback note"
        assert hostname not in compose.get("services", {})


def test_firewall_with_no_recognized_role_still_gets_a_clear_fallback_note():
    """The 'soft' VM-only type must still fail clearly, not become an inert bare-OS container,
    when nothing on the node resolves to a container role."""
    from labforge_schema import (
        Credentials,
        LabConfig,
        NodeConfig,
        NodeType,
        OsType,
        Position,
        TopologyNode,
    )

    node = TopologyNode(
        id="fw1",
        type=NodeType.FIREWALL,
        label="fw1",
        position=Position(x=0, y=0),
        config=NodeConfig(
            os=OsType.UBUNTU_2204,
            ip="192.168.90.10",
            hostname="fw1",
            roles=["some-unrecognized-role"],
            credentials=Credentials(username="vagrant", password="vagrant"),
        ),
    )
    topology = LabConfig(name="soft-vm-only-test", network_cidr="192.168.90.0/24", nodes=[node], provider=Provider.DOCKER)
    files, artifacts = cg.build_bundle(topology, project="lf-soft", include_readme=False, include_hosts_file=False)
    assert "fw1" in artifacts.fallback_notes
    assert "needs a VM" in artifacts.fallback_notes["fw1"] or "runs in Docker" in artifacts.fallback_notes["fw1"]
    compose = yaml.safe_load(files["docker-compose.yml"]) or {}
    assert "fw1" not in compose.get("services", {})


def test_pfsense_and_frr_roles_carry_net_admin_and_ip_forward():
    from labforge_core.services.docker_roles import lookup

    for role_id in ("pfsense", "opnsense", "pfsense-emulator", "frr"):
        role, _ = lookup(role_id)
        assert role is not None, role_id
        assert "NET_ADMIN" in role.cap_add, role_id
        assert any("ip_forward" in s for s in role.sysctls), role_id
        assert role.verified is False, f"{role_id}: not integration-tested, must not claim verified"


def test_every_template_has_catalog_metadata():
    """The Templates gallery filters on category and shows difficulty, so no bundled
    template may ship without them."""
    for t in TEMPLATES:
        assert t.category, f"{t.id} has no category"
        assert t.difficulty in {"beginner", "intermediate", "advanced"}, f"{t.id} has no difficulty"


def test_every_docker_role_has_a_linux_installer_or_is_in_docker_only_roles():
    """Catches the quietest kind of drift: a new DockerRole lands in the catalogue but no
    Linux installer is written for it AND it's not in DOCKER_ONLY_ROLES — so a VM-provider
    template that picks it silently installs nothing. The existing per-template test
    (``test_every_role_on_a_template_resolves_to_a_curated_installer``) only catches this
    for roles already on a bundled template; this one guards the catalogue itself."""
    from labforge_core.services.docker_roles import DOCKER_ROLES

    missing = []
    for role_id in sorted(DOCKER_ROLES):
        if role_id in DOCKER_ONLY_ROLES:
            continue
        if linux_snippet(role_id) is None:
            missing.append(role_id)
    assert not missing, (
        "These Docker roles have no Linux installer and are not marked DOCKER_ONLY_ROLES. "
        "Either add an installer in role_installers.py or add the role to DOCKER_ONLY_ROLES "
        "in this test: " + ", ".join(missing)
    )

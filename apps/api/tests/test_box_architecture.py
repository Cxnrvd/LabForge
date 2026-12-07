"""Native CPU and provider selection without requiring a hypervisor."""

from __future__ import annotations

import subprocess

import pytest
from labforge_schema import OsType, Provider

from labforge_core.services import boxes, hostenv
from labforge_core.services.generator import BOX_MAP, generate_artifacts


@pytest.fixture
def debian_vm(minimal_topology, monkeypatch):
    monkeypatch.setattr(boxes.get_settings(), "box_overrides", {})
    minimal_topology.provider = Provider.VMWARE
    minimal_topology.nodes[0].config.os = OsType.DEBIAN_12
    return minimal_topology


@pytest.mark.parametrize(
    ("machine", "macos", "arm_capability", "expected"),
    [
        ("x86_64", True, "1", "arm64"),  # Rosetta
        ("x86_64", True, "0", "amd64"),  # Intel Mac
        ("aarch64", False, None, "arm64"),
        ("AMD64", False, None, "amd64"),
        ("x86_64", False, None, "amd64"),
    ],
)
def test_native_cpu_detection(monkeypatch, machine, macos, arm_capability, expected):
    def sysctl(argv, **kwargs):
        assert macos
        assert argv[-1] == "hw.optional.arm64"
        return subprocess.CompletedProcess(argv, 0, stdout=f"{arm_capability}\n")

    monkeypatch.setattr(hostenv, "is_macos", lambda: macos)
    monkeypatch.setattr(hostenv.platform, "machine", lambda: machine)
    monkeypatch.setattr(hostenv.subprocess, "run", sysctl)
    assert hostenv.host_architecture() == expected


def test_local_box_inventory_reads_each_architecture_and_skips_ui_text(monkeypatch):
    lines = []
    for provider, arch in (
        ("vmware_desktop", "amd64"),
        ("vmware_desktop", "arm64"),
        ("virtualbox", "n/a"),
    ):
        lines.extend(
            [
                "1,,ui,info,example/base (irrelevant format)",
                "1,,box-name,example/base",
                f"1,,box-provider,{provider}",
                "1,,box-version,1.0",
                f"1,,box-architecture,{arch}",
            ]
        )

    def vagrant(argv, **kwargs):
        assert argv == ["vagrant", "box", "list", "--machine-readable"]
        return subprocess.CompletedProcess(argv, 0, stdout="\n".join(lines))

    monkeypatch.setattr(boxes.subprocess, "run", vagrant)
    assert boxes.cached_boxes() == {
        ("example/base", "virtualbox", None),
        ("example/base", "vmware_desktop", "amd64"),
        ("example/base", "vmware_desktop", "arm64"),
    }


def _record(*pairs):
    return {
        "current_version": {
            "providers": [{"name": provider, "architecture": arch} for provider, arch in pairs]
        }
    }


def _resolve(topology, fetch, cache=(), *, architecture="arm64", verify=True):
    return boxes.resolve_boxes(
        topology,
        "vmware_desktop",
        BOX_MAP,
        architecture=architecture,
        fetch=fetch,
        cached=lambda: set(cache),
        verify=verify,
    )


def test_arm64_cache_requires_provider_and_architecture(debian_vm):
    def offline(name):
        pytest.fail(f"Matching installed box should avoid metadata lookup: {name}")

    result = _resolve(
        debian_vm,
        offline,
        [
            ("debian/bookworm64", "vmware_desktop", "amd64"),
            ("debian/bookworm64", "virtualbox", "arm64"),
            ("bento/debian-12", "vmware_desktop", "arm64"),
        ],
    )
    assert result.overrides == {OsType.DEBIAN_12: "bento/debian-12"}
    assert result.architectures == {OsType.DEBIAN_12: "arm64"}


def test_remote_match_must_use_the_same_provider_architecture_entry(debian_vm):
    records = {
        "debian/bookworm64": _record(("vmware_desktop", "amd64"), ("virtualbox", "arm64")),
        "bento/debian-12": _record(("vmware_fusion", "arm64")),
    }
    result = _resolve(debian_vm, records.__getitem__)
    assert result.overrides == {OsType.DEBIAN_12: "bento/debian-12"}


def test_older_active_remote_release_can_match(debian_vm):
    record = _record(("vmware_desktop", "amd64"))
    record["versions"] = [
        {"status": "revoked", "providers": [{"name": "vmware_desktop", "architecture": "arm64"}]},
        {"status": "active", "providers": [{"name": "vmware_desktop", "architecture": "arm64"}]},
    ]
    assert not _resolve(debian_vm, lambda _: record).overrides
    record["versions"].pop()
    with pytest.raises(boxes.BoxUnavailable, match=r"vmware_desktop/arm64.*available: amd64"):
        _resolve(debian_vm, lambda _: record)


def test_arm64_does_not_assume_legacy_box_architecture(debian_vm):
    with pytest.raises(boxes.BoxUnavailable, match=r"vmware_desktop/arm64.*unlabelled"):
        _resolve(
            debian_vm,
            lambda _: _record(("vmware_desktop", "unknown")),
            [
                ("debian/bookworm64", "vmware_desktop", None),
            ],
        )


def test_amd64_retains_legacy_box_fallback(debian_vm):
    result = _resolve(
        debian_vm,
        lambda _: {},
        [("debian/bookworm64", "vmware_desktop", None)],
        architecture="amd64",
    )
    assert not result.overrides
    assert result.architectures == {OsType.DEBIAN_12: "auto"}
    assert "does not declare" in result.warnings[0]
    vagrantfile = generate_artifacts(debian_vm, box_architectures=result.architectures).vagrantfile
    assert "m.vm.box_architecture = :auto" in vagrantfile


def test_amd64_prefers_labelled_remote_candidate_over_legacy(debian_vm):
    records = {
        "debian/bookworm64": _record(("vmware_desktop", "unknown")),
        "bento/debian-12": _record(("vmware_desktop", "amd64")),
    }
    result = _resolve(debian_vm, records.__getitem__, architecture="amd64")
    assert result.overrides == {OsType.DEBIAN_12: "bento/debian-12"}
    assert result.architectures == {OsType.DEBIAN_12: "amd64"}


def test_offline_fallback_skips_a_candidate_known_to_be_incompatible(debian_vm):
    result = _resolve(
        debian_vm,
        {
            "debian/bookworm64": _record(("vmware_desktop", "amd64")),
            "bento/debian-12": None,
        }.__getitem__,
    )
    assert result.overrides == {OsType.DEBIAN_12: "bento/debian-12"}
    assert "unreachable" in result.warnings[0]
    assert result.architectures == {OsType.DEBIAN_12: "arm64"}


def test_build_and_portable_debian_vagrantfile(debian_vm):
    resolved = _resolve(
        debian_vm,
        lambda name: _record(("vmware_desktop", "arm64")) if name == "bento/debian-12" else {},
    )
    build = generate_artifacts(
        debian_vm, box_overrides=resolved.overrides, box_architectures=resolved.architectures
    ).vagrantfile
    assert 'm.vm.box = "bento/debian-12"' in build
    assert 'm.vm.box_architecture = "arm64"' in build
    assert "RbConfig" not in build

    portable = generate_artifacts(debian_vm).vagrantfile
    assert 'if RUBY_PLATFORM.include?("darwin")' in portable
    assert 'box_architecture == "arm64" ? "bento/debian-12" : "debian/bookworm64"' in portable

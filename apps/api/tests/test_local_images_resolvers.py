"""Batch 2 wiring: custom-iso and Vagrant box resolvers look at the user's image library first."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture()
def tmp_images_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from labforge_core import settings
    from labforge_core.services import local_images

    s = settings.Settings(images_dir=tmp_path, data_dir=tmp_path.parent)
    monkeypatch.setattr(settings, "get_settings", lambda: s)
    monkeypatch.setattr(local_images, "_CACHE", None, raising=False)
    monkeypatch.setattr(local_images, "_CACHE_TIME", 0.0, raising=False)
    return tmp_path


def _win_node(role: str) -> object:
    from labforge_schema.topology import LabConfig

    topo = LabConfig.model_validate({
        "name": "t", "provider": "docker", "network_cidr": "10.0.0.0/24",
        "nodes": [{
            "id": "win", "type": "server", "label": "Win", "position": {"x": 0, "y": 0},
            "config": {"hostname": "win", "ip": "10.0.0.2", "os": "windows_server_2019",
                       "roles": [role], "packs": [], "cves": [],
                       "credentials": {"username": "a", "password": "b"}},
        }],
    })
    return topo.nodes[0]


def test_bare_name_in_custom_iso_role_resolves_to_the_local_library(tmp_images_dir: Path) -> None:
    from labforge_core.services import compose_generator, local_images

    (tmp_images_dir / "isos").mkdir(parents=True, exist_ok=True)
    iso = tmp_images_dir / "isos" / "windows-2019.iso"
    iso.write_bytes(b"x" * 100)
    local_images.scan(force=True)

    node = _win_node("custom-iso@windows-2019.iso")
    assert compose_generator.custom_iso_path(node) == str(iso)


def test_absolute_path_in_custom_iso_role_is_returned_as_is(tmp_images_dir: Path) -> None:
    from labforge_core.services import compose_generator

    node = _win_node("custom-iso@/mnt/images/mine.iso")
    assert compose_generator.custom_iso_path(node) == "/mnt/images/mine.iso"


def test_missing_bare_name_gives_a_helpful_error_naming_the_folder(tmp_images_dir: Path) -> None:
    from labforge_core.services import compose_generator

    err = compose_generator.custom_iso_problem("nope.iso")
    assert err is not None
    assert "nope.iso" in err
    assert str(tmp_images_dir / "isos") in err


def test_local_box_file_matches_slugified_name(tmp_images_dir: Path) -> None:
    from labforge_core.services import images as images_svc
    from labforge_core.services import local_images

    (tmp_images_dir / "vagrant-boxes").mkdir(parents=True, exist_ok=True)
    (tmp_images_dir / "vagrant-boxes" / "bento-ubuntu-22.04.box").write_bytes(b"x")
    local_images.scan(force=True)

    assert images_svc._local_box_file("bento/ubuntu-22.04") is not None
    assert images_svc._local_box_file("other/missing") is None


def test_windows_node_without_a_custom_iso_role_uses_the_implicit_local_iso(tmp_images_dir: Path) -> None:
    from labforge_core.services import compose_generator, local_images

    (tmp_images_dir / "isos").mkdir(parents=True, exist_ok=True)
    iso = tmp_images_dir / "isos" / "windows-2019.iso"
    iso.write_bytes(b"x" * 100)
    local_images.scan(force=True)

    node = _win_node("whatever-other-role@foo")  # no custom-iso
    assert compose_generator.implicit_windows_iso(node) == str(iso)


def test_implicit_lookup_returns_none_when_no_matching_file(tmp_images_dir: Path) -> None:
    from labforge_core.services import compose_generator

    node = _win_node("golden-image@mine")
    assert compose_generator.implicit_windows_iso(node) is None

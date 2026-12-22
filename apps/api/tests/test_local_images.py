"""The user-placed image library: folder bootstrap, scan, find and the API shape."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def tmp_images_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Point the settings cache at a clean per-test directory. The settings object is
    # lru_cache'd, so swap the whole instance for this test.
    from labforge_core import settings
    from labforge_core.services import local_images

    s = settings.Settings(images_dir=tmp_path, data_dir=tmp_path.parent)
    monkeypatch.setattr(settings, "get_settings", lambda: s)
    # Bust the module-level cache.
    monkeypatch.setattr(local_images, "_CACHE", None, raising=False)
    monkeypatch.setattr(local_images, "_CACHE_TIME", 0.0, raising=False)
    return tmp_path


def test_first_access_creates_the_folder_layout_and_the_readme(tmp_images_dir: Path) -> None:
    from labforge_core.services import local_images

    local_images.scan(force=True)
    assert (tmp_images_dir / "README.md").exists()
    for kind, (folder, _ext) in local_images.KINDS.items():
        assert (tmp_images_dir / folder).is_dir(), kind


def test_scan_picks_up_files_by_extension_in_their_kind_folder(tmp_images_dir: Path) -> None:
    from labforge_core.services import local_images

    local_images.scan(force=True)
    (tmp_images_dir / "isos" / "windows-2019.iso").write_bytes(b"x")
    (tmp_images_dir / "vagrant-boxes" / "bento-ubuntu-22.04.box").write_bytes(b"x")
    (tmp_images_dir / "vulnhub" / "kioptrix-level-1.ova").write_bytes(b"x")
    # A stray non-matching file is ignored.
    (tmp_images_dir / "isos" / "notes.txt").write_text("ignore me")

    items = local_images.scan(force=True)
    kinds = {i.kind for i in items}
    assert {"iso", "vagrant_box", "vulnhub"} <= kinds
    assert "notes.txt" not in {i.name for i in items}


def test_find_returns_the_matching_file_case_insensitive(tmp_images_dir: Path) -> None:
    from labforge_core.services import local_images

    (tmp_images_dir / "isos").mkdir(parents=True, exist_ok=True)
    (tmp_images_dir / "isos" / "Windows-2019.ISO").write_bytes(b"x")
    local_images.scan(force=True)
    assert local_images.find("iso", "windows-2019.iso") is not None
    assert local_images.find("iso", "Windows-2019.ISO") is not None
    assert local_images.find("iso", "nope.iso") is None
    # Wrong kind returns None even when a file with that name exists in another folder.
    assert local_images.find("vagrant_box", "windows-2019.iso") is None


def test_catalog_groups_by_kind_with_totals(tmp_images_dir: Path) -> None:
    from labforge_core.services import local_images

    (tmp_images_dir / "isos").mkdir(parents=True, exist_ok=True)
    (tmp_images_dir / "isos" / "a.iso").write_bytes(b"1234567890")
    cat = local_images.catalog()
    assert cat["root"] == str(tmp_images_dir)
    assert cat["count"] == 1
    assert cat["total_bytes"] == 10
    assert cat["kinds"]["iso"][0]["name"] == "a.iso"


def test_api_local_endpoint_returns_the_catalog(tmp_images_dir: Path) -> None:
    from labforge_core.api.main import app

    client = TestClient(app)
    r = client.get("/api/v1/images/local")
    assert r.status_code == 200
    body = r.json()
    assert body["root"] == str(tmp_images_dir)
    assert "iso" in body["kinds"]


def test_default_data_and_images_dirs_resolve_under_home() -> None:
    from pathlib import Path

    from labforge_core.settings import default_data_dir, default_images_dir

    assert default_data_dir() == Path.home() / "LabForge"
    assert default_images_dir() == Path.home() / "LabForge" / "images"


def test_images_dir_follows_data_dir_when_only_data_dir_is_overridden(tmp_path, monkeypatch):
    # The bug Round 10 caught: setting LABFORGE_DATA_DIR alone used to leave images_dir on
    # the home directory because default_factory resolves before other fields are applied.
    from labforge_core import settings

    monkeypatch.setenv("LABFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("LABFORGE_IMAGES_DIR", raising=False)
    s = settings.Settings()
    assert s.data_dir == tmp_path
    assert s.images_dir == tmp_path / "images"


def test_explicit_images_dir_still_wins_when_data_dir_is_set(tmp_path, monkeypatch):
    from labforge_core import settings

    monkeypatch.setenv("LABFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LABFORGE_IMAGES_DIR", str(tmp_path / "elsewhere"))
    s = settings.Settings()
    assert s.images_dir == tmp_path / "elsewhere"

"""A Windows machine can install from the person's own ISO instead of a downloaded one."""

from __future__ import annotations

from labforge_core.services import compose_generator, preflight
from tests.test_packs import _topology


def _win(roles):
    topo = _topology("docker", os="windows_server_2019")
    topo.nodes[0].config.roles = roles
    return topo


def test_a_custom_iso_is_mounted_at_the_path_the_windows_image_reads(tmp_path):
    iso = tmp_path / "win.iso"
    iso.write_bytes(b"0" * (101 * 1024 * 1024))
    art = compose_generator.render(_win([f"custom-iso@{iso}"]))
    svc = next(iter(__import__("yaml").safe_load(art.compose_yaml)["services"].values()))
    mounts = [v for v in svc["volumes"] if isinstance(v, dict)]
    assert mounts and mounts[0]["target"] == "/custom.iso" and mounts[0]["read_only"] is True
    assert "VERSION" not in next(iter(art.env_files.values()))
    assert any("your own image" in w for w in art.warnings)


def test_without_the_role_the_download_path_is_unchanged():
    art = compose_generator.render(_win([]))
    svc = next(iter(__import__("yaml").safe_load(art.compose_yaml)["services"].values()))
    assert "VERSION=2019" in next(iter(art.env_files.values()))
    assert not [v for v in svc["volumes"] if isinstance(v, dict)]


def test_a_missing_or_wrong_file_blocks_the_build_with_a_clear_message(tmp_path, monkeypatch):
    for path, expect in (("relative.iso", "full path"), (str(tmp_path / "nope.iso"), "not a file"),):
        assert expect in compose_generator.custom_iso_problem(path)
    small = tmp_path / "tiny.iso"
    small.write_bytes(b"x")
    assert "too small" in compose_generator.custom_iso_problem(str(small))
    monkeypatch.setattr(preflight, "run", lambda **kw: {"checks": []})
    code, message = preflight.blocking_problem(_win([f"custom-iso@{tmp_path / 'nope.iso'}"]))
    assert code == "custom_iso_missing" and "Nothing was built" in message

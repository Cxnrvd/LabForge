"""Roles catalog and folder roles: scanning, registering, scaffolding and the routes."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from labforge_core.api.main import app
from labforge_core.provisioners import role_installers
from labforge_core.services import role_files, roles_catalog
from labforge_core.settings import get_settings


@pytest.fixture()
def roles_dir(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "role_dirs", [tmp_path / "roles"])
    snapshot = (dict(role_installers.LINUX_INSTALLERS), dict(role_installers.WINDOWS_INSTALLERS), set(role_files._LOADED))
    yield tmp_path / "roles"
    for table, saved in ((role_installers.LINUX_INSTALLERS, snapshot[0]), (role_installers.WINDOWS_INSTALLERS, snapshot[1])):
        table.clear()
        table.update(saved)
    role_files._LOADED.clear()
    role_files._LOADED.update(snapshot[2])


def test_scaffold_creates_a_folder_role_that_registers(roles_dir):
    folder = role_files.scaffold("Case Notes", "Web", "linux")
    assert folder == roles_dir / "case-notes" and (folder / "role.yaml").is_file() and (folder / "install.sh").is_file()
    assert "case-notes" in role_installers.LINUX_INSTALLERS
    cat = {r["id"]: r for r in roles_catalog.list_roles()["roles"]}["case-notes"]
    assert cat["source"] == "Folder" and cat["category"] == "Web" and cat["systems"] == ["linux"]


def test_scaffold_refuses_bad_input_and_duplicates(roles_dir):
    for args in (("x", "Web", "linux"), ("Fine Name", "Nope", "linux"), ("Fine Name", "Web", "beos"), ("nginx", "Web", "linux")):
        with pytest.raises(role_files.RoleFileError):
            role_files.scaffold(*args)
    role_files.scaffold("Once", "Other", "windows")
    with pytest.raises(role_files.RoleFileError):
        role_files.scaffold("Once", "Other", "windows")


def test_broken_folders_are_reported_not_loaded(roles_dir):
    (roles_dir / "bad-one").mkdir(parents=True)
    (roles_dir / "bad-one" / "role.yaml").write_text("id: bad-one\nos: linux\ncategory: Web\n")  # no install.sh
    (roles_dir / "bad-two").mkdir()
    (roles_dir / "bad-two" / "role.yaml").write_text("id: Bad Two\n")
    roles, problems = role_files.scan()
    assert roles == [] and len(problems) == 2 and any("install.sh is missing" in p for p in problems)
    assert "bad-one" not in {r["id"] for r in roles_catalog.list_roles()["roles"]}


def test_builtin_roles_have_categories_and_detail(roles_dir):
    cat = {r["id"]: r for r in roles_catalog.list_roles()["roles"]}
    assert cat["mysql"]["category"] == "Database" and "docker" in cat["mysql"]["systems"]
    d = roles_catalog.detail("mysql")
    assert d and any(f["name"] == "container" for f in d["files"]) and roles_catalog.detail("no-such-role") is None


def test_routes(roles_dir):
    c = TestClient(app)
    assert c.get("/api/v1/roles").json()["folder"] == str(roles_dir)
    r = c.post("/api/v1/roles", json={"name": "Route Role", "category": "Other", "os": "linux"})
    assert r.status_code == 201 and r.json()["id"] == "route-role"
    assert c.post("/api/v1/roles", json={"name": "Route Role", "category": "Other", "os": "linux"}).status_code == 409
    d = c.get("/api/v1/roles/route-role").json()
    assert d["source"] == "Folder" and {f["name"] for f in d["files"]} >= {"role.yaml", "install.sh"}
    assert c.get("/api/v1/roles/nope-nope").status_code == 404

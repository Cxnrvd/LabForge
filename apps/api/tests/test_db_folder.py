"""The API creates the folder of its SQLite database when it is missing."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from labforge_core.models import db
from labforge_core.settings import get_settings


@pytest.fixture
def database_url(monkeypatch):
    def use(url: str) -> None:
        monkeypatch.setenv("LABFORGE_DATABASE_URL", url)
        get_settings.cache_clear()
        db.get_engine.cache_clear()

    yield use
    db.get_engine().dispose()
    monkeypatch.undo()
    get_settings.cache_clear()
    db.get_engine.cache_clear()


def test_missing_database_folder_is_created(tmp_path, database_url) -> None:
    file = tmp_path / "not" / "there yet" / "labforge.db"
    database_url(f"sqlite:///{file.as_posix()}")

    with db.get_engine().connect() as conn:
        assert conn.execute(text("select 1")).scalar() == 1

    assert file.is_file()


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///:memory:", "sqlite:///labforge.db"])
def test_no_folder_is_made_when_none_is_needed(tmp_path, monkeypatch, url) -> None:
    monkeypatch.chdir(tmp_path)

    db._make_sqlite_folder(url)

    assert list(tmp_path.iterdir()) == []

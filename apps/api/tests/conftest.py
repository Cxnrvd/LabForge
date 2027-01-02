"""Shared pytest fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from labforge_schema import (
    Credentials,
    LabConfig,
    NodeConfig,
    NodeType,
    OsType,
    Position,
    Protocol,
    TopologyEdge,
    TopologyNode,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_DIR = REPO_ROOT / "packages" / "schema" / "templates"


def _minimal_node(
    node_id: str,
    *,
    type_: NodeType = NodeType.SERVER,
    os: OsType = OsType.UBUNTU_2204,
    hostname: str | None = None,
    ip: str = "192.168.56.10",
    x: float = 0,
    y: float = 0,
    roles: list[str] | None = None,
) -> TopologyNode:
    return TopologyNode(
        id=node_id,
        type=type_,
        label=node_id,
        position=Position(x=x, y=y),
        config=NodeConfig(
            os=os,
            ip=ip,
            hostname=hostname or node_id,
            roles=roles or [],
            credentials=Credentials(username="vagrant", password="vagrant"),
        ),
    )


def _minimal_edge(
    edge_id: str,
    source: str,
    target: str,
    *,
    protocol: Protocol = Protocol.TCP,
) -> TopologyEdge:
    return TopologyEdge(id=edge_id, source=source, target=target, protocol=protocol)


@pytest.fixture
def minimal_topology() -> LabConfig:
    """Smallest valid topology — one Ubuntu server."""
    return LabConfig(
        name="minimal",
        network_cidr="192.168.56.0/24",
        nodes=[_minimal_node("srv")],
    )


@pytest.fixture
def two_node_topology() -> LabConfig:
    return LabConfig(
        name="two-node",
        network_cidr="192.168.56.0/24",
        nodes=[
            _minimal_node("srv", ip="192.168.56.10"),
            _minimal_node(
                "kali",
                type_=NodeType.ATTACKER,
                os=OsType.KALI_ROLLING,
                hostname="kali",
                ip="192.168.56.20",
                x=200,
            ),
        ],
        edges=[_minimal_edge("e1", "kali", "srv", protocol=Protocol.SSH)],
    )


@pytest.fixture
def all_template_paths() -> list[Path]:
    return sorted(p for p in TEMPLATES_DIR.glob("*.json") if not p.name.startswith("._"))


@pytest.fixture
def load_template():
    def _load(path: Path) -> LabConfig:
        with path.open() as fh:
            return LabConfig.model_validate(json.load(fh))

    return _load


def pytest_collection_modifyitems(config, items):
    """Make the docker_smoke suite opt-in in a way ``-m`` cannot undo.

    test_docker_role_smoke.py starts a real container for every unverified
    Docker role. The ``-m 'not docker_smoke'`` in addopts was being overridden
    whenever CI (or anyone) passed its own ``-m`` (e.g. ``-m "not
    docker_role"``), which silently launched ~44 real Docker roles on the
    runner and hung CI for an hour. Skipping here, keyed on an env var rather
    than a marker expression, cannot be re-enabled by a stray ``-m``. The
    nightly smoke workflow sets LABFORGE_DOCKER_SMOKE=1 to run them.
    """
    import os

    if os.environ.get("LABFORGE_DOCKER_SMOKE") == "1":
        return
    skip = pytest.mark.skip(reason="docker_smoke is opt-in: set LABFORGE_DOCKER_SMOKE=1 to run it")
    for item in items:
        if "docker_smoke" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Rate-limit buckets are process-global; clear them so tests don't
    cross-contaminate."""
    from labforge_core.api.rate_limit import reset_for_tests

    reset_for_tests()
    yield
    reset_for_tests()


@pytest.fixture(autouse=True)
def _isolate_nvd_cache():
    """The TTL caches are module-singletons — clear them between tests."""
    from labforge_core.services.nvd_cache import lookup_cache, search_cache

    search_cache.clear()
    lookup_cache.clear()
    yield
    search_cache.clear()
    lookup_cache.clear()


__all__ = [
    "all_template_paths",
    "load_template",
    "minimal_topology",
    "two_node_topology",
]


@pytest.fixture(autouse=True)
def _isolated_config_dir(tmp_path_factory, monkeypatch):
    """The saved workspace choice lives in the config dir. Tests must never touch the real one."""
    monkeypatch.setenv("LABFORGE_CONFIG_DIR", str(tmp_path_factory.mktemp("lf-config")))


@pytest.fixture(autouse=True)
def _no_real_vmware_list(monkeypatch):
    """Starting the app cleans VMware's list. Tests must never touch the real one."""
    from labforge_core.services import vmware_list

    monkeypatch.setattr(vmware_list, "_folder", lambda: None)


import labforge_core.models.db as _db_mod  # noqa: E402

# The real lru_cached engine factory, captured before any test can rebind the
# module attribute (some tests reassign db.get_engine directly).
_REAL_GET_ENGINE = _db_mod.get_engine


@pytest.fixture(autouse=True)
def _isolated_database(tmp_path_factory, monkeypatch):
    """Every test gets its own empty SQLite database with the tables created.

    Without this, tests that reach the global engine (``get_engine`` — the
    app-wide auth check, the proof and labs endpoints) silently used whatever
    ``labforge.db`` happened to be in the developer's working tree. On a clean
    clone or in CI there is no such file, so those tests failed with
    ``no such table: labs``. Point the engine at a throwaway file and create
    the schema, clearing the settings/engine caches so the redirect takes.

    db.get_engine is restored to the real factory at setup and teardown so a
    test that reassigns it (and never puts it back) cannot leak into the next.
    """
    from labforge_core.settings import get_settings

    _db_mod.get_engine = _REAL_GET_ENGINE
    db_path = tmp_path_factory.mktemp("lf-db") / "test.db"
    monkeypatch.setenv("LABFORGE_DATABASE_URL", f"sqlite:///{db_path}")
    get_settings.cache_clear()
    _REAL_GET_ENGINE.cache_clear()
    _db_mod.create_db_and_tables()
    yield
    _db_mod.get_engine = _REAL_GET_ENGINE
    _REAL_GET_ENGINE.cache_clear()
    get_settings.cache_clear()

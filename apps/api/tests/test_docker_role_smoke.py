"""Single-node smoke test for every unverified Docker role.

Opt in with ``-m docker_smoke``; the default run skips this module. Each parametrised
case renders a one-node topology that carries the role, runs ``docker compose up -d``,
waits up to the role's own start_period + retries for a healthy or running state, then
``docker compose down -v`` to clean up.

A role that passes here is a candidate to flip ``verified=True`` in docker_roles.py.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import pytest
from labforge_schema import LabConfig

from labforge_core.services import compose_generator
from labforge_core.services.docker_roles import DOCKER_ROLES


def _docker_daemon_running() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


DOCKER_AVAILABLE = _docker_daemon_running()
pytestmark = [
    pytest.mark.docker_smoke,
    pytest.mark.skipif(not DOCKER_AVAILABLE, reason="docker is not installed or its daemon is not running"),
]

def _shard(ids: list[str]) -> list[str]:
    """Optionally keep only this shard's roles, for the nightly smoke workflow
    that splits them across parallel jobs. LABFORGE_SMOKE_SHARD is "i/n"
    (1-based); unset means every role."""
    import os

    spec = os.environ.get("LABFORGE_SMOKE_SHARD")
    if not spec:
        return ids
    i, n = (int(x) for x in spec.split("/"))
    return [r for idx, r in enumerate(ids) if idx % n == (i - 1)]


ROLE_IDS = _shard(sorted(name for name, r in DOCKER_ROLES.items() if not r.verified and r.role_id == name))


def _one_node_topology(role_id: str) -> LabConfig:
    """A minimal one-node LabConfig that carries ``role_id``."""
    return LabConfig.model_validate(
        {
            "id": f"smoke-{role_id}",
            "name": f"Smoke {role_id}"[:64],
            "description": "",
            "network_cidr": "10.99.0.0/24",
            "provider": "docker",
            "nodes": [
                {
                    "id": "n1",
                    "type": "server",
                    "label": role_id,
                    "position": {"x": 0, "y": 0},
                    "config": {
                        "hostname": "n1",
                        "os": "ubuntu_2204",
                        "ip": "10.99.0.10",
                        "roles": [role_id],
                        "credentials": {"username": "admin", "password": "LabForge!2026"},
                    },
                }
            ],
            "edges": [],
        }
    )


def _write_project(workspace: Path, artifacts) -> None:
    (workspace / "docker-compose.yml").write_text(artifacts.compose_yaml)
    for rel, text in (artifacts.env_files or {}).items():
        target = workspace / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    for rel, data in (artifacts.extra_files or {}).items():
        target = workspace / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            target.write_bytes(data)
        else:
            target.write_text(str(data))


def _compose(workspace: Path, *args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *args],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _wait_healthy_or_running(workspace: Path, service: str, budget_s: int) -> str:
    """Return the final container state within budget_s. Healthy if there is a
    healthcheck; otherwise 'running' for a plain container that has started."""
    deadline = time.monotonic() + budget_s
    last = "unknown"
    while time.monotonic() < deadline:
        proc = _compose(workspace, "ps", "--format", "json")
        if proc.returncode != 0:
            time.sleep(2)
            continue
        import json

        for line in proc.stdout.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("Service") != service:
                continue
            health = row.get("Health", "")
            state = row.get("State", "")
            last = health or state
            if health == "healthy":
                return "healthy"
            if not health and state == "running":
                return "running"
            if state == "exited":
                return "exited"
        time.sleep(3)
    return last or "timeout"


@pytest.mark.parametrize("role_id", ROLE_IDS)
def test_role_comes_up(role_id: str, tmp_path: Path) -> None:
    artifacts = compose_generator.render(_one_node_topology(role_id))
    _write_project(tmp_path, artifacts)
    try:
        up = _compose(tmp_path, "up", "-d", "--wait=false", timeout=600)
        assert up.returncode == 0, f"compose up failed: {up.stderr[-512:]}"
        role = DOCKER_ROLES[role_id]
        start = int((role.healthcheck or {}).get("start_period", "60s").rstrip("s")) if role.healthcheck else 60
        retries = int((role.healthcheck or {}).get("retries", 20)) if role.healthcheck else 1
        interval = int((role.healthcheck or {}).get("interval", "5s").rstrip("s")) if role.healthcheck else 5
        budget = start + retries * interval + 30
        state = _wait_healthy_or_running(tmp_path, "n1", budget)
        assert state in ("healthy", "running"), f"service state after {budget}s: {state!r}"
    finally:
        _compose(tmp_path, "down", "-v", "--remove-orphans", timeout=180)

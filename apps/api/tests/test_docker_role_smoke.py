"""Single-node smoke test for every unverified Docker role.

Opt in with ``-m docker_smoke``; the default run skips this module. Each parametrised
case renders a one-node topology that carries the role, runs ``docker compose up -d``,
waits up to the role's own start_period + retries for a healthy or running state, then
``docker compose down -v`` to clean up.

A role that passes here is a candidate to flip ``verified=True`` in docker_roles.py.
"""

from __future__ import annotations

import re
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
    # The GitHub ubuntu-latest runner's docker daemon can need more than 5s on
    # first contact (one shard reported `docker info` timing out at 5s and
    # skipped every role in its slice); give it more room.
    try:
        return subprocess.run(["docker", "info"], capture_output=True, timeout=30).returncode == 0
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


# Per-role hard wall overrides; defaults to 1500s (set as the module-level
# @pytest.mark.timeout on the test). caldera's healthcheck window alone is 21
# min on first boot, and the image pull + HC budget together can run close to
# 30 min, so it needs more room; splunk-forwarder waits for splunk-enterprise's
# 12-min healthcheck before its own 14.5-min HC window starts, so it can run
# past the default. Everyone else fits the default.
_HARD_TIMEOUT: dict[str, int] = {"caldera": 3000, "splunk-forwarder": 2100}


_PLACEHOLDER = re.compile(r"\{(?:peer|peer_ip|peers|login):([a-z0-9-]+)\}")


def _peer_refs(role_id: str) -> set[str]:
    """Role ids named by {peer:...} or {peer_ip:...} in env / command / volumes.

    wazuh-certgen reads INDEXER_IP, MANAGER_IP and DASHBOARD_IP from these
    placeholders. Its depends_on is empty because at build-time it is itself
    the thing every other wazuh role waits on, but to actually generate certs
    it still needs those three peer IPs; without them compose renders the env
    as the role-name string, sed writes that string into config.yml, and the
    cert tool fails. This companion scan plugs the gap.
    """
    role = DOCKER_ROLES.get(role_id)
    if role is None:
        return set()
    refs: set[str] = set()
    for text in role.environment.values():
        refs.update(_PLACEHOLDER.findall(text))
    for part in role.command or ():
        refs.update(_PLACEHOLDER.findall(part))
    for vol in role.volumes:
        refs.update(_PLACEHOLDER.findall(vol))
    refs.discard(role_id)
    return refs


def _dep_chain(role_id: str) -> list[str]:
    """Every role this role needs to actually come up, in start order.

    Walks both depends_on (compose refuses to start a role whose named deps
    are not in the file) and peer-ref placeholders (envs that resolve to a
    peer's hostname / IP). Cycle-safe: a role that transitively depends on
    the one being smoked (wazuh-indexer depends on wazuh-certgen, which
    references wazuh-indexer) is listed once and never doubles back.
    """
    order: list[str] = []
    seen: set[str] = {role_id}

    def walk(rid: str) -> None:
        role = DOCKER_ROLES.get(rid)
        if role is None:
            return
        companions = list(role.depends_on) + sorted(_peer_refs(rid))
        for c in companions:
            if c in seen:
                continue
            seen.add(c)
            walk(c)
            if c not in order:
                order.append(c)

    walk(role_id)
    return order


def _topology_with_deps(role_id: str) -> LabConfig:
    """A LabConfig that carries ``role_id`` plus every role it depends on.

    The main role lives on n1 so the health wait still targets the same name as
    the old one-node topology. Dep nodes come after, named dep1..depN and given
    a fixed .20+ ip each; the base network is wide enough to hold them all.
    """
    deps = _dep_chain(role_id)
    nodes: list[dict] = [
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
    ]
    for idx, dep in enumerate(deps):
        nodes.append({
            "id": f"dep{idx+1}",
            "type": "server",
            "label": dep,
            "position": {"x": 0, "y": 0},
            "config": {
                "hostname": dep,
                "os": "ubuntu_2204",
                "ip": f"10.99.0.{20 + idx}",
                "roles": [dep],
                "credentials": {"username": "admin", "password": "LabForge!2026"},
            },
        })
    return LabConfig.model_validate(
        {
            "id": f"smoke-{role_id}",
            "name": f"Smoke {role_id}"[:64],
            "description": "",
            "network_cidr": "10.99.0.0/24",
            "provider": "docker",
            "nodes": nodes,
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


_NO_HC_SETTLE_S = 45  # bake-in window before a no-healthcheck role is judged


def _restart_count(workspace: Path, service: str) -> int:
    """`docker inspect`'s RestartCount for the container backing service."""
    ps = _compose(workspace, "ps", "-q", service)
    cid = (ps.stdout or "").strip().splitlines()[0] if ps.stdout else ""
    if not cid:
        return -1
    probe = subprocess.run(
        ["docker", "inspect", "-f", "{{.RestartCount}}", cid],
        capture_output=True, text=True, timeout=30, check=False,
    )
    if probe.returncode != 0:
        return -1
    try:
        return int(probe.stdout.strip())
    except ValueError:
        return -1


def _wait_healthy_or_running(workspace: Path, service: str, budget_s: int, *, has_hc: bool) -> str:
    """Return the final container state within budget_s.

    With a healthcheck: wait for ``healthy``; return early on ``exited``.

    Without a healthcheck: a container can be ``running`` right now and still
    be in a crash-and-restart loop (the retest flagged suricata on 523387a).
    Wait at least _NO_HC_SETTLE_S after the first time the container reports
    ``running``, then require ``RestartCount == 0`` for the verdict to
    stand. Any restart in that window is a fail.
    """
    deadline = time.monotonic() + budget_s
    last = "unknown"
    first_running: float | None = None
    while time.monotonic() < deadline:
        # -a: a container that gave up is left out otherwise, and its last state here stayed "running".
        proc = _compose(workspace, "ps", "-a", "--format", "json")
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
            if has_hc:
                if health == "healthy":
                    return "healthy"
                if state == "exited":
                    return "exited"
            else:
                if state == "exited":
                    return "exited"
                if state == "running":
                    if first_running is None:
                        first_running = time.monotonic()
                    if time.monotonic() - first_running >= _NO_HC_SETTLE_S:
                        rc = _restart_count(workspace, service)
                        if rc == 0:
                            return "running"
                        if rc > 0:
                            return f"restart-loop (restart_count={rc})"
                        # -1: inspect failed, give it another tick
        time.sleep(3)
    # "running" only counts from inside the loop, after the settle time.
    return f"not settled (last seen {last})"


# Hard per-role wall-clock cap: no one role may hide the others. 25 min covers
# caldera-lite's git-clone + pip + npm build + 21-min healthcheck window and
# still leaves the shard time to run the others; a few heavier roles get more
# through _HARD_TIMEOUT. pytest.param carries the mark per-role.
@pytest.mark.parametrize(
    "role_id",
    [
        pytest.param(rid, marks=pytest.mark.timeout(_HARD_TIMEOUT.get(rid, 1500)))
        for rid in ROLE_IDS
    ],
)
def test_role_comes_up(role_id: str, tmp_path: Path) -> None:
    role = DOCKER_ROLES[role_id]
    if role.smoke_skip:
        pytest.skip(role.smoke_skip)
    artifacts = compose_generator.render(_topology_with_deps(role_id))
    _write_project(tmp_path, artifacts)
    try:
        # Build + pull may be slow for source-built roles (caldera-lite runs
        # git clone + pip install + npm ci + npm run build on first boot). Give
        # the up itself 20 min; the HC wait that follows has its own budget.
        up = _compose(tmp_path, "up", "-d", "--wait=false", timeout=1200)
        assert up.returncode == 0, f"compose up failed: {up.stderr[-512:]}"
        has_hc = role.healthcheck is not None
        if has_hc:
            start = int((role.healthcheck or {}).get("start_period", "60s").rstrip("s"))
            retries = int((role.healthcheck or {}).get("retries", 20))
            interval = int((role.healthcheck or {}).get("interval", "5s").rstrip("s"))
            budget = start + retries * interval + 30
        else:
            # Needs to clear the 45-s settle window plus a little slack for
            # docker-inspect to answer; no HC means we cannot infer its own idea.
            budget = _NO_HC_SETTLE_S + 30
        state = _wait_healthy_or_running(tmp_path, "n1", budget, has_hc=has_hc)
        if state not in ("healthy", "running"):
            logs = _compose(tmp_path, "logs", "--no-color", "--tail", "40", "n1")
            pytest.fail(f"service state after {budget}s: {state!r}\n{(logs.stdout + logs.stderr)[-4000:]}")
    finally:
        _compose(tmp_path, "down", "-v", "--remove-orphans", timeout=180)

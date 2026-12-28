"""Docker runtime: run, inspect and tear down a lab as a Compose project.

Everything here shells out to the ``docker`` CLI. Each lab is one Compose
*project* (``lf<id>-<slug>``), recorded in ``<workspace>/.labforge-project``.
Containers, the lab network and named volumes all carry the
``com.docker.compose.project`` label, which is what teardown and verification
use, so destroy keeps working even if the compose file is gone.
"""

from __future__ import annotations

import ipaddress
import json
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_FILE = ".labforge-project"
COMPOSE_FILE = "docker-compose.yml"
_LABEL = "com.docker.compose.project"

# Oldest Compose that understands every flag we pass (--wait-timeout,
# --progress). Older versions work for most labs but are not supported.
MIN_COMPOSE = (2, 24)


def docker_available() -> bool:
    return shutil.which("docker") is not None


def _run(args: list[str], *, cwd: Path | None = None, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        timeout=timeout,
        check=False,
    )


def _parse_version(text: str) -> tuple[int, ...] | None:
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    if not match:
        return None
    return tuple(int(part) for part in match.groups(default="0"))


# The Launch dialog polls whatever calls this every 10s while it's open. Each probe is two real
# subprocess calls (`docker version`, `docker compose version`), 10s timeout apiece — on a slow or
# loaded host that is real, felt latency, repeated for as long as the dialog stays open. Docker's
# own version/daemon state does not change second to second, so a short cache removes the repeat
# cost without making a genuine state change (Docker just started) take more than a few seconds to
# be noticed.
_STATUS_TTL = 15.0
_status_cache: tuple[float, dict[str, object]] | None = None


def reset_cache() -> None:
    """Force the next runtime_status() call to probe again (the Launch dialog's Re-check)."""
    global _status_cache
    _status_cache = None


def runtime_status() -> dict[str, object]:
    """Probe the docker CLI, the daemon and Compose, cached for a few seconds. Never raises."""
    global _status_cache
    now = time.monotonic()
    if _status_cache is not None and now - _status_cache[0] < _STATUS_TTL:
        return dict(_status_cache[1])
    result = _runtime_status_uncached()
    _status_cache = (now, result)
    return dict(result)


def _runtime_status_uncached() -> dict[str, object]:
    info: dict[str, object] = {
        "docker_available": docker_available(),
        "docker_daemon": False,
        "docker_version": None,
        "compose_version": None,
        "compose_supported": False,
        "detail": None,
    }
    if not info["docker_available"]:
        info["detail"] = "docker is not on PATH on the API host"
        return info
    try:
        server = _run(["docker", "version", "--format", "{{.Server.Version}}"], timeout=10)
        if server.returncode == 0 and server.stdout.strip():
            info["docker_daemon"] = True
            info["docker_version"] = server.stdout.strip()
        else:
            info["detail"] = (server.stderr or "docker daemon is not reachable").strip().splitlines()[-1]
        compose = _run(["docker", "compose", "version", "--short"], timeout=10)
        if compose.returncode == 0:
            version = compose.stdout.strip().lstrip("v")
            info["compose_version"] = version
            parsed = _parse_version(version)
            info["compose_supported"] = bool(parsed and parsed[:2] >= MIN_COMPOSE)
        else:
            info["detail"] = info["detail"] or "docker compose v2 plugin is not installed"
    except (OSError, subprocess.TimeoutExpired) as exc:
        info["detail"] = f"docker probe failed: {exc}"
    return info


def prereq_problem() -> tuple[str, str] | None:
    """``(code, message)`` if a build cannot start, else ``None``."""
    status = runtime_status()
    if not status["docker_available"]:
        return "docker_missing", "docker is not on PATH on the API host. Install Docker Desktop or Docker Engine first."
    if not status["docker_daemon"]:
        return "docker_daemon_down", f"The Docker daemon is not reachable ({status['detail']}). Start Docker and retry."
    if status["compose_version"] is None:
        return "docker_compose_missing", "The 'docker compose' v2 plugin is not installed."
    if not status["compose_supported"]:
        return (
            "docker_compose_old",
            f"Docker Compose {status['compose_version']} is too old; "
            f"{'.'.join(map(str, MIN_COMPOSE))} or newer is required.",
        )
    return None


# ------------------------------------------------------------------ project


def read_project(workspace: Path) -> str | None:
    path = workspace / PROJECT_FILE
    if path.exists():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    return None


def install_tag(root: Path) -> str:
    """A short random id kept in the workspace root, so two LabForge installs on one Docker
    never share a project name (each would otherwise start at lab 1 and collide)."""
    path = root / ".labforge-install"
    try:
        value = path.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[a-z0-9]{4,8}", value):
            return value
    except OSError:
        pass
    value = secrets.token_hex(2)
    try:
        root.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n", encoding="utf-8")
    except OSError:
        pass
    return value


def foreign_resources(project: str) -> list[str]:
    """Containers or networks already carrying this project name before we built anything."""
    left = resources_left(project)
    return [x for kind in ("containers", "networks") for x in left[kind] if x != "<unknown>"]


def is_docker_workspace(workspace: Path) -> bool:
    return (workspace / COMPOSE_FILE).exists() and not (workspace / "Vagrantfile").exists()


def _compose_images(workspace: Path) -> list[str]:
    """Read docker-compose.yml for the images this lab actually uses.

    The owner's note on S54's cleanup container: "use one of the lab's own
    images, and try the next one if it has no shell." Containers may have
    been torn down by the time we get here, so parse the compose file rather
    than query Docker for live names. Returns images in declaration order.
    """
    import yaml  # local import keeps this module import-cheap
    compose = workspace / COMPOSE_FILE
    if not compose.exists():
        return []
    try:
        data = yaml.safe_load(compose.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return []
    out: list[str] = []
    for svc in (data.get("services") or {}).values():
        if isinstance(svc, dict) and isinstance(svc.get("image"), str):
            out.append(svc["image"])
    return out


def _available_locally(image: str) -> bool:
    try:
        proc = _run(["docker", "image", "inspect", image], timeout=10)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return proc.returncode == 0


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def force_clean_workspace(
    workspace: Path,
    *,
    workspace_root: Path | None = None,
    timeout: float = 60,
    rmtree_retries: int = 10,
) -> tuple[bool, str]:
    """Delete everything inside ``workspace`` on disk, via Docker if needed.

    Returns (ok, message). On success the folder is gone. On failure it may
    still be there; the caller should surface the lab as destroy_failed.

    Safety gate: when ``workspace_root`` is given, refuses any path that is
    not inside it. Call sites in build_runner pass the real workspace root
    so a stray or malformed path never clears files elsewhere.

    rmtree first (cheap). On Windows the daemon's log file can be held open
    for a second or two after a SIGTERM, so rmtree is retried up to
    ``rmtree_retries`` x 1 s before the Docker fallback runs; this is the
    #2 fix from the owner's part-A follow-up.

    Falls back to ``docker run --rm --network none -u 0 --entrypoint sh
    -v <path>:/w <lab image> -c 'find /w -mindepth 1 -delete'``, trying
    each of the lab's own compose-declared images in order. If none has a
    shell, returns a failure the caller surfaces as destroy_failed.
    """
    import shutil as _shutil
    import time as _time

    if not workspace.exists():
        return True, "already gone"
    if workspace_root is not None and not _is_under(workspace, workspace_root):
        return False, (
            f"refusing to clean {workspace}: it is not inside the workspace root "
            f"{workspace_root}"
        )

    # Read the compose images BEFORE rmtree. rmtree may succeed on
    # non-root-owned files (including docker-compose.yml itself) and only
    # fail on the Wazuh / samba root-owned leftovers, so by the time the
    # fallback runs the file we'd read is gone.
    images = _compose_images(workspace)

    for attempt in range(rmtree_retries + 1):
        _shutil.rmtree(workspace, ignore_errors=True)
        if not workspace.exists():
            if attempt == 0:
                return True, "removed by rmtree"
            return True, f"removed by rmtree after {attempt} retries (file was busy)"
        _time.sleep(1)

    if not docker_available():
        # On a VM lab (no Docker on the host) we can't fall back. Name the file
        # that's keeping the folder alive so the user knows what to close.
        blocker = _first_remaining_file(workspace)
        return False, (
            "docker not available for root-owned cleanup; "
            f"folder is held by a file this user cannot delete: {blocker}"
        )

    tried: list[str] = []
    for image in images:
        if not _available_locally(image):
            continue
        tried.append(image)
        ok, _note = _run_cleanup_container(workspace, image, timeout=timeout)
        if ok:
            _shutil.rmtree(workspace, ignore_errors=True)
            if not workspace.exists():
                return True, f"removed via {image}"
        # try next image
    if not tried:
        return False, f"folder is held by a file that cannot be deleted: {_first_remaining_file(workspace)}"
    return False, f"folder still present after trying {len(tried)} lab image(s): {tried}"


def _first_remaining_file(workspace: Path) -> str:
    for entry in workspace.rglob("*"):
        if entry.is_file():
            return str(entry)
    return str(workspace)


def _run_cleanup_container(
    workspace: Path, image: str, *, timeout: float
) -> tuple[bool, str]:
    mount = f"{workspace.resolve()}:/w"
    try:
        proc = _run(
            [
                "docker", "run", "--rm", "--network", "none",
                "-u", "0", "--entrypoint", "sh",
                "-v", mount, image,
                "-c", "find /w -mindepth 1 -delete",
            ],
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, "root cleanup container timed out"
    except OSError as exc:
        return False, f"could not run docker: {exc}"
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip()[-400:]
        return False, f"{image} exit {proc.returncode}: {tail}"
    return True, "ok"


def up_command(project: str, *, wait_timeout: int = 900, workspace: Path | None = None) -> list[str]:
    """``docker compose up``. With golden images in the workspace the copy step runs first."""
    command = [
        "docker", "compose", "-p", project, "--ansi", "never", "--progress", "plain",
        "up", "-d", "--wait", "--wait-timeout", str(wait_timeout), "--remove-orphans",
    ]
    if workspace is not None and (workspace / ".labforge-seeds.json").exists():
        return [sys.executable, "-m", "labforge_core.services.build_steps", str(workspace), *command]
    return command


# ------------------------------------------------------------------- status


def _parse_ps_json(text: str) -> list[dict]:
    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            return list(json.loads(text))
        except ValueError:
            return []
    rows: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def published_port(workspace: Path, service: str, container_port: int) -> int | None:
    """The loopback port that Docker published for ``service:container_port``, or None."""
    project = read_project(workspace)
    if not project:
        return None
    try:
        proc = _run(
            ["docker", "compose", "-p", project, "port", service, str(container_port)],
            cwd=workspace, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    # Output is ``<host>:<port>`` (or empty); the host is loopback in LabForge's publish mode.
    text = (proc.stdout or "").strip()
    if ":" not in text:
        return None
    try:
        return int(text.rsplit(":", 1)[1])
    except ValueError:
        return None


def ps(workspace: Path, project: str | None = None) -> list[dict]:
    """Per-container state: ``[{service, state, health, name}]``. Empty on failure."""
    project = project or read_project(workspace)
    if not project:
        return []
    try:
        proc = _run(["docker", "compose", "-p", project, "ps", "-a", "--format", "json"], cwd=workspace, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    out = []
    for row in _parse_ps_json(proc.stdout):
        out.append(
            {
                "service": row.get("Service") or row.get("Name", ""),
                "name": row.get("Name", ""),
                "state": (row.get("State") or "unknown").lower(),
                "health": (row.get("Health") or "").lower(),
                "status": row.get("Status", ""),
                "id": row.get("ID", ""),
            }
        )
    return out


def running_count(workspace: Path) -> int:
    """Number of running containers, or -1 when it cannot be determined."""
    project = read_project(workspace)
    if not project:
        return -1
    try:
        proc = _run(
            ["docker", "ps", "-q", "--filter", f"label={_LABEL}={project}", "--filter", "status=running"],
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return -1
    if proc.returncode != 0:
        return -1
    return len([ln for ln in proc.stdout.splitlines() if ln.strip()])


def healthy_running_count(workspace: Path) -> int:
    """Running containers that are not still starting or unhealthy; -1 when unknown."""
    project = read_project(workspace)
    total = running_count(workspace)
    if not project or total < 0:
        return -1
    bad = 0
    for health in ("starting", "unhealthy"):
        try:
            proc = _run(
                ["docker", "ps", "-q", "--filter", f"label={_LABEL}={project}",
                 "--filter", "status=running", "--filter", f"health={health}"],
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return -1
        if proc.returncode != 0:
            return -1
        bad += len([ln for ln in proc.stdout.splitlines() if ln.strip()])
    return max(0, total - bad)


def service_health(workspace: Path) -> dict[str, str | None]:
    """``{service: "ready" | "failed" | None}`` from ``docker compose ps -a``; empty when unknown.

    ``ready``: running and not still starting or unhealthy. ``failed``: running but unhealthy,
    or exited with a real error code. ``None``: no verdict (stopped on purpose, or mid-stop).
    """
    project = read_project(workspace)
    if not project:
        return {}
    try:
        proc = _run(["docker", "compose", "-p", project, "ps", "-a", "--format", "json"],
                    cwd=workspace, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if proc.returncode != 0:
        return {}
    text = proc.stdout.strip()
    rows: list[dict] = []
    try:
        if text.startswith("["):
            rows = list(json.loads(text))
        else:
            rows = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    except ValueError:
        return {}
    out: dict[str, str | None] = {}
    for row in rows:
        name = row.get("Service") or row.get("Name")
        if not name:
            continue
        state = str(row.get("State") or "").lower()
        health = str(row.get("Health") or "").lower()
        if state == "running":
            out[name] = "failed" if health == "unhealthy" else None if health == "starting" else "ready"
        elif state in ("exited", "dead"):
            # 0 = clean exit; 137/143 = killed by a stop. Anything else is a crash.
            code = row.get("ExitCode")
            out[name] = None if code in (0, 137, 143, None) else "failed"
        else:
            out[name] = None
    return out


def logs_tail(workspace: Path, lines: int = 50) -> list[str]:
    project = read_project(workspace)
    if not project:
        return []
    try:
        proc = _run(
            ["docker", "compose", "-p", project, "logs", "--no-color", "--tail", "6"],
            cwd=workspace,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    text = proc.stdout.strip().splitlines() if proc.returncode == 0 else []
    return text[-lines:]


# ------------------------------------------------------------------ subnets


def subnet_conflicts(cidr: str, *, own_project: str | None = None) -> list[str]:
    """Docker networks whose subnet overlaps ``cidr``, as readable strings."""
    try:
        wanted = ipaddress.ip_network(cidr, strict=False)
    except ValueError:
        return []
    try:
        ids = _run(["docker", "network", "ls", "-q"], timeout=15)
        if ids.returncode != 0 or not ids.stdout.strip():
            return []
        inspect = _run(
            [
                "docker", "network", "inspect", *ids.stdout.split(),
                "--format",
                '{{.Name}}|{{range .IPAM.Config}}{{.Subnet}} {{end}}|{{index .Labels "' + _LABEL + '"}}',
            ],
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    conflicts: list[str] = []
    for line in inspect.stdout.splitlines():
        parts = line.split("|")
        if len(parts) < 3:
            continue
        name, subnets, project = parts[0], parts[1].split(), parts[2]
        if own_project and project == own_project:
            continue
        for subnet in subnets:
            try:
                other = ipaddress.ip_network(subnet, strict=False)
            except ValueError:
                continue
            if other.version == wanted.version and wanted.overlaps(other):
                owner = f", lab project {project}" if project and project != "<no value>" else ""
                conflicts.append(f"network '{name}' ({subnet}{owner})")
    return conflicts


# ----------------------------------------------------------------- teardown


@dataclass
class TeardownResult:
    ok: bool
    steps: list[str] = field(default_factory=list)
    error: str | None = None


def resources_left(project: str) -> dict[str, list[str]]:
    """Find containers, networks and volumes left for a compose project.

    Primary lookup is the ``com.docker.compose.project`` label compose adds
    to everything it creates. A second lookup catches resources whose label
    is missing or lost: containers compose up started before being killed,
    and networks named by the ``<project>_<network-name>`` convention (the
    agent reported one of these surviving a DELETE on a build that failed
    mid-compose-up, blocking the CIDR for a rebuild). Entries are deduped
    by id.
    """
    left: dict[str, list[str]] = {"containers": [], "networks": [], "volumes": []}
    queries = {
        "containers": ["docker", "ps", "-aq", "--filter", f"label={_LABEL}={project}"],
        "networks": ["docker", "network", "ls", "-q", "--filter", f"label={_LABEL}={project}"],
        "volumes": ["docker", "volume", "ls", "-q", "--filter", f"label={_LABEL}={project}"],
    }
    for kind, cmd in queries.items():
        try:
            proc = _run(cmd, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            left[kind] = ["<unknown>"]
            continue
        if proc.returncode != 0:
            left[kind] = ["<unknown>"]
            continue
        left[kind] = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]

    # Name-based fallback for networks: compose names a project's networks
    # `<project>_<name>` so an exact prefix match pulls in anything the
    # label query missed (interrupted creation, label stripped, ...).
    name_filter = ["docker", "network", "ls", "-q", "--filter", f"name=^{project}_"]
    try:
        proc = _run(name_filter, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        pass
    else:
        if proc.returncode == 0:
            for nid in (ln.strip() for ln in proc.stdout.splitlines()):
                if nid and nid not in left["networks"] and left["networks"] != ["<unknown>"]:
                    left["networks"].append(nid)

    # Same fallback for containers: compose names them `<project>-<svc>-<n>`.
    name_filter = ["docker", "ps", "-aq", "--filter", f"name=^{project}-"]
    try:
        proc = _run(name_filter, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        pass
    else:
        if proc.returncode == 0:
            for cid in (ln.strip() for ln in proc.stdout.splitlines()):
                if cid and cid not in left["containers"] and left["containers"] != ["<unknown>"]:
                    left["containers"].append(cid)

    return left


def _force_remove(project: str) -> None:
    """Label + name based cleanup used when ``compose down`` is not enough."""
    leftovers = resources_left(project)
    for cid in leftovers["containers"]:
        if cid != "<unknown>":
            _run(["docker", "rm", "-f", "-v", cid], timeout=60)
    for nid in leftovers["networks"]:
        if nid != "<unknown>":
            _run(["docker", "network", "rm", nid], timeout=30)
    for vid in leftovers["volumes"]:
        if vid != "<unknown>":
            _run(["docker", "volume", "rm", "-f", vid], timeout=30)


def teardown(workspace: Path, project: str | None = None, *, timeout: float = 180) -> TeardownResult:
    """Stop and remove containers, network and volumes, then verify nothing is left."""
    project = project or read_project(workspace)
    result = TeardownResult(ok=False)
    if not project:
        result.error = "no .labforge-project file in the workspace, cannot tell which Compose project to remove"
        return result
    if not docker_available():
        result.error = "docker is not on PATH on the API host"
        return result

    if (workspace / COMPOSE_FILE).exists():
        try:
            proc = _run(
                ["docker", "compose", "-p", project, "down", "-v", "--remove-orphans", "-t", "10"],
                cwd=workspace,
                timeout=timeout,
            )
            result.steps.append(f"compose down exit {proc.returncode}")
            if proc.returncode != 0:
                result.steps.append((proc.stderr or proc.stdout).strip()[-400:])
        except subprocess.TimeoutExpired:
            result.steps.append("compose down timed out")
        except OSError as exc:
            result.error = f"could not run docker: {exc}"
            return result

    # Always sweep by label + name after compose down, even on exit 0.
    # If the shim was killed mid-compose-up (see the failed-status
    # heartbeat bug on slow builds) compose's own state can be ahead of
    # what it reports; the sweep catches any surviving network, which is
    # the case that bites hardest since the CIDR blocks a rebuild.
    left = resources_left(project)
    if any(left.values()):
        result.steps.append("force-removing leftover resources")
        _force_remove(project)
        left = resources_left(project)

    remaining = {kind: ids for kind, ids in left.items() if ids}
    if remaining:
        result.error = "resources still present after teardown: " + ", ".join(
            f"{len(ids)} {kind}" for kind, ids in remaining.items()
        )
        return result
    result.ok = True
    return result


def halt(workspace: Path, project: str | None = None, *, timeout: float = 240) -> TeardownResult:
    """Stop the containers but keep the network, volumes and workspace.

    Windows guests get a minute to shut down cleanly so their disk survives.
    ``resume`` (``up_command``) brings the same lab back with its data.
    """
    project = project or read_project(workspace)
    result = TeardownResult(ok=False)
    if not project:
        result.error = "no .labforge-project file in the workspace, cannot tell which Compose project to stop"
        return result
    if not docker_available():
        result.error = "docker is not on PATH on the API host"
        return result
    try:
        proc = _run(
            ["docker", "compose", "-p", project, "stop", "-t", "60"],
            cwd=workspace,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        result.error = "docker compose stop timed out"
        return result
    except OSError as exc:
        result.error = f"could not run docker: {exc}"
        return result
    result.steps.append(f"compose stop exit {proc.returncode}")
    if proc.returncode != 0:
        result.error = (proc.stderr or proc.stdout).strip()[-300:] or "docker compose stop failed"
        return result
    if running_count(workspace) > 0:
        result.error = "some containers are still running after docker compose stop"
        return result
    result.ok = True
    return result


def pause(workspace: Path, project: str | None = None, *, timeout: float = 60) -> TeardownResult:
    """Freeze every container's processes in place (SIGSTOP via the cgroup
    freezer) without stopping them — ``docker compose pause``.

    This is a different trade-off than a Vagrant VM's ``suspend`` (which
    saves real guest RAM state to disk and powers the VM off): a paused
    container stays fully resident in memory the whole time, using no CPU
    but still holding its RAM, and ``unpause`` is near-instant since
    nothing has to reboot or restore anything. Still meaningfully
    different from ``stop``+``up`` (no container restart, no re-attach,
    processes resume exactly where they were, mid-syscall and all).
    """
    project = project or read_project(workspace)
    result = TeardownResult(ok=False)
    if not project:
        result.error = "no .labforge-project file in the workspace, cannot tell which Compose project to pause"
        return result
    if not docker_available():
        result.error = "docker is not on PATH on the API host"
        return result
    try:
        proc = _run(["docker", "compose", "-p", project, "pause"], cwd=workspace, timeout=timeout)
    except subprocess.TimeoutExpired:
        result.error = "docker compose pause timed out"
        return result
    except OSError as exc:
        result.error = f"could not run docker: {exc}"
        return result
    result.steps.append(f"compose pause exit {proc.returncode}")
    if proc.returncode != 0:
        result.error = (proc.stderr or proc.stdout).strip()[-300:] or "docker compose pause failed"
        return result
    result.ok = True
    return result


def unpause(workspace: Path, project: str | None = None, *, timeout: float = 60) -> TeardownResult:
    """Resume containers frozen by ``pause`` — ``docker compose unpause``."""
    project = project or read_project(workspace)
    result = TeardownResult(ok=False)
    if not project:
        result.error = "no .labforge-project file in the workspace, cannot tell which Compose project to resume"
        return result
    if not docker_available():
        result.error = "docker is not on PATH on the API host"
        return result
    try:
        proc = _run(["docker", "compose", "-p", project, "unpause"], cwd=workspace, timeout=timeout)
    except subprocess.TimeoutExpired:
        result.error = "docker compose unpause timed out"
        return result
    except OSError as exc:
        result.error = f"could not run docker: {exc}"
        return result
    result.steps.append(f"compose unpause exit {proc.returncode}")
    if proc.returncode != 0:
        result.error = (proc.stderr or proc.stdout).strip()[-300:] or "docker compose unpause failed"
        return result
    result.ok = True
    return result


_SERVICE_VERBS = ("start", "stop", "pause", "unpause", "restart")


def service_state(workspace: Path, service: str) -> str | None:
    """Compose state of one machine (``running``, ``paused``, ``exited``...), or None if it is not in this lab."""
    for row in ps(workspace):
        if row["service"] == service:
            return str(row["state"])
    return None


def service_action(
    workspace: Path, verb: str, service: str, project: str | None = None, *, timeout: float = 90
) -> TeardownResult:
    """Run ``docker compose <verb> <service>`` for ONE machine, leaving the rest of the lab alone.

    ``verb`` is one of start, stop, pause or unpause.
    """
    result = TeardownResult(ok=False)
    if verb not in _SERVICE_VERBS:
        result.error = f"unknown action {verb!r}"
        return result
    project = project or read_project(workspace)
    if not project:
        result.error = "no .labforge-project file in the workspace, cannot tell which Compose project this is"
        return result
    if not docker_available():
        result.error = "docker is not on PATH on the API host"
        return result
    try:
        proc = _run(["docker", "compose", "-p", project, verb, service], cwd=workspace, timeout=timeout)
    except subprocess.TimeoutExpired:
        result.error = f"docker compose {verb} {service} timed out"
        return result
    except OSError as exc:
        result.error = f"could not run docker: {exc}"
        return result
    result.steps.append(f"compose {verb} {service} exit {proc.returncode}")
    if proc.returncode != 0:
        result.error = (proc.stderr or proc.stdout).strip()[-300:] or f"docker compose {verb} {service} failed"
        return result
    result.ok = True
    return result


def snapshot_lab(workspace: Path, label: str, *, timeout: float = 30) -> dict:
    """Snapshot every running container of this lab as a docker image.

    For each container in the lab's compose project this calls ``docker commit`` and writes
    the resulting image as ``labforge-snap/<project>-<service>:<label>``. Returns a dict with
    ``snapshots`` (one entry per service: service, image, id) and ``errors`` (service, detail
    for anything that failed; a half-successful snapshot still returns 200 so the student can
    try again on the failed services without losing the good ones).
    """
    project = read_project(workspace)
    if not project:
        return {"snapshots": [], "errors": [{"service": "", "detail": "no .labforge-project"}]}
    if not docker_available():
        return {"snapshots": [], "errors": [{"service": "", "detail": "docker is not on PATH"}]}
    rows = ps(workspace)
    if not rows:
        return {"snapshots": [], "errors": [{"service": "", "detail": "no containers in this lab"}]}
    safe_label = re.sub(r"[^A-Za-z0-9._-]", "-", label).strip("-") or "stage"
    snapshots: list[dict] = []
    errors: list[dict] = []
    for row in rows:
        service = row.get("service") or ""
        name = row.get("name") or ""
        if not name:
            continue
        image = f"labforge-snap/{project}-{service}:{safe_label}"
        try:
            proc = _run(["docker", "commit", name, image], timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append({"service": service, "detail": str(exc)})
            continue
        if proc.returncode != 0:
            errors.append({"service": service, "detail": (proc.stderr or "").strip() or "docker commit failed"})
            continue
        snapshots.append({"service": service, "image": image, "id": proc.stdout.strip()})
    return {"snapshots": snapshots, "errors": errors}

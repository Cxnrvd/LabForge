"""Snapshots of one machine, and taking a machine out of a lab.

VM labs use ``vagrant snapshot``. Docker labs save the container's files as a local image
(``docker commit``), so a Docker snapshot holds disk changes but not running memory.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from labforge_core.services import build_runner, docker_runtime
from labforge_core.services.machine_ops import (
    MachineOpError,
    _require_created,
    _tail,
    _vagrant,
    check_hostname,
)

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$")
_OVERRIDE = "snapshot-override.yml"


def check_snapshot_name(name: str) -> str:
    if not _NAME_RE.match(name):
        raise MachineOpError("Snapshot names use letters, numbers, dots, dashes and underscores, up to 41 characters")
    return name


def _repo(project: str, hostname: str) -> str:
    return f"labforge-snap/{project.lower()}-{hostname.lower()}"


def _docker(workspace: Path, args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    if not docker_runtime.docker_available():
        raise MachineOpError("docker is not on PATH on the API host")
    try:
        return docker_runtime._run(["docker", *args], cwd=workspace, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise MachineOpError(f"docker {args[0]} timed out") from exc
    except OSError as exc:
        raise MachineOpError(str(exc)) from exc


def _project(workspace: Path) -> str:
    project = docker_runtime.read_project(workspace)
    if not project:
        raise MachineOpError("This workspace has no Compose project, so snapshots are not possible")
    return project


def parse_vagrant_list(text: str) -> list[dict[str, str]]:
    """``vagrant snapshot list`` prints one name per line, with ``==>`` lines for notices."""
    out: list[dict[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("==>") or line.lower().startswith("no snapshots"):
            continue
        out.append({"name": line, "created": ""})
    return out


def parse_image_list(text: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        tag = str(row.get("Tag") or "")
        if tag and tag != "<none>":
            out.append({"name": tag, "created": str(row.get("CreatedAt") or "")})
    return out


def list_snapshots(workspace: Path, hostname: str, *, use_docker: bool) -> list[dict[str, str]]:
    check_hostname(hostname)
    if use_docker:
        proc = _docker(workspace, ["image", "ls", _repo(_project(workspace), hostname), "--format", "{{json .}}"], timeout=30)
        return parse_image_list(proc.stdout or "") if proc.returncode == 0 else []
    if not build_runner.machine_created(workspace, hostname):
        return []
    proc = _vagrant(workspace, ["snapshot", "list", hostname], timeout=60)
    return parse_vagrant_list(proc.stdout or "") if proc.returncode == 0 else []


def take(workspace: Path, hostname: str, name: str, *, use_docker: bool) -> None:
    check_hostname(hostname)
    check_snapshot_name(name)
    if name in {s["name"] for s in list_snapshots(workspace, hostname, use_docker=use_docker)}:
        raise MachineOpError(f"{hostname} already has a snapshot called {name}")
    if use_docker:
        project = _project(workspace)
        found = _docker(workspace, ["compose", "-p", project, "ps", "-q", hostname], timeout=30)
        cid = (found.stdout or "").strip().splitlines()[:1]
        if found.returncode != 0 or not cid:
            raise MachineOpError(f"{hostname} is not running, so there is nothing to snapshot")
        proc = _docker(workspace, ["commit", "--pause=false", cid[0], f"{_repo(project, hostname)}:{name}"], timeout=300)
    else:
        _require_created(workspace, hostname)
        proc = _vagrant(workspace, ["snapshot", "save", hostname, name], timeout=600)
    if proc.returncode != 0:
        raise MachineOpError(_tail(proc) or f"Could not snapshot {hostname}")


def restore(workspace: Path, hostname: str, name: str, *, use_docker: bool) -> None:
    check_hostname(hostname)
    check_snapshot_name(name)
    if name not in {s["name"] for s in list_snapshots(workspace, hostname, use_docker=use_docker)}:
        raise MachineOpError(f"{hostname} has no snapshot called {name}")
    if use_docker:
        project = _project(workspace)
        image = f"{_repo(project, hostname)}:{name}"
        override = workspace / _OVERRIDE
        override.write_text(f"services:\n  {hostname}:\n    image: {json.dumps(image)}\n", encoding="utf-8")
        try:
            proc = _docker(
                workspace,
                ["compose", "-p", project, "-f", "docker-compose.yml", "-f", _OVERRIDE,
                 "up", "-d", "--force-recreate", "--no-deps", "--no-build", hostname],
                timeout=300,
            )
        finally:
            override.unlink(missing_ok=True)
    else:
        _require_created(workspace, hostname)
        proc = _vagrant(workspace, ["snapshot", "restore", hostname, name, "--no-provision"], timeout=900)
    if proc.returncode != 0:
        raise MachineOpError(_tail(proc) or f"Could not restore {hostname}")


def delete(workspace: Path, hostname: str, name: str, *, use_docker: bool) -> None:
    check_hostname(hostname)
    check_snapshot_name(name)
    if use_docker:
        proc = _docker(workspace, ["image", "rm", f"{_repo(_project(workspace), hostname)}:{name}"], timeout=60)
    else:
        _require_created(workspace, hostname)
        proc = _vagrant(workspace, ["snapshot", "delete", hostname, name], timeout=300)
    if proc.returncode != 0:
        raise MachineOpError(_tail(proc) or f"Could not delete snapshot {name}")


def remove_machine(workspace: Path, hostname: str, *, use_docker: bool) -> None:
    """Destroy one machine and its snapshots. The topology file is updated by the caller."""
    check_hostname(hostname)
    if use_docker:
        project = _project(workspace)
        proc = _docker(workspace, ["compose", "-p", project, "rm", "-sf", hostname], timeout=120)
        if proc.returncode != 0:
            raise MachineOpError(_tail(proc) or f"Could not remove {hostname}")
        for snap in list_snapshots(workspace, hostname, use_docker=True):
            _docker(workspace, ["image", "rm", f"{_repo(project, hostname)}:{snap['name']}"], timeout=60)
        return
    proc = _vagrant(workspace, ["destroy", "-f", hostname], timeout=300)
    if proc.returncode != 0:
        raise MachineOpError(_tail(proc) or f"vagrant destroy {hostname} failed")


def drop_from_topology(workspace: Path, hostname: str, *, dry_run: bool = False) -> bool:
    """Take the machine and its connections out of ``topology.json``. True when it was there.

    With ``dry_run`` nothing is written, but the same checks run."""
    path = workspace / "topology.json"
    if not path.exists():
        return False
    data = json.loads(path.read_text(encoding="utf-8"))
    ids = {n["id"] for n in data.get("nodes", [])
           if (n.get("config") or {}).get("hostname") == hostname or n.get("label") == hostname}
    if not ids:
        return False
    if len(ids) >= len(data["nodes"]):
        raise MachineOpError("A lab needs at least one machine, so the last one cannot be removed")
    if dry_run:
        return True
    data["nodes"] = [n for n in data["nodes"] if n["id"] not in ids]
    data["edges"] = [e for e in data.get("edges", []) if e.get("source") not in ids and e.get("target") not in ids]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return True

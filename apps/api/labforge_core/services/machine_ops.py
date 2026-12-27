"""Things you do to one running machine from the monitor: restart, re-run provisioning,
move a file in or out, and read how busy it is.

Every function takes the lab's workspace and works the same for Docker and VM labs: the
commands run inside the machine through ``pack_verify.run_in_machine`` (container exec or SSH).
"""

from __future__ import annotations

import base64
import binascii
import json
import posixpath
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any

from labforge_core.services import docker_runtime, pack_verify

# Files travel inside the command line, so they stay small. Bigger files belong in a pack or a mirror.
MAX_UPLOAD_BYTES = 512 * 1024
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024

_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")


class MachineOpError(RuntimeError):
    """The action could not be done. The message is fit to show the user."""


def check_hostname(hostname: str) -> str:
    if not _HOST_RE.match(hostname):
        raise MachineOpError(f"{hostname!r} is not a machine name")
    return hostname


def clean_remote_path(path: str) -> str:
    """An absolute path with no tricks: no NUL, no newline, no `..`."""
    if not path.startswith("/") or "\x00" in path or "\n" in path or len(path) > 400:
        raise MachineOpError("Use an absolute path such as /tmp/report.txt")
    norm = posixpath.normpath(path)
    if ".." in path.split("/") or norm == "/":
        raise MachineOpError("That path is not allowed")
    return norm


def upload(workspace: Path, hostname: str, dest_dir: str, filename: str, data: bytes, *, use_docker: bool) -> str:
    """Put a file in a machine's folder. Returns the full path written."""
    check_hostname(hostname)
    if len(data) > MAX_UPLOAD_BYTES:
        raise MachineOpError(f"Files over {MAX_UPLOAD_BYTES // 1024} KB are too big to drop in here")
    if not filename or "/" in filename or filename in (".", "..") or "\x00" in filename or "\n" in filename:
        raise MachineOpError("That file name is not allowed")
    folder = clean_remote_path(dest_dir)
    target = posixpath.join(folder, filename)
    payload = base64.b64encode(data).decode()
    script = (
        f"mkdir -p {shlex.quote(folder)} && "
        f"echo {payload} | base64 -d > {shlex.quote(target)} && echo written\n"
    )
    proc = _run(workspace, hostname, script, use_docker=use_docker, timeout=60)
    if proc.returncode != 0 or "written" not in (proc.stdout or ""):
        raise MachineOpError(_tail(proc) or f"Could not write {target} on {hostname}")
    return target


def download(workspace: Path, hostname: str, path: str, *, use_docker: bool) -> bytes:
    """Read a file out of a machine."""
    check_hostname(hostname)
    target = clean_remote_path(path)
    script = (
        f"[ -f {shlex.quote(target)} ] || {{ echo 'no such file' >&2; exit 3; }}\n"
        f"[ \"$(wc -c < {shlex.quote(target)})\" -le {MAX_DOWNLOAD_BYTES} ] || {{ echo 'file is too big' >&2; exit 4; }}\n"
        f"base64 < {shlex.quote(target)}\n"
    )
    proc = _run(workspace, hostname, script, use_docker=use_docker, timeout=120)
    if proc.returncode == 3:
        raise MachineOpError(f"{target} does not exist on {hostname}")
    if proc.returncode == 4:
        raise MachineOpError(f"{target} is over {MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB")
    if proc.returncode != 0:
        raise MachineOpError(_tail(proc) or f"Could not read {target}")
    try:
        return base64.b64decode("".join((proc.stdout or "").split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise MachineOpError("The machine sent back something that is not a file") from exc


def restart(workspace: Path, hostname: str, *, use_docker: bool) -> None:
    check_hostname(hostname)
    if use_docker:
        result = docker_runtime.service_action(workspace, "restart", hostname)
        if not result.ok:
            raise MachineOpError(result.error or f"Could not restart {hostname}")
        return
    _require_created(workspace, hostname)
    proc = _vagrant(workspace, ["reload", hostname, "--no-provision"], timeout=300)
    if proc.returncode != 0:
        raise MachineOpError(_tail(proc) or f"vagrant reload {hostname} failed")


def reprovision(workspace: Path, hostname: str, *, use_docker: bool) -> None:
    """Run the machine's setup again: pack installs and roles, from the files already in the workspace."""
    check_hostname(hostname)
    if use_docker:
        project = docker_runtime.read_project(workspace)
        if not project:
            raise MachineOpError("This workspace has no Compose project, so there is nothing to re-run")
        proc = docker_runtime._run(
            ["docker", "compose", "-p", project, "up", "-d", "--force-recreate", "--no-deps", hostname],
            cwd=workspace, timeout=600,
        )
        if proc.returncode != 0:
            raise MachineOpError(_tail(proc) or f"Could not re-create {hostname}")
        return
    _require_created(workspace, hostname)
    proc = _vagrant(workspace, ["provision", hostname], timeout=900)
    if proc.returncode != 0:
        raise MachineOpError(_tail(proc) or f"vagrant provision {hostname} failed")


def _require_created(workspace: Path, hostname: str) -> None:
    """A Vagrant command for a machine that is still being copied would delete the copy."""
    from labforge_core.services import build_runner

    if not build_runner.machine_created(workspace, hostname):
        raise MachineOpError(f"{hostname} has not been created yet")


def _vagrant(workspace: Path, args: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
    from labforge_core.services import build_runner

    try:
        return build_runner._run_killtree(["vagrant", *args], cwd=str(workspace), timeout=timeout)
    except FileNotFoundError as exc:
        raise MachineOpError("vagrant is not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise MachineOpError(f"vagrant {args[0]} timed out") from exc


def _run(workspace: Path, hostname: str, script: str, *, use_docker: bool, timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        return pack_verify.run_in_machine(workspace, hostname, script, use_docker=use_docker, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise MachineOpError(f"{hostname} did not answer in time") from exc
    except OSError as exc:
        raise MachineOpError(str(exc)) from exc


def _tail(proc: subprocess.CompletedProcess[str]) -> str:
    return ((proc.stderr or "") + (proc.stdout or "")).strip()[-300:]


# ---------------------------------------------------------------- load


def parse_docker_stats(text: str, *, by_container: bool = False) -> dict[str, dict[str, float]]:
    """``docker stats --no-stream --format '{{json .}}'`` lines -> service name -> cpu and ram percent.

    The service name is the Compose service label when present, else the container name with the
    project prefix and index stripped (``lab-web01-1`` -> ``web01``).
    """
    out: dict[str, dict[str, float]] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            row: dict[str, Any] = json.loads(line)
        except ValueError:
            continue
        name = str(row.get("Name") or "")
        m = re.match(r"^.+?[-_](.+)[-_]\d+$", name)
        service = name if by_container else (m.group(1) if m else name)
        try:
            cpu = float(str(row.get("CPUPerc", "0")).rstrip("%") or 0)
            mem = float(str(row.get("MemPerc", "0")).rstrip("%") or 0)
        except ValueError:
            continue
        out[service] = {"cpu": round(cpu, 1), "ram": round(mem, 1)}
    return out


def docker_load(workspace: Path) -> dict[str, dict[str, float]]:
    """CPU and RAM percent for each running container of a Docker lab, by machine name. Empty when Docker is not reachable."""
    project = docker_runtime.read_project(workspace)
    if not project or not docker_runtime.docker_available():
        return {}
    try:
        listing = docker_runtime._run(
            ["docker", "ps", "--filter", f"label=com.docker.compose.project={project}", "--format",
             '{{.Names}} {{.Label "com.docker.compose.service"}}'],
            cwd=workspace, timeout=15)
        service_of = dict(line.split(None, 1) for line in (listing.stdout or "").splitlines() if len(line.split(None, 1)) == 2)
        if listing.returncode != 0 or not service_of:
            return {}
        stats = docker_runtime._run(
            ["docker", "stats", "--no-stream", "--format", "{{json .}}", *service_of], cwd=workspace, timeout=20)
    except (subprocess.TimeoutExpired, OSError):
        return {}
    if stats.returncode != 0:
        return {}
    by_name = parse_docker_stats(stats.stdout or "", by_container=True)
    return {svc.strip(): by_name[name] for name, svc in service_of.items() if name in by_name}


_LOAD_SCRIPT = r"""
read -r _ a b c d e f g _ < /proc/stat; sleep 1; read -r _ a2 b2 c2 d2 e2 f2 g2 _ < /proc/stat
t1=$((a+b+c+d+e+f+g)); t2=$((a2+b2+c2+d2+e2+f2+g2)); i1=$((d+e)); i2=$((d2+e2))
dt=$((t2-t1)); [ "$dt" -gt 0 ] || dt=1
echo "cpu $(( 100*(dt-(i2-i1))/dt ))"
awk '/MemTotal/{t=$2}/MemAvailable/{a=$2}END{if(t>0)print "ram", int(100*(t-a)/t)}' /proc/meminfo
"""


def parse_load(text: str) -> dict[str, float] | None:
    vals: dict[str, float] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] in ("cpu", "ram"):
            try:
                vals[parts[0]] = float(parts[1])
            except ValueError:
                return None
    return vals if set(vals) == {"cpu", "ram"} else None


def vm_load(workspace: Path, hostnames: list[str]) -> dict[str, dict[str, float]]:
    """CPU and RAM percent for each running Linux VM, read over SSH. Machines that do not answer are left out."""
    out: dict[str, dict[str, float]] = {}
    for host in hostnames:
        try:
            proc = _run(workspace, host, _LOAD_SCRIPT, use_docker=False, timeout=15)
        except MachineOpError:
            continue
        got = parse_load(proc.stdout or "") if proc.returncode == 0 else None
        if got:
            out[host] = got
    return out


def run_command(workspace: Path, hostname: str, command: str, *, use_docker: bool) -> dict[str, Any]:
    """Run one shell command inside a machine (the guide's "Run on kali"). Same reach as the console."""
    check_hostname(hostname)
    if not command.strip() or len(command) > 2000 or "\x00" in command:
        raise MachineOpError("That command is empty or too long")
    proc = _run(workspace, hostname, command + "\n", use_docker=use_docker, timeout=60)
    return {"exit_code": proc.returncode, "output": ((proc.stdout or "") + (proc.stderr or ""))[-6000:]}

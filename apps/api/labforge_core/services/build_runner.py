"""In-app Build Lab runner.

The web Build button POSTs the canvas topology here. We:
  1. Create the Lab row first, so the lab id (not its name) keys everything
     that follows: workspace directory, Compose project, process sentinels.
  2. Generate the bundle straight to disk (no zip round-trip): a Vagrantfile
     for the VM providers, a docker-compose project for ``provider: docker``.
  3. Spawn ``vagrant up`` / ``docker compose up --wait`` as a detached
     subprocess writing combined stdout+stderr to ``<workspace>/build.log``.
     A sentinel file ``.build.exit`` carries the eventual exit code.
  4. Spawn the heartbeat daemon so the dashboard sees per-VM / per-container
     state once things come up.

The runner returns immediately. The /labs/{id}/build/log endpoint tails
the log; the /labs/{id}/build/status endpoint reads the sentinel.

Lifecycle rules
---------------
* A workspace belongs to exactly one lab row and is never reused, so a second
  Build can no longer wipe the directory a running build is still using.
* Building a topology whose name matches a live lab is refused (``LabExistsError``)
  unless the caller asks to ``replace`` it, which performs a real teardown first.
* ``destroy_lab`` removes the VMs/containers first, verifies they are gone, and
  only then deletes the workspace. If teardown fails the lab is kept so the user
  can see it and retry.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import gzip
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from labforge_schema import LabConfig, Provider
from sqlmodel import Session, select

from labforge_core.models import Lab, purge_lab_rows
from labforge_core.services import (
    boxes,
    docker_runtime,
    hostenv,
    images,
    lab_gateway,
    preflight,
    template_guide,
    vmnet_profile,
)
from labforge_core.services import workspace as workspace_store
from labforge_core.services.compose_generator import (
    build_bundle,
    coverage_from_fallback_notes,
    has_slow_first_boot_roles,
    has_windows_guests,
    host_port_free,
    project_name,
)
from labforge_core.services.generator import BOX_MAP, generate_artifacts, vagrant_provider_name
from labforge_core.settings import get_settings

BUILD_LOG = "build.log"
BUILD_EXIT = ".build.exit"
BUILD_PID = ".build.pid"
BUILD_ABORTED = ".build.aborted"
BUILD_ONLY = ".build.only"  # the last run was for this one machine
DAEMON_PID = ".labforge-daemon.pid"

# Lab statuses that mean "something may be running or still starting".
ACTIVE_STATUSES = ("building", "running", "partial")

_LOGGER = logging.getLogger("labforge.build_runner")

# Serialises "is there already a live lab with this name? -> create the row".
# The API runs as one process, so a process-local lock is enough.
_CREATE_LOCK = threading.Lock()
_LAB_LOCKS: dict[int, threading.Lock] = {}
_LAB_LOCKS_GUARD = threading.Lock()


def _lab_lock(lab_id: int) -> threading.Lock:
    with _LAB_LOCKS_GUARD:
        return _LAB_LOCKS.setdefault(lab_id, threading.Lock())


# One lock per (workspace, hostname) so concurrent calls against the SAME VM
# (the webinar dashboard's 20s node-log polling, a scenario-switch click, a
# wazuh-password fetch, all landing around the same time) queue instead of
# running in parallel — different VMs are unaffected. Found necessary against
# a live lab: with no serialization here, overlapping `vagrant ssh` calls plus
# the Windows process-tree leak below piled up a couple dozen orphaned
# vagrant.exe/ruby.exe processes within a couple of minutes, which then
# garbled/slowed every subsequent call (a scenario switch that actually
# succeeded on the VM was reported as a false-negative "unknown error").
_GUEST_LOCKS: dict[tuple[str, str], threading.Lock] = {}
_GUEST_LOCKS_GUARD = threading.Lock()


def _guest_lock(workspace: Path, hostname: str) -> threading.Lock:
    key = (str(workspace), hostname)
    with _GUEST_LOCKS_GUARD:
        return _GUEST_LOCKS.setdefault(key, threading.Lock())


# Commands running right now, by process id, with the folder they run in. A lab that is being
# deleted must not leave one behind: see _end_commands_in.
_RUNNING: dict[int, str] = {}


def _kill_tree(pid: int) -> None:
    if hostenv.is_windows():
        subprocess.call(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)  # type: ignore[attr-defined,unused-ignore]


def _end_commands_in(workspace: Path) -> None:
    """End the commands LabForge still runs in this folder.

    A new lab can get the same folder a moment later. A `vagrant` that started for the old lab
    then finds a machine it thinks is gone, and empties the folder of the new one (see
    machine_created).
    """
    for pid, cwd in list(_RUNNING.items()):
        if cwd == str(workspace):
            _kill_tree(pid)


def machine_created(workspace: Path, hostname: str) -> bool:
    """True once Vagrant has written down that this machine exists.

    Vagrant deletes everything under ``.vagrant/machines/<name>/<provider>`` when it loads a
    machine that has no id. While `vagrant up` is still making the copy there is no id yet, so
    any other `vagrant` command for that machine (ssh, ssh-config, snapshot list) deletes the
    copy, and the build ends with "No such file or directory ... .vmx". Ask this first.
    """
    try:
        ids = list((workspace / ".vagrant" / "machines" / hostname).glob("*/id"))
        return any(f.read_text(encoding="utf-8", errors="replace").strip() for f in ids)
    except OSError:
        return False


def _run_killtree(
    argv: list[str], *, cwd: str | None = None, timeout: float,
) -> subprocess.CompletedProcess:
    """Like ``subprocess.run(argv, timeout=timeout)``, but a timeout actually
    kills the whole process tree instead of leaking it.

    Plain ``subprocess.run(..., timeout=N)`` calls ``Popen.kill()`` on
    ``TimeoutExpired``, which on Windows is ``TerminateProcess()`` on the
    immediate child only — for every call here that child is ``vagrant.exe``,
    which has already spawned a ``ruby.exe`` (and, underneath that, an
    ssh/plink client) by the time it's killed. Those survive as orphans.
    `stop_build` already solved this the right way for the build shim
    (`taskkill /T` on Windows, `killpg` on POSIX) — this reuses the same
    pattern for every other place that shells out to `vagrant`/`vagrant ssh`.
    """
    proc = subprocess.Popen(
        argv, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace",
        start_new_session=not hostenv.is_windows(),
    )
    if cwd:
        _RUNNING[proc.pid] = cwd
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc.pid)
        with contextlib.suppress(Exception):
            proc.communicate(timeout=5)
        raise
    finally:
        _RUNNING.pop(proc.pid, None)
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


class BuildPrereqError(RuntimeError):
    """Vagrant/Docker isn't installed, not running, wrong version, etc."""

    def __init__(self, message: str, code: str = "vagrant_missing") -> None:
        super().__init__(message)
        self.code = code


class LabExistsError(RuntimeError):
    """A live lab already exists for this topology name."""

    def __init__(self, lab_ids: list[int], name: str) -> None:
        super().__init__(
            f"A lab named '{name}' already exists (id {', '.join(map(str, lab_ids))}). "
            "Destroy it first, or build with replace to tear it down and start over."
        )
        self.lab_ids = lab_ids


class SubnetConflictError(RuntimeError):
    """The lab network overlaps one that already exists on the Docker host."""


class HaltFailed(RuntimeError):
    """Stopping or resuming a lab failed; the message says why."""


class DestroyFailed(RuntimeError):
    """Teardown could not be verified; the lab was left in place."""


def _utcnow() -> datetime:
    """Aware UTC now, without the deprecated ``datetime.utcnow()`` call.

    The DB column type (``UTCDateTime``) rejects naive datetimes, so this must stay aware."""
    return datetime.now(UTC)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-") or "lab"


def vagrant_available() -> bool:
    return shutil.which("vagrant") is not None


def runtime_of(workspace: Path) -> str:
    """``"docker"`` or ``"vagrant"``, decided by what is in the workspace."""
    return "docker" if docker_runtime.is_docker_workspace(workspace) else "vagrant"


def _write_artifacts(
    topology: LabConfig,
    workspace: Path,
    box_overrides: dict | None = None,
    *,
    box_architectures: dict | None = None,
    lab_id: int | None = None,
) -> list[str]:
    """Write the Vagrant project; returns the generator's warnings (roles with no curated
    installer, CVEs that are a stub or notes-only), the same shape as _write_docker_bundle's."""
    # NAT pinning only works on the build path (host context available).
    # Download zips call generate_zip without this, so they get the plain
    # Vagrantfile without base_mac/base_address.
    nat_subnet: str | None = None
    nat_prefix: int | None = None
    if topology.provider is Provider.VMWARE:
        try:
            from labforge_core.services.vmnet_profile import discover_host_vmnets
            for vnet in discover_host_vmnets():
                if vnet.name == "vmnet8" and vnet.role == "nat":
                    nat_subnet, nat_prefix = vnet.subnet, vnet.prefix
                    break
        except Exception:
            pass
    artifacts = generate_artifacts(
        topology,
        box_overrides=box_overrides,
        box_architectures=box_architectures,
        lab_id=lab_id,
        host_nat_subnet=nat_subnet,
        host_nat_prefix=nat_prefix,
    )
    workspace.mkdir(parents=True, exist_ok=True)
    # LF endings everywhere: these scripts run inside Linux guests, where a
    # CRLF shebang fails with "bad interpreter", even if the API runs on Windows.
    hostenv.write_guest_file(workspace / "Vagrantfile", artifacts.vagrantfile)
    provision_dir = workspace / "provision"
    provision_dir.mkdir(exist_ok=True)
    for filename, body in artifacts.provisioner_scripts.items():
        hostenv.write_guest_file(provision_dir / filename, body)
    if artifacts.hosts_file:
        hostenv.write_guest_file(workspace / "hosts", artifacts.hosts_file)
    if artifacts.readme:
        hostenv.write_guest_file(workspace / "README.md", artifacts.readme)
    hostenv.write_guest_file(workspace / "topology.json", topology.model_dump_json(indent=2))
    template_guide.copy_into(topology.id, workspace)
    _write_pack_files(workspace, artifacts.verify_scripts, artifacts.artifact_files)
    return artifacts.warnings


def _write_pack_files(workspace: Path, verify_scripts: dict[str, str], artifact_files: dict[str, Path]) -> None:
    """verify/<host>.sh check scripts, and the mirrored pack downloads the Vagrantfile uploads."""
    verify_dir = workspace / "verify"
    if verify_dir.exists():
        for old in verify_dir.glob("*.sh"):
            old.unlink()
    for host, script in verify_scripts.items():
        verify_dir.mkdir(exist_ok=True)
        hostenv.write_guest_file(verify_dir / f"{host}.sh", script)
    for rel, src in artifact_files.items():
        dest = workspace / rel
        if dest.exists() and dest.stat().st_size == src.stat().st_size:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(src, dest)  # same drive: no copy, no extra space
        except OSError:
            shutil.copy2(src, dest)


def _prepare_own_machine(
    own_machine: lab_gateway.GatewayOptions | None, *, use_docker: bool
) -> lab_gateway.GatewayOptions | None:
    """Check what was asked for before anything is created, so a typo cannot leave a failed lab behind."""
    if own_machine is None or not own_machine.enabled:
        return None
    if not use_docker:
        return own_machine  # it joins the lab's network itself, so there is no gateway and no key
    try:
        lab_gateway.check_bind(own_machine.bind)
        pasted = (own_machine.public_key or "").strip()
        key = lab_gateway.clean_public_key(pasted) if pasted else None
    except lab_gateway.GatewayError as exc:
        raise BuildPrereqError(str(exc), "gateway_invalid") from exc
    return own_machine.model_copy(update={"public_key": key})


def _write_docker_bundle(
    topology: LabConfig, workspace: Path, *, project: str, publish: str,
    own_machine: lab_gateway.GatewayOptions | None = None,
) -> tuple[list[str], dict[str, object]]:
    """Write the compose project; returns the generator's warnings and the node-coverage summary
    (compose_generator.coverage_from_fallback_notes) — which nodes this exact build includes,
    separate from the general warnings list so the caller can make it impossible to miss."""
    private_key: str | None = None
    if own_machine is not None and own_machine.enabled and not own_machine.public_key:
        private_key, public = lab_gateway.generate_keypair()
        own_machine = own_machine.model_copy(update={"public_key": public})
    try:
        # Avoid colliding with ports another LabForge lab is already publishing.
        # host_port_free alone can miss the conflict (docker-proxy SO_REUSEADDR
        # on Linux, vpnkit forwarding on Docker Desktop) and docker then refuses
        # the second lab with "Bind for 127.0.0.1:80 failed: port is already
        # allocated". _labforge_published_ports reads docker ps for containers
        # labelled labforge.managed=true, so the picker skips those too.
        from labforge_core.services import preflight
        reserved = preflight._labforge_published_ports()

        def _port_free(port: int) -> bool:
            if port in reserved:
                return False
            return host_port_free(port)

        files, artifacts = build_bundle(
            topology, publish=publish, project=project, port_free=_port_free, own_machine=own_machine
        )
    except lab_gateway.GatewayError as exc:
        raise BuildPrereqError(str(exc), "gateway_invalid") from exc
    coverage = coverage_from_fallback_notes(topology, artifacts.fallback_notes)
    workspace.mkdir(parents=True, exist_ok=True)
    if private_key is not None and lab_gateway.INFO_FILE in files:
        info = json.loads(files[lab_gateway.INFO_FILE])
        info["key_generated"] = True
        files[lab_gateway.INFO_FILE] = json.dumps(info, indent=2)
    for rel, content in files.items():
        target = workspace / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        hostenv.write_guest_file(target, content, rel)
    if private_key is not None:
        key_file = lab_gateway.key_path(workspace)
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_bytes(private_key.encode())  # bytes: OpenSSH refuses a key with CRLF line ends
        with contextlib.suppress(OSError):
            key_file.chmod(0o600)
    # Windows guests whose installer is already downloaded start from a copy of it.
    seeds_path = workspace / ".labforge-seeds.json"
    existing = json.loads(seeds_path.read_text(encoding="utf-8")) if seeds_path.exists() else []
    try:
        extra = images.base_seeds(topology, project, existing)
    except Exception:
        _LOGGER.warning("base_seed_lookup_failed", exc_info=True)
        extra = []
    if extra:
        hostenv.write_guest_file(seeds_path, json.dumps([*existing, *extra], indent=2), ".labforge-seeds.json")
    return artifacts.warnings, coverage


def _shim_dir() -> Path:
    """Where to drop the throwaway build-shim script.

    We deliberately put this outside the workspace so the workspace stays
    a clean artifact dir (no `_build_shim.py` litter once the build is
    over) and so the shim can survive workspace recreation.
    """
    d = Path(tempfile.gettempdir()) / "labforge-shims"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _spawn_build(
    workspace: Path, argv: list[str], *, banner: str, env_extra: dict[str, str] | None = None, only: str | None = None,
) -> int:
    """Detach ``argv`` (``vagrant up ...`` / ``docker compose up ...``).

    The shim runs the command, captures its exit code, and writes the
    ``.build.exit`` sentinel however the command ends. Output goes to
    ``build.log``. With ``only`` (one machine's hostname) the log goes on
    below what is there, because it also says how far the others got.
    """
    # What an earlier build left here says nothing about this one.
    (workspace / BUILD_EXIT).unlink(missing_ok=True)
    (workspace / BUILD_ONLY).unlink(missing_ok=True)
    log_path = workspace / BUILD_LOG
    start = f"--- build start {_utcnow().isoformat()} ---\n{banner}\n"
    if only:
        (workspace / BUILD_ONLY).write_text(only, encoding="utf-8")
        start = f"\n--- retry {only} ---\n{start}"
    else:
        log_path.write_text("", encoding="utf-8")
    fh = log_path.open("a", encoding="utf-8", buffering=1)  # line-buffered
    fh.write(start)

    # On POSIX `start_new_session=True` detaches. On Windows use a new process
    # group plus a hidden console (CREATE_NO_WINDOW): unlike DETACHED_PROCESS,
    # the console children (vagrant, VBoxManage, docker) then inherit it instead
    # of each opening a visible window.
    creationflags = 0
    if hostenv.is_windows():
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x08000000  # type: ignore[attr-defined]

    shim_name = f"build_shim_{_slug(workspace.name)}_{int(time.time())}.py"
    shim = _shim_dir() / shim_name
    shim.write_text(_BUILD_SHIM, encoding="utf-8")

    env = {**os.environ, **(env_extra or {})}
    # Force the shim and every Python/UV child inside it to UTF-8 on Windows.
    # Without this, a Windows build can crash while Vagrant prints a non-ASCII
    # byte (pip/netexec progress, a locale string, a box message): the shim's
    # own sys.stdout wraps the inherited file handle with the OS ANSI codepage
    # (cp1252), and decoding anything that isn't valid cp1252 raises
    # UnicodeDecodeError and kills the whole build.
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")

    proc = subprocess.Popen(
        [sys.executable, str(shim), str(workspace), json.dumps(argv)],
        cwd=str(workspace),
        stdout=fh,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=not hostenv.is_windows(),
        creationflags=creationflags,
        env=env,
    )
    (workspace / BUILD_PID).write_text(str(proc.pid), encoding="utf-8")
    return proc.pid


# Shim that runs the build command, captures the exit code, and writes the
# sentinel file regardless of how the command terminates. Lives in a temp dir
# so the workspace stays free of build scaffolding.
_BUILD_SHIM = '''import json, os, re, subprocess, sys, time
# Windows gives a redirected-to-file stdout the OS ANSI codepage (cp1252) by
# default, not UTF-8 — any non-ASCII byte a child process prints (vagrant,
# apt, dpkg locale strings, box messages) then raises UnicodeEncodeError and
# kills the whole shim mid-build, even though provisioning itself succeeded.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ws = sys.argv[1]
argv = json.loads(sys.argv[2])
exit_path = os.path.join(ws, ".build.exit")
# docker pull prints one progress line per layer every few hundred ms, which buries the
# useful lines in tens of KB of noise. Keep one of them every 10 seconds.
progress = re.compile(r"^[ \t]*[0-9a-f]{12}[ \t]+(Downloading|Extracting|Pulling fs layer|Waiting|Download complete|Verifying Checksum)")

# A download that broke off halfway. Docker keeps the finished layers, so running the same
# command again goes on where it stopped. Nothing else is repeated: any other error is final.
broken_pull = re.compile(r"unexpected EOF|short read: expected|TLS handshake timeout|"
                         r"(read|dial) tcp .*(connection reset by peer|i/o timeout)")
PULL_TRIES = 3
PULL_WAIT = float(os.environ.get("LABFORGE_PULL_WAIT", "15"))

def _compose_project(av):
    # docker compose -p <project> up ...
    if not av or av[0] != "docker":
        return None
    up_ix = None
    for i, a in enumerate(av):
        if a == "up":
            up_ix = i
            break
    if up_ix is None:
        return None
    for i, a in enumerate(av):
        if a == "-p" and i + 1 < len(av):
            return av[i + 1]
    return None

def _post_up_check_once(project, workspace):
    try:
        chk = subprocess.run(
            ["docker", "compose", "-p", project, "ps", "-a", "--format", "json"],
            cwd=workspace, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30,
        )
    except Exception as exc:
        return None, f"could not run docker compose ps: {exc}"
    if chk.returncode != 0:
        return None, f"docker compose ps exit {chk.returncode}"
    rows = []
    text = chk.stdout.strip()
    if text.startswith("["):
        try: rows = json.loads(text)
        except Exception: rows = []
    else:
        for line in text.splitlines():
            try: rows.append(json.loads(line))
            except Exception: continue
    bad = []
    containers = []
    for row in rows:
        st = (row.get("State") or "").lower()
        svc = row.get("Service") or row.get("Name", "?")
        name = row.get("Name", "")
        if name:
            containers.append(name)
        if st in ("exited", "dead", "restarting", "created"):
            bad.append(f"{svc}={st}")
    # A healthy container that silently restarted since boot is still
    # unstable. RestartCount > 0 in docker inspect catches
    # restart: on-failure:3 loops that end up back in "running" between
    # exits, which plain ps -a misses.
    if not bad and containers:
        try:
            ins = subprocess.run(
                ["docker", "inspect", "--format",
                 "{{.Name}} {{.RestartCount}} {{.State.Status}}", *containers],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=30,
            )
            if ins.returncode == 0:
                for line in ins.stdout.splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 3:
                        nm, rc_s, st = parts[0].lstrip("/"), parts[1], parts[2]
                        try:
                            if int(rc_s) > 0:
                                bad.append(f"{nm}=restarted-{rc_s}x")
                        except ValueError:
                            pass
        except Exception:
            pass
    return bad, None

def _post_up_verify(project, workspace):
    # "docker compose up --wait" counts a container as up when its first
    # process starts. A container can start and then exit at once (missing
    # required env var), or exit a few seconds in and ride restart:on-
    # failure until its retries run out. Sample twice (10 s and 25 s after
    # --wait returned) and also check docker inspect's RestartCount, so
    # neither a fast exit nor a mid-restart loop is missed.
    for delay in (15, 15):
        time.sleep(delay)
        bad, err = _post_up_check_once(project, workspace)
        if err is not None:
            print(f"[labforge] post-up check: {err}", flush=True)
            return False
        if bad:
            print(f"[labforge] post-up check: {len(bad)} service(s) not running: " + ", ".join(bad), flush=True)
            return False
    return True

def _run_once():
    proc = subprocess.Popen(argv, cwd=ws, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1)
    last = 0.0
    broke_off = False
    for line in proc.stdout:
        if progress.match(line):
            now = time.time()
            if now - last < 10:
                continue
            last = now
        elif broken_pull.search(line):
            broke_off = True
        sys.stdout.write(line)
        sys.stdout.flush()
    return proc.wait(), broke_off

try:
    is_compose_up = "compose" in argv and "up" in argv
    for attempt in range(1, PULL_TRIES + 1):
        rc, broke_off = _run_once()
        if rc == 0 or not broke_off or not is_compose_up or attempt == PULL_TRIES:
            break
        print(f"[labforge] a download broke off, trying again ({attempt + 1} of {PULL_TRIES})", flush=True)
        time.sleep(PULL_WAIT * attempt)
    if rc == 0:
        project = _compose_project(argv)
        if project and not _post_up_verify(project, ws):
            rc = 1
except FileNotFoundError:
    rc = 127
except Exception as exc:
    print(f"[build-shim] {exc}", file=sys.stdout, flush=True)
    rc = 1
with open(exit_path, "w", encoding="utf-8") as fh:
    fh.write(f"{rc}\\n{int(time.time())}\\n")
'''


def _log_reuse(topology: LabConfig, workspace: Path) -> None:
    """Say in the build log what was already on this computer and what is being fetched.

    The fetching itself is Compose's job (it only pulls images that are missing) and, for Windows
    guests, the seeding step; this makes the decision visible.
    """
    try:
        plan = images.plan(topology)
    except Exception:
        _LOGGER.warning("image_plan_failed", exc_info=True)
        return
    with (workspace / BUILD_LOG).open("a", encoding="utf-8") as fh:
        fh.write(f"[labforge] reusing {len(plan['present_ids'])} image(s) already on this computer\n")
        if plan["missing_ids"]:
            fh.write(
                f"[labforge] fetching {len(plan['missing_ids'])} missing item(s), about {plan['download_mb']} MB: "
                + ", ".join(plan["missing_ids"])
                + "\n"
            )
        else:
            fh.write("[labforge] nothing to download\n")


def _spawn_daemon(lab: Lab, workspace: Path) -> None:
    """Heartbeat daemon, best effort: the build proceeds without it."""
    try:
        from labforge_agent import daemon as _daemon

        _daemon.spawn_detached(
            lab_id=lab.id or 0,
            workspace=workspace,
            api_base=f"http://127.0.0.1:{os.environ.get('LABFORGE_API_PORT', '8000')}",
            api_token=get_settings().agent_token,
        )
    except Exception:
        _LOGGER.warning("heartbeat_daemon_spawn_failed", exc_info=True)


def _live_labs_named(session: Session, slug: str) -> list[Lab]:
    rows = session.exec(select(Lab).where(Lab.topology_slug == slug)).all()
    # A stopped lab still owns its network, volumes and subnet.
    return [row for row in rows if row.status in (*ACTIVE_STATUSES, "stopped")]


@dataclass
class BuildResult:
    lab: Lab
    workspace: Path
    warnings: list[str]


def start_build(
    topology: LabConfig,
    session: Session,
    workspace_root: Path | None = None,
    *,
    replace: bool = False,
    publish: str = "loopback",
    own_machine: lab_gateway.GatewayOptions | None = None,
) -> tuple[Lab, Path]:
    """Create the lab, write its bundle and start the build.

    Returns the persisted Lab and its workspace. Raises:

    * ``BuildPrereqError`` if Vagrant / Docker is unavailable,
    * ``LabExistsError`` if a live lab with this name exists and ``replace`` is false,
    * ``SubnetConflictError`` if a docker lab's network overlaps an existing one,
    * ``DestroyFailed`` if ``replace`` could not tear the old lab down.
    """
    result = start_build_detailed(
        topology, session, workspace_root, replace=replace, publish=publish, own_machine=own_machine
    )
    return result.lab, result.workspace


def start_build_detailed(
    topology: LabConfig,
    session: Session,
    workspace_root: Path | None = None,
    *,
    replace: bool = False,
    publish: str = "loopback",
    own_machine: lab_gateway.GatewayOptions | None = None,
) -> BuildResult:
    use_docker = topology.provider is Provider.DOCKER
    own_machine = _prepare_own_machine(own_machine, use_docker=use_docker)
    if own_machine is not None:
        topology = lab_gateway.replace_attacker(topology)
    if use_docker:
        problem = docker_runtime.prereq_problem() or preflight.blocking_problem(topology)
        if problem:
            raise BuildPrereqError(problem[1], problem[0])
    else:
        vm_problem = hostenv.provider_problem(topology.provider)
        if vm_problem:
            raise BuildPrereqError(vm_problem[1], vm_problem[0])

    if workspace_root is not None:
        root = workspace_root
    else:
        try:
            root = workspace_store.require_usable()
        except workspace_store.WorkspaceError as exc:
            raise BuildPrereqError(str(exc), exc.code) from exc
    slug = _slug(topology.name)

    if replace:
        # Real teardown of every lab built from this topology name, outside
        # the create lock because it can take a while.
        for old in session.exec(select(Lab).where(Lab.topology_slug == slug)).all():
            destroy_lab(old, session)

    with _CREATE_LOCK:
        live = _live_labs_named(session, slug)
        if live:
            raise LabExistsError([lab.id or 0 for lab in live], topology.name)
        lab = Lab(
            topology_slug=slug,
            name=topology.name,
            provider=topology.provider.value,
            status="building",
            workspace_path=None,
            created_at=_utcnow(),
            updated_at=_utcnow(),
        )
        session.add(lab)
        session.commit()
        session.refresh(lab)
        # An older lab may have left rows under this id (ids are reused). Start clean.
        purge_lab_rows(session, lab.id or 0)
        session.commit()
        # Immutable workspace key: the lab id. The name only decorates it.
        workspace = root / f"{slug}-{lab.id}"
        # Lab ids are reused. If an older teardown left root-owned files
        # behind (the Wazuh / samba case), the rebuild would start on top
        # of .ready markers and skip SIEM init. Clean, or stop loud.
        # A failure here raises before the except block below runs, so we
        # tear the half-created row down ourselves to avoid leaving a
        # "building" lab with no workspace_path (which blocks any next
        # build with 409 lab_exists).
        if workspace.exists() and any(workspace.iterdir()):
            ok, why = docker_runtime.force_clean_workspace(
                workspace, workspace_root=root
            )
            if not ok and not use_docker:
                why = "non-docker provider: workspace_dirty; " + why
            if not ok:
                session.delete(lab)
                session.commit()
                raise BuildPrereqError(
                    f"workspace folder {workspace} could not be cleaned before build: {why}",
                    "workspace_dirty",
                )
        lab.workspace_path = str(workspace)
        session.add(lab)
        session.commit()

    warnings: list[str] = []
    try:
        tag = docker_runtime.install_tag(root) if use_docker else ""
        project = project_name(f"lf{lab.id}-{tag}-{slug}" if tag else f"lf{lab.id}-{slug}")
        if use_docker:
            taken = docker_runtime.foreign_resources(project)
            if taken:
                raise BuildPrereqError(
                    f"Docker already has containers or networks named for {project} that LabForge did not "
                    "create in this workspace. Nothing was changed. Remove them yourself or use a different "
                    "workspace folder.",
                    "docker_project_in_use",
                )
            conflicts = docker_runtime.subnet_conflicts(topology.network_cidr, own_project=project)
            if conflicts:
                raise SubnetConflictError(
                    f"The lab network {topology.network_cidr} overlaps "
                    + "; ".join(conflicts)
                    + ". Change the network CIDR or destroy the other lab."
                )
            warnings, node_coverage = _write_docker_bundle(
                topology, workspace, project=project, publish=publish, own_machine=own_machine
            )
            # A Windows guest downloads and installs Windows on its first start. A
            # heavy SIEM collector (wazuh-manager, splunk-enterprise, elastic) can
            # run past 15 min on first boot when the host is under contention, so
            # bump the compose --wait window to 30 min for those stacks rather than
            # dropping them as "partial" at the first timeout and asking the user
            # to resume.
            if has_windows_guests(topology):
                wait = 5400
            elif has_slow_first_boot_roles(topology):
                wait = 1800
            else:
                wait = 900
            argv = docker_runtime.up_command(project, wait_timeout=wait, workspace=workspace)
            banner = f"--- runtime=docker project={project} ---"
            env_extra = None
        else:
            node_coverage = None
            provider = vagrant_provider_name(topology.provider)
            try:
                resolved = boxes.resolve_boxes(topology, provider, BOX_MAP)
            except boxes.BoxUnavailable as exc:
                raise BuildPrereqError(str(exc), "box_unavailable") from exc
            warnings = [
                *resolved.warnings,
                *hostenv.provider_warnings(topology.provider),
                *hostenv.resource_warnings(topology, root),
            ]
            # Non-admin VMware remap: if the template's CIDR does not fit any existing
            # vmnet, rewrite every static IP onto one that does. A hard miss (no vmnet
            # of the right prefix length) raises BuildPrereqError before anything on
            # disk is touched.
            # Vmnets other live vmware labs already claimed must not be reused, or the two
            # labs land on the same host-only subnet and collide on guest IPs. Seed the
            # matcher with their occupancies, read back from each live lab's own
            # vmnet-plan.json.
            reserved = vmnet_profile.collect_reserved_vmnets(
                (
                    (row.provider, row.status, row.workspace_path, row.id)
                    for row in session.exec(select(Lab)).all()
                ),
                exclude_lab_id=lab.id,
            )
            try:
                topology, vmnet_plan = vmnet_profile.remap_topology(topology, reserved_vmnets=reserved)
            except vmnet_profile.RemapFailed as exc:
                raise BuildPrereqError(
                    str(exc) + ". Another running lab may already hold the vmnet this template "
                    "would use; destroy it first, or open VMware's Virtual Network Editor to add "
                    "another host-only network.",
                    "vmnet_subnet_unmapped",
                ) from exc
            if vmnet_plan.mappings:
                vmnet_profile.write_plan_file(vmnet_plan, workspace)
                rewrites = [m for m in vmnet_plan.mappings if m.template_cidr != m.host_cidr]
                if rewrites:
                    warnings.append(
                        "VMware subnet remap: "
                        + "; ".join(f"{m.template_cidr} -> {m.host_cidr} ({m.host_vmnet})" for m in rewrites)
                    )
            if own_machine is not None:
                lab_gateway.write_vm_checks(topology, workspace)
            clash = hostenv.host_ip_conflicts(topology.network_cidr)
            if clash:
                warnings.append(
                    f"This computer already has address(es) {', '.join(clash)} inside the lab network "
                    f"{topology.network_cidr}. Pick a different network CIDR if VMs are unreachable."
                )
            warnings.extend(_write_artifacts(
                topology,
                workspace,
                resolved.overrides,
                box_architectures=resolved.architectures,
                lab_id=lab.id,
            ))
            # `_vagrant_up_argv` absorbs the known vagrant-vmware-desktop
            # boot-SSH flake (see its docstring) instead of letting one VM's
            # transient hiccup report the whole build as failed. No
            # `recover_hosts` here — a first `vagrant up` already runs every
            # `run: "always"` provisioner itself, so chaining USB recovery
            # again would just duplicate it.
            argv = _vagrant_up_argv(["vagrant", "up", "--provider", provider, _VAGRANT_UP_SERIAL])
            banner = f"--- runtime=vagrant provider={provider} ---"
            env_extra = {"VAGRANT_DEFAULT_PROVIDER": provider}
            # Before each script on Windows, Vagrant waits while a restart is going
            # on, 120 s at most. That is tight on VMware, where WinRM can come back a
            # minute after the restart. 15 min, so one slow restart doesn't fail the build.
            if any(n.config.os.value.startswith("windows") for n in topology.nodes):
                env_extra["VAGRANT_MAX_REBOOT_RETRY_DURATION"] = "900"
            # On a Windows host with Hyper-V / WSL2 / VBS active, VirtualBox falls back to
            # the slow NEM path and Windows guests have been seen to never reach WinRM
            # inside a 30-min boot_timeout (host-level finding from the Dec-24 retest, both
            # gusztavvargadr and StefanScherer boxes behaved the same with LabForge out of
            # the loop). Surface that in the build log before we start, so the operator
            # does not stare at a boot_timeout for half an hour wondering what went wrong.
            if (
                provider == "virtualbox"
                and hostenv.is_windows()
                and hostenv.hypervisor_present()
                and any(n.config.os.value.startswith("windows") for n in topology.nodes)
            ):
                warnings.append(
                    "This Windows host has Hyper-V, WSL2 or VBS active, so VirtualBox will "
                    "run through the slow NEM path. Windows guests on that path typically "
                    "never reach WinRM inside the boot_timeout; Linux guests still boot "
                    "fine. For a lab with Windows VMs on this computer, use VMware "
                    "Workstation, or turn Hyper-V off with `bcdedit /set "
                    "hypervisorlaunchtype off` + reboot (stops Docker Desktop's WSL2 "
                    "backend)."
                )
        for warning in warnings:
            _LOGGER.info("compose_warning lab=%s %s", lab.id, warning)
        pid = _spawn_build(workspace, argv, banner=banner, env_extra=env_extra)
        skipped = cast(
            "list[dict[str, object]]", node_coverage["skipped"] if node_coverage else []  # type: ignore[index]
        )
        if skipped or warnings:
            with (workspace / BUILD_LOG).open("a", encoding="utf-8") as fh:
                if skipped:
                    built, total = node_coverage["built"], node_coverage["total"]  # type: ignore[index]
                    fh.write(
                        f"[labforge] NOTE: {built} of {total} nodes will run. "
                        f"{len(skipped)} cannot run on Docker:\n"
                    )
                    for s in skipped:
                        fh.write(f"[labforge]   - {s['hostname']}: {s['reason']}\n")
                fh.writelines(f"[labforge] warning: {w}\n" for w in warnings)
        _log_reuse(topology, workspace)
    except Exception:
        # Never leave a half-created lab behind: drop the row and any files.
        session.delete(lab)
        session.commit()
        shutil.rmtree(workspace, ignore_errors=True)
        raise

    _spawn_daemon(lab, workspace)
    print(f"[build_runner] {banner} pid={pid} workspace={workspace}", flush=True)
    return BuildResult(lab=lab, workspace=workspace, warnings=warnings)


# ------------------------------------------------------------------ destroy


def _stop_daemon(workspace: Path) -> None:
    with contextlib.suppress(Exception):
        from labforge_agent import daemon as _daemon

        _daemon.request_stop(workspace)
    pid_file = workspace / DAEMON_PID
    if pid_file.exists():
        with contextlib.suppress(ValueError, OSError):
            pid = int(pid_file.read_text().strip())
            if pid > 0 and is_pid_alive(pid):
                if hostenv.is_windows():
                    _kill_tree(pid)  # with the vagrant or vmrun it may be waiting for
                else:
                    os.kill(pid, signal.SIGTERM)


def _wait_for_daemon_exit(workspace: Path, *, timeout: float = 5.0) -> None:
    """Wait for the heartbeat daemon to let go of its log file.

    On Windows the open .labforge-agent.log blocks a plain folder delete
    until the process exits and releases the handle. This waits up to
    ``timeout`` seconds for the pid to be gone before the caller tries
    to delete the folder.
    """
    pid_file = workspace / DAEMON_PID
    if not pid_file.exists():
        return
    try:
        pid = int(pid_file.read_text().strip())
    except (ValueError, OSError):
        return
    if pid <= 0:
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not is_pid_alive(pid):
            return
        time.sleep(0.1)


def _machine_count(workspace: Path) -> int:
    """How many machines the lab has, at least 1. Vagrant stops and removes them one after another."""
    try:
        topo = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
        return max(1, len(topo["nodes"]))
    except (OSError, ValueError, KeyError, TypeError):
        return 1


def _machines_left(workspace: Path) -> int:
    """How many machines Vagrant still has written down for this lab."""
    return len(list((workspace / ".vagrant" / "machines").glob("*/*/id")))


def _vagrant_teardown(workspace: Path) -> str | None:
    """Return an error string, or ``None`` on success."""
    limit = max(600, 120 * _machine_count(workspace))
    if not vagrant_available():
        return "vagrant is not on PATH, so the VMs cannot be destroyed"
    try:
        proc = _run_killtree(["vagrant", "destroy", "-f"], cwd=str(workspace), timeout=limit)
    except subprocess.TimeoutExpired:
        return f"vagrant destroy timed out after {limit // 60} minutes"
    except OSError as exc:
        return f"could not run vagrant: {exc}"
    if proc.returncode == 0:
        return None
    # A killed `VBoxManage import` (slow disk, user interrupt) leaves vagrant
    # with partial state: `destroy -f` exits non-zero even though there is no
    # live VM to remove. Ask vagrant what it thinks is running; if every
    # machine is `not_created`, teardown is effectively complete.
    if _vagrant_has_no_live_machines(workspace):
        return None
    tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
    return f"vagrant destroy exited {proc.returncode}: {' | '.join(tail)}"


def _vagrant_has_no_live_machines(workspace: Path) -> bool:
    """True iff `vagrant status` lists at least one machine and every one is `not_created`.

    An allowlist, not a blacklist: paused, not_running, gurumeditation,
    stuck, unknown, empty output and any state a future provider adds all
    count as live (i.e. 'delete is not safe yet'), so the delete falls back
    to reporting the destroy error and the user keeps ?force=true as the
    escape hatch.
    """
    try:
        status = _run_killtree(
            ["vagrant", "status", "--machine-readable"], cwd=str(workspace), timeout=60
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    if status.returncode != 0:
        return False
    # Machine-readable lines look like: TS,<name>,state,<value>
    state_lines = []
    for line in (status.stdout or "").splitlines():
        parts = line.split(",", 3)
        if len(parts) >= 4 and parts[2] == "state":
            state_lines.append(parts[3].strip())
    if not state_lines:
        return False
    return all(state == "not_created" for state in state_lines)


# Services the webinar dashboard's live-log tab is allowed to tail inside a
# guest. Kept to a tiny allowlist because the service name is spliced into a
# remote shell string for ``vagrant ssh -c`` — never take it from the request
# unchecked. freeradius and labforge-captive-portal were added alongside
# those roles — found missing here (silently rejecting the dashboard's own
# RADIUS log panel) during a real end-to-end run against actual VMs.
NODE_LOG_SERVICES = {"hostapd", "dnsmasq", "wazuh-agent", "freeradius", "labforge-captive-portal"}


# ---------------------------------------------------------------- fast guest exec
#
# `vagrant ssh` pays Ruby/Vagrant startup (plus the VMware plugin's own probes)
# on every call: ~25s per scenario click on this host. The VM's SSH endpoint is
# a stable NAT forward, so resolve it once with `vagrant ssh-config`, cache it,
# and talk to the guest with plain ssh (~0.3s). Any failure falls back to
# `vagrant ssh`, so this is purely an accelerator.

_SSH_CACHE_FILE = ".labforge-ssh.json"


def _ssh_info(workspace: Path, hostname: str, *, refresh: bool = False) -> dict | None:
    cache_path = workspace / _SSH_CACHE_FILE
    cache: dict = {}
    if cache_path.exists() and not refresh:
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        if hostname in cache:
            return cache[hostname]
    if not machine_created(workspace, hostname):
        return None
    if not refresh and (info := _ssh_info_from_build(workspace, hostname)):
        return _remember_ssh_info(cache_path, cache, hostname, info)
    if not vagrant_available():
        return None
    try:
        proc = _vagrant_when_free(["vagrant", "ssh-config", hostname], workspace, 90)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    fields: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            fields[parts[0]] = parts[1].strip().strip('"')
    if not {"HostName", "Port", "User", "IdentityFile"} <= fields.keys():
        return None
    info = {k: fields[k] for k in ("HostName", "Port", "User", "IdentityFile")}
    return _remember_ssh_info(cache_path, cache, hostname, info)


def _remember_ssh_info(cache_path: Path, cache: dict, hostname: str, info: dict) -> dict:
    cache[hostname] = info
    with contextlib.suppress(OSError):
        cache_path.write_text(json.dumps(cache), encoding="utf-8")
    return info


def _ssh_info_from_build(workspace: Path, hostname: str) -> dict | None:
    """Where the machine answers, from what Vagrant printed while it built the lab.

    On a computer whose processor is fully used, `vagrant ssh-config` took longer than its 90
    seconds for every machine of a lab. Each machine has a key of its own, so an address that now
    belongs to another machine lets nobody in, and the caller then asks Vagrant.
    """
    try:
        log = (workspace / BUILD_LOG).read_text(encoding="utf-8", errors="replace")
        keys = list((workspace / ".vagrant" / "machines" / hostname).glob("*/private_key"))
    except OSError:
        return None
    said = {
        what: re.findall(rf"^\s*{re.escape(hostname)}: SSH {what}: (\S+)", log, re.MULTILINE)
        for what in ("address", "username")
    }
    if len(keys) != 1 or not said["address"] or not said["username"]:
        return None
    host, _, port = said["address"][-1].rpartition(":")
    try:
        socket.create_connection((host, int(port)), timeout=3).close()
    except (OSError, ValueError):
        return None
    return {"HostName": host, "Port": port, "User": said["username"][-1], "IdentityFile": str(keys[0])}


def _vagrant_when_free(argv: list[str], workspace: Path, timeout: float) -> subprocess.CompletedProcess:
    """Run a `vagrant` command, and again while another one has the machine: Vagrant turns the second
    of two commands for the same machine away without running it, so trying again is safe."""
    deadline = time.monotonic() + timeout
    while True:
        proc = _run_killtree(argv, cwd=str(workspace), timeout=timeout)
        turned_away = proc.returncode != 0 and "because it is locked" in (proc.stderr or "") + (proc.stdout or "")
        if not turned_away or time.monotonic() > deadline:
            return proc
        time.sleep(3)


_GIT_SSH_CANDIDATES = (
    Path(r"C:\Program Files\Git\usr\bin\ssh.exe"),
    Path(r"C:\Program Files (x86)\Git\usr\bin\ssh.exe"),
)


def _ssh_binary() -> str | None:
    """The ssh client for the direct-ssh fast path.

    Windows' built-in OpenSSH refuses Vagrant's private key ("UNPROTECTED PRIVATE KEY FILE":
    the key's ACL is too open), exits 255, and so sends every call down the ~35 s `vagrant ssh`
    fallback — a scenario switch took 36-78 s through the API but 1 s from a shell that had
    Git's ssh first on PATH. Git for Windows' ssh does not enforce Windows ACLs, so prefer it.
    """
    if hostenv.is_windows():
        for candidate in (*_GIT_SSH_CANDIDATES, *_git_ssh_elsewhere()):
            if candidate.is_file():
                return str(candidate)
    return shutil.which("ssh")


def _git_ssh_elsewhere() -> list[Path]:
    """Git's ssh when Git is not in Program Files: installed for one user, or on another drive."""
    found = []
    if local := os.environ.get("LOCALAPPDATA"):
        found.append(Path(local) / "Programs" / "Git" / "usr" / "bin" / "ssh.exe")
    if git := shutil.which("git"):
        # git.exe is in <Git>/cmd, <Git>/bin or <Git>/mingw64/bin.
        found += [folder / "usr" / "bin" / "ssh.exe" for folder in list(Path(git).parents)[1:3]]
    return found


def guest_exec(workspace: Path, hostname: str, script: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run a bash script in a guest. Fast direct ssh first, `vagrant ssh` as the fallback.

    Serialized per (workspace, hostname): see `_guest_lock`'s comment — the
    webinar dashboard's own log polling plus a scenario-switch click can
    otherwise overlap calls against the same VM.
    """
    packed = base64.b64encode(gzip.compress(script.encode(), mtime=0)).decode()
    with _guest_lock(workspace, hostname):
        ssh = _ssh_binary()
        if ssh:
            for attempt in (0, 1):
                info = _ssh_info(workspace, hostname, refresh=bool(attempt))
                if not info:
                    break
                # Only Windows' own ssh knows NUL: the one of Git makes a file of that name.
                nowhere = "NUL" if hostenv.is_windows() and "git" not in ssh.lower() else "/dev/null"
                argv = [
                    ssh, "-i", info["IdentityFile"], "-p", info["Port"],
                    "-o", "StrictHostKeyChecking=no", "-o", f"UserKnownHostsFile={nowhere}",
                    "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=5",
                    f"{info['User']}@{info['HostName']}",
                    # Script travels as one base64 argument, not on stdin: commands
                    # inside it (sudo tee ...) would otherwise swallow the rest of it.
                    # Packed, because the ssh of Git for Windows cut a command of 9,440 characters short.
                    f"bash -c \"$(echo {packed} | base64 -d | gzip -d)\"",
                ]
                try:
                    # Despite having no Ruby child underneath it, plain
                    # Popen.kill() (TerminateProcess on Windows) was observed
                    # NOT reliably killing this Git-for-Windows (MSYS2) ssh.exe
                    # on timeout — it sat alive and unresponsive for 180s+ past
                    # a 60s timeout in a live repro on this host, hanging the
                    # caller indefinitely since subprocess.run still blocks on
                    # communicate() after the failed kill. taskkill /F /T is
                    # more forceful and was already proven reliable for the
                    # vagrant/ruby case below — reuse it here too.
                    proc = _run_killtree(argv, timeout=timeout)
                except subprocess.TimeoutExpired:
                    raise
                except OSError:
                    break
                if proc.returncode != 255:  # 255 = ssh itself could not connect
                    return proc
                if "UNPROTECTED PRIVATE KEY" in (proc.stderr or ""):
                    break  # a key-permission problem, not a stale port: re-resolving won't help
        argv = ["vagrant", "ssh", hostname, "-c", script]
        if not machine_created(workspace, hostname):
            return subprocess.CompletedProcess(argv, 255, "", f"{hostname} has not been created yet")
        return _vagrant_when_free(argv, workspace, max(timeout, 90))


def node_log(
    workspace: Path, hostname: str, use_docker: bool, service: str, tail: int,
) -> tuple[list[str], str | None]:
    """Best-effort ``journalctl -u <service>`` tail from inside a running guest.

    Returns ``(lines, error)`` — never raises. A VM that isn't up yet, a
    missing CLI, or a bad hostname all come back as an error string the
    caller can surface inline instead of failing the request outright.
    """
    if service not in NODE_LOG_SERVICES:
        return [], f"service {service!r} is not on the allowed list"
    if use_docker:
        argv = [
            "docker", "compose", "exec", "-T", hostname,
            "journalctl", "-u", service, "--no-pager", "-n", str(tail),
        ]
    else:
        if not vagrant_available():
            return [], "vagrant is not on PATH"
        argv = None
    try:
        if argv is None:
            # The vagrant user isn't in the adm/systemd-journal groups, so
            # plain journalctl silently returns "No entries" for another
            # service's logs — needs sudo (passwordless by default on every
            # Vagrant box this generator targets).
            proc = guest_exec(
                workspace, hostname, f"sudo journalctl -u {service} --no-pager -n {tail} 2>&1", timeout=60
            )
        else:
            proc = subprocess.run(
                argv, cwd=str(workspace), capture_output=True, text=True,
                errors="replace", timeout=60, check=False,
            )
    except subprocess.TimeoutExpired:
        return [], "timed out reaching the guest"
    except OSError as exc:
        return [], str(exc)
    if proc.returncode != 0 and not proc.stdout.strip():
        tail_err = (proc.stderr or "").strip().splitlines()[-2:]
        return [], f"exited {proc.returncode}: {' | '.join(tail_err) or 'no output'}"
    return proc.stdout.splitlines(), None


def fetch_wazuh_password(workspace: Path, hostname: str, use_docker: bool) -> tuple[str | None, str | None]:
    """Read the Wazuh dashboard admin password straight off the manager VM.

    Returns ``(password, error)`` — never raises. Deliberately NOT a log
    search: the wazuh-manager role's install step only ever runs once (the
    VM's first `vagrant up`), so a password that only ever reached
    build.log is unrecoverable the moment that one-time output scrolls
    past or the log gets rotated/truncated by a later pause/resume. This
    instead re-reads the fixed file the role also drops on disk
    (/var/log/labforge-wazuh-password), which exists for as long as the
    VM itself does — fetchable on demand, not dependent on anything
    having been logged at all.
    """
    cat_cmd = "sudo cat /var/log/labforge-wazuh-password 2>&1"
    if use_docker:
        argv = ["docker", "compose", "exec", "-T", hostname, "sh", "-c", cat_cmd]
        try:
            proc = subprocess.run(
                argv, cwd=str(workspace), capture_output=True, text=True,
                errors="replace", timeout=20, check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            return None, str(exc)
    else:
        if not vagrant_available():
            return None, "vagrant is not on PATH"
        try:
            proc = guest_exec(workspace, hostname, cat_cmd, timeout=20)
        except subprocess.TimeoutExpired:
            return None, "timed out reaching the guest"
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 or not out:
        return None, "not available yet — the VM may still be provisioning, or isn't up"
    return out, None


# The security-relevant tail of a hostapd.conf for each demo segment — the
# interface/driver/ssid/logging lines come from whatever the hostapd role
# already wrote, so switching scenarios never has to re-detect the adapter.
WIFI_SCENARIOS: dict[str, str] = {
    "open": "hw_mode=g\nchannel=6\n",
    # hostapd requires an ASCII WEP key to be quoted — unquoted, it tries to
    # parse the text as hex digits and rejects it as "invalid WEP key".
    "wep": 'hw_mode=g\nchannel=6\nwep_default_key=0\nwep_key0="LabForgeWEP01"\n',
    # WPS is bundled into the WPA2 scenario rather than its own button —
    # WPS-on-WPA2-Personal is the common real-world pairing (most
    # consumer routers ship exactly this combo), and segment 5's WPS
    # process needs an AP that actually advertises it to have anything to
    # attack at all. hostapd needs the full device-identity block below for
    # WPS to activate, not just wps_state — verified: without
    # uuid/device_name/config_methods/eap_server, `wash` sees nothing here.
    "wpa2": (
        "hw_mode=g\nchannel=6\nwpa=2\nwpa_passphrase=LabForgeDemo123\n"
        "wpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\n"
        "wps_state=2\nap_setup_locked=0\neap_server=1\n"
        "config_methods=virtual_push_button physical_display\n"
        "uuid=87654321-9abc-def0-1234-56789abcdef0\n"
        "device_name=LabForge-Demo-AP\nmanufacturer=LabForge\n"
        "model_name=LabForge-Demo-AP\nmodel_number=1\nserial_number=12345\n"
        "device_type=6-0050F204-1\nos_version=01020300\n"
    ),
    # Hidden SSID — HTB's "Finding Hidden SSIDs": the AP stops broadcasting
    # its SSID in beacons (still answers a directed probe for it), so the
    # live angle is recovering the name from probe/association traffic
    # rather than reading it straight off a beacon frame.
    "hidden-ssid": (
        "hw_mode=g\nchannel=6\nwpa=2\nwpa_passphrase=LabForgeDemo123\n"
        "wpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\nignore_broadcast_ssid=1\n"
    ),
    "wpa3": (
        "hw_mode=g\nchannel=6\nwpa=2\nwpa_key_mgmt=SAE\nrsn_pairwise=CCMP\n"
        "ieee80211w=2\nsae_password=LabForgeDemo123\n"
    ),
    # Transition mode: the AP accepts BOTH a WPA2-PSK client and an SAE
    # client on the same BSSID (ieee80211w=1, "optional", is what the WPA3
    # spec requires here — =2 would force PMF and break the WPA2-PSK side).
    # This is what makes a live SAE-downgrade / Evil-Twin-against-WPA3 demo
    # possible: an attacker clones the SSID as WPA2-only and a transition-
    # aware client that would otherwise prefer SAE can be talked down to it.
    "wpa3-transition": (
        "hw_mode=g\nchannel=6\nwpa=2\nwpa_key_mgmt=WPA-PSK SAE\nrsn_pairwise=CCMP\n"
        "ieee80211w=1\nwpa_passphrase=LabForgeDemo123\nsae_password=LabForgeDemo123\n"
    ),
    # Enhanced Open (OWE) — no PSK at all, so there's nothing to crack; the
    # live angle here is OWE's lack of AP authentication (any adapter can
    # clone this SSID open or OWE, same signal strength, and a client has no
    # way to tell which is real).
    "owe": "hw_mode=g\nchannel=6\nwpa=2\nwpa_key_mgmt=OWE\nrsn_pairwise=CCMP\nieee80211w=2\n",
    # MAC filtering — HTB's "Bypassing MAC Filtering": the AP only accepts
    # associations from one fixed, documented "allowed" MAC
    # (AA:BB:CC:DD:EE:FF, written to hostapd.accept below), not tied to any
    # real device in this lab. The live demo is spoofing *to* that address
    # (macchanger/ip link) after an initial attempt from the attacker's own
    # MAC is rejected — the point is the bypass technique, not who the
    # allowed address actually belongs to.
    "mac-filter": (
        "hw_mode=g\nchannel=6\nwpa=2\nwpa_passphrase=LabForgeDemo123\n"
        "wpa_key_mgmt=WPA-PSK\nrsn_pairwise=CCMP\nmacaddr_acl=1\n"
        "accept_mac_file=/etc/hostapd/hostapd.accept\n"
    ),
}

# The one fixed "allowed" address for the mac-filter scenario — not a real
# device, just the address a presenter spoofs to during the demo.
_MAC_FILTER_ALLOWED = "AA:BB:CC:DD:EE:FF"

# Real OWE transition mode needs TWO BSSIDs (one Open, one OWE, each
# advertising the other's address/SSID) — unlike SAE's transition mode,
# which is a single BSS. hostapd makes the second interface ($IFACE + "1") itself and removes it
# when it stops. $SECOND_IFACE/$IFACE_MAC/$SECOND_MAC are bash variables the remote script below
# fills in, expanded by the unquoted heredoc same as $IFACE already is for every other scenario.
WIFI_MULTI_BSS_SCENARIOS: dict[str, str] = {
    "owe-transition": (
        "hw_mode=g\nchannel=6\nwpa=2\nwpa_key_mgmt=OWE\nrsn_pairwise=CCMP\n"
        "ieee80211w=2\nowe_transition_bssid=$SECOND_MAC\n"
        'owe_transition_ssid="LabForge-Open"\n'
        "\nbss=$SECOND_IFACE\nbssid=$SECOND_MAC\nssid=LabForge-Open\nowe_transition_bssid=$IFACE_MAC\n"
        'owe_transition_ssid="LabForge-Demo-AP"\n'
    ),
}

# Scenarios that hand off authentication to a RADIUS server instead of a
# local PSK/SAE secret — the auth_server_* lines get the freeradius role's
# node IP spliced in at apply time (see _find_role_ip below), not baked in
# here, since which node runs that role is a per-lab topology choice.
WIFI_ENTERPRISE_SCENARIOS: dict[str, str] = {
    "wpa2-enterprise": (
        "hw_mode=g\nchannel=6\nwpa=2\nieee8021x=1\nwpa_key_mgmt=WPA-EAP\n"
        "rsn_pairwise=CCMP\n"
    ),
    "wpa3-enterprise": (
        "hw_mode=g\nchannel=6\nwpa=2\nieee8021x=1\nwpa_key_mgmt=WPA-EAP-SHA256\n"
        "rsn_pairwise=CCMP\nieee80211w=2\n"
    ),
}

# All valid scenario names — used for the Query() description in labs.py and
# the "unknown scenario" validation below; the two dicts stay separate since
# WIFI_ENTERPRISE_SCENARIOS needs the extra radius_ip lookup the others don't.
ALL_WIFI_SCENARIOS: frozenset[str] = (
    frozenset(WIFI_SCENARIOS) | frozenset(WIFI_ENTERPRISE_SCENARIOS) | frozenset(WIFI_MULTI_BSS_SCENARIOS)
)

# Shared secret between every hostapd node's wpa2/3-enterprise scenario and
# the freeradius role's NAS client entry (see role_installers.py) — fixed,
# like the rest of this lab's default credentials, so switching scenarios
# never needs a secret passed around by hand.
_RADIUS_SHARED_SECRET = "LabForgeRadius123"


def _find_role_ip(workspace: Path, role: str) -> str | None:
    """Look up the IP of the (first) node carrying ``role`` in this lab's
    frozen topology.json — used to wire the hostapd role's enterprise
    scenarios to wherever the freeradius role actually landed, without the
    webinar dashboard having to know or pass that IP itself."""
    topo_file = workspace / "topology.json"
    if not topo_file.exists():
        return None
    try:
        topo = LabConfig.model_validate_json(topo_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for node in topo.nodes:
        for configured_role in node.config.roles:
            bare = configured_role.split("@", 1)[0]
            if bare == role:
                return node.config.ip
    return None


def apply_wifi_scenario(
    workspace: Path, hostname: str, use_docker: bool, scenario: str,
) -> tuple[bool, str]:
    """Rewrite a hostapd node's security config to a named demo scenario and
    restart hostapd — the webinar dashboard's segment switcher, so moving
    from WEP to WPA2 to WPA3 between segments doesn't mean SSHing in and
    hand-editing hostapd.conf on stage. Returns (ok, message); never raises.
    """
    if scenario not in ALL_WIFI_SCENARIOS:
        return False, f"unknown scenario {scenario!r} — choose one of {sorted(ALL_WIFI_SCENARIOS)}"
    if use_docker:
        return False, "wifi scenarios only apply to VM (hostapd) nodes, not Docker containers"
    if not vagrant_available():
        return False, "vagrant is not on PATH"

    if scenario in WIFI_ENTERPRISE_SCENARIOS:
        radius_ip = _find_role_ip(workspace, "freeradius")
        if radius_ip is None:
            return False, (
                f"scenario {scenario!r} needs a node with the 'freeradius' role "
                "in this lab's topology — none found"
            )
        scenario_lines = (
            f"{WIFI_ENTERPRISE_SCENARIOS[scenario]}"
            f"auth_server_addr={radius_ip}\nauth_server_port=1812\n"
            f"auth_server_shared_secret={_RADIUS_SHARED_SECRET}\n"
        )
    elif scenario in WIFI_MULTI_BSS_SCENARIOS:
        scenario_lines = WIFI_MULTI_BSS_SCENARIOS[scenario]
    else:
        scenario_lines = WIFI_SCENARIOS[scenario]

    conf_body = (
        f"interface=$IFACE\ndriver=nl80211\nssid=LabForge-Demo-AP\n"
        f"{scenario_lines}logger_syslog=-1\nlogger_syslog_level=2\n"
    )
    needs_second_bss = scenario in WIFI_MULTI_BSS_SCENARIOS
    remote = (
        "IFACE=$(sudo grep -oP '^interface=\\K.*' /etc/hostapd/hostapd.conf 2>/dev/null || true)\n"
        "if [ -z \"$IFACE\" ]; then echo __NO_IFACE__; exit 0; fi\n"
        # A second interface left by a lab built with an older version blocks the first one.
        "SECOND_IFACE=\"${IFACE}1\"\n"
        "sudo iw dev \"$SECOND_IFACE\" del 2>/dev/null\n"
        # Read before the config is overwritten below; see the reload step after the tee.
        "OLD_HIDDEN=$(sudo grep -c '^ignore_broadcast_ssid=1' /etc/hostapd/hostapd.conf 2>/dev/null || true)\n"
        + (
            # Only computed for the OWE-transition scenario — every other
            # scenario's config text has no $SECOND_IFACE/$IFACE_MAC/
            # $SECOND_MAC references, so this is a no-op for them.
            # Two interfaces with the same address cannot both be up, so the second BSS gets the
            # adapter's address marked as "locally administered". One that is marked already
            # (02:...) changes in the next bit instead (06:...).
            "IFACE_MAC=$(cat /sys/class/net/$IFACE/address 2>/dev/null)\n"
            "FIRST=$((0x${IFACE_MAC%%:*}))\n"
            "SECOND_MAC=$(printf '%02x:%s' $(((FIRST | 2) ^ ((FIRST & 2) * 2))) \"${IFACE_MAC#*:}\")\n"
            "if ! sudo iw dev \"$IFACE\" interface add \"$SECOND_IFACE\" type __ap; then echo __NO_SECOND_IFACE__; exit 0; fi\n"
            "sudo iw dev \"$SECOND_IFACE\" del\n"
            if needs_second_bss
            else ""
        )
        # Unquoted heredoc delimiter is deliberate — $IFACE (and, for
        # owe-transition, $SECOND_IFACE/$IFACE_MAC/$SECOND_MAC) must expand.
        + "sudo tee /etc/hostapd/hostapd.conf >/dev/null <<LFCONF\n"
        f"{conf_body}"
        "LFCONF\n"
        + (
            f"sudo sh -c 'echo {_MAC_FILTER_ALLOWED} > /etc/hostapd/hostapd.accept'\n"
            if scenario == "mac-filter"
            else ""
        )
        # The AltoBeam driver reads the hidden-SSID flag only while the VIF is not
        # yet in AP join status (ap.c: `if (priv->join_status != ...JOIN_STATUS_AP)`),
        # i.e. once per driver load. Verified on the live lab with raw beacons: a
        # plain hostapd restart into hidden-ssid kept broadcasting the name, and
        # after hidden-ssid a plain restart into wpa2 stayed hidden. So whenever the
        # hidden state changes, do the same clean stop/unload/reload the lab already
        # does before a pause, then let hostapd start on a fresh driver.
        + f"NEW_HIDDEN={1 if 'ignore_broadcast_ssid=1' in conf_body else 0}\n"
        "if [ \"${OLD_HIDDEN:-0}\" != \"$NEW_HIDDEN\" ] && lsmod | grep -q '^atbm6012bx'; then\n"
        "  sudo systemctl stop hostapd; sleep 1\n"
        "  sudo rmmod atbm6012bx && sudo modprobe atbm6012bx\n"
        "  for i in $(seq 1 40); do [ -e \"/sys/class/net/$IFACE\" ] && break; sleep 1; done\n"
        # The sysfs node appears before nl80211 can actually bring the interface
        # up — verified on the live lab: hostapd failed 7 times in a row right
        # after a reload with "Could not set interface wlan0 flags (UP):
        # Operation not supported" until it happened to land on a later systemd
        # restart-backoff slot ~40s later. Probe real readiness instead of
        # trusting the backoff's timing, so hostapd's first start attempt lands
        # on a working interface.
        "  for i in $(seq 1 60); do\n"
        "    sudo ip link set \"$IFACE\" up 2>/dev/null && { sudo ip link set \"$IFACE\" down 2>/dev/null; break; }\n"
        "    sleep 1\n"
        "  done\n"
        "fi\n"
        # No `set -e`: a failed restart must still reach the status/journal
        # checks below rather than aborting the script right there, which is
        # all the caller would otherwise see (systemd's generic "Job failed"
        # text) instead of hostapd's actual reason (e.g. the driver not
        # supporting 802.11w for a WPA3 request).
        #
        # The up/down probe above narrows but does not close the race: on the
        # live lab, hostapd restarts right after a reload sometimes still hit
        # "Could not set interface wlan0 flags (UP): Operation not supported"
        # for 40-90s, AND that instability outlasts the call that caused it —
        # a later restart that triggered no reload at all hit the exact same
        # error, for over a minute, before the chip settled. So retry the
        # whole stop/start/check cycle here rather than trusting one
        # restart (or systemd's own backoff timing) to land on a working
        # moment. Rapid repeated hidden-ssid toggling (a stress test, not
        # realistic presenter use — one toggle per segment, not six in five
        # minutes) pushed the settle time past 100s more than once, so this
        # is bounded generously (~200s) rather than tightly; still fails
        # loudly if the chip genuinely never recovers.
        "ATTEMPT=0\n"
        "while [ $ATTEMPT -lt 14 ]; do\n"
        "  ATTEMPT=$((ATTEMPT + 1))\n"
        "  sudo systemctl stop hostapd 2>/dev/null\n"
        "  T=$(date '+%Y-%m-%d %H:%M:%S')\n"
        "  sudo systemctl start hostapd\n"
        "  for i in $(seq 1 40); do\n"
        "    st=$(systemctl is-active hostapd)\n"
        "    if [ \"$st\" = active ] && sudo journalctl -u hostapd --since \"$T\" --no-pager | grep -q AP-ENABLED; then break 2; fi\n"
        "    sleep 0.25\n"
        "  done\n"
        "  sleep 2\n"
        "done\n"
        "echo \"$st\"\n"
        "sudo journalctl -u hostapd --no-pager -n 20\n"
    )
    try:
        proc = guest_exec(workspace, hostname, remote, timeout=220)
    except subprocess.TimeoutExpired:
        return False, "timed out reaching the guest"
    except OSError as exc:
        return False, str(exc)
    out = (proc.stdout or "").strip()
    if "__NO_IFACE__" in out:
        return False, (
            "no interface found in this node's hostapd.conf yet — pass a USB "
            "adapter through and let the hostapd role provision first"
        )
    if "__NO_SECOND_IFACE__" in out:
        return False, (
            f"scenario {scenario!r} needs a second AP-mode interface on this adapter "
            "(real OWE-transition is two BSSIDs, unlike SAE's single-BSS transition "
            "mode) — this adapter/driver can only have one"
        )
    if proc.returncode != 0 and not out:
        # The script never ran (VM suspended/off, ssh refused, vagrant error), so there is no
        # hostapd status to interpret — say what the transport reported, not "unknown error".
        err = ((proc.stderr or "").strip().splitlines() or ["no output"])[-1]
        return False, f"could not reach {hostname} (exit {proc.returncode}): {err} - is the VM running?"
    out_lines = out.splitlines()
    status_line = out_lines[0] if out_lines else ""
    if status_line == "active":
        return True, f"hostapd restarted in '{scenario}' mode"
    # Lines after the is-active status are the journalctl tail. Restart=on-
    # failure means systemd retries a few times, so the tail can be mostly
    # "Failed to start"/"Scheduled restart" boilerplate — prefer hostapd's
    # own log lines (its actual reason, e.g. a rejected config line or a
    # driver that doesn't support a requested feature) when any are present.
    journal_lines = [ln for ln in out_lines[1:] if ln.strip()]
    hostapd_lines = [ln for ln in journal_lines if "hostapd[" in ln]
    journal_tail = (hostapd_lines or journal_lines)[-3:]
    reason = " | ".join(journal_tail) or (proc.stderr or "").strip() or "unknown error"
    return False, f"hostapd did not come back up in '{scenario}' mode: {reason}"


# Files the webinar dashboard is allowed to pull out of a guest. Like
# NODE_LOG_SERVICES, kept to an allowlist on the caller side — this function
# itself will fetch any path it's given.
NODE_FILES = {"capture.pcap": "/var/log/labforge/capture.pcap"}


def fetch_node_file(
    workspace: Path, hostname: str, use_docker: bool, remote_path: str,
    *, max_bytes: int = 50_000_000,
) -> tuple[bytes | None, str | None]:
    """Best-effort fetch of one file from inside a guest.

    Piped through base64 over ``vagrant ssh`` / ``docker exec`` so binary
    content (a pcap) survives the trip intact — these commands return text,
    and a raw binary stream through the same channel as journalctl's text
    output risks corruption on any newline/encoding translation along the
    way. Returns (bytes, None) or (None, error); never raises.
    """
    if use_docker:
        argv = ["docker", "compose", "exec", "-T", hostname, "sh", "-c", f"base64 '{remote_path}'"]
    else:
        if not vagrant_available():
            return None, "vagrant is not on PATH"
        if not machine_created(workspace, hostname):
            return None, f"{hostname} has not been created yet"
        argv = ["vagrant", "ssh", hostname, "-c", f"sudo base64 '{remote_path}' 2>&1"]
    try:
        if use_docker:
            proc = subprocess.run(
                argv, cwd=str(workspace), capture_output=True, text=True,
                errors="replace", timeout=90, check=False,
            )
        else:
            with _guest_lock(workspace, hostname):
                proc = _run_killtree(argv, cwd=str(workspace), timeout=90)
    except subprocess.TimeoutExpired:
        return None, "timed out reaching the guest"
    except OSError as exc:
        return None, str(exc)
    if proc.returncode != 0 or not proc.stdout.strip():
        tail_err = (proc.stderr or proc.stdout or "").strip().splitlines()[-2:]
        return None, f"could not read {remote_path}: {' | '.join(tail_err) or 'no output'}"
    try:
        data = base64.b64decode(proc.stdout, validate=False)
    except (binascii.Error, ValueError) as exc:
        return None, f"could not decode file contents: {exc}"
    if len(data) > max_bytes:
        return None, f"file is {len(data)} bytes, over the {max_bytes} limit"
    return data, None


def destroy_lab(lab: Lab, session: Session, *, force: bool = False) -> None:
    """Tear down a lab for real, then delete its workspace and row.

    The VMs / containers are removed first and verified gone. If that fails and
    ``force`` is false, ``DestroyFailed`` is raised and nothing else is deleted,
    so the lab stays visible and can be retried. ``force`` removes the record
    even when teardown failed (for orphans whose infrastructure is already gone).
    """
    lab_id = lab.id or 0
    with _lab_lock(lab_id):
        workspace = Path(lab.workspace_path) if lab.workspace_path else None
        if workspace is not None and workspace.exists():
            if read_build_status(workspace)["phase"] == "running":
                stop_build(workspace, halt_containers=False)
            _stop_daemon(workspace)
            _end_commands_in(workspace)
            is_docker_lab = runtime_of(workspace) == "docker"
            if is_docker_lab:
                result = docker_runtime.teardown(workspace)
                error = None if result.ok else (result.error or "teardown failed")
            else:
                error = _vagrant_teardown(workspace)
                # Another command of the app (a log, a check) can still hold a machine for a moment.
                # Destroying twice is safe, so a refusal gets two more tries before it counts.
                # VMware can refuse once for each machine ("The virtual machine is not powered on",
                # when the machine went off by itself), so the count starts again when one is gone.
                tries, left = 2, _machines_left(workspace)
                while error and tries:
                    _LOGGER.warning("lab %s: destroy did not work, trying again: %s", lab_id, error)
                    time.sleep(10)
                    _end_commands_in(workspace)
                    error = _vagrant_teardown(workspace)
                    now = _machines_left(workspace)
                    tries, left = (2 if now < left else tries - 1), now
            if error and not force:
                _LOGGER.error("lab %s: destroy failed: %s", lab_id, error)
                lab.status = "destroy_failed"
                lab.updated_at = _utcnow()
                session.add(lab)
                session.commit()
                raise DestroyFailed(error)
            # On Windows the daemon's .labforge-agent.log is held open for a
            # second or two after SIGTERM; rmtree won't delete a file that is
            # still open, so a lab would become destroy_failed for a file we
            # own. Wait for the pid to actually exit first (affects VM labs too,
            # which hit the same daemon).
            _wait_for_daemon_exit(workspace)
            # Wazuh-certs and samba-share volumes are mounted into containers
            # that run as root, so plain rmtree leaves .ready / .secadmin-ready
            # (and SMB share files) behind on Linux. For VM labs force_clean
            # stays on the rmtree-with-retries path (no Docker fallback: the
            # host has no Docker) and names the blocking file on failure.
            root = Path(lab.workspace_path).parent if lab.workspace_path else None
            # A command that ran in the folder of a VM lab can hold it open for longer than a log file.
            _end_commands_in(workspace)
            retries = 10 if is_docker_lab else 60
            ok, why = docker_runtime.force_clean_workspace(workspace, workspace_root=root, rmtree_retries=retries)
            if not ok and not force:
                _LOGGER.error("lab %s: folder not removed: %s", lab_id, why)
                lab.status = "destroy_failed"
                lab.updated_at = _utcnow()
                session.add(lab)
                session.commit()
                raise DestroyFailed(
                    f"workspace folder {workspace} could not be removed: {why}"
                )
        purge_lab_rows(session, lab_id)
        session.delete(lab)
        session.commit()
    with _LAB_LOCKS_GUARD:
        _LAB_LOCKS.pop(lab_id, None)


def _run_vagrant_lifecycle(workspace: Path, verb: str) -> None:
    """Run a Vagrant lifecycle command (``halt``/``suspend``) and raise
    ``HaltFailed`` with the real error tail on anything but a clean exit.

    One Windows machine may take 180 s to shut down (graceful_halt_timeout in the Vagrantfile),
    and they go one after another, so the limit grows with the lab.
    """
    timeout = 60 + 200 * _machine_count(workspace)
    if not vagrant_available():
        raise HaltFailed("vagrant is not on PATH")
    try:
        proc = _run_killtree(["vagrant", verb], cwd=str(workspace), timeout=timeout)
    except subprocess.TimeoutExpired:
        raise HaltFailed(f"vagrant {verb} timed out after {timeout}s") from None
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
        raise HaltFailed(f"vagrant {verb} exited {proc.returncode}: {' | '.join(tail)}")


# Every passed-through USB wifi driver role that's known to hang if the host
# side disappears mid-suspend (see docs/labs/wifi/altobeam), mapped to the
# kernel module `_release_usb_radios` must unload before VMware detaches the
# device. This list drifted once already: `ap-target` moved from
# `atbm-wifi-driver` to `rtl8188fu-wifi-driver` (see wifi-lab.json) when the
# chipset swap happened, and `_usb_radio_hosts`/`_release_usb_radios` were
# left hardcoded to only the old role — a suspend of the Realtek-based
# `ap-target` silently skipped this cleanup entirely, leaving hostapd and the
# dongle live right up to the suspend and producing a VM that could not be
# cleanly resumed. Add any future USB wifi driver role here, not as a new
# hardcoded string elsewhere.
_USB_RADIO_DRIVER_ROLES = {
    "atbm-wifi-driver": "atbm6012bx",
    "rtl8188fu-wifi-driver": "rtl8xxxu",
}


def _usb_radio_hosts(workspace: Path) -> list[str]:
    """Hostnames of nodes running a USB wifi driver role that hangs on an abrupt suspend."""
    try:
        topo = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [
        n["config"]["hostname"]
        for n in topo.get("nodes", [])
        if any(
            str(r).split("@")[0] in _USB_RADIO_DRIVER_ROLES
            for r in n.get("config", {}).get("roles", [])
        )
    ]


def _release_usb_radios(workspace: Path, only_host: str | None = None) -> None:
    """Cleanly unload the passed-through USB wifi driver before a suspend.

    Suspending drops the passed-through dongle mid-session, and these chips'
    firmware hangs when the host side vanishes under a loaded driver (seen
    repeatedly, see docs/labs/wifi/altobeam). Stop the AP and unload the module
    first so the device is idle when VMware detaches it. Best effort: a
    failure here must not block the pause. Pass ``only_host`` to scope this
    to a single per-VM pause rather than every USB-radio host in the lab.
    """
    try:
        topo = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for node in topo.get("nodes", []):
        cfg = node.get("config", {})
        if only_host is not None and cfg.get("hostname") != only_host:
            continue
        roles = [str(r).split("@")[0] for r in cfg.get("roles", [])]
        module = next((_USB_RADIO_DRIVER_ROLES[r] for r in roles if r in _USB_RADIO_DRIVER_ROLES), None)
        if module:
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                _run_killtree(
                    ["vagrant", "ssh", cfg.get("hostname", ""), "-c",
                     f"sudo systemctl stop hostapd dnsmasq; sudo rmmod {module}; sync"],
                    cwd=str(workspace), timeout=90,
                )


# vagrant-vmware-desktop has a known flake: right after a guest's
# hostname/interface rename, the brief network bounce can drop the SSH
# session the "Configuring network adapters within the VM" step is using,
# and vagrant aborts *that one machine's* `up` with this message — exiting
# the whole multi-machine `vagrant up` non-zero even though the VM itself
# finishes booting fine a few seconds later. Reproduced live: `siem` hit
# this during a resume, `vagrant up` exited 1, and `vmrun list` moments
# later showed `siem` (and every other VM) genuinely running. Retrying
# `vagrant up <that-one-host>` alone resolves it without touching the other
# machines or reporting a false failure to the user.
_VAGRANT_UP_FLAKE_SIGNATURE = "SSH connection was unexpectedly closed"

# The same plugin can lose sight of a machine right after "Machine booted and ready!": it finds no
# address for it at the moment the setup script should start, and `vagrant up` ends there, before
# the machines that come after it. Vagrant has already written down that the machine was set up, so
# a plain `up` would skip its script. It has to be asked for.
_VAGRANT_UP_NOT_READY = "not yet ready for SSH"

# A new Windows machine can freeze while it loads its drivers in its very first start (seen on a
# computer where VMware runs on top of Hyper-V: no heartbeat, no disk activity, until Vagrant gave
# up after 30 minutes). Waiting longer does not help. Vagrant writes ``action_provision`` as soon as
# a machine has answered once; without that file nothing was ever set up in it, so it is safe to
# delete that one machine and make it again. A machine that has the file is never deleted.
_VAGRANT_UP_NEVER_STARTED = "Timed out while waiting for the machine to boot"
# Stands in for ``action_provision`` where LabForge took that away to have the setup run again.
_SETUP_BEGUN = "labforge_setup_begun"

# VirtualBox's provider has been default-serial on `vagrant up` for years, but
# other providers (VMware, libvirt) default to parallel, and a parallel up
# across a lab that mixes a Linux `vagrant ssh` probe (SSH-cache warmup) with
# a Windows guest's long post-boot provisioner has raced the machine lock on
# at least one Windows retest. Force serial everywhere so each guest finishes
# before the next starts; the wall-time cost on an AD lab is small compared
# with AD DS promotion, and the ordering is exactly what domain-joined wants.
_VAGRANT_UP_SERIAL = "--no-parallel"


def _vagrant_up_argv(base_argv: list[str] | None = None, recover_hosts: list[str] | None = None) -> list[str]:
    """Build the argv for a resilient ``vagrant up``.

    Runs ``base_argv`` (default ``["vagrant", "up"]`` — pass e.g.
    ``["vagrant", "up", "--provider", provider]`` for a first-time build),
    watches its output for ``_VAGRANT_UP_FLAKE_SIGNATURE``,
    ``_VAGRANT_UP_NOT_READY`` and ``_VAGRANT_UP_NEVER_STARTED`` (that machine is
    made again first, once), and if one is seen in a failed run, retries
    ``vagrant up <host>`` for the specific machine that flaked (identified
    from the last ``==> <host>:`` line before the error) up to twice before
    giving up on it. Then ``base_argv`` runs again, for the machines that the
    failed run did not get to; its exit code counts. Afterward chains the USB radio-recovery
    provisioner for any host in ``recover_hosts``, since ``vagrant up`` does
    not re-run ``run: "always"`` provisioners for a machine that was already
    running going in.
    """
    base_argv = base_argv or ["vagrant", "up"]
    script = f'''
import glob, os, re, subprocess, sys, time

FLAKE = {_VAGRANT_UP_FLAKE_SIGNATURE!r}
NOT_READY = {_VAGRANT_UP_NOT_READY!r}
NEVER_STARTED = {_VAGRANT_UP_NEVER_STARTED!r}
WAIT = float(os.environ.get("LABFORGE_VAGRANT_WAIT", "20"))
base_argv = {base_argv!r}
recover = {(recover_hosts or [])!r}
provider = base_argv[base_argv.index("--provider"):][:2] if "--provider" in base_argv else []
HOST_RE = re.compile(r"==>\\s+([A-Za-z0-9][A-Za-z0-9._-]*):")

def was_set_up(host):
    return any(glob.glob(os.path.join(".vagrant", "machines", host, "*", name))
               for name in ("action_provision", {_SETUP_BEGUN!r}))

def make_again(host):
    print(f"[labforge] {{host}} froze in its first start and was never set up; "
          f"deleting it and making it again", flush=True)
    if subprocess.call(["vagrant", "destroy", "-f", host]) != 0:
        return False
    rc, again = run(["vagrant", "up", *provider, host])
    if rc != 0 and again.get(host) is not None:
        return retry(host, again[host])
    return rc == 0

def run(argv):
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1)
    last_host = None
    flaked = {{}}  # host -> what `vagrant up <host>` needs besides, None: make it again
    for line in proc.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        m = HOST_RE.match(line)
        if m:
            last_host = m.group(1)
        if FLAKE in line and last_host:
            flaked.setdefault(last_host, [])
        if NOT_READY in line and last_host:
            flaked[last_host] = ["--provision"]
        if NEVER_STARTED in line and last_host and not was_set_up(last_host):
            flaked[last_host] = None
    return proc.wait(), flaked

def retry(host, extra):
    for attempt in range(2):
        print(f"[labforge] {{host}} hit a known boot-SSH flake, "
              f"retrying vagrant up for just this host (attempt {{attempt + 1}})", flush=True)
        time.sleep(WAIT)
        rc, again = run(["vagrant", "up", host, *extra])
        if rc == 0:
            return True
        if again.get(host, extra) is None:
            return False
        extra = again.get(host, extra)
    return False

rc, flaked = run(base_argv)
tried = set()
while rc != 0 and set(flaked) - tried:
    tried |= set(flaked)
    if not all([make_again(host) if extra is None else retry(host, extra) for host, extra in flaked.items()]):
        break
    print("[labforge] going on with the other machines", flush=True)
    rc, flaked = run(base_argv)

for host in recover:
    subprocess.call(["vagrant", "provision", host, "--provision-with", "usb-radio-recover"])

sys.exit(rc)
'''
    return [sys.executable, "-c", script]


def _unfinished_setups(workspace: Path) -> set[str]:
    """Machines whose setup the last run began and did not finish, going by build.log."""
    hosts: set[str] = set()
    try:
        with (workspace / BUILD_LOG).open("r", encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                m = _VM_LINE_RE.match(raw)
                if not m:
                    continue
                host, rest = m.group(1), m.group(2)
                # The radio step runs at every start, also on a machine that is done.
                if rest.startswith("Running provisioner") and "usb-radio-recover" not in rest:
                    hosts.add(host)
                elif "LabForge provisioner complete" in rest:
                    hosts.discard(host)
    except OSError:
        return set()
    return hosts


def _set_up_unfinished_again(workspace: Path) -> None:
    """Make the next ``vagrant up`` run the setup again where it broke off.

    Vagrant writes ``action_provision`` before it runs the scripts, so it takes such a machine for
    done and skips it. Without the file it sets the machine up. Machines that are done keep theirs.
    """
    for host in _unfinished_setups(workspace):
        for done in (workspace / ".vagrant" / "machines" / host).glob("*/action_provision"):
            (done.parent / _SETUP_BEGUN).touch()
            done.unlink()


def halt_lab(lab: Lab, session: Session) -> None:
    """Stop a lab's VMs/containers and keep its data. ``resume_lab`` brings it back.

    Docker: ``compose stop``. Vagrant: ``vagrant halt`` (clean guest shutdown,
    full poweroff — for a faster round-trip that keeps RAM state, see
    ``pause_lab`` instead).
    """
    lab_id = lab.id or 0
    with _lab_lock(lab_id):
        workspace = Path(lab.workspace_path) if lab.workspace_path else None
        if workspace is None or not workspace.exists():
            raise HaltFailed("The lab workspace is gone, so there is nothing to stop. Destroy the lab instead.")
        runtime = runtime_of(workspace)
        if read_build_status(workspace)["phase"] == "running":
            stop_build(workspace)
        _stop_daemon(workspace)
        if runtime == "docker":
            result = docker_runtime.halt(workspace)
            if not result.ok:
                raise HaltFailed(result.error or "docker compose stop failed")
        else:
            _run_vagrant_lifecycle(workspace, "halt")
        lab.status = "stopped"
        lab.updated_at = _utcnow()
        session.add(lab)
        session.commit()


def pause_lab(lab: Lab, session: Session) -> None:
    """Pause a lab without tearing it down.

    Vagrant: ``vagrant suspend`` — saves real guest RAM state to disk and
    powers the VM off; ``resume`` restores exactly where it left off with
    no boot sequence. Docker: ``docker compose pause`` — freezes every
    container's processes in place via the cgroup freezer (no stop, no
    restart on the way back); it uses no CPU while paused but still holds
    its RAM, which is a different trade-off than Vagrant's suspend-to-disk
    but still meaningfully faster/less disruptive to come back from than
    Stop + Start.
    """
    lab_id = lab.id or 0
    with _lab_lock(lab_id):
        workspace = Path(lab.workspace_path) if lab.workspace_path else None
        if workspace is None or not workspace.exists():
            raise HaltFailed("The lab workspace is gone, so there is nothing to pause. Destroy the lab instead.")
        runtime = runtime_of(workspace)
        if read_build_status(workspace)["phase"] == "running":
            stop_build(workspace)
        _stop_daemon(workspace)
        if runtime == "docker":
            result = docker_runtime.pause(workspace)
            if not result.ok:
                raise HaltFailed(result.error or "docker compose pause failed")
        else:
            _release_usb_radios(workspace)
            _run_vagrant_lifecycle(workspace, "suspend")
        lab.status = "paused"
        lab.updated_at = _utcnow()
        session.add(lab)
        session.commit()


def resume_lab(lab: Lab, session: Session, *, rebuild: bool = False, only: str | None = None) -> int:
    """Start a stopped or paused lab again. Returns the build pid.

    ``rebuild`` also runs the setup again on every machine, and creates the
    ones that are missing. ``only`` does that for one machine.

    Docker: ``compose up``. Vagrant: ``vagrant resume`` when the lab was
    paused (fast, restores saved RAM state) or ``vagrant up`` when it was
    halted/failed/partial (boots from poweroff — still fast, since nothing
    needs reprovisioning, but a real boot sequence). Progress shows up in
    the normal /build/status and /build/log endpoints either way.
    """
    lab_id = lab.id or 0
    with _lab_lock(lab_id):
        workspace = Path(lab.workspace_path) if lab.workspace_path else None
        if workspace is None or not workspace.exists():
            raise HaltFailed("The lab workspace is gone. Build the lab again.")
        runtime = runtime_of(workspace)
        if only is not None:
            known = _compose_services(workspace) if runtime == "docker" else _expected_vm_hostnames(workspace)
            if only not in known:
                raise NodeNotFound(f"No machine named {only} in this lab")
        rebuild = rebuild or only is not None
        if runtime == "docker":
            if not (workspace / docker_runtime.COMPOSE_FILE).exists():
                raise HaltFailed("The lab workspace is gone. Build the lab again.")
            if lab.status not in ("stopped", "paused", "failed", "partial", "unknown"):
                raise HaltFailed(f"The lab is {lab.status}, only a stopped or paused lab can be started.")
            project = docker_runtime.read_project(workspace)
            if not project:
                raise HaltFailed("The lab has no .labforge-project file, build it again.")
            if lab.status == "paused" and not rebuild:
                # Containers are frozen, not stopped — `compose unpause` is
                # near-instant and needs none of the cold-start machinery
                # below (no prereq re-check, no sentinel reset, no spawned
                # build process to wait on).
                result = docker_runtime.unpause(workspace, project)
                if not result.ok:
                    raise HaltFailed(result.error or "docker compose unpause failed")
                lab.status = "running"
                lab.updated_at = _utcnow()
                session.add(lab)
                session.commit()
                # Pause leaves this marker behind; without clearing it the new daemon exits at once.
                (workspace / ".labforge-daemon-stop").unlink(missing_ok=True)
                _spawn_daemon(lab, workspace)
                return 0
            problem = docker_runtime.prereq_problem()
            if problem:
                raise BuildPrereqError(problem[1], problem[0])
            for sentinel in (BUILD_EXIT, BUILD_ABORTED, BUILD_PID, ".labforge-daemon-stop"):
                (workspace / sentinel).unlink(missing_ok=True)
            topology = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
            nodes_ = topology.get("nodes", [])
            has_win = any(str(n.get("config", {}).get("os", "")).startswith("windows") for n in nodes_)
            # Mirrors the slow-first-boot bump on the build path (see compose_generator._SLOW_FIRST_BOOT_ROLES).
            has_slow = any(
                r in {"wazuh-manager", "splunk-enterprise", "elastic"}
                for n in nodes_
                for r in (n.get("config", {}).get("roles") or [])
            )
            if has_win:
                wait = 5400
            elif has_slow:
                wait = 1800
            else:
                wait = 900
            argv = docker_runtime.up_command(project, wait_timeout=wait)
            if rebuild:
                argv += ["--force-recreate", *(["--no-deps", only] if only else [])]
            pid = _spawn_build(
                workspace,
                argv,
                banner=f"--- {'rebuild' if rebuild else 'resume'} runtime=docker project={project} ---",
                only=only,
            )
        else:
            if not (workspace / "Vagrantfile").exists():
                raise HaltFailed("The lab workspace is gone. Build the lab again.")
            # "unknown" happens when the DB's last-known status can't be trusted —
            # e.g. a VM process was killed outside the app (host crash, manual
            # `taskkill`, VirtualBox itself wedging) rather than through halt/pause.
            # `vagrant up` is the right recovery either way: idempotent against an
            # already-running VM, and boots a genuinely stopped one.
            if lab.status not in ("stopped", "paused", "failed", "partial", "unknown"):
                raise HaltFailed(f"The lab is {lab.status}, only a stopped or paused lab can be started.")
            if not vagrant_available():
                raise BuildPrereqError("Vagrant is not installed or not on PATH.", "vagrant_missing")
            for sentinel in (BUILD_EXIT, BUILD_ABORTED, BUILD_PID, ".labforge-daemon-stop"):
                (workspace / sentinel).unlink(missing_ok=True)
            # `vagrant up` on a suspended VM resumes it AND runs the run:"always"
            # provisioners (USB radio recovery); a bare `vagrant resume` skips them.
            # `_vagrant_up_argv` also absorbs the known vagrant-vmware-desktop
            # boot-SSH flake (see its docstring) instead of letting one
            # transient hiccup report the whole resume as failed.
            verb = "up"
            radios = _usb_radio_hosts(workspace)
            if rebuild:
                # A plain `vagrant up` skips the setup of a machine whose setup broke off:
                # Vagrant notes "provisioned" before it runs the scripts, not after.
                argv = _vagrant_up_argv(
                    ["vagrant", "up", "--provider", vagrant_provider_name(Provider(lab.provider)), _VAGRANT_UP_SERIAL,
                     "--provision", *([only] if only else [])],
                    recover_hosts=[h for h in radios if only in (None, h)],
                )
            else:
                _set_up_unfinished_again(workspace)
                argv = _vagrant_up_argv(recover_hosts=radios)
            pid = _spawn_build(
                workspace,
                argv,
                banner=f"--- {'rebuild' if rebuild else 'resume'} runtime=vagrant verb={verb} ---",
                only=only,
            )
        lab.status = "building"
        lab.updated_at = _utcnow()
        session.add(lab)
        session.commit()
    _spawn_daemon(lab, workspace)
    return pid


class NodeNotFound(RuntimeError):
    """Raised when a hostname isn't one of this lab's Vagrant machines."""


def _require_vagrant_node(workspace: Path, hostname: str) -> None:
    """Raise if ``hostname`` isn't a machine Vagrant actually knows about in
    this workspace — guards against typos silently no-opping against a
    machine name vagrant doesn't recognize."""
    if not (workspace / ".vagrant" / "machines" / hostname).is_dir():
        raise NodeNotFound(f"{hostname!r} is not a machine in this lab.")


def _live_lab_status(workspace: Path) -> str | None:
    """The lab's current status read from the real runtime, using the same
    computation the agent heartbeat uses (``_compose_status`` /
    ``_vagrant_status``). ``None`` when it can't be read.

    A per-node stop/pause/start used to leave ``lab.status`` untouched and
    rely on the next heartbeat to reconcile it, so stopping one machine left
    the whole lab reading "running" until (or unless) a heartbeat arrived.
    Callers use this to set the new status straight away.
    """
    with contextlib.suppress(Exception):
        from labforge_agent import daemon as _daemon

        if runtime_of(workspace) == "docker":
            lab_status, _vms = _daemon._compose_status(workspace)
        else:
            lab_status, _vms = _daemon._vagrant_status(workspace)
        if lab_status and lab_status != "unknown":
            return lab_status
    return None


def _reflect_node_status(lab: Lab, session: Session, workspace: Path) -> None:
    """Set ``lab.status`` from the live runtime after a per-node action."""
    new_status = _live_lab_status(workspace)
    if new_status and new_status != lab.status:
        lab.status = new_status
        lab.updated_at = _utcnow()
        session.add(lab)
        session.commit()


def _docker_node_action(workspace: Path, hostname: str, verb: str) -> None:
    """One container of a Docker lab: ``docker compose <verb> <hostname>``."""
    state = docker_runtime.service_state(workspace, hostname)
    if state is None:
        raise NodeNotFound(f"{hostname!r} is not a machine in this lab.")
    if verb == "start" and state == "paused":
        verb = "unpause"  # a frozen container resumes where it was; `start` would do nothing
    elif verb == "pause" and state == "paused":
        return
    elif verb == "pause" and state != "running":
        raise HaltFailed(f"{hostname} is {state}, so it cannot be paused. Start it first.")
    result = docker_runtime.service_action(workspace, verb, hostname)
    if not result.ok:
        raise HaltFailed(result.error or f"docker compose {verb} {hostname} failed")


def stop_node(lab: Lab, session: Session, hostname: str) -> None:
    """Fully power off one VM in a Vagrant-backed lab, leaving the rest alone.

    Mirrors ``halt_lab`` but scoped to a single machine (``vagrant halt
    <hostname>``), so a per-VM Stop button doesn't have to take the whole
    lab down.
    """
    lab_id = lab.id or 0
    with _lab_lock(lab_id):
        workspace = Path(lab.workspace_path) if lab.workspace_path else None
        if workspace is None or not workspace.exists():
            raise HaltFailed("The lab workspace is gone, so there is nothing to stop. Destroy the lab instead.")
        if runtime_of(workspace) == "docker":
            _docker_node_action(workspace, hostname, "stop")
            _reflect_node_status(lab, session, workspace)
            return
        _require_vagrant_node(workspace, hostname)
        # Unlike pause_node's suspend, a clean `vagrant halt` guest shutdown
        # already stops services (hostapd included) in the normal order —
        # no USB-release cleanup needed here, matching `halt_lab`.
        if not vagrant_available():
            raise HaltFailed("vagrant is not on PATH")
        try:
            proc = _run_killtree(["vagrant", "halt", hostname], cwd=str(workspace), timeout=180)
        except subprocess.TimeoutExpired:
            raise HaltFailed(f"vagrant halt {hostname} timed out") from None
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            raise HaltFailed(f"vagrant halt {hostname} exited {proc.returncode}: {' | '.join(tail)}")
        _reflect_node_status(lab, session, workspace)


def pause_node(lab: Lab, session: Session, hostname: str) -> None:
    """Suspend (save-state) one VM in a Vagrant-backed lab, leaving the rest alone."""
    lab_id = lab.id or 0
    with _lab_lock(lab_id):
        workspace = Path(lab.workspace_path) if lab.workspace_path else None
        if workspace is None or not workspace.exists():
            raise HaltFailed("The lab workspace is gone, so there is nothing to pause. Destroy the lab instead.")
        if runtime_of(workspace) == "docker":
            _docker_node_action(workspace, hostname, "pause")
            _reflect_node_status(lab, session, workspace)
            return
        _require_vagrant_node(workspace, hostname)
        if hostname in _usb_radio_hosts(workspace):
            _release_usb_radios(workspace, only_host=hostname)
        if not vagrant_available():
            raise HaltFailed("vagrant is not on PATH")
        try:
            proc = _run_killtree(["vagrant", "suspend", hostname], cwd=str(workspace), timeout=180)
        except subprocess.TimeoutExpired:
            raise HaltFailed(f"vagrant suspend {hostname} timed out") from None
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            raise HaltFailed(f"vagrant suspend {hostname} exited {proc.returncode}: {' | '.join(tail)}")
        _reflect_node_status(lab, session, workspace)


def start_node(lab: Lab, session: Session, hostname: str) -> None:
    """Bring one VM in a Vagrant-backed lab up, leaving the rest alone.

    Works equally for a halted, suspended, or (per the stale-DB ``"unknown"``
    case ``resume_lab`` already handles) externally-killed VM — ``vagrant up
    <hostname>`` is the single right verb for all three. Reuses
    ``_vagrant_up_argv`` for the same boot-SSH-flake retry and USB
    radio-recovery chaining the whole-lab resume path gets. Synchronous
    (unlike the whole-lab build/resume path) since a single VM's boot is
    quick enough not to need the background build-log machinery — the
    caller gets a definitive answer in the response.
    """
    lab_id = lab.id or 0
    with _lab_lock(lab_id):
        workspace = Path(lab.workspace_path) if lab.workspace_path else None
        if workspace is None or not workspace.exists():
            raise HaltFailed("The lab workspace is gone. Build the lab again.")
        if runtime_of(workspace) == "docker":
            _docker_node_action(workspace, hostname, "start")
            _reflect_node_status(lab, session, workspace)
            return
        _require_vagrant_node(workspace, hostname)
        if not vagrant_available():
            raise HaltFailed("vagrant is not on PATH")
        recover = [hostname] if hostname in _usb_radio_hosts(workspace) else []
        argv = _vagrant_up_argv(["vagrant", "up", hostname], recover_hosts=recover)
        try:
            proc = _run_killtree(argv, cwd=str(workspace), timeout=300)
        except subprocess.TimeoutExpired:
            raise HaltFailed(f"vagrant up {hostname} timed out") from None
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            raise HaltFailed(f"vagrant up {hostname} exited {proc.returncode}: {' | '.join(tail)}")
        _reflect_node_status(lab, session, workspace)


_VMWARE_NETWORK_HINT = (
    "LabForge: VMware could not create the lab network. Open the Virtual Network Editor as Administrator "
    "(VMware > Edit > Virtual Network Editor), add a host-only network on the lab's subnet with DHCP off, "
    "then start the lab again."
)


_VMWARE_FULL_HINT = (
    "LabForge: VMware did not open this machine. Most often its window still holds too many old machines. "
    "Shut down your own machines and close VMware completely. Then open LabForge > Settings > Providers, "
    "press Clean up VMware's list, and build the lab again."
)


def _with_hints(lines: list[str]) -> list[str]:
    """Plain-language advice added after a known Vagrant error line."""
    out: list[str] = []
    for ln in lines:
        out.append(ln)
        if "Failed to create new device" in ln or "failed to create a new VMware networking device" in ln:
            out.append(_VMWARE_NETWORK_HINT)
        elif "Error: There was an error in communication" in ln:
            out.append(_VMWARE_FULL_HINT)
    return out


# docker buildx wget dot-progress: `#8 4.413  31900K .......... .......... ... 41% 7.29M 4s`.
# Each log of a slow Dockerfile pull is a few hundred of these and little else, which makes the
# Logs tab unusable. Pattern is strict: #N timestamp NNNNK dots... NN% rate eta.
_WGET_DOT_RE = re.compile(
    r"^(#\d+\s+\d+(?:\.\d+)?\s+)?\s*\d+K[ .]+\d+%\s+[\d.]+[KMG]?\s+\d+[smh]?\s*$"
)
# `#8 ...  31900K .......... ...` without the percentage (first/last of the block).
_WGET_DOT_NO_PCT_RE = re.compile(r"^(#\d+\s+\d+(?:\.\d+)?\s+)?\s*\d+K[ .]+$")
# Vagrant box download: `box: Progress: 37% (Rate: 11.4M/s, Estimated time remaining: 0:00:12)`.
_VAGRANT_DL_RE = re.compile(r"Progress:\s+(\d+)%")
# Compose buildx layer-pull progress a client drew with spinners (`#5 extracting sha256:... 3.1s`).
_BUILDX_STEP_RE = re.compile(r"^#\d+\s+(?:extracting|resolve|exporting layers|transferring)\s")


def _collapse_progress(lines: list[str]) -> list[str]:
    """Fold a run of download-progress lines into a single `... downloading X%` placeholder.

    The log on disk stays verbatim. Only what the UI tails is collapsed. The algorithm walks
    once through the chunk, keeps a running counter of consecutive matches, and on the first
    non-progress line emits one summary line in their place. A reader that polls mid-download
    sees the latest percentage; the final report (with Mbps and eta) is kept so the reader
    knows what the collapsed run was.
    """
    out: list[str] = []
    run: list[str] = []
    last_pct: str | None = None

    def flush() -> None:
        nonlocal last_pct
        if not run:
            return
        if len(run) <= 2:
            out.extend(run)
        else:
            # Keep the final line, which usually carries the summary (`100% 10.6M=7.0s`), and
            # prepend one collapsed marker so the UI knows what was folded.
            marker = f"... folded {len(run) - 1} progress lines"
            if last_pct is not None:
                marker += f" (at {last_pct}%)"
            out.append(marker)
            out.append(run[-1])
        run.clear()
        last_pct = None

    for ln in lines:
        pct_match: str | None = None
        if _WGET_DOT_RE.match(ln) or _WGET_DOT_NO_PCT_RE.match(ln):
            m = re.search(r"(\d+)%", ln)
            if m:
                pct_match = m.group(1)
        else:
            vm = _VAGRANT_DL_RE.search(ln)
            if vm:
                pct_match = vm.group(1)
            elif _BUILDX_STEP_RE.match(ln):
                # Not a strict pct match, but still noisy: fold as 'in progress' line.
                pct_match = ""
        if pct_match is not None:
            run.append(ln)
            if pct_match:
                last_pct = pct_match
            continue
        flush()
        out.append(ln)
    flush()
    return out


def read_log_chunk(workspace: Path, since: int = 0, max_bytes: int = 64 * 1024) -> dict:
    """Tail-style read of build.log from byte offset ``since``.

    Returns ``{lines: [...], next_offset: N, bytes_total: M}``.
    """
    path = workspace / BUILD_LOG
    if not path.exists():
        return {"lines": [], "next_offset": since, "bytes_total": 0}
    size = path.stat().st_size
    if since > size:
        # Log was rotated/truncated; rewind.
        since = 0
    with path.open("rb") as fh:
        fh.seek(since)
        chunk = fh.read(max_bytes)
    text = chunk.decode("utf-8", errors="replace")
    # Hold back any incomplete trailing line so the next poll picks it up
    # whole.
    if not text.endswith("\n"):
        last_nl = text.rfind("\n")
        if last_nl >= 0:
            text[last_nl + 1 :]
            text = text[: last_nl + 1]
            chunk_consumed = len(text.encode("utf-8"))
        else:
            chunk_consumed = 0
    else:
        chunk_consumed = len(chunk)
    raw = [ln for ln in text.split("\n") if ln]
    lines = _with_hints(_collapse_progress(raw))
    return {
        "lines": lines,
        "next_offset": since + chunk_consumed,
        "bytes_total": size,
    }


_EXTERNAL_NODE_TYPES = frozenset({"internet"})


def _expected_vm_count(workspace: Path) -> int:
    """How many VMs Vagrant should build for this workspace. -1 if unknown.

    External nodes (the abstract "internet" endpoint; see generator
    ``_is_provisionable``) have no Vagrant VM and are excluded here so a
    non-zero vagrant exit with every real VM up can no longer slip past
    the succeeded check.
    """
    try:
        topo = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return -1
    nodes = topo.get("nodes")
    if not isinstance(nodes, list):
        return -1
    return sum(1 for n in nodes if isinstance(n, dict) and n.get("type") not in _EXTERNAL_NODE_TYPES)


def _expected_vm_hostnames(workspace: Path) -> list[str]:
    """Hostnames Vagrant should build. Empty list on any read failure.

    Used by read_build_status to confirm every machine reached the
    provisioner-complete phase before promoting a non-zero exit to
    succeeded, and by the daemon to seed "not_created" entries for VMs
    the build never even reached.
    """
    try:
        topo = json.loads((workspace / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    nodes = topo.get("nodes")
    if not isinstance(nodes, list):
        return []
    out: list[str] = []
    for n in nodes:
        if not isinstance(n, dict) or n.get("type") in _EXTERNAL_NODE_TYPES:
            continue
        hostname = ((n.get("config") or {}).get("hostname")) if isinstance(n.get("config"), dict) else None
        if isinstance(hostname, str) and hostname:
            out.append(hostname)
    return out


def _provider_vms_running(workspace: Path) -> int:
    """Cheap, per-provider probe: how many of this workspace's VMs are up?

    Each Vagrant-managed VM stamps its hypervisor UUID into
    ``.vagrant/machines/<name>/<provider>/id`` when it's first created.
    We collect those UUIDs and cross-reference against the hypervisor's
    running-VM list — UUID match is provider-canonical and survives
    every renaming convention (the human-readable VM name embeds the
    topology label which we can't reverse-engineer from the workspace
    slug).

    Returns the count of VMs whose hypervisor process can still be
    observed. Returns -1 when we can't probe at all (no .vagrant dir,
    no provider CLI on PATH) — callers treat that as "unknown" and do
    NOT promote a failure to partial in that case.
    """
    machines_dir = workspace / ".vagrant" / "machines"
    if not machines_dir.exists():
        return -1

    # Collect (machine_name, provider, uuid) tuples for every VM
    # Vagrant has created. We use the directory layout instead of
    # parsing state files because the layout is documented and
    # stable across Vagrant 2.2 → 2.4.
    expected: list[tuple[str, str, str]] = []
    try:
        for machine_dir in machines_dir.iterdir():
            if not machine_dir.is_dir():
                continue
            machine = machine_dir.name
            for provider_dir in machine_dir.iterdir():
                if not provider_dir.is_dir():
                    continue
                id_file = provider_dir / "id"
                if not id_file.exists():
                    continue
                try:
                    uuid = id_file.read_text(encoding="utf-8").strip()
                except OSError:
                    continue
                if uuid:
                    expected.append((machine, provider_dir.name, uuid))
    except OSError:
        return -1
    if not expected:
        return -1

    # We only check VirtualBox + VMware because they're the two
    # providers LabForge supports today. libvirt would require
    # virsh + a session bus; bail to -1 in that case so the caller
    # doesn't make a decision on stale data.
    providers = {p for _, p, _ in expected}
    if "vmware_desktop" in providers and "virtualbox" not in providers:
        # `vmrun list` prints the .vmx path of each running VM; Vagrant keeps
        # them under this workspace's .vagrant/machines tree.
        vmrun = hostenv.vmrun_path()
        if not vmrun:
            return -1
        try:
            out = subprocess.run(
                [vmrun, "list"], capture_output=True, text=True, errors="replace", timeout=10, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return -1
        # A recorded `.vmx` path can use a Windows junction's alias (the
        # workspace path) while `vmrun list` reports the real, resolved
        # target underneath it — or vice versa, if one machine happened to
        # be created from a shell whose cwd resolved the junction
        # differently than the others (reproduced live: wifi-lab-3's
        # `ap-second` recorded `E:\LABS\...`, the other four recorded
        # `F:\Workspaces\...`, same junction, same VM). A plain string
        # prefix/equality check then silently misses that one machine
        # forever, undercounting "alive" VMs by exactly the suspended/
        # already-running count mismatch this probe exists to avoid.
        # Resolve both sides through realpath first — the same approach
        # `_vmx_key()` in packages/agent/labforge_agent/daemon.py already
        # uses for the lab-level status, so these two independent
        # VM-liveness probes agree on the same underlying fact.
        def _vmx_key(path: str) -> str:
            return os.path.normcase(os.path.realpath(path.strip()))

        recorded_vmx = {_vmx_key(vmx) for machine, provider, vmx in expected if provider == "vmware_desktop"}
        return sum(1 for line in (out.stdout or "").splitlines() if _vmx_key(line) in recorded_vmx)
    if "virtualbox" not in providers:
        return -1

    try:
        out = subprocess.run(
            [*_vboxmanage_command(), "list", "runningvms"],
            capture_output=True,
            text=True, errors="replace",
            timeout=5,
            check=False,
        )
        running_blob = out.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return -1

    # Each line looks like:  "labforge-foo-kali" {2644078d-...}
    # We just look for the UUIDs Vagrant stamped — name renaming
    # cannot fool the match.
    alive = sum(
        1 for _machine, provider, uuid in expected
        if provider == "virtualbox" and uuid in running_blob
    )
    return alive


def _vboxmanage_command() -> list[str]:
    return hostenv.vboxmanage_command()


def read_build_status(workspace: Path) -> dict:
    """Resolve build state from sentinel files.

    Normally the ``.build.exit`` exit code is authoritative — zero means
    succeeded, anything else failed, plus the ``.build.aborted`` flag
    overrides to ``aborted``. The one tricky case the original logic got
    wrong: ``vagrant up`` can exit non-zero (e.g. SSH timeout on the last
    VM) WHILE earlier VMs in the multi-machine config are healthy and
    SSH-reachable. We now poll the hypervisor's running-VM list and, when
    at least one of this workspace's VMs is alive, downgrade ``failed``
    to ``partial`` so the dashboard reflects what the user can actually
    see in VirtualBox / VMware.
    """
    pid_file = workspace / BUILD_PID
    exit_file = workspace / BUILD_EXIT
    aborted_file = workspace / BUILD_ABORTED
    if exit_file.exists():
        body = exit_file.read_text(encoding="utf-8").strip().splitlines()
        try:
            exit_code = int(body[0])
        except (IndexError, ValueError):
            exit_code = -1
        finished_at = body[1] if len(body) > 1 else None
        if aborted_file.exists():
            phase = "aborted"
        elif exit_code == 0 and (runtime_of(workspace) == "docker" or not (workspace / BUILD_ONLY).exists()):
            phase = "succeeded"
        else:
            # One machine went well, which says nothing about the others, or the
            # build exited non-zero. Check if any VM is still alive in
            # the hypervisor — if so this is a partial success rather
            # than a hard failure. If EVERY VM this workspace defines is
            # alive, treat it as a full success instead: a non-zero vagrant
            # exit can come from a transient per-VM hiccup (see
            # `_vagrant_up_argv`'s docstring — reproduced live, `siem` hit
            # this during a resume while every VM including itself ended up
            # running) and reporting "partial" in that case just leaves the
            # dashboard showing a stale retry prompt for a lab that is
            # actually fully up.
            if runtime_of(workspace) == "docker":
                # Healthy machines against the compose services: a container that is
                # up but still "starting" or "unhealthy" is not a finished build, and
                # once it turns healthy the phase upgrades to succeeded by itself.
                alive = docker_runtime.healthy_running_count(workspace)
                expected = len(_compose_services(workspace)) or -1
                every_machine_ready = expected > 0 and alive >= expected
            else:
                alive = _provider_vms_running(workspace)
                expected = _expected_vm_count(workspace)
                # Running != provisioned. A box that powered on but died at
                # "Setting hostname..." is still "running" in vmrun; only
                # the "Machine booted and ready!" / "LabForge provisioner
                # complete" marker means the shell provisioners finished.
                expected_hosts = _expected_vm_hostnames(workspace)
                phases = parse_per_vm_phases(workspace) if expected_hosts else {}
                every_machine_ready = (
                    expected > 0
                    and alive >= expected
                    and bool(expected_hosts)
                    and all(phases.get(h) == "ready" for h in expected_hosts)
                )
            up_any = docker_runtime.running_count(workspace) if runtime_of(workspace) == "docker" else alive
            if up_any <= 0 and alive <= 0:
                phase = "failed"
            elif every_machine_ready:
                phase = "succeeded"
                exit_code = 0  # every machine is up AND provisioned: a late hiccup only.
            else:
                phase = "partial"
            if phase != "succeeded" and exit_code == 0:
                exit_code = 1  # the retried machine is fine, the build as a whole is not
        result = {
            "phase": phase,
            "exit_code": exit_code,
            "finished_at": finished_at,
            "pid": int(pid_file.read_text().strip()) if pid_file.exists() else None,
        }
        if phase in ("failed", "partial") and runtime_of(workspace) != "docker":
            # Tell the caller which machine stopped making progress and at
            # which step, so the dashboard can show more than just "partial".
            # Prefer a host that started but didn't complete over one that
            # never started: in a 4-VM lab where WKS01 hangs during setup
            # and WKS02 therefore never gets created, WKS01 is the real
            # casualty to point at, not WKS02 "not_created".
            expected_hosts = _expected_vm_hostnames(workspace)
            phases = parse_per_vm_phases(workspace) if expected_hosts else {}
            picked_started: tuple[str, str] | None = None
            picked_missing: tuple[str, str] | None = None
            for host in expected_hosts:
                p = phases.get(host)
                if p == "ready":
                    continue
                if p and picked_started is None:
                    picked_started = (host, p)
                elif not p and picked_missing is None:
                    picked_missing = (host, "not_created")
            chosen = picked_started or picked_missing
            if chosen:
                result["failed_host"], result["failed_step"] = chosen
        return result
    if pid_file.exists():
        return {
            "phase": "running",
            "exit_code": None,
            "finished_at": None,
            "pid": int(pid_file.read_text().strip()),
        }
    return {"phase": "unknown", "exit_code": None, "finished_at": None, "pid": None}


_SHIM_GRACE_SECONDS = 45.0
"""If the shim pid lookup says dead but build.log was touched in the last N
seconds, keep ``running``. A slow `docker compose up --wait` with a long
BuildKit pip install writes to the log as output streams in; a transient
pid-check miss (pid reused, OpenProcess returning a one-shot error on
Windows, API-shim parentage edge cases) shouldn't flip the lab to
``failed`` while the build itself is clearly still making progress."""


def reconcile_if_dead(workspace: Path) -> dict:
    """Like ``read_build_status`` but also writes a synthetic ``.build.exit -2`` when the
    pid file points at a dead process and no exit sentinel is next to it. Callers that want
    the dashboard to move off 'running' / 'building' on a crashed shim use this; pure reads
    stay on ``read_build_status``.

    Guards against a false "shim died" flip while the build is still writing
    output. The agent reported slow caldera-lite builds flipping to ``failed``
    at 60-90 s with ``.build.exit -2`` while ``docker compose up --wait`` and
    a BuildKit pip install were still running. That diagnosis needs the log
    to be moving; a stale log that stops moving is a real crash.
    """
    snap = read_build_status(workspace)
    if snap["phase"] in ("running", "unknown"):
        pid_file = workspace / BUILD_PID
        exit_file = workspace / BUILD_EXIT
        if exit_file.exists():
            return snap
        pid_val: int | None = None
        if pid_file.exists():
            try:
                pid_val = int(pid_file.read_text().strip())
            except ValueError:
                pid_val = None
        if pid_val is not None and is_pid_alive(pid_val):
            return snap
        # Pid says dead. Before we write the -2 sentinel, give the build the
        # benefit of the doubt when build.log is still being written to:
        # that means something downstream of the shim (docker compose, a
        # BuildKit step) is still producing output. Without this guard a
        # single transient pid-check miss flips a healthy slow build to
        # "failed".
        log_file = workspace / BUILD_LOG
        if not pid_file.exists() and not log_file.exists():
            # The lab's files are still being written: the build has not started, so it
            # cannot have died. If the API itself stops here, reconcile_orphan_builds
            # clears the lab at the next start.
            return snap
        try:
            age = time.time() - log_file.stat().st_mtime
        except OSError:
            age = _SHIM_GRACE_SECONDS + 1.0
        if age < _SHIM_GRACE_SECONDS:
            return snap
        # Dead pid, or no pid at all, with no exit sentinel, and the log has
        # stopped moving. Synthesize an exit and report 'failed' directly.
        # Don't re-run read_build_status for the answer — a lingering healthy
        # container from a prior attempt would otherwise promote this crashed
        # build to 'succeeded'.
        with contextlib.suppress(OSError):
            exit_file.write_text(f"-2\n{int(time.time())}\n", encoding="utf-8")
        if pid_file.exists():
            with contextlib.suppress(OSError):
                pid_file.unlink()
        return {"phase": "failed", "exit_code": -2, "finished_at": None, "pid": None}
    return snap


# Phase parsing. Vagrant prefixes its own action lines with `==> hostname:`
# and a shell provisioner's stdout with `    hostname:`; we accept both so
# the end-of-script marker (printed by the provisioner) can mark a VM ready.
_VM_LINE_RE = re.compile(r"^(?:==>|\s{2,})\s*([A-Za-z0-9][A-Za-z0-9._-]*):\s+(.*)$")
_RETRY_RE = re.compile(r"^--- retry (\S+) ---$")
_PHASE_MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("downloading", re.compile(r"^(Downloading:|Box Provider:|Adding box)")),
    ("importing", re.compile(r"^(Importing base box|Cloning VMware VM)")),
    ("booting", re.compile(r"^(Booting VM|Waiting for the VM to receive an address|Starting the VMware VM)")),
    ("network", re.compile(r"^(Setting hostname|Configuring (?:and enabling )?network|Preparing network adapters|Forwarding ports)")),
    # "Machine booted and ready!" only means Vagrant can WinRM/SSH in; the
    # shell provisioners haven't started yet. Treat it as still-provisioning
    # so a VM that boots and then dies at labforge-lab-nic-1 isn't counted
    # as ready. Only the end-of-script "LabForge provisioner complete"
    # line, printed by provision_windows.ps1.j2 and provision_linux.sh.j2,
    # moves a VM to ready. The Linux copy has a `[timestamp]` prefix, so
    # match the marker anywhere in the message, not only at its start.
    ("provisioning", re.compile(r"^(Running provisioner|Machine booted and ready!)")),
    ("ready", re.compile(r".*LabForge provisioner complete")),
)
_PHASE_ORDER: tuple[str, ...] = (
    "defined",
    "downloading",
    "importing",
    "booting",
    "network",
    "provisioning",
    "ready",
)
_PHASE_RANK = {p: i for i, p in enumerate(_PHASE_ORDER)}


_DOCKER_CONTAINER_RE = re.compile(r"^\s*Container\s+(\S+)\s+(\w+)\s*$")
_DOCKER_UNHEALTHY_RE = re.compile(r"container\s+(\S+)\s+is unhealthy", re.IGNORECASE)
_DOCKER_IMAGE_RE = re.compile(r"^\s*(?:Image\s+)?(\S+)\s+(Pulling|Pulled|Building|Built)\s*$")
_DOCKER_BUILD_STEP_RE = re.compile(r"^#\d+\s+\[([A-Za-z0-9._-]+)\s")
_DOCKER_ACTION_PHASE = {
    "pulling": "downloading",
    "pulled": "importing",
    "building": "importing",
    "built": "importing",
    "creating": "booting",
    "created": "booting",
    "starting": "booting",
    "started": "booting",
    "waiting": "provisioning",
    "healthy": "ready",
    "running": "ready",
    "error": "failed",
    "exited": "failed",
}


def _compose_services(workspace: Path) -> list[str]:
    try:
        import yaml

        doc = yaml.safe_load((workspace / docker_runtime.COMPOSE_FILE).read_text(encoding="utf-8"))
        return list((doc or {}).get("services", {}).keys())
    except Exception:
        return []


def _parse_docker_phases(workspace: Path) -> dict[str, str]:
    """Per-service phase from ``docker compose up --progress plain`` output."""
    path = workspace / BUILD_LOG
    if not path.exists():
        return {}
    project = docker_runtime.read_project(workspace) or ""
    services = _compose_services(workspace)
    out: dict[str, str] = dict.fromkeys(services, "defined")

    def service_of(token: str) -> str:
        if project and token.startswith(f"{project}-"):
            token = token[len(project) + 1 :]
        return re.sub(r"-\d+$", "", token)

    def bump(service: str, phase: str) -> None:
        if services and service not in out:
            return
        current = out.get(service)
        advances = phase == "failed" or current is None or _PHASE_RANK[phase] > _PHASE_RANK[current]
        if advances and current != "failed":
            out[service] = phase

    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                line = raw.rstrip("\n")
                again = _RETRY_RE.match(line)
                if again and again.group(1) in out:
                    out[again.group(1)] = "defined"
                    continue
                m = _DOCKER_UNHEALTHY_RE.search(line)
                if m:
                    # Compose says which machine blocked the build; keep saying so after a stop.
                    bump(service_of(m.group(1)), "failed")
                    continue
                m = _DOCKER_CONTAINER_RE.match(line)
                if m:
                    phase = _DOCKER_ACTION_PHASE.get(m.group(2).lower())
                    if phase:
                        bump(service_of(m.group(1)), phase)
                    continue
                m = _DOCKER_IMAGE_RE.match(line)
                if m:
                    phase = _DOCKER_ACTION_PHASE.get(m.group(2).lower())
                    if phase:
                        bump(m.group(1), phase)
                    continue
                m = _DOCKER_BUILD_STEP_RE.match(line)
                if m:
                    bump(m.group(1), "importing")
    except OSError:
        return {}

    # ``Started`` is final for services without a healthcheck, and compose
    # only exits 0 once everything is up and healthy: trust the exit code.
    exit_file = workspace / BUILD_EXIT
    if exit_file.exists():
        body = exit_file.read_text(encoding="utf-8").strip().splitlines()
        if body and body[0].strip() == "0":
            for service in services:
                out[service] = "ready"
        else:
            # A failed or partial build: what the log says only shows how far each machine got,
            # not which one is the problem. Mark machines by what Docker reports right now, so
            # the unhealthy one is "failed" and a healthy one is "ready" (and a machine that
            # recovers later flips back by itself).
            # (Machines with no verdict, e.g. stopped on purpose or mid-stop, keep the log's view.)
            for service, verdict in docker_runtime.service_health(workspace).items():
                if service in out and verdict:
                    out[service] = verdict
    return {k: v for k, v in out.items() if v != "defined"}


def parse_per_vm_phases(workspace: Path) -> dict[str, str]:
    """Scan build.log and return ``{hostname: phase}`` per VM / container.

    The returned phase is the highest-ranked one we saw for that VM —
    so a brief "booting" line followed by "Running provisioner: shell"
    yields ``provisioning``. Hostnames that have never appeared in the
    log map to nothing (omitted from the dict). VMs that hit an error
    marker map to ``failed``.

    Cheap regex pass; runs once per request, no caching. build.log
    rarely exceeds ~1 MB even for long builds so this is fine.
    """
    if runtime_of(workspace) == "docker":
        return _parse_docker_phases(workspace)
    path = workspace / BUILD_LOG
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    error_seen: set[str] = set()
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                again = _RETRY_RE.match(raw)
                if again:  # this machine starts over, so what it did before no longer counts
                    out.pop(again.group(1), None)
                    error_seen.discard(again.group(1))
                    continue
                m = _VM_LINE_RE.match(raw)
                if not m:
                    continue
                host, rest = m.group(1), m.group(2)
                # Any obvious error from this VM line marks it failed,
                # but only after it has at least started progressing —
                # an early "Box could not be found" isn't a failure.
                lower = rest.lower()
                if (
                    "error:" in lower
                    or "exception" in lower
                    or "could not connect" in lower
                ) and host in out:
                    error_seen.add(host)
                for phase, pattern in _PHASE_MARKERS:
                    if pattern.match(rest):
                        existing = out.get(host)
                        if existing is None or _PHASE_RANK[phase] > _PHASE_RANK[existing]:
                            out[host] = phase
                        break
    except OSError:
        return {}
    for host in error_seen:
        out[host] = "failed"
    return out


def is_pid_alive(pid: int) -> bool:
    """Cross-platform liveness probe.

    On POSIX, ``os.kill(pid, 0)`` raises ``ProcessLookupError`` for a
    missing PID. On Windows, we use ``OpenProcess`` via ctypes — it
    returns 0 for non-existent PIDs.
    """
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes  # local import keeps Linux paths clean
        import ctypes.wintypes as wt  # type: ignore[attr-defined]

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        # OpenProcess returns a HANDLE (void*), which is 64-bit on 64-bit Windows. Without
        # restype set, ctypes assumes c_int: a HANDLE value above 2^31 wraps to a negative
        # int or to zero, so `not handle` falsely reports the process as dead. Set the
        # types explicitly, and keep CloseHandle's signature matching.
        kernel32.OpenProcess.restype = wt.HANDLE
        kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        kernel32.GetExitCodeProcess.restype = wt.BOOL
        kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
        kernel32.CloseHandle.restype = wt.BOOL
        kernel32.CloseHandle.argtypes = [wt.HANDLE]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            # Access denied is a "still alive" signal, not a dead one: a build runner
            # started by another user (or elevated) is not reachable by OpenProcess but
            # is very much not dead. Treat anything that returns NULL but has a last
            # error of ERROR_ACCESS_DENIED (5) as alive.
            ACCESS_DENIED = 5
            return kernel32.GetLastError() == ACCESS_DENIED
        try:
            STILL_ACTIVE = 259
            exit_code = wt.DWORD(0)
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) == 0:
                return False
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # PID exists but we can't signal it — still "alive" for our purposes.
        return True
    except OSError:
        return False


def stop_build(workspace: Path, *, kill_timeout_s: float = 5.0, halt_containers: bool = True) -> dict:
    """User-initiated abort of an in-flight build.

    Sends SIGTERM to the shim, waits up to ``kill_timeout_s`` for a
    clean exit, then SIGKILLs the survivor. Writes the ``.build.aborted``
    sentinel so the UI can distinguish a user-cancel from a Vagrant
    failure, and writes ``.build.exit -1`` if the shim never wrote one
    itself.

    Returns ``{"phase": "...", "killed_pid": N|None, "force_killed": bool}``.
    """
    pid_file = workspace / BUILD_PID
    exit_file = workspace / BUILD_EXIT

    snap = read_build_status(workspace)
    if snap["phase"] != "running":
        # Nothing to stop — but still tag the workspace so a UI poll
        # races back a consistent "aborted" if appropriate.
        return {"phase": snap["phase"], "killed_pid": None, "force_killed": False}

    pid: int | None = None
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
        except ValueError:
            pid = None

    force_killed = False
    if pid and is_pid_alive(pid):
        try:
            if hostenv.is_windows():
                # The shim is detached from any console, so CTRL_BREAK cannot
                # reach it. taskkill /T ends the whole tree (shim, vagrant,
                # ruby, VBoxManage) in one go.
                subprocess.call(
                    ["taskkill", "/T", "/PID", str(pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                # The shim leads its own session; signal the whole group so
                # the vagrant / docker child dies with it.
                try:
                    os.killpg(pid, signal.SIGTERM)  # type: ignore[attr-defined]
                except (ProcessLookupError, PermissionError):
                    os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, OSError) as exc:
            _LOGGER.info("stop_build_signal_failed pid=%s err=%s", pid, exc)

        deadline = time.monotonic() + kill_timeout_s
        while time.monotonic() < deadline:
            if not is_pid_alive(pid):
                break
            time.sleep(0.2)
        else:
            try:
                if hostenv.is_windows():
                    subprocess.call(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                else:
                    try:
                        os.killpg(pid, signal.SIGKILL)  # type: ignore[attr-defined]
                    except (ProcessLookupError, PermissionError):
                        os.kill(pid, signal.SIGKILL)  # type: ignore[attr-defined]
                force_killed = True
            except (ProcessLookupError, OSError) as exc:
                _LOGGER.info("stop_build_kill_failed pid=%s err=%s", pid, exc)

    # Mark aborted regardless of whether we actually had to kill anything.
    (workspace / BUILD_ABORTED).write_text(
        _utcnow().isoformat(), encoding="utf-8"
    )
    if not exit_file.exists():
        exit_file.write_text(f"-1\n{int(time.time())}\n", encoding="utf-8")

    if halt_containers and runtime_of(workspace) == "docker":
        # Killing ``compose up`` leaves the containers it already created running.
        docker_runtime.halt(workspace)

    return {"phase": "aborted", "killed_pid": pid, "force_killed": force_killed}


def reattach_daemons(session: Session) -> int:
    """API-startup sweep: restart the heartbeat daemon of every live lab that lost it.

    The daemon is a child of the API run, so a restart of the API (or a reboot) leaves
    running labs with no heartbeat and a blank monitor. Returns how many were restarted.
    """
    restarted = 0
    rows = session.exec(select(Lab).where(Lab.status.in_(("running", "partial")))).all()  # type: ignore[attr-defined]
    for lab in rows:
        if not lab.workspace_path:
            continue
        ws = Path(lab.workspace_path)
        if not ws.exists():
            continue
        pid_file = ws / DAEMON_PID
        alive = False
        if pid_file.exists():
            with contextlib.suppress(ValueError, OSError):
                alive = is_pid_alive(int(pid_file.read_text().strip()))
        if not alive:
            (ws / ".labforge-daemon-stop").unlink(missing_ok=True)
            _spawn_daemon(lab, ws)
            restarted += 1
    return restarted


def reconcile_orphan_builds(session: Session) -> int:
    """API-startup sweep for builds whose host process died unnoticed.

    For every Lab with ``status='building'``:
      * If its workspace has no ``.build.exit`` AND its PID file points
        at a process that is no longer alive, write
        ``.build.exit -2`` with the current epoch, drop the PID file,
        and flip the lab to ``failed``.
      * If the workspace is missing, also flip to ``failed``.

    Returns the number of labs reconciled.
    """
    reconciled = 0
    rows = session.exec(select(Lab).where(Lab.status == "building")).all()
    for lab in rows:
        if not lab.workspace_path:
            lab.status = "failed"
            lab.updated_at = _utcnow()
            session.add(lab)
            reconciled += 1
            continue
        ws = Path(lab.workspace_path)
        if not ws.exists():
            lab.status = "failed"
            lab.updated_at = _utcnow()
            session.add(lab)
            reconciled += 1
            continue
        exit_file = ws / BUILD_EXIT
        pid_file = ws / BUILD_PID
        if exit_file.exists():
            # The shim already wrote its sentinel — the build endpoint
            # will reconcile lab.status on the next /build/status poll.
            continue
        pid: int | None = None
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text().strip())
            except ValueError:
                pid = None
        if pid and is_pid_alive(pid):
            # Real, still-running build. Leave alone.
            continue
        # Dead PID + no exit sentinel => orphan. Write a synthetic exit
        # so /monitor reflects it; clear the stale PID file.
        exit_file.write_text(f"-2\n{int(time.time())}\n", encoding="utf-8")
        if pid_file.exists():
            with contextlib.suppress(OSError):
                pid_file.unlink()
        lab.status = "failed"
        lab.updated_at = _utcnow()
        session.add(lab)
        reconciled += 1
    if reconciled:
        session.commit()
        _LOGGER.info("reconciled %d orphaned build(s) on startup", reconciled)
    return reconciled

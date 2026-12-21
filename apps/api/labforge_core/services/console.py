"""A shell inside a lab machine, for the browser console.

The browser talks to a WebSocket; this module runs the real command (``docker compose exec`` for
containers, ``ssh`` for VMs) on a pseudo-terminal and hands bytes back and forth. Nothing here
decides who may open a console: the caller checks that, and the API's origin guard keeps other
web pages from opening one.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import select
import signal
import struct
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from labforge_core.services import docker_runtime
from labforge_core.services.machine_ops import MachineOpError, check_hostname

# Pseudo-terminals exist on macOS and Linux only. On Windows the shell runs on plain pipes: commands
# and output work, but full-screen programs (vim, top) and window resizing do not.
POSIX = os.name == "posix"
if POSIX:
    import fcntl
    import pty
    import termios


def console_argv(workspace: Path, hostname: str, *, use_docker: bool) -> list[str]:
    check_hostname(hostname)
    if use_docker:
        project = docker_runtime.read_project(workspace)
        if not project:
            raise MachineOpError("This workspace has no Compose project, so there is no machine to open")
        if not docker_runtime.docker_available():
            raise MachineOpError("docker is not on PATH on the API host")
        return ["docker", "compose", "-p", project, "exec", "-e", "TERM=xterm-256color", hostname,
                "sh", "-c", "command -v bash >/dev/null 2>&1 && exec bash -l || exec sh"]
    from labforge_core.services.build_runner import _ssh_binary, _ssh_info

    ssh = _ssh_binary()
    info = _ssh_info(workspace, hostname)
    if not ssh or not info:
        raise MachineOpError(f"Could not find how to reach {hostname} over SSH. Is it running?")
    return [ssh, "-tt", "-i", info["IdentityFile"], "-p", info["Port"],
            "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
            f"{info['User']}@{info['HostName']}"]


class Terminal:
    """One shell, on a pseudo-terminal where the system has them and on pipes otherwise."""

    def __init__(self, argv: list[str], *, cwd: Path | None = None, rows: int = 24, cols: int = 80) -> None:
        self._master = -1
        self._queue: queue.Queue[bytes | None] = queue.Queue()
        if POSIX:
            self._master, slave = pty.openpty()
            self.resize(rows, cols)
            try:
                self._proc = subprocess.Popen(
                    argv, stdin=slave, stdout=slave, stderr=slave, cwd=str(cwd) if cwd else None,
                    start_new_session=True, close_fds=True,
                )
            finally:
                os.close(slave)
        else:
            self._proc = subprocess.Popen(
                argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                cwd=str(cwd) if cwd else None, bufsize=0,
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        """Windows: a pipe cannot be waited on with select, so a thread moves its bytes into a queue."""
        out = self._proc.stdout
        assert out is not None
        try:
            while True:
                chunk = out.read1(65536) if hasattr(out, "read1") else out.read(1)
                if not chunk:
                    break
                self._queue.put(chunk)
        except (OSError, ValueError):
            pass
        self._queue.put(None)

    @property
    def alive(self) -> bool:
        return self._proc.poll() is None

    def read(self, timeout: float = 0.1) -> bytes | None:
        """Bytes the shell wrote, b"" when nothing came in time, None once it has ended."""
        if not POSIX:
            try:
                data = self._queue.get(timeout=timeout)
            except queue.Empty:
                return b"" if self.alive else None
            return data
        try:
            ready, _, _ = select.select([self._master], [], [], timeout)
            if not ready:
                return b"" if self.alive else None
            data = os.read(self._master, 65536)
        except OSError:
            return None
        return data or None

    def write(self, data: bytes) -> None:
        with contextlib.suppress(OSError, ValueError):
            if POSIX:
                os.write(self._master, data)
            elif self._proc.stdin:
                self._proc.stdin.write(data)
                self._proc.stdin.flush()

    def resize(self, rows: int, cols: int) -> None:
        if not POSIX:
            return
        rows, cols = max(1, min(rows, 500)), max(1, min(cols, 500))
        with contextlib.suppress(OSError):
            fcntl.ioctl(self._master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def close(self) -> None:
        if self.alive:
            if not POSIX:
                with contextlib.suppress(OSError):
                    subprocess.call(["taskkill", "/F", "/T", "/PID", str(self._proc.pid)],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with contextlib.suppress(OSError):
                    self._proc.kill()
            else:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(self._proc.pid, signal.SIGHUP)
                try:
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        os.killpg(self._proc.pid, signal.SIGKILL)
        if POSIX:
            with contextlib.suppress(OSError):
                os.close(self._master)
        else:
            for f in (self._proc.stdin, self._proc.stdout):
                if f:
                    with contextlib.suppress(OSError, ValueError):
                        f.close()


class Recorder:
    """What a shell printed, with timing, in the asciicast v2 format that players read.

    Only output is kept, never what was typed, so passwords typed at a prompt are not stored.
    """

    MAX_BYTES = 5_000_000

    def __init__(self, rows: int = 24, cols: int = 80, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._start = clock()
        self._started_at = int(time.time())
        self.rows, self.cols = rows, cols
        self._events: list[list[object]] = []
        self._size = 0
        self.full = False

    def output(self, data: bytes) -> None:
        if self.full or not data:
            return
        text = data.decode("utf-8", errors="replace")
        self._size += len(text)
        if self._size > self.MAX_BYTES:
            self.full = True
            return
        self._events.append([round(self._clock() - self._start, 4), "o", text])

    @property
    def duration(self) -> float:
        return float(self._events[-1][0]) if self._events else 0.0  # type: ignore[arg-type]

    def to_bytes(self) -> bytes:
        header = {"version": 2, "width": self.cols, "height": self.rows, "timestamp": self._started_at}
        lines = [json.dumps(header)] + [json.dumps(e) for e in self._events]
        return ("\n".join(lines) + "\n").encode("utf-8")

    def __bool__(self) -> bool:
        return bool(self._events)


def parse_cast(data: bytes) -> dict[str, object]:
    """Header and output events of an asciicast v2 file."""
    lines = data.decode("utf-8", errors="replace").splitlines()
    try:
        header = json.loads(lines[0])
        events = [json.loads(ln) for ln in lines[1:] if ln.strip()]
    except (ValueError, IndexError) as exc:
        raise MachineOpError("That is not a terminal recording") from exc
    return {"width": header.get("width", 80), "height": header.get("height", 24),
            "events": [e for e in events if isinstance(e, list) and len(e) == 3 and e[1] == "o"]}

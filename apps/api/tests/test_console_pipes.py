"""The browser console on systems without pseudo-terminals (Windows): shells run on plain pipes."""

from __future__ import annotations

import sys
import time

from labforge_core.services import console


def test_pipe_terminal_runs_a_command_and_ends(monkeypatch):
    monkeypatch.setattr(console, "POSIX", False)
    t = console.Terminal([sys.executable, "-u", "-c", "import sys\nfor l in sys.stdin:\n    print('got ' + l.strip(), flush=True)\n    break"])
    t.resize(30, 100)  # a no-op without a pty, must not fail
    t.write(b"hello\n")
    out = b""
    end = time.time() + 10
    while time.time() < end:
        chunk = t.read(0.2)
        if chunk is None:
            break
        out += chunk
    assert b"got hello" in out
    t.close()
    assert not t.alive


def test_pipe_terminal_close_stops_a_running_shell(monkeypatch):
    monkeypatch.setattr(console, "POSIX", False)
    t = console.Terminal([sys.executable, "-c", "import time; time.sleep(60)"])
    assert t.alive
    t.close()
    time.sleep(0.5)
    assert not t.alive

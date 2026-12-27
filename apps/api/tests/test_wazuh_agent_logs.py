"""Containers with a Wazuh agent must not lose log lines while the agent starts.

The agent looks for a log file that is missing at its start only about once a minute, and it restarts
once after it first reaches the manager. Without the settings checked here, early logins never became
alerts (5 to 6 of 40, one login a second).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import labforge_core

ROLES = Path(labforge_core.__file__).parent / "docker_roles"
WATCHED = [
    (p, block)
    for p in sorted(ROLES.glob("*/entrypoint.sh"))
    for block in re.findall(r"<localfile>.*?</localfile>", p.read_text(encoding="utf-8"), re.S)
    if "<location>/" in block
]


def test_there_are_watched_logs() -> None:
    assert len(WATCHED) >= 6


@pytest.mark.parametrize(("path", "block"), WATCHED, ids=lambda v: v.parent.name if isinstance(v, Path) else "")
def test_agent_reads_lines_written_during_its_restart(path: Path, block: str) -> None:
    assert "<only-future-events>no</only-future-events>" in block


@pytest.mark.parametrize("role", ["ssh-victim", "phantom-victim", "eng-workstation"])
def test_login_log_exists_before_the_agent_starts(role: str) -> None:
    script = (ROLES / role / "entrypoint.sh").read_text(encoding="utf-8")
    assert script.index("/dev/null /var/log/auth.log") < script.index("wazuh-control start")

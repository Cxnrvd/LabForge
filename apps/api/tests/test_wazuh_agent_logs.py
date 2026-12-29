"""Containers with a Wazuh agent must not lose log lines while the agent starts.

The agent looks for a log file that is missing at its start only about once a minute, and it restarts
once after it first reaches the manager. Without the settings checked here, early logins never became
alerts (5 to 6 of 40, one login a second).
"""

from __future__ import annotations

import re
import subprocess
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


@pytest.mark.parametrize("path", sorted({p for p, _ in WATCHED}), ids=lambda p: p.parent.name)
def test_starting_again_does_not_add_the_settings_twice(path: Path, tmp_path: Path) -> None:
    script = path.read_text(encoding="utf-8")
    start = script.index("sed -i \"s/<address>")
    part = script[start : script.index("for _ in $(seq 1 30)", start)]
    conf = tmp_path / "ossec.conf"
    conf.write_text("<ossec_config>\n<address>x</address>\n<syscheck>\n</syscheck>\n</ossec_config>\n", encoding="utf-8")
    part = part.replace("/var/ossec/etc/ossec.conf", str(conf)).replace("/srv/backups\n", f"{tmp_path}/backups\n")
    part = part.replace('install -d -o "$SSH_USER"', "install -d")

    def run() -> str:
        subprocess.run(["bash", "-euc", part], check=True, env={"PATH": "/usr/bin:/bin", "WAZUH_MANAGER_IP": "10.0.0.2"})
        return conf.read_text(encoding="utf-8")

    first = run()
    assert "<localfile>" in first
    assert run() == first


def test_a_machine_that_is_built_again_can_report_to_wazuh_again() -> None:
    dockerfile = (ROLES / "wazuh-manager" / "Dockerfile").read_text(encoding="utf-8")
    assert '<disconnected_time enabled="no">' in dockerfile
    assert "<after_registration_time>0</after_registration_time>" in dockerfile

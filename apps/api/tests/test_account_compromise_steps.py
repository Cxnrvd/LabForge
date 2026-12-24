"""The account-compromise-chain steps must be runnable (retest item 4).

The description has the attacker, after logging in as jdoe, escalate and create
a backdoor account / edit /etc/sudoers. jdoe used to be created with no sudo
rights, so those commands failed. The ssh-victim entrypoint now adds the login
account to the sudo group on purpose (a weak-password admin, the root cause the
lab teaches). These guard that grant and keep the description honest about it.

The end-to-end proof is a built container: ssh in as jdoe/password123, `sudo`
to root (uid 0), create svc-backup, append the NOPASSWD sudoers line, then
reset. That is run by hand; this test guards the two pieces that make it work.
"""

from __future__ import annotations

from pathlib import Path

from labforge_core.services.template_loader import get_template

_ENTRYPOINT = (
    Path(__file__).resolve().parents[1]
    / "labforge_core" / "docker_roles" / "ssh-victim" / "entrypoint.sh"
)


def test_ssh_victim_grants_the_login_user_sudo():
    script = _ENTRYPOINT.read_text(encoding="utf-8")
    # The escalation step needs root; the entrypoint gives the SSH account sudo.
    assert 'usermod -aG sudo "$SSH_USER"' in script


def test_account_compromise_description_escalates_with_sudo():
    desc = get_template("account-compromise-chain").description.lower()
    # jdoe is called out as a sudo admin, and the steps escalate with sudo.
    assert "sudo group" in desc
    assert "sudo -i" in desc
    assert "svc-backup" in desc and "/etc/sudoers" in desc

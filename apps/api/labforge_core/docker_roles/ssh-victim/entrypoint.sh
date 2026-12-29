#!/bin/bash
# Runtime setup for the account-compromise-chain 'victim' container.
#
# Build-time (Dockerfile) installs sshd, rsyslog and the wazuh-agent package. Everything that
# depends on *this lab's* topology (the SSH login account, the manager's address) happens here
# instead, since those values only exist once the compose project is rendered.
set -euo pipefail

SSH_USER="${LABFORGE_USER:-jdoe}"
SSH_PASSWORD="${LABFORGE_PASSWORD:-password123}"
WAZUH_MANAGER_IP="${WAZUH_MANAGER_IP:-}"
# LABFORGE_SIEM is set by the compose generator when the lab opts into a non-Wazuh SIEM
# (splunk, elastic, none). Unset or "wazuh" keeps the historical Wazuh enrolment so every
# existing template works unchanged. Any other value skips the enrolment and the operator
# is expected to run a shipper sidecar (splunk-forwarder, elastic-agent, etc.).
SIEM_PICK="${LABFORGE_SIEM:-wazuh}"
case "$SIEM_PICK" in
    "" | wazuh) :;;
    *) WAZUH_MANAGER_IP="";;
esac

if ! id -u "$SSH_USER" >/dev/null 2>&1; then
    useradd -m -s /bin/bash "$SSH_USER"
fi
echo "${SSH_USER}:${SSH_PASSWORD}" | chpasswd

# Deliberate weakness that makes the account-compromise chain work: the SSH login
# account is a local admin (sudo group) with a weak password. That weak-admin
# combination is the real-world root cause these labs teach - once the attacker
# brute-forces the password they can escalate, so the privilege-escalation step
# (create a backdoor account, edit /etc/sudoers) succeeds and Wazuh's sudo rules
# and the FIM watches on /etc/passwd and /etc/sudoers fire. The membership is
# written to /etc/group here at startup, before the agent's realtime FIM begins,
# so it raises no alert of its own. The attacker still needs the password: sudo
# prompts for it (they have it from the brute force), and nothing is passwordless.
usermod -aG sudo "$SSH_USER"

# rsyslog is what turns sshd/PAM's syslog(3) calls into a real /var/log/auth.log; a bare
# container has no systemd/journald (so no `service` command either, hence calling the daemon
# directly), and without this step journalctl -u ssh shows nothing and the raw-log half of the
# lesson (comparing auth.log to what Wazuh parsed) has nothing to show.
# The log must exist before the Wazuh agent starts: the agent looks for a missing file only about
# once a minute, and logins until then would never reach Wazuh.
[ -e /var/log/auth.log ] || install -o syslog -g adm -m 0640 /dev/null /var/log/auth.log
/usr/sbin/rsyslogd

if [ -n "$WAZUH_MANAGER_IP" ]; then
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf

    # A place for backups that the login account can write to, as on a real shared server.
    install -d -o "$SSH_USER" /srv/backups

    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every login twice.
    if ! grep -q '<location>/var/log/auth.log</location>' /var/ossec/etc/ossec.conf; then
    # File Integrity Monitoring. Two separate watches so each uses the right pattern:
    #   /etc  — restrict to passwd / sudoers only. Wazuh's realtime option watches inotify on a
    #           directory; a bare file watch on /etc/passwd is fragile because useradd's atomic
    #           rename replaces the inode and the kernel then stops notifying the old watch, so
    #           rule 550 fires inconsistently. The /etc watch with a restrict filter, as
    #           phantom-victim does, catches both files reliably.
    #   /home, /srv/backups — Beast's wiped-backups and mass-rename stages need full-folder
    #           watches, so no restrict filter; rules fire on any file in either tree.
    sed -i 's#</syscheck>#  <directories realtime="yes" check_all="yes" restrict="passwd$|sudoers$">/etc</directories>\n  <directories realtime="yes" check_all="yes">/home,/srv/backups</directories>\n  </syscheck>#' \
        /var/ossec/etc/ossec.conf

    # The agent package only reads dpkg.log and its own logs. Without this it never sees the SSH,
    # sudo and account lines that rsyslog writes to auth.log, so none of this lab's login activity
    # would reach the SIEM.
    cat >> /var/ossec/etc/ossec.conf <<'CONF'

<ossec_config>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/auth.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
</ossec_config>
CONF
    fi

    # agent-auth talks to the manager's authd (port 1515) and writes this agent's registration
    # key itself; retried because the manager's healthcheck can report healthy a few seconds
    # before authd actually accepts connections.
    for _ in $(seq 1 30); do
        if /var/ossec/bin/agent-auth -m "$WAZUH_MANAGER_IP"; then
            break
        fi
        sleep 2
    done
    /var/ossec/bin/wazuh-control start
else
    echo "WAZUH_MANAGER_IP not set: starting sshd without agent enrollment" >&2
fi

# Without -e, sshd logs via syslog (AUTH facility), which rsyslog writes to /var/log/auth.log.
# With -e everything goes to stderr instead and the only auth record is the single PAM failure
# line, so a brute-force burst leaves one line in auth.log and Wazuh's sshd rules (5503, 5710,
# 5716, 5760) never fire.
exec /usr/sbin/sshd -D

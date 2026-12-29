#!/bin/bash
# Engineering workstation: SSH login (the node's credentials), rsyslog and a Wazuh agent.
set -euo pipefail

[ -z "${LABFORGE_GATEWAY:-}" ] || ip route replace default via "$LABFORGE_GATEWAY"

id -u "$LABFORGE_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$LABFORGE_USER"
echo "${LABFORGE_USER}:${LABFORGE_PASSWORD}" | chpasswd

# The log must exist before the Wazuh agent starts: the agent looks for a missing file only about
# once a minute, and logins until then would never reach Wazuh.
[ -e /var/log/auth.log ] || install -o syslog -g adm -m 0640 /dev/null /var/log/auth.log
/usr/sbin/rsyslogd
if [ -n "${WAZUH_MANAGER_IP:-}" ]; then
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf
    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every line twice.
    if ! grep -q '<location>/var/log/auth.log</location>' /var/ossec/etc/ossec.conf; then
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
    for _ in $(seq 1 30); do
        if /var/ossec/bin/agent-auth -m "$WAZUH_MANAGER_IP"; then break; fi
        sleep 2
    done
    /var/ossec/bin/wazuh-control start
fi
exec /usr/sbin/sshd -D

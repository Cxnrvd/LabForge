#!/bin/bash
# Engineering workstation: SSH login (the node's credentials), rsyslog and a Wazuh agent.
set -euo pipefail

[ -z "${LABFORGE_GATEWAY:-}" ] || ip route replace default via "$LABFORGE_GATEWAY"

id -u "$LABFORGE_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$LABFORGE_USER"
echo "${LABFORGE_USER}:${LABFORGE_PASSWORD}" | chpasswd

/usr/sbin/rsyslogd
if [ -n "${WAZUH_MANAGER_IP:-}" ]; then
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf
    cat >> /var/ossec/etc/ossec.conf <<'CONF'

<ossec_config>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/auth.log</location>
  </localfile>
</ossec_config>
CONF
    for _ in $(seq 1 30); do
        if /var/ossec/bin/agent-auth -m "$WAZUH_MANAGER_IP"; then break; fi
        sleep 2
    done
    /var/ossec/bin/wazuh-control start
fi
exec /usr/sbin/sshd -D

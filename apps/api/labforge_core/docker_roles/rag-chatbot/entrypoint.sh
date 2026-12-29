#!/bin/bash
# Starts the Wazuh agent (when the lab has a manager), then the chatbot.
set -euo pipefail

install -o chatbot -m 0644 /dev/null /var/log/chatbot.json

if [ -n "${WAZUH_MANAGER_IP:-}" ]; then
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf
    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every line twice.
    if ! grep -q '<location>/var/log/chatbot.json</location>' /var/ossec/etc/ossec.conf; then
    cat >> /var/ossec/etc/ossec.conf <<'CONF'

<ossec_config>
  <localfile>
    <log_format>json</log_format>
    <location>/var/log/chatbot.json</location>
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
else
    echo "WAZUH_MANAGER_IP not set: chats are logged but not sent anywhere" >&2
fi

exec setpriv --reuid=chatbot --regid=chatbot --clear-groups python3 -u /opt/chatbot/app.py

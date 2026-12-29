#!/bin/bash
# Firewall between the lab's zones. LABFORGE_FIREWALL_ALLOW holds one "from>to:port" per
# connection drawn between two zones; everything else between zones is dropped.
set -euo pipefail

iptables -F FORWARD
iptables -P FORWARD DROP
iptables -A FORWARD -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
plc=""
for rule in ${LABFORGE_FIREWALL_ALLOW:-}; do
    from="${rule%%>*}"; to="${rule#*>}"; port="${to##*:}"; to="${to%:*}"
    iptables -A FORWARD -s "$from" -d "$to" -p tcp --dport "$port" -j ACCEPT
    if [ "$port" = 502 ]; then plc="$to"; fi
done

touch /var/log/suricata/eve.json
if [ -n "${WAZUH_MANAGER_IP:-}" ]; then
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf
    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every line twice.
    if ! grep -q '<location>/var/log/suricata/eve.json</location>' /var/ossec/etc/ossec.conf; then
    cat >> /var/ossec/etc/ossec.conf <<'CONF'

<ossec_config>
  <localfile>
    <log_format>json</log_format>
    <location>/var/log/suricata/eve.json</location>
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

if [ -z "$plc" ]; then
    echo "no Modbus connection between zones, so Suricata has nothing to watch" >&2
    exec sleep infinity
fi
# Watch the side the controllers are on, so that each packet is seen once.
dev="$(ip -o route get "$plc" | sed -n 's/.* dev \([^ ]*\).*/\1/p')"
exec suricata -c /etc/suricata/labforge/suricata.yaml -i "$dev" -k none

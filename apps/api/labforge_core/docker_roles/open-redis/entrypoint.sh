#!/bin/bash
# A server whose Redis is open to the network, asks for no password and runs as root.
set -euo pipefail

start_wazuh_agent() {
    [ -n "${WAZUH_MANAGER_IP:-}" ] || return 0
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf
    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every line twice.
    if ! grep -q 'Settings of this lab' /var/ossec/etc/ossec.conf; then
        cat >> /var/ossec/etc/ossec.conf <<'CONF'

<!-- Settings of this lab -->
<ossec_config>
  <syscheck>
    <directories realtime="yes" check_all="yes">/root/.ssh,/etc/cron.d,/var/spool/cron,/etc/systemd/system</directories>
    <directories realtime="yes" check_all="yes">/usr/local/bin,/tmp,/var/tmp</directories>
    <directories realtime="yes" check_all="yes" restrict="ld.so.preload$|crontab$|passwd$">/etc</directories>
  </syscheck>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/auth.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/syslog</location>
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
    # Only a file that the first scan has seen can be reported as changed.
    for _ in $(seq 1 60); do
        if grep -q 'File integrity monitoring scan ended' /var/ossec/logs/ossec.log; then break; fi
        sleep 1
    done
}

id -u "$LABFORGE_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$LABFORGE_USER"
echo "${LABFORGE_USER}:${LABFORGE_PASSWORD}" | chpasswd
install -d -m 700 /root/.ssh
install -d /var/lib/redis /var/log/redis

# The log must exist before the Wazuh agent starts: the agent looks for a missing file only about
# once a minute, and logins until then would never reach Wazuh.
for log in auth.log syslog; do
    [ -e "/var/log/$log" ] || install -o syslog -g adm -m 0640 /dev/null "/var/log/$log"
done
rm -f /run/rsyslogd.pid /run/crond.pid
/usr/sbin/rsyslogd
/usr/sbin/cron
/usr/sbin/sshd
start_wazuh_agent

cat > /etc/redis/lab.conf <<'CONF'
# The mistake in this story: every address, no password, and it runs as root.
bind 0.0.0.0
protected-mode no
port 6379
dir /var/lib/redis
dbfilename dump.rdb
syslog-enabled yes
syslog-ident redis
CONF
(
    until redis-cli ping >/dev/null 2>&1; do sleep 1; done
    redis-cli set "cart:1042" "3 x tea, 1 x mug" >/dev/null
    redis-cli set "session:amina" "made up for this lab" >/dev/null
) &
exec redis-server /etc/redis/lab.conf

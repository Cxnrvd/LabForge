#!/bin/bash
# phantom-victim: an Ubuntu box seeded with the detectable side effects of the
# Phantom Dropper / libaudit.so kill chain, keyed off LABFORGE_STAGE. Every
# artefact here is a benign teaching stub. The point of the lab is for the
# student to find them, not for them to actually work as malware.
set -euo pipefail

STAGE="${LABFORGE_STAGE:--1}"
LAB_USER="${LABFORGE_USER:-analyst}"
LAB_PASS="${LABFORGE_PASSWORD:-labforge}"
WAZUH_MANAGER_IP="${WAZUH_MANAGER_IP:-}"
# Flip to a non-Wazuh SIEM: skip enrolment so a shipper sidecar can handle telemetry.
SIEM_PICK="${LABFORGE_SIEM:-wazuh}"
case "$SIEM_PICK" in
    "" | wazuh) :;;
    *) WAZUH_MANAGER_IP="";;
esac

# Reset the analyst password to whatever the lab picked, so the student can SSH in.
echo "${LAB_USER}:${LAB_PASS}" | chpasswd 2>/dev/null || true

# rsyslog turns auth messages into /var/log/auth.log so the agent's localfile tail works.
# The log must exist before the Wazuh agent starts: the agent looks for a missing file only about
# once a minute, and logins until then would never reach Wazuh.
[ -e /var/log/auth.log ] || install -o syslog -g adm -m 0640 /dev/null /var/log/auth.log
touch /var/log/phantom.log
/usr/sbin/rsyslogd 2>/dev/null || true

# Stage 1: persistence. Copy the build-time no-op shared object (a real, valid ELF that does
# nothing) into /usr/local/lib/libaudit.so, point ld.so.preload at it, and timestomp mtime to
# match /bin/cp. Wazuh FIM on /etc/ld.so.preload and on /usr/local/lib fires; no shell-command
# noise because the file is a valid ELF.
# The raw payload files the walkthrough steps reach for are part of the image (/opt/phantom).
# STAGE below only controls *effects* (preloading, running the beacon).
plant_stage_1() {
    cp /opt/phantom/libaudit-noop.so /usr/local/lib/libaudit.so
    chmod 644 /usr/local/lib/libaudit.so
    echo "/usr/local/lib/libaudit.so" >/etc/ld.so.preload
    touch -acmr /bin/cp /usr/local/lib/libaudit.so
}

# Stage 2: credential-harvest hook. Drop C++ source that would, in the real attack, be compiled
# on-box and dlopen'd into sshd. Here the source itself is the IOC; auditd on execve of g++
# and gdb is the detection story.
plant_stage_2() {
    cp /opt/phantom/libaudit.cpp /tmp/libaudit.cpp
    cat >/artefacts/injected-into-pid.txt <<EOF
pid=$(pgrep -ox sshd 2>/dev/null || echo 0)
EOF
}

# Stage 3: beacon. A background process that calls itself "/usr/bin/python3 -q" sends a harmless
# web request to the lab's benign-c2 container every 30 s and notes each one in
# /var/log/phantom.log. /opt/phantom/beacon.sh is the same script the walkthrough starts by hand.
plant_stage_3() {
    if [ -s /var/run/phantom-beacon.pid ] && kill -0 "$(cat /var/run/phantom-beacon.pid)" 2>/dev/null; then
        return 0
    fi
    setsid /opt/phantom/beacon.sh >/dev/null 2>&1 </dev/null &
}

# `--replant N` (what /artefacts/stage-N-*.sh call) puts the artefacts of stage N, and the ones
# before it, on a running machine and leaves everything else alone.
if [ "${1:-}" = "--replant" ]; then
    case "${2:-}" in
        1 | 2 | 3) ;;
        *) echo "usage: $0 --replant 1|2|3" >&2; exit 2;;
    esac
    plant_stage_1
    if [ "$2" -ge 2 ]; then plant_stage_2; fi
    if [ "$2" -ge 3 ]; then plant_stage_3; fi
    echo "[phantom-victim] planted stage $2"
    exit 0
fi

# Each stage is a superset of the one before.
if [ "$STAGE" -ge 1 ]; then plant_stage_1; fi
if [ "$STAGE" -ge 2 ]; then plant_stage_2; fi
if [ "$STAGE" -ge 3 ]; then plant_stage_3; fi

# auditd is best-effort: it needs CAP_AUDIT_CONTROL which many Docker installs do not grant.
# When it fails, Wazuh's own syscheck (configured below) still carries the lab.
service auditd start 2>/dev/null || echo "[phantom-victim] auditd did not start; wazuh FIM still covers the key paths" >&2

# Wazuh agent: enrolment + syscheck for the paths the kill chain touches. Mirrors ssh-victim's
# pattern (retry-until-authd-accepts) so a cold-start race with the manager does not leave the
# victim unenrolled.
if [ -n "$WAZUH_MANAGER_IP" ] && [ -x /var/ossec/bin/agent-auth ]; then
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf

    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every line twice.
    if ! grep -q '<location>/var/log/phantom.log</location>' /var/ossec/etc/ossec.conf; then
    # The stock ossec.conf ships `/etc,/usr/bin,/usr/sbin` as one scheduled syscheck entry.
    # We watch /etc in realtime below, so pull /etc out of the scheduled block to avoid two
    # watchers racing on the same path. /usr/bin and /usr/sbin stay on the default schedule.
    sed -i -E 's#(<directories[^>]*>)/etc,/usr/bin,/usr/sbin(</directories>)#\1/usr/bin,/usr/sbin\2#' \
        /var/ossec/etc/ossec.conf

    # Realtime FIM on exactly the paths the Phantom kill chain writes to. /etc/ld.so.preload is
    # a file, so it is watched under /etc with a restrict that avoids pulling in the rest.
    sed -i 's#</syscheck>#  <directories realtime="yes" check_all="yes" restrict="ld.so.preload$">/etc</directories>\n  <directories realtime="yes" check_all="yes">/usr/local/lib,/tmp</directories>\n  </syscheck>#' \
        /var/ossec/etc/ossec.conf

    cat >> /var/ossec/etc/ossec.conf <<'CONF'

<ossec_config>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/auth.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/phantom.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
  <!-- Processes whose name does not match the program they really run. The manager's
       labforge_rules.xml turns a hit into an alert. -->
  <localfile>
    <log_format>command</log_format>
    <command>/usr/local/sbin/labforge-process-names</command>
    <alias>labforge-process-names</alias>
    <frequency>30</frequency>
  </localfile>
</ossec_config>
CONF
    fi

    for _ in $(seq 1 30); do
        if /var/ossec/bin/agent-auth -m "$WAZUH_MANAGER_IP" 2>/dev/null; then
            break
        fi
        sleep 2
    done
    /var/ossec/bin/wazuh-control start 2>/dev/null || true
else
    echo "[phantom-victim] WAZUH_MANAGER_IP not set: FIM alerts will not reach a dashboard" >&2
fi

echo "[phantom-victim] staged at LABFORGE_STAGE=${STAGE}"
exec /usr/sbin/sshd -D

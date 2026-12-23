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
/usr/sbin/rsyslogd 2>/dev/null || true

# Stage 1: persistence. Copy the build-time no-op shared object (a real, valid ELF that does
# nothing) into /usr/local/lib/libaudit.so, point ld.so.preload at it, and timestomp mtime to
# match /bin/cp. Wazuh FIM on /etc/ld.so.preload and on /usr/local/lib fires; no shell-command
# noise because the file is a valid ELF.
# Pre-stage the raw payload files that the walkthrough steps reach for, regardless of
# LABFORGE_STAGE. The STAGE gate below only controls *effects* (preloading, running the
# beacon); the files themselves must be on disk at stage 0 so a student running the
# walkthrough from scratch can `cp` and `bash` them without the entrypoint having planted
# the effect first.
mkdir -p /opt/phantom
if [ ! -f /opt/phantom/libaudit.cpp ]; then
    cat >/opt/phantom/libaudit.cpp <<'EOF'
// Teaching stub: this is what the Phantom Dropper writes to /tmp before compiling with
// g++ and GDB-attaching to sshd. The real attack hooks pam_authenticate and exfils
// typed creds. This file is harmless: it defines no symbols, allocates nothing, is
// never compiled in this lab.
EOF
fi
if [ ! -f /opt/phantom/beacon.sh ]; then
    cat >/opt/phantom/beacon.sh <<'EOF'
#!/bin/sh
# Pre-staged beacon the walkthrough step launches. Exec a shell under argv[0]
# "/usr/bin/python3 -q" so a process-name masquerade rule fires. A tiny touch marker
# lets the step verify fingerprint it without matching its own grep.
touch /var/run/phantom-beacon.pid
exec -a "/usr/bin/python3 -q" sh -c '
    while true; do
        echo "$(date -Is) beacon to ${C2_HOST:-benign-c2}" >>/var/log/phantom.log
        sleep 30
    done
'
EOF
    chmod +x /opt/phantom/beacon.sh
fi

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
    cat >/tmp/libaudit.cpp <<'EOF'
// Teaching stub: this is what the Phantom Dropper writes to /tmp before compiling with
// g++ and GDB-attaching to sshd. The real attack hooks pam_authenticate and exfils
// typed creds. This file is harmless: it defines no symbols, allocates nothing, is
// never compiled in this lab.
EOF
    cat >/artefacts/injected-into-pid.txt <<EOF
pid=$(pgrep -nx sshd 2>/dev/null || echo 0)
EOF
}

# Stage 3: beacon. A background process named /usr/bin/python3 -q writes a periodic line to
# /var/log/phantom.log with the hostname of the lab's benign-c2 container; a detection rule
# for process-name masquerade, or for the log line, catches it.
plant_stage_3() {
    (
        exec -a "/usr/bin/python3 -q" sh -c '
            while true; do
                echo "$(date -Is) beacon to ${C2_HOST:-benign-c2}" >>/var/log/phantom.log
                sleep 30
            done
        '
    ) &
    disown $! 2>/dev/null || true
}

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
  </localfile>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/phantom.log</location>
  </localfile>
</ossec_config>
CONF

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

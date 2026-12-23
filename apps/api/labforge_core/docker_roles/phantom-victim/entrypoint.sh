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

# Reset the analyst password to whatever the lab picked, so the student can SSH in.
echo "${LAB_USER}:${LAB_PASS}" | chpasswd 2>/dev/null || true

# Stage 1: persistence. Write /etc/ld.so.preload pointing to a teaching stub, and
# timestomp it so mtime matches /bin/cp. The stub itself prints a banner on load,
# so any shell started after it exports an obvious "I was preloaded" line for the
# student to notice. It is NOT a real preload library.
plant_stage_1() {
    cat >/usr/local/lib/libaudit.so <<'EOF'
# This is a teaching stub, not an ELF file. On a real system this path is where
# Phantom Dropper writes its compiled PAM-hooking library. A detection rule that
# fires on changes to /etc/ld.so.preload catches it; so does a file-type check
# that asks "is this really an ELF?".
EOF
    echo "/usr/local/lib/libaudit.so" >/etc/ld.so.preload
    touch -acmr /bin/cp /usr/local/lib/libaudit.so
    chmod 644 /usr/local/lib/libaudit.so
}

# Stage 2: credential-harvest hook. Drop a harness that would, in the real attack,
# be compiled on-box and dlopen'd into sshd. Here we just write the C++ source
# alongside a README. The detection story is "a g++ source file for a PAM hook
# appeared under /tmp".
plant_stage_2() {
    cat >/tmp/libaudit.cpp <<'EOF'
// Teaching stub: this is what the Phantom Dropper writes to /tmp before
// compiling with g++ and GDB-attaching to sshd. The real attack hooks
// pam_authenticate and exfils typed creds. This file is harmless: it defines
// no symbols, allocates nothing, is never compiled in this lab.
EOF
    cat >/artefacts/injected-into-pid.txt <<EOF
pid=$(pgrep -nx sshd 2>/dev/null || echo 0)
EOF
}

# Stage 3: beacon. A background process named /usr/bin/python3 -q writes a
# periodic line to /var/log/phantom.log with the benign "C2" hostname; a
# detection rule for process-name masquerade or for the log line catches it.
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

# Each stage is a superset of the one before; LABFORGE_STAGE=3 plants everything.
if [ "$STAGE" -ge 1 ]; then plant_stage_1; fi
if [ "$STAGE" -ge 2 ]; then plant_stage_2; fi
if [ "$STAGE" -ge 3 ]; then plant_stage_3; fi

# auditd for FIM, best-effort (auditd needs CAP_AUDIT_CONTROL which many Docker
# installs do not grant; we log the failure and keep going).
service auditd start 2>/dev/null || echo "[phantom-victim] auditd did not start; FIM via wazuh agent still works" >&2

# Register with the Wazuh manager if one is on the lab network. This mirrors the
# ssh-victim role so the SOC side of the workshop gets real alerts.
if [ -n "$WAZUH_MANAGER_IP" ] && [ -x /var/ossec/bin/agent-auth ]; then
    /var/ossec/bin/agent-auth -m "$WAZUH_MANAGER_IP" 2>/dev/null || true
    /var/ossec/bin/wazuh-control start 2>/dev/null || true
fi

echo "[phantom-victim] staged at LABFORGE_STAGE=${STAGE}"
exec /usr/sbin/sshd -D -e

"""Per-role install snippets.

Each entry is a self-contained, idempotent shell or PowerShell block. The
generator strips ``@version`` suffixes before lookup, so e.g.
``wazuh@4.9.0`` maps to the ``wazuh`` snippet.

Snippets are inlined into the provisioner script for each node — they
assume the script already has ``set -euo pipefail`` for bash, and
``$ErrorActionPreference = 'Continue'`` for PowerShell (so a single failing
step doesn't abort the whole provisioner).

When a role has no entry here the generator emits a labelled stub comment
so the user knows where to hand-finish.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path

from labforge_core.provisioners import harbour_files

# Kernel-6.1 port of the AltoBeam out-of-tree driver (gtxaspec/atbm-wifi, pinned
# commit below). Shipped as a patch and embedded base64 so the provisioner needs
# nothing from the LabForge host but the internet to clone the upstream tree.
_ATBM_PATCH_B64 = base64.b64encode(
    (Path(__file__).parent / "assets" / "atbm-kernel-6.1.patch").read_bytes().replace(b"\r\n", b"\n")
).decode("ascii")

# Detection rules for the Wazuh server. The first file is shared with the Docker labs.
_WAZUH_FILES = {
    "rules/labforge_rules.xml": Path(__file__).parents[1] / "docker_roles" / "wazuh-manager" / "labforge_rules.xml",
    "rules/labforge_vm_rules.xml": Path(__file__).parent / "assets" / "wazuh_vm_rules.xml",
    "decoders/labforge_vm_decoders.xml": Path(__file__).parent / "assets" / "wazuh_vm_decoders.xml",
}
_WAZUH_INSTALL_FILES = "".join(
    f"echo '{base64.b64encode(src.read_bytes()).decode()}' | base64 -d > /var/ossec/etc/{dest}\n"
    for dest, src in _WAZUH_FILES.items()
)
_ATBM_COMMIT = "380838e871c793ff4feb19bd584d9508b162b835"

# Builds and installs the AltoBeam module for kernel $KVER, unless it is there already.
ATBM_BUILD = (
    "  SRC=/usr/src/atbm-wifi\n"
    "  if [ ! -f \"/lib/modules/$KVER/extra/atbm6012bx.ko\" ]; then\n"
    "    echo \"[atbm-wifi-driver] building AltoBeam driver for kernel $KVER\"\n"
    "    rm -rf \"$SRC\"\n"
    "    for i in 1 2 3 4 5 6; do git clone -q https://github.com/gtxaspec/atbm-wifi \"$SRC\" && break; sleep 20; done\n"
    f"    git -C \"$SRC\" checkout -q {_ATBM_COMMIT}\n"
    f"    echo '{_ATBM_PATCH_B64}' | base64 -d > /tmp/atbm-kernel-6.1.patch\n"
    # Most upstream files end their lines with CRLF, the stored patch with LF. Without this option
    # it does not apply.
    "    git -C \"$SRC\" apply --ignore-whitespace /tmp/atbm-kernel-6.1.patch\n"
    "    cp \"$SRC/configs/atbm6012bx.config\" \"$SRC/.config\"\n"
    "    sed -i 's/^# CONFIG_ATBM_BLE is not set/CONFIG_ATBM_BLE=y\\n"
    "CONFIG_ATBM_BLE_WIFI_PLATFORM=y/' \"$SRC/.config\"\n"
    "    grep -q '^CONFIG_ATBM_BLE_WIFI_PLATFORM=y' \"$SRC/.config\"\n"
    # The top Makefile includes $(PWD)/.config before it defines PWD, so
    # PWD must be passed in or the module name comes out empty.
    "    (cd \"$SRC\" && make modules PWD=\"$SRC\" KDIR=\"/lib/modules/$KVER/build\" "
    ">/var/log/atbm-build.log 2>&1) || { tail -30 /var/log/atbm-build.log; exit 1; }\n"
    "    install -D -m644 \"$SRC/hal_apollo/atbm6012bx.ko\" "
    "\"/lib/modules/$KVER/extra/atbm6012bx.ko\"\n"
    "    depmod -a\n"
    "  fi\n"
)


@dataclass(frozen=True)
class RoleSnippet:
    role_id: str
    description: str
    script: str
    platform: str  # "linux" | "windows"


# ---------------------------------------------------------------- LINUX

# Apt sanity preamble — every Linux install block should be safe to run on a
# minty Ubuntu/Debian box without a network race.
_APT_PREAMBLE = (
    "export DEBIAN_FRONTEND=noninteractive\n"
    "apt-get update -y >/dev/null 2>&1 || true\n"
)

# An older kalilinux/rolling box (the VMware build is 2023.4) ships an expired archive key, so
# `apt-get update` fails and every package install then 404s against a stale index. Goes before the
# update. The key is replaced only when the new one arrived.
_KALI_KEY = (
    "if grep -qi kali /etc/os-release; then\n"
    "  if wget -qO /tmp/kali-key.asc https://archive.kali.org/archive-key.asc "
    "&& gpg --batch --yes --dearmor -o /tmp/kali-key.gpg /tmp/kali-key.asc; then\n"
    "    install -m 644 /tmp/kali-key.gpg /usr/share/keyrings/kali-archive-keyring.gpg\n"
    "  fi\n"
    "  rm -f /tmp/kali-key.asc /tmp/kali-key.gpg\n"
    "fi\n"
)


# An adapter that is unplugged and plugged in again comes back as a new interface. hostapd keeps
# running but no longer broadcasts, so it has to start again. Does nothing while hostapd is stopped.
_AP_ADAPTER_CAME_BACK = (
    "cat > /etc/udev/rules.d/90-labforge-ap.rules <<EOF\n"
    'ACTION=="add", SUBSYSTEM=="net", KERNEL=="$IFACE", '
    'RUN+="/bin/systemctl --no-block try-restart hostapd.service dnsmasq.service"\n'
    "EOF\n"
    "udevadm control --reload 2>/dev/null || true\n"
)
# Starts the Realtek adapter (rtl8xxxu). The chip can arrive still switched on (seen when a new lab took over an
# adapter that an earlier one had handed back to Windows), and the driver then never starts it: "Failed power
# on", again on every reload and USB reset. A plain restart of the machine does not cause it.
# So when wlan0 does not come up, the chip is switched off with the same register writes the driver uses to
# power it down (rtl8188fu_active_to_emu and _emu_to_disabled), and the driver is loaded again.
_RTL_UP = r'''#!/usr/bin/python3
import ctypes, fcntl, glob, os, subprocess, time

WLAN = "/sys/class/net/wlan0"


class Ctrl(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint8), ("request", ctypes.c_uint8), ("value", ctypes.c_uint16),
                ("index", ctypes.c_uint16), ("length", ctypes.c_uint16), ("ms", ctypes.c_uint32),
                ("data", ctypes.c_void_p)]


def adapter():
    for d in glob.glob("/sys/bus/usb/devices/*"):
        try:
            ids = [open(f"{d}/{name}").read().strip() for name in ("idVendor", "idProduct", "busnum", "devnum")]
        except OSError:
            continue
        if ids[:2] == ["0bda", "f179"]:
            return f"/dev/bus/usb/{int(ids[2]):03d}/{int(ids[3]):03d}"
    return None


def wait(test, seconds):
    for _ in range(seconds):
        if test():
            return True
        time.sleep(1)
    return bool(test())


def run(*command):
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def switch_off(rd, wr):
    wr(0x1F, 0)                       # radio off
    wr(0x03, rd(0x03) & ~0x04)        # stop the chip's own processor
    wr(0x80, 0)
    wr(0x4E, rd(0x4E) & 0x7F)
    wr(0x27, 0x34)
    wr(0x05, rd(0x05) | 0x02)         # MAC off, the chip clears the bit when done
    for _ in range(500):
        if not rd(0x05) & 0x02:
            break
    wr(0x05, rd(0x05) & ~0x18 | 0x08)
    wr(0xC4, rd(0xC4) | 0x10)


def switch_off_adapter(node):
    fd = os.open(node, os.O_RDWR)

    def transfer(kind, address, data):
        fcntl.ioctl(fd, 0xC0185500, Ctrl(kind, 5, address, 0, 1, 500, ctypes.cast(data, ctypes.c_void_p).value))
        return data.raw[0]

    try:
        switch_off(lambda a: transfer(0xC0, a, ctypes.create_string_buffer(1)),
                   lambda a, v: transfer(0x40, a, ctypes.create_string_buffer(bytes([v & 0xFF]), 1)))
    finally:
        os.close(fd)


def main():
    if os.path.exists(WLAN):
        return 0
    with open("/run/labforge-rtl-up.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not wait(adapter, 30):
            print("[rtl8188fu-wifi-driver] no 0bda:f179 adapter on this machine")
            return 1
        run("modprobe", "rtl8xxxu")
        if wait(lambda: os.path.exists(WLAN), 12):
            return 0
        for attempt in (1, 2):
            print("[rtl8188fu-wifi-driver] the adapter did not start, switching it off and on", flush=True)
            run("rmmod", "rtl8xxxu")
            time.sleep(1)
            try:
                switch_off_adapter(adapter() or "")
            except OSError as error:
                print(f"[rtl8188fu-wifi-driver] could not switch it off: {error}", flush=True)
            run("modprobe", "rtl8xxxu")
            if wait(lambda: os.path.exists(WLAN), 12):
                return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
'''
# The adapter's own interface. `iw dev` lists the newest one first, and the OWE-transition scenario has a
# second one (wlan01), so the first line can be the wrong one. The shortest name is the adapter's.
_WIFI_IFACE = (
    "IFACE=$(iw dev 2>/dev/null | awk '$1==\"Interface\" && $2 !~ /^mon\\./{print $2}' | sort | head -n 1) || true\n"
)


def _bash(role_id: str, description: str, script: str) -> RoleSnippet:
    return RoleSnippet(
        role_id=role_id,
        description=description,
        platform="linux",
        script=script,
    )


def _pwsh(role_id: str, description: str, script: str) -> RoleSnippet:
    return RoleSnippet(
        role_id=role_id,
        description=description,
        platform="windows",
        script=script,
    )


LINUX_INSTALLERS: dict[str, RoleSnippet] = {
    # =========================================================== SIEM / Logs
    "wazuh": _bash(
        "wazuh",
        "Wazuh agent — auto-registers with manager via WAZUH_MANAGER env",
        _APT_PREAMBLE + r"""
apt-get install -y curl gnupg lsb-release apt-transport-https
curl -fsS https://packages.wazuh.com/key/GPG-KEY-WAZUH | gpg --no-default-keyring --keyring gnupg-ring:/usr/share/keyrings/wazuh.gpg --import
chmod 644 /usr/share/keyrings/wazuh.gpg
echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" > /etc/apt/sources.list.d/wazuh.list
apt-get update -y
# Wazuh's apt repo only ever serves one rolling "4.x" feed (there is no
# per-branch apt repo the way there's a per-branch install-script
# tarball), and it hard-rejects enrollment from any agent newer than its
# manager ("Agent version must be lower or equal to manager version").
# The wazuh-manager role below pins the manager itself to 4.9 via
# packages.wazuh.com/4.9/wazuh-install.sh, so pin the agent package to
# the matching 4.9.2-1 build out of that same rolling repo — confirmed in
# the wild: without this, apt installs whatever's newest (4.14.8 as of
# this writing) and the agent can never enroll against a 4.9.x manager.
WAZUH_MANAGER='{{ endpoints.wazuh_manager_ip | default("127.0.0.1") }}' \
  apt-get install -y wazuh-agent=4.9.2-1

# The default agent config watches classic log FILES (/var/log/syslog,
# /var/log/auth.log, ...) — on a minimal cloud box without rsyslog
# installed, those files may never exist, and anything that only logs via
# the systemd journal (hostapd's `logger_syslog`, sshd's auth events, PAM,
# useradd) is then invisible to Wazuh no matter what rules exist on the
# manager. journald ingestion sidesteps that entirely: it reads the
# journal directly, works with or without rsyslog, and is what actually
# makes the hostapd-specific rules on the manager (and the default
# SSH/PAM/user-management rules Wazuh already ships) see anything at all
# on a box like this. Broad on purpose — unmatched events just sit in the
# index without becoming a visible alert, so this doesn't flood the
# dashboard, it just stops silently dropping everything that isn't a
# classic log file.
#
# The extra syscheck directories are the other half of the same gap for
# the "post-compromise on a WiFi-compromised box" story this lab's docs
# walk through (new SSH keys, new local accounts, log tampering): Wazuh's
# own default FIM coverage on Debian doesn't include /root/.ssh or /home
# by default. realtime=yes is deliberate — the default syscheck scan
# interval is 12 hours, useless for a live demo where the whole point is
# seeing the alert land within seconds of the attacker's command.
CONF=/var/ossec/etc/ossec.conf
if [ -f "$CONF" ] && ! grep -q "log_format>journald" "$CONF"; then
  sed -i '0,/<\/ossec_config>/{s|</ossec_config>|  <localfile>\n    <log_format>journald</log_format>\n    <location>journald</location>\n  </localfile>\n  <syscheck>\n    <directories realtime="yes" report_changes="yes">/root/.ssh,/home</directories>\n    <directories realtime="yes" report_changes="yes">/etc/passwd,/etc/shadow,/etc/ssh,/etc/rsyslog.conf</directories>\n  </syscheck>\n</ossec_config>|}' "$CONF"
fi
# File shares: every new, changed or deleted file, as it happens.
if [ -f "$CONF" ] && [ -d /srv/shares ] && ! grep -q /srv/shares "$CONF"; then
  cat >> "$CONF" <<'SHARES'
<ossec_config>
  <syscheck>
    <directories realtime="yes">/srv/shares</directories>
  </syscheck>
</ossec_config>
SHARES
fi
systemctl daemon-reload || true
systemctl enable --now wazuh-agent || true
systemctl restart wazuh-agent || true
""",
    ),
    "wazuh-manager": _bash(
        "wazuh-manager",
        "Wazuh single-node manager (manager + indexer + dashboard via the official quickstart script)",
        _APT_PREAMBLE + r"""
apt-get install -y curl
curl -fsSO https://packages.wazuh.com/4.9/wazuh-install.sh
# Wazuh gives its indexer 10 seconds to load the new passwords, and its installer stops at the first timeout.
# A busy computer needs longer, so that step is tried again.
cat > /usr/local/sbin/labforge-securityadmin <<'EOF'
#!/bin/bash
for attempt in 1 2 3 4 5; do
  /usr/share/wazuh-indexer/plugins/opensearch-security/tools/securityadmin.sh "$@" && exit 0
  [ "$attempt" = 5 ] || { echo "[wazuh-manager] the indexer did not take the change, trying again"; sleep 20; }
done
exit 1
EOF
chmod 755 /usr/local/sbin/labforge-securityadmin
sed -i 's#/usr/share/wazuh-indexer/plugins/opensearch-security/tools/securityadmin\.sh#/usr/local/sbin/labforge-securityadmin#g' wazuh-install.sh
# A second run on the same machine would stop at "already installed". One that stopped halfway is installed anew.
HALFWAY=/var/lib/labforge-wazuh-installing
if [ ! -d /var/ossec/etc ] || [ -e "$HALFWAY" ]; then
  AGAIN=
  if [ -e "$HALFWAY" ]; then AGAIN=-o; fi
  touch "$HALFWAY"
  bash ./wazuh-install.sh -a -i $AGAIN || { grep -v 'Reading database' /var/log/wazuh-install.log | tail -n 40; echo "--- what went wrong"; grep -E 'ERROR|WARNING|^E: |rror:' /var/log/wazuh-install.log | tail -n 8; echo "ERROR: the Wazuh installer failed"; exit 1; }
  rm -f "$HALFWAY"
fi

# The installer generates a random dashboard admin password and only ever
# writes it to wazuh-install-files.tar on this VM — nothing surfaces it
# anywhere a user would see it, so logging in means SSHing in and
# extracting a tarball by hand. Pull it out and print it to the
# provisioning log for visibility, but ALSO drop it in a fixed, well-known
# file: build.log is a one-time, append-only transcript of whatever
# `vagrant up` ran — a VM that's already provisioned skips this whole
# script on every later `up`/resume (Vagrant only re-runs one-time
# provisioners on the VM's very first boot), so if this line scrolled by
# before anyone looked, or the log file itself got rotated/truncated, the
# password is gone for good. The file below is re-readable on demand any
# time the VM is up, by the API's own wazuh-password endpoint — it does
# not depend on log retention at all.
TARFILE=
for f in ./wazuh-install-files.tar /root/wazuh-install-files.tar; do
  if [ -f "$f" ]; then TARFILE=$f; break; fi
done
if [ -n "$TARFILE" ]; then
  # Not finding the password must not end the setup here: the warning below says so.
  ADMIN_PASS=$(tar -xOf "$TARFILE" wazuh-install-files/wazuh-passwords.txt 2>/dev/null \
    | grep -A1 "indexer_username: 'admin'" | grep indexer_password \
    | sed "s/.*: '\\(.*\\)'/\\1/") || true
  if [ -n "$ADMIN_PASS" ]; then
    echo "[labforge] Wazuh dashboard login: admin / $ADMIN_PASS"
    printf '%s\n' "$ADMIN_PASS" > /var/log/labforge-wazuh-password
    chmod 600 /var/log/labforge-wazuh-password
  else
    echo "[labforge] WARNING: could not extract the Wazuh dashboard admin password from $TARFILE"
  fi
fi

# Out of the box the installer gives you a SIEM with nothing taught to
# recognize this lab's own traffic — hostapd's association/deauth/
# handshake/WPS events would just sit in the index as unclassified
# journald noise, never becoming an alert, which defeats the entire point
# of "run an attack, see it on the dashboard." local_decoder.xml /
# local_rules.xml are Wazuh's own designated override files (never
# touched by upgrades) for exactly this. Rule IDs are in the 100100+
# range, which is the user-reserved block Wazuh's own docs set aside so
# these can never collide with a shipped rule. Rules match on the log text
# (<match>) under the parent hostapd decoder: child decoder names are NOT
# visible to <decoded_as> (Wazuh reports the parent's name), so
# <decoded_as>hostapd-assoc</decoded_as> never matched. Verified on a live
# lab with wazuh-logtest and real hostapd lines: associated / authenticated /
# pairwise key handshake completed / disassociated fire; hostapd never
# writes "MLME-DEAUTHENTICATE" at this log level, so 100103 counts repeated
# authentications for the same client instead. WPS (100105) is untested.
mkdir -p /var/ossec/etc/decoders /var/ossec/etc/rules
cat > /var/ossec/etc/decoders/local_decoder.xml <<'EOF'
<decoder name="hostapd">
  <program_name>^hostapd</program_name>
</decoder>

<decoder name="hostapd-assoc">
  <parent>hostapd</parent>
  <prematch>IEEE 802.11: associated</prematch>
  <regex>STA (\S+) IEEE 802.11: associated</regex>
  <order>srcmac</order>
</decoder>

<decoder name="hostapd-disassoc">
  <parent>hostapd</parent>
  <prematch>IEEE 802.11: disassociated</prematch>
  <regex>STA (\S+) IEEE 802.11: disassociated</regex>
  <order>srcmac</order>
</decoder>

<decoder name="hostapd-deauth">
  <parent>hostapd</parent>
  <prematch>MLME-DEAUTHENTICATE|Deauthentication frame</prematch>
  <regex offset="after_prematch">STA (\S+)</regex>
  <order>srcmac</order>
</decoder>

<decoder name="hostapd-handshake">
  <parent>hostapd</parent>
  <prematch>pairwise key handshake completed</prematch>
  <regex>STA (\S+) WPA: pairwise key handshake completed</regex>
  <order>srcmac</order>
</decoder>

<decoder name="hostapd-auth">
  <parent>hostapd</parent>
  <prematch>IEEE 802.11: authenticated</prematch>
  <regex>STA (\S+) IEEE 802.11: authenticated</regex>
  <order>srcmac</order>
</decoder>

<decoder name="hostapd-wps">
  <parent>hostapd</parent>
  <prematch>WPS-PBC-ACTIVE|WPS-SUCCESS|WPS-FAIL|WPS-TIMEOUT</prematch>
</decoder>
EOF

cat > /var/ossec/etc/rules/local_rules.xml <<'EOF'
<group name="labforge_wifi,">
  <rule id="100100" level="3">
    <decoded_as>hostapd</decoded_as>
    <description>LabForge WiFi Lab: hostapd event on the target AP</description>
  </rule>

  <rule id="100101" level="5">
    <if_sid>100100</if_sid>
    <match>IEEE 802.11: associated</match>
    <description>LabForge WiFi Lab: client $(srcmac) associated to the AP</description>
    <mitre>
      <id>T1200</id>
    </mitre>
  </rule>

  <rule id="100106" level="3">
    <if_sid>100100</if_sid>
    <match>IEEE 802.11: authenticated</match>
    <description>LabForge WiFi Lab: client $(srcmac) authenticated to the AP</description>
  </rule>

  <rule id="100102" level="7">
    <if_sid>100100</if_sid>
    <match>IEEE 802.11: disassociated|deauthenticated</match>
    <description>LabForge WiFi Lab: client $(srcmac) disassociated or deauthenticated</description>
    <mitre>
      <id>T1498</id>
    </mitre>
  </rule>

  <rule id="100103" level="10" frequency="3" timeframe="20">
    <if_matched_sid>100106</if_matched_sid>
    <same_field>srcmac</same_field>
    <description>LabForge WiFi Lab: client $(srcmac) re-authenticated repeatedly within 20 seconds - consistent with forced reconnects. Mitigation: 802.11w (Management Frame Protection) and WPA3.</description>
    <mitre>
      <id>T1498</id>
    </mitre>
  </rule>

  <rule id="100104" level="6">
    <if_sid>100100</if_sid>
    <match>pairwise key handshake completed</match>
    <description>LabForge WiFi Lab: WPA/WPA2 4-way handshake completed for $(srcmac) — handshake traffic captured during this exchange is crackable offline against the real passphrase strength, not this alert itself</description>
    <mitre>
      <id>T1110.002</id>
    </mitre>
  </rule>

  <rule id="100105" level="8">
    <if_sid>100100</if_sid>
    <match>WPS-</match>
    <description>LabForge WiFi Lab: WPS negotiation activity observed on the AP — WPS should be disabled entirely on any network handling sensitive traffic, PIN-based or push-button</description>
    <mitre>
      <id>T1110.001</id>
    </mitre>
  </rule>
</group>
EOF
""" + _WAZUH_INSTALL_FILES + r"""
chown wazuh:wazuh /var/ossec/etc/rules/*.xml /var/ossec/etc/decoders/*.xml
# Show within a minute that a machine stopped sending, not only after ten.
sed -i 's|<agents_disconnection_time>.*</agents_disconnection_time>|<agents_disconnection_time>1m</agents_disconnection_time>|' /var/ossec/etc/ossec.conf
systemctl restart wazuh-manager || { tail -n 20 /var/ossec/logs/ossec.log; echo "ERROR: wazuh-manager does not start"; exit 1; }
""",
    ),
    "splunk": _bash(
        "splunk",
        "Splunk Universal Forwarder (Linux): sends the login, system and audit logs to the lab's Splunk",
        _APT_PREAMBLE + r"""
apt-get install -y wget rsyslog
systemctl enable --now rsyslog
UF=/opt/splunkforwarder
if [ ! -x "$UF/bin/splunk" ]; then
  wget -nv -O /tmp/splunkforwarder.deb \
    "https://download.splunk.com/products/universalforwarder/releases/9.3.0/linux/splunkforwarder-9.3.0-51ccf43db5bd-linux-2.6-amd64.deb"
  dpkg -i /tmp/splunkforwarder.deb
  rm -f /tmp/splunkforwarder.deb
fi
mkdir -p "$UF/etc/system/local"
if [ ! -f "$UF/etc/passwd" ]; then
  printf '[user_info]\nUSERNAME = admin\nPASSWORD = %s\n' "$(head -c 18 /dev/urandom | base64 | tr -d '/+=')" \
    > "$UF/etc/system/local/user-seed.conf"
fi
{% if endpoints.splunk_indexer_ip is defined %}
printf '[tcpout]\ndefaultGroup = lab\n[tcpout:lab]\nserver = %s:9997\n' \
  {{ endpoints.splunk_indexer_ip | bash_q }} > "$UF/etc/system/local/outputs.conf"
{% endif %}
cat > "$UF/etc/system/local/inputs.conf" <<'INPUTS'
[default]
host = {{ node.config.hostname }}
[monitor:///var/log/auth.log]
sourcetype = linux_secure
[monitor:///var/log/syslog]
sourcetype = syslog
[monitor:///var/log/audit/audit.log]
sourcetype = linux_audit
# Programs of the lab write here, one JSON object per line.
[monitor:///var/log/lab/*.log]
sourcetype = _json
INPUTS
printf '[general]\nserverName = %s\n' {{ node.config.hostname | bash_q }} > "$UF/etc/system/local/server.conf"
# As root, because only root may read the audit log.
"$UF/bin/splunk" stop >/dev/null 2>&1 || true
chown -R root:root "$UF"
[ -f /etc/systemd/system/SplunkForwarder.service ] || \
  "$UF/bin/splunk" enable boot-start -systemd-managed 1 -user root --accept-license --answer-yes --no-prompt
systemctl daemon-reload
systemctl enable SplunkForwarder
systemctl restart SplunkForwarder
""",
    ),
    "splunk-enterprise": _bash(
        "splunk-enterprise",
        "Splunk Enterprise 9.3.0 (web page on 8000, receives forwarded logs on 9997)",
        _APT_PREAMBLE + r"""
apt-get install -y wget curl
if [ ! -x /opt/splunk/bin/splunk ]; then
  wget -nv -O /tmp/splunk.deb \
    "https://download.splunk.com/products/splunk/releases/9.3.0/linux/splunk-9.3.0-51ccf43db5bd-linux-2.6-amd64.deb"
  dpkg -i /tmp/splunk.deb
  rm -f /tmp/splunk.deb
  mkdir -p /opt/splunk/etc/system/local
  SPLUNK_PW={{ node.config.credentials.password | bash_q }}
  cat > /opt/splunk/etc/system/local/user-seed.conf <<SEED
[user_info]
USERNAME = admin
PASSWORD = $SPLUNK_PW
SEED
  printf '[splunktcp://9997]\ndisabled = 0\n' > /opt/splunk/etc/system/local/inputs.conf
  # The trial works for 60 days. Small labs also need less free disk than Splunk asks for.
  printf '[diskUsage]\nminFreeSpace = 1000\n' > /opt/splunk/etc/system/local/server.conf
  chown -R splunk:splunk /opt/splunk
fi
# As a service, so it comes back after a restart of the machine.
/opt/splunk/bin/splunk enable boot-start -systemd-managed 1 -user splunk --accept-license --answer-yes --no-prompt || true
systemctl daemon-reload
systemctl enable --now Splunkd
for _ in $(seq 1 60); do
  curl -skf -o /dev/null https://127.0.0.1:8089/services/server/info -u admin:{{ node.config.credentials.password | bash_q }} && break
  sleep 5
done
curl -skf -o /dev/null https://127.0.0.1:8089/services/server/info -u admin:{{ node.config.credentials.password | bash_q }}
""",
    ),
    "elastic": _bash(
        "elastic",
        "Elastic Agent (managed by Fleet, no enrollment by default)",
        _APT_PREAMBLE + r"""
apt-get install -y curl
ELASTIC_VER="8.15.0"
cd /tmp && curl -fsSLO "https://artifacts.elastic.co/downloads/beats/elastic-agent/elastic-agent-${ELASTIC_VER}-linux-x86_64.tar.gz"
tar -xzf "elastic-agent-${ELASTIC_VER}-linux-x86_64.tar.gz"
cd "elastic-agent-${ELASTIC_VER}-linux-x86_64"
./elastic-agent install --non-interactive || true
""",
    ),
    "kibana": _bash(
        "kibana",
        "Kibana (installed under the Elastic apt repo)",
        _APT_PREAMBLE + r"""
apt-get install -y curl gnupg apt-transport-https
curl -fsSL https://artifacts.elastic.co/GPG-KEY-elasticsearch | gpg --dearmor -o /usr/share/keyrings/elastic.gpg
echo "deb [signed-by=/usr/share/keyrings/elastic.gpg] https://artifacts.elastic.co/packages/8.x/apt stable main" > /etc/apt/sources.list.d/elastic-8.x.list
apt-get update -y
apt-get install -y kibana
systemctl enable --now kibana || true
""",
    ),
    "grafana": _bash(
        "grafana",
        "Grafana OSS",
        _APT_PREAMBLE + r"""
apt-get install -y apt-transport-https software-properties-common wget
mkdir -p /etc/apt/keyrings/
wget -qO- https://apt.grafana.com/gpg.key | gpg --dearmor -o /etc/apt/keyrings/grafana.gpg
echo "deb [signed-by=/etc/apt/keyrings/grafana.gpg] https://apt.grafana.com stable main" > /etc/apt/sources.list.d/grafana.list
apt-get update -y
apt-get install -y grafana
systemctl enable --now grafana-server
""",
    ),
    "prometheus": _bash(
        "prometheus",
        "Prometheus (binary + minimal config)",
        _APT_PREAMBLE + r"""
apt-get install -y prometheus
systemctl enable --now prometheus
""",
    ),

    # =================================================================== Web
    "apache": _bash(
        "apache",
        "Apache HTTPD with default site",
        _APT_PREAMBLE + "apt-get install -y apache2\nsystemctl enable --now apache2\n",
    ),
    "nginx": _bash(
        "nginx",
        "nginx with default site",
        _APT_PREAMBLE + "apt-get install -y nginx\nsystemctl enable --now nginx\n",
    ),

    # ============================================================ Databases
    "mysql": _bash(
        "mysql",
        "MySQL Server with default credentials from the topology",
        _APT_PREAMBLE + r"""
apt-get install -y mysql-server
systemctl enable --now mysql
# Password is shell-quoted via bash_q so the bash double-quoted string can
# never be broken out of. SQL quotes remain inside the -e arg; the schema
# regex separately rejects raw single quotes from the password field.
LF_PW={{ node.config.credentials.password | bash_q }}
mysql -e "ALTER USER 'root'@'localhost' IDENTIFIED WITH mysql_native_password BY '$LF_PW';" 2>/dev/null || true
unset LF_PW
""",
    ),
    "postgresql": _bash(
        "postgresql",
        "PostgreSQL with the topology's password",
        _APT_PREAMBLE + r"""
apt-get install -y postgresql
systemctl enable --now postgresql
# bash_q neutralises any shell metacharacter; SQL quotes stay so the
# password lands inside a Postgres string literal as intended.
LF_PW={{ node.config.credentials.password | bash_q }}
sudo -u postgres psql -c "ALTER USER postgres WITH PASSWORD '$LF_PW';" 2>/dev/null || true
unset LF_PW
""",
    ),
    "mongodb": _bash(
        "mongodb",
        "MongoDB Community 7.0 from the official Mongo apt repo",
        _APT_PREAMBLE + r"""
apt-get install -y curl gnupg
curl -fsSL https://pgp.mongodb.com/server-7.0.asc | gpg -o /usr/share/keyrings/mongodb-server-7.0.gpg --dearmor
echo "deb [signed-by=/usr/share/keyrings/mongodb-server-7.0.gpg] https://repo.mongodb.org/apt/ubuntu jammy/mongodb-org/7.0 multiverse" > /etc/apt/sources.list.d/mongodb-org-7.0.list
apt-get update -y
apt-get install -y mongodb-org
systemctl enable --now mongod
""",
    ),
    "redis": _bash(
        "redis",
        "Redis server",
        _APT_PREAMBLE + "apt-get install -y redis-server\nsystemctl enable --now redis-server\n",
    ),

    # ============================================================ Containers
    "docker": _bash(
        "docker",
        "Docker Engine + buildx + compose plugin",
        _APT_PREAMBLE + r"""
apt-get install -y ca-certificates curl
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
apt-get update -y
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
usermod -aG docker vagrant || true
systemctl enable --now docker
""",
    ),

    # =================================================================== IDS
    "snort": _bash(
        "snort",
        "Snort 2 (community ruleset)",
        _APT_PREAMBLE + "apt-get install -y snort\nsystemctl enable --now snort || true\n",
    ),
    "suricata": _bash(
        "suricata",
        "Suricata IDS",
        _APT_PREAMBLE + "apt-get install -y suricata\nsystemctl enable --now suricata || true\n",
    ),
    "zeek": _bash(
        "zeek",
        "Zeek network analysis framework",
        _APT_PREAMBLE + r"""
echo 'deb http://download.opensuse.org/repositories/security:/zeek/xUbuntu_22.04/ /' > /etc/apt/sources.list.d/zeek.list
curl -fsSL https://download.opensuse.org/repositories/security:zeek/xUbuntu_22.04/Release.key | gpg --dearmor > /etc/apt/trusted.gpg.d/zeek.gpg
apt-get update -y && apt-get install -y zeek
""",
    ),
    "wireshark": _bash(
        "wireshark",
        "Wireshark CLI (tshark + dumpcap)",
        _APT_PREAMBLE + "DEBIAN_FRONTEND=noninteractive apt-get install -y tshark\n",
    ),

    # ================================================================= Samba
    "samba": _bash(
        "samba",
        "Samba file server with four small shares, open to the machine's login; every visit is logged",
        _APT_PREAMBLE + r"""
apt-get install -y samba samba-vfs-modules
U={{ node.config.credentials.username | bash_q }}
P={{ node.config.credentials.password | bash_q }}
if getent group "$U" >/dev/null; then GROUP="-g $U"; else GROUP=""; fi
id -u "$U" >/dev/null 2>&1 || useradd -M -s /usr/sbin/nologin $GROUP "$U"
printf '%s\n%s\n' "$P" "$P" | smbpasswd -s -a "$U"
{
  printf '[global]\n  workgroup = LABFORGE\n  security = user\n  map to guest = never\n'
  # One log line for each share that somebody opens, with the user, the address and the share.
  printf '  vfs objects = full_audit\n  full_audit:prefix = %%u|%%I|%%S\n'
  printf '  full_audit:success = connect\n  full_audit:failure = none\n  full_audit:priority = notice\n'
  for share in finance hr projects backups; do
    printf '[%s]\n  path = /srv/shares/%s\n  valid users = %s\n  read only = no\n' "$share" "$share" "$U"
  done
} > /etc/samba/smb.conf
for share in finance hr projects backups; do
  mkdir -p "/srv/shares/$share"
  for n in 1 2 3 4 5 6 7 8; do
    f="/srv/shares/$share/$share-$n.txt"
    [ -e "$f" ] || printf 'Made-up document %s of the %s share.\n' "$n" "$share" > "$f"
  done
done
chown -R "$U" /srv/shares
testparm -s >/dev/null
systemctl enable smbd
systemctl restart smbd
""",
    ),

    # =================================================================== ICS
    "openplc": _bash(
        "openplc",
        "OpenPLC v3 runtime + WebUI (port 8080, user openplc:openplc)",
        _APT_PREAMBLE + r"""
apt-get install -y git build-essential automake bison flex libssl-dev cmake python3-pip
if [ ! -d /opt/openplc ]; then
  git clone --depth 1 https://github.com/thiagoralves/OpenPLC_v3.git /opt/openplc
  cd /opt/openplc && yes | ./install.sh linux >/var/log/openplc-install.log 2>&1 || true
fi
# OpenPLC's install.sh ships its own systemd unit at /lib/systemd/system/openplc.service
# with the right WorkingDirectory / pip-installed Python env. Earlier versions of this
# snippet hand-rolled a unit that pointed at the wrong CWD and restart-looped on
# missing imports; trust upstream's unit and just ensure it's enabled.
systemctl daemon-reload
systemctl enable --now openplc || true
""",
    ),
    "rapidscada": _bash(
        "rapidscada",
        "Rapid SCADA (Linux) — NOT auto-installable: see note, needs a maintained download",
        _APT_PREAMBLE + r"""
apt-get install -y curl unzip default-jre
if [ ! -d /opt/scada ]; then
  # The old RapidScada/scada v6.1.0 release asset is gone (404) and the
  # current RapidScada/scada-v6 repo attaches no binary to any release, so
  # there is no pinnable URL to fetch. The previous `wget -q ... || true`
  # saved a 404 page and carried on, leaving nothing under /opt/scada while
  # the build reported success and the lab claimed "web on :10008".
  # Fail loudly instead of faking it. To make this role real, point it at a
  # maintained Rapid SCADA v6 Linux build (rapidscada.org) and start it
  # under systemd, then check :10008 answers.
  echo '[rapidscada] no pinnable Rapid SCADA v6 Linux download exists; install it from https://rapidscada.org and re-point this role before using it in a lab' >&2
  exit 1
fi
""",
    ),
    "modbus-tcp": _bash(
        "modbus-tcp",
        "pymodbus + diagslave CLI helpers for testing Modbus",
        _APT_PREAMBLE + r"""
apt-get install -y python3-pip
pip3 install --break-system-packages pymodbus 'pyserial' 2>/dev/null || pip3 install pymodbus pyserial
""",
    ),
    "mqtt": _bash(
        "mqtt",
        "Mosquitto MQTT broker on port 1883",
        _APT_PREAMBLE + "apt-get install -y mosquitto mosquitto-clients\nsystemctl enable --now mosquitto\n",
    ),

    # ================================================================ Camera
    "mediamtx": _bash(
        "mediamtx",
        "MediaMTX RTSP/RTMP/WebRTC server on :8554",
        _APT_PREAMBLE + r"""
apt-get install -y wget tar
MTX_VER="v1.9.3"
cd /tmp && wget -q "https://github.com/bluenviron/mediamtx/releases/download/${MTX_VER}/mediamtx_${MTX_VER}_linux_amd64.tar.gz"
tar -xzf mediamtx_${MTX_VER}_linux_amd64.tar.gz
install -m 0755 mediamtx /usr/local/bin/mediamtx
[ -f /etc/mediamtx.yml ] || install -m 0644 mediamtx.yml /etc/mediamtx.yml
cat > /etc/systemd/system/mediamtx.service <<'UNIT'
[Unit]
Description=MediaMTX
After=network.target
[Service]
ExecStart=/usr/local/bin/mediamtx /etc/mediamtx.yml
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now mediamtx
""",
    ),
    "motion": _bash(
        "motion",
        "Linux motion-detection CCTV daemon",
        _APT_PREAMBLE + "apt-get install -y motion\nsystemctl enable --now motion || true\n",
    ),
    "rtsp-server": _bash(
        "rtsp-server",
        "Alias — defers to MediaMTX",
        "# rtsp-server: see the mediamtx role for the actual server.\n",
    ),

    # ============================================================== AI / ML
    "ollama": _bash(
        "ollama",
        "Ollama local LLM runner (also pulls a small default model)",
        _APT_PREAMBLE + r"""
apt-get install -y curl
curl -fsSL https://ollama.com/install.sh | sh
systemctl enable --now ollama
# Pull a tiny model so the lab works without manual steps. The user can swap
# in larger models with `ollama pull llama3.1:70b` etc.
(sleep 10 && ollama pull llama3.2:3b) &
""",
    ),
    "langchain": _bash(
        "langchain",
        "LangChain + Python tooling in a venv at /opt/langchain",
        _APT_PREAMBLE + r"""
apt-get install -y python3 python3-venv python3-pip
python3 -m venv /opt/langchain
/opt/langchain/bin/pip install --upgrade pip
/opt/langchain/bin/pip install langchain langchain-community langchain-openai langchain-anthropic
""",
    ),
    "huggingface": _bash(
        "huggingface",
        "Hugging Face hub + transformers + datasets",
        _APT_PREAMBLE + r"""
apt-get install -y python3 python3-pip
pip3 install --break-system-packages huggingface_hub transformers datasets 2>/dev/null || pip3 install huggingface_hub transformers datasets
""",
    ),
    "pytorch": _bash(
        "pytorch",
        "PyTorch CPU build",
        _APT_PREAMBLE + r"""
apt-get install -y python3 python3-pip
pip3 install --break-system-packages torch --index-url https://download.pytorch.org/whl/cpu 2>/dev/null \
  || pip3 install torch --index-url https://download.pytorch.org/whl/cpu
""",
    ),
    "openai": _bash(
        "openai",
        "OpenAI Python SDK + env file scaffold",
        _APT_PREAMBLE + r"""
apt-get install -y python3 python3-pip
pip3 install --break-system-packages openai 2>/dev/null || pip3 install openai
echo "# Drop your key here: OPENAI_API_KEY=sk-..." > /etc/labforge/openai.env
""",
    ),
    "anthropic": _bash(
        "anthropic",
        "Anthropic Python SDK + env file scaffold",
        _APT_PREAMBLE + r"""
apt-get install -y python3 python3-pip
pip3 install --break-system-packages anthropic 2>/dev/null || pip3 install anthropic
mkdir -p /etc/labforge
echo "# Drop your key here: ANTHROPIC_API_KEY=sk-ant-..." > /etc/labforge/anthropic.env
""",
    ),
    "ai-jailbreak-detector": _bash(
        "ai-jailbreak-detector",
        "garak LLM red-team probe suite",
        _APT_PREAMBLE + r"""
apt-get install -y python3 python3-pip
pip3 install --break-system-packages garak 2>/dev/null || pip3 install garak
""",
    ),
    "vllm": _bash(
        "vllm",
        "vLLM inference engine",
        _APT_PREAMBLE + r"""
apt-get install -y python3 python3-pip
pip3 install --break-system-packages vllm 2>/dev/null || pip3 install vllm
""",
    ),

    # ============================================================ Offensive
    "metasploit": _bash(
        "metasploit",
        "Metasploit Framework (already on Kali; installs on plain Linux otherwise)",
        _APT_PREAMBLE + r"""
if ! command -v msfconsole >/dev/null; then
  apt-get install -y curl
  curl -fsSL https://raw.githubusercontent.com/rapid7/metasploit-omnibus/master/config/templates/metasploit-framework-wrappers/msfupdate.erb > /tmp/msfinstall
  chmod +x /tmp/msfinstall && /tmp/msfinstall || true
fi
""",
    ),
    "impacket": _bash(
        "impacket",
        "Python Impacket toolkit",
        _APT_PREAMBLE + r"""
# On Kali this gives the usual commands (impacket-GetUserSPNs and friends).
apt-get install -y impacket-scripts python3-impacket || {
  apt-get install -y python3-pip
  pip3 install --break-system-packages impacket 2>/dev/null || pip3 install impacket
}
""",
    ),
    "bloodhound": _bash(
        "bloodhound",
        "BloodHound CE (community edition) via Docker compose",
        _APT_PREAMBLE + r"""
apt-get install -y curl ca-certificates
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
mkdir -p /opt/bloodhound && cd /opt/bloodhound
curl -fsSL https://github.com/SpecterOps/bloodhound/raw/main/examples/docker-compose/docker-compose.yml -o docker-compose.yml || true
docker compose up -d 2>/dev/null || true
""",
    ),
    "crackmapexec": _bash(
        "crackmapexec",
        "NetExec (maintained CrackMapExec fork)",
        _APT_PREAMBLE + r"""
# CrackMapExec was renamed to NetExec and removed from PyPI; install from the
# maintained source. pipx keeps it in its own venv so it never fights Kali's
# own python3 packages. The wheel route (`pipx install netexec`) is kept as a
# fallback for the occasional day when PyPI has it again.
apt-get install -y pipx git
# Kali packages it; everywhere else it goes in /usr/local/bin, so sudo finds it too.
export PIPX_HOME=/opt/pipx PIPX_BIN_DIR=/usr/local/bin
apt-get install -y netexec \
  || pipx install git+https://github.com/Pennyw0rth/NetExec.git \
  || pipx install netexec \
  || { echo 'ERROR: netexec install failed; see role_installers.py:crackmapexec'; exit 1; }
""",
    ),
    "password-cracking": _bash(
        "password-cracking",
        "John the Ripper and the rockyou word list, unpacked",
        _APT_PREAMBLE + r"""
apt-get install -y john wordlists
[ -s /usr/share/wordlists/rockyou.txt ] || gunzip -k /usr/share/wordlists/rockyou.txt.gz
""",
    ),
    "pivot-tools": _bash(
        "pivot-tools",
        "nmap, sshpass and proxychains, to work through a machine that was broken into",
        _APT_PREAMBLE + r"""
apt-get install -y nmap sshpass proxychains4 smbclient curl openssh-server
printf 'strict_chain\nquiet_mode\ntcp_read_time_out 15000\ntcp_connect_time_out 8000\n[ProxyList]\nsocks5 127.0.0.1 1080\n' \
  > /etc/proxychains-lab.conf
""",
    ),
    "ad-cert-tools": _bash(
        "ad-cert-tools",
        "Certipy, for Active Directory certificates, and dig",
        _APT_PREAMBLE + "apt-get install -y certipy-ad dnsutils openssl curl smbclient\n",
    ),
    "public-dns": _bash(
        "public-dns",
        "The company's public name server (BIND), which hands its whole zone to anyone who asks",
        _APT_PREAMBLE + r"""
{% set fws = (topology.nodes | selectattr("type.value", "equalto", "firewall") | list) %}
apt-get install -y bind9 dnsutils
cat > /etc/bind/named.conf.options <<'BIND'
options {
  directory "/var/cache/bind";
  listen-on { any; };
  listen-on-v6 { none; };
  recursion no;
  allow-query { any; };
};
BIND
cat > /etc/bind/named.conf.local <<'BIND'
// The mistake: anyone may copy the whole zone, internal names included.
zone "northtel.example" { type primary; file "/etc/bind/db.northtel.example"; allow-transfer { any; }; };
BIND
cat > /etc/bind/db.northtel.example <<'ZONE'
$TTL 300
@ IN SOA ns1.northtel.example. hostmaster.northtel.example. ( 1 3600 600 86400 300 )
@ IN NS ns1.northtel.example.
@ IN MX 10 mail.northtel.example.
ns1 IN A {{ node.config.ip }}
{% for fw in fws %}
www IN A {{ fw.config.ip }}
{% endfor %}
{% for n in topology.nodes if n.type.value not in ("attacker", "firewall") and n.id != node.id %}
{{ n.config.hostname | lower }} IN A {{ n.config.ip }}
{% if "company-mail" in n.config.roles %}
mail IN A {{ n.config.ip }}
{% endif %}
{% endfor %}
ZONE
named-checkconf
named-checkzone northtel.example /etc/bind/db.northtel.example
systemctl enable named
systemctl restart named
""",
    ),
    "company-mail": _bash(
        "company-mail",
        "A small mail server (Postfix and Dovecot). People log in with their Windows password",
        _APT_PREAMBLE + r"""
{% set dcs = (topology.nodes | selectattr("type.value", "equalto", "domain_controller") | list) %}
echo "postfix postfix/main_mailer_type string Internet Site" | debconf-set-selections
echo "postfix postfix/mailname string northtel.example" | debconf-set-selections
apt-get install -y postfix dovecot-core dovecot-imapd dovecot-lmtpd dovecot-ldap curl
id vmail >/dev/null 2>&1 || useradd -r -u 5000 -d /var/vmail -s /usr/sbin/nologin vmail
install -d -o vmail -g vmail -m 750 /var/vmail
postconf -e "mydestination = localhost" "inet_interfaces = all" "inet_protocols = ipv4" \
  "virtual_mailbox_domains = northtel.example" "virtual_mailbox_maps = hash:/etc/postfix/mailboxes" \
  "virtual_transport = lmtp:unix:private/dovecot-lmtp" "smtpd_relay_restrictions = permit_mynetworks, reject_unauth_destination"
printf 'dana.reid@northtel.example ok\nomar.diaz@northtel.example ok\n' > /etc/postfix/mailboxes
postmap /etc/postfix/mailboxes
cat > /etc/dovecot/local.conf <<'DOVE'
protocols = imap lmtp
listen = *
# A lab: logins are allowed without encryption, so they can be watched on the network.
disable_plaintext_auth = no
ssl = no
mail_location = maildir:/var/vmail/%n
auth_username_format = %Ln
service lmtp {
  unix_listener /var/spool/postfix/private/dovecot-lmtp {
    mode = 0600
    user = postfix
    group = postfix
  }
}
DOVE
# Passwords are checked by the domain controller, so they are the same as for Windows.
cat > /etc/dovecot/dovecot-ldap.conf.ext <<'DOVE'
hosts = {{ dcs[0].config.ip if dcs else "127.0.0.1" }}
ldap_version = 3
auth_bind = yes
auth_bind_userdn = %n@labforge.local
base = dc=labforge,dc=local
DOVE
chmod 600 /etc/dovecot/dovecot-ldap.conf.ext
cat > /etc/dovecot/conf.d/auth-system.conf.ext <<'DOVE'
passdb {
  driver = ldap
  args = /etc/dovecot/dovecot-ldap.conf.ext
}
userdb {
  driver = static
  args = uid=vmail gid=vmail home=/var/vmail/%n allow_all_users=yes
}
DOVE
systemctl enable dovecot postfix
systemctl restart dovecot postfix
# Two mails to start with. All names, companies and numbers are made up.
if [ ! -f /var/lib/labforge-mail-sent ]; then
  sendmail -f omar.diaz@northtel.example dana.reid@northtel.example <<'MAIL'
From: Omar Diaz <omar.diaz@northtel.example>
To: Dana Reid <dana.reid@northtel.example>
Subject: Roaming contract, final numbers

Dana, these are the numbers for the roaming contract with Coastline Mobile.
We pay 0.014 per megabyte from April. Please keep this between us until it is signed.
Reference: LAB-ROAMING-5582

Omar
MAIL
  sendmail -f dana.reid@northtel.example omar.diaz@northtel.example <<'MAIL'
From: Dana Reid <dana.reid@northtel.example>
To: Omar Diaz <omar.diaz@northtel.example>
Subject: Re: Roaming contract, final numbers

Thanks Omar. I sign on Friday.
MAIL
  for _ in $(seq 1 30); do
    [ -n "$(find /var/vmail/dana.reid/new /var/vmail/dana.reid/cur -type f 2>/dev/null)" ] && break
    sleep 1
  done
  [ -n "$(find /var/vmail/dana.reid/new /var/vmail/dana.reid/cur -type f 2>/dev/null)" ] || {
    echo 'ERROR: the first mail did not arrive'; mailq; exit 1; }
  touch /var/lib/labforge-mail-sent
fi
""",
    ),
    "telecom-ready": _bash(
        "telecom-ready",
        "Waits until the portal, its database, the certificate authority and the mail logins work",
        r"""
# The Windows machines restart after their setup, and the certificate authority is installed after
# that. This machine is built last and waits, so the lab only counts as running when all of it works.
DC=$(getent hosts DC01 | awk '{print $1; exit}')
wait_for() {  # what, command
  for _ in $(seq 1 80); do
    if timeout 90 bash -c "$2" >/tmp/telecom-ready.log 2>&1; then echo "[+] $1 works"; return 0; fi
    sleep 15
  done
  echo "ERROR: $1 still does not work. The last answer:"
  tail -20 /tmp/telecom-ready.log
  exit 1
}
wait_for "the portal with its database" "curl -s -m 60 'http://fw01/customer.aspx?number=1002' | grep -q 'Harbour Taxis'"
wait_for "the mail login" "curl -s -m 30 -u 'dana.reid:Princess1' 'imap://MAIL01/INBOX;UID=1' | grep -q LAB-ROAMING"
wait_for "the certificate authority" "cd /tmp && certipy-ad find -u svc-billing@labforge.local -p Bill-Export-44 -dc-ip $DC -vulnerable -stdout >ca.txt 2>&1; grep -q ESC1 ca.txt || { tail -15 ca.txt; false; }"
rm -f /tmp/telecom-ready.log /tmp/ca.txt
""",
    ),
    "domain-ready": _bash(
        "domain-ready",
        "Waits until the lab's domain, its accounts and its joined computers accept logins",
        r"""
{% set dcs = (topology.nodes | selectattr("type.value", "equalto", "domain_controller") | list) %}
{% set pcs = (topology.nodes | selectattr("type.value", "equalto", "workstation") | list) %}
# Domain controllers and joined computers restart once more after their own setup has ended. This
# machine is built last and waits for them, so the lab only counts as running when logins work.
command -v nxc >/dev/null || command -v smbclient >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y smbclient
domain_login() {  # address, user, password
  if ! command -v nxc >/dev/null; then
    timeout 40 smbclient "//$1/IPC$" -t 20 -U "LABFORGE/$2%$3" -c quit >/dev/null 2>&1
    return
  fi
  timeout 40 nxc smb "$1" -d labforge.local -u "$2" -p "$3" 2>/dev/null | grep -F '[+]' | grep -qvi guest
}
wait_login() {
  for _ in $(seq 1 60); do
    if domain_login "$@"; then echo "[+] $2 can log in on $1"; return 0; fi
    sleep 15
  done
  echo "ERROR: $2 still cannot log in on $1. The last answer:"
  if command -v nxc >/dev/null; then timeout 40 nxc smb "$1" -d labforge.local -u "$2" -p "$3" 2>&1 | tail -3
  else timeout 40 smbclient "//$1/IPC$" -t 20 -U "LABFORGE/$2%$3" -c quit 2>&1 | tail -3; fi
  timeout 5 bash -c "</dev/tcp/$1/445" 2>/dev/null && echo "port 445 answers" || echo "port 445 does not answer"
  exit 1
}
{% for dc in dcs %}
wait_login {{ dc.config.ip | bash_q }} {{ dc.config.credentials.username | bash_q }} {{ dc.config.credentials.password | bash_q }}
{% if "weak-ad-accounts" in dc.config.roles %}
wait_login {{ dc.config.ip | bash_q }} it-admin Football1
{% endif %}
{% if "help-desk-accounts" in dc.config.roles %}
wait_login {{ dc.config.ip | bash_q }} liam.cho Winter-Coat-41
{% endif %}
{% if "affiliate-accounts" in dc.config.roles %}
wait_login {{ dc.config.ip | bash_q }} svc-vpn 'VpnBind!2024'
{% endif %}
{% if "telecom-accounts" in dc.config.roles %}
wait_login {{ dc.config.ip | bash_q }} svc-billing Bill-Export-44
{% endif %}
{% endfor %}
{% for pc in pcs if "domain-joined" in pc.config.roles %}
wait_login {{ pc.config.ip | bash_q }} {{ pc.config.credentials.username | bash_q }} {{ pc.config.credentials.password | bash_q }}
{% endfor %}
""",
    ),
    "nmap": _bash(
        "nmap",
        "nmap network scanner",
        _APT_PREAMBLE + "apt-get install -y nmap\n",
    ),
    "burpsuite": _bash(
        "burpsuite",
        "Burp Suite Community (already on Kali)",
        "# burpsuite ships on Kali by default. On non-Kali use: snap install burpsuite\n",
    ),

    # ============================================================ Networking
    "iptables": _bash(
        "iptables",
        "iptables-persistent for saving NAT/forwarding rules",
        _APT_PREAMBLE + r"""
echo iptables-persistent iptables-persistent/autosave_v4 boolean true | debconf-set-selections
echo iptables-persistent iptables-persistent/autosave_v6 boolean true | debconf-set-selections
apt-get install -y iptables-persistent
""",
    ),
    "frr": _bash(
        "frr",
        "FRRouting (OSPF, BGP, RIP, IS-IS)",
        _APT_PREAMBLE + "apt-get install -y frr\nsystemctl enable --now frr || true\n",
    ),
    "openwrt": _bash(
        "openwrt",
        "Simulated router: enable IP forwarding + dnsmasq",
        _APT_PREAMBLE + r"""
apt-get install -y dnsmasq iptables-persistent
sysctl -w net.ipv4.ip_forward=1
grep -q '^net.ipv4.ip_forward=1' /etc/sysctl.conf || echo 'net.ipv4.ip_forward=1' >> /etc/sysctl.conf
systemctl enable --now dnsmasq || true
""",
    ),
    "pfsense": _bash(
        "pfsense",
        "pfSense stand-in: publishes the web servers it has an HTTP connection to (nftables)",
        _APT_PREAMBLE + r"""
{% set web = [] %}
{% for e in topology.edges if e.source == node.id and e.protocol.value in ("http", "https") and e.rule != "deny" %}
{% for n in topology.nodes if n.id == e.target %}
{% set _ = web.append((443 if e.protocol.value == "https" else 80, n.config, e.port or (443 if e.protocol.value == "https" else 80))) %}
{% endfor %}
{% endfor %}
apt-get install -y nftables
# Forwarding is on, but only for what is published below. Everything else is dropped and logged.
printf 'net.ipv4.ip_forward=1\nnet.ipv4.conf.all.send_redirects=0\nnet.ipv4.conf.default.send_redirects=0\n' > /etc/sysctl.d/98-labforge-firewall.conf
sysctl -q --system || true
for f in /proc/sys/net/ipv4/conf/*/send_redirects; do echo 0 > "$f" || true; done
# No "flush ruleset" here: the lab's own segmentation rules live next to these.
cat > /etc/nftables.conf <<'NFT'
#!/usr/sbin/nft -f
table ip labforge_edge
delete table ip labforge_edge
table ip labforge_edge {
  chain published {
    type nat hook prerouting priority dstnat; policy accept;
{% for port, target, inside in web %}
    ip daddr {{ node.config.ip }} tcp dport {{ port }} dnat to {{ target.ip }}:{{ inside }}
{% endfor %}
  }
  chain answers_come_back {
    type nat hook postrouting priority srcnat; policy accept;
    ct status dnat masquerade
  }
  chain passing {
    type filter hook forward priority filter; policy drop;
    ct state established,related accept
    ct status dnat log prefix "fw-pass " accept
    log prefix "fw-drop "
  }
}
NFT
nft -f /etc/nftables.conf
systemctl enable nftables
echo "[+] published: {% for port, target, inside in web %}port {{ port }} -> {{ target.hostname }}:{{ inside }} {% endfor %}"
""",
    ),
    "opnsense": _bash(
        "opnsense",
        "OPNsense stand-in: nftables + dnsmasq",
        _APT_PREAMBLE + r"""
apt-get install -y nftables dnsmasq iptables-persistent
sysctl -w net.ipv4.ip_forward=1
grep -q '^net.ipv4.ip_forward=1' /etc/sysctl.conf || echo 'net.ipv4.ip_forward=1' >> /etc/sysctl.conf
systemctl enable --now nftables || true
""",
    ),

    # ============================================================ Auth / IAM
    "shop-config": _bash(
        "shop-config",
        "The web shop's settings file, with its database login, and a database client",
        _APT_PREAMBLE + r"""
{% set db = (topology.nodes | selectattr("type.value", "equalto", "database") | list) %}
apt-get install -y mysql-client openssh-client
install -d -m 755 /opt/shop
cat > /opt/shop/db.properties <<'SHOP'
# Shop: stock and staff database
db.host={{ db[0].config.hostname if db else "localhost" }}
db.name=shop
db.user=shop
db.password=Shop-Reader-19
SHOP
""",
    ),
    "shop-database": _bash(
        "shop-database",
        "The web shop's database: stock, and a staff table with passwords in plain text (all made up)",
        r"""
{% set pcs = (topology.nodes | selectattr("type.value", "equalto", "workstation") | list) %}
command -v mysql >/dev/null || { echo 'ERROR: shop-database needs the mysql role'; exit 1; }
printf '[mysqld]\nbind-address = 0.0.0.0\nmysqlx-bind-address = 127.0.0.1\n' > /etc/mysql/mysql.conf.d/zz-labforge.cnf
# MySQL ignores a settings file that everyone can write to.
chmod 644 /etc/mysql/mysql.conf.d/zz-labforge.cnf
systemctl restart mysql
export MYSQL_PWD={{ node.config.credentials.password | bash_q }}
mysql -uroot <<'SQL'
CREATE DATABASE IF NOT EXISTS shop;
CREATE USER IF NOT EXISTS 'shop'@'%' IDENTIFIED BY 'Shop-Reader-19';
GRANT SELECT ON shop.* TO 'shop'@'%';
USE shop;
CREATE TABLE IF NOT EXISTS stock (item VARCHAR(64) PRIMARY KEY, amount INT);
REPLACE INTO stock VALUES ('desk lamp', 41), ('office chair', 12), ('whiteboard', 7);
CREATE TABLE IF NOT EXISTS staff (login VARCHAR(64) PRIMARY KEY, password VARCHAR(64), note VARCHAR(128));
{% for pc in pcs %}
REPLACE INTO staff VALUES ('{{ pc.config.credentials.username }}', '{{ pc.config.credentials.password }}', 'same password as Windows');
{% endfor %}
SQL
unset MYSQL_PWD
""",
    ),
    "ssh-victim": _bash(
        "ssh-victim",
        "SSH server with a weak administrator login; stands in for a VPN appliance",
        _APT_PREAMBLE + r"""
{% set dcs = (topology.nodes | selectattr("type.value", "equalto", "domain_controller") | list) %}
apt-get install -y openssh-server sudo
U={{ node.config.credentials.username | bash_q }}
# Ubuntu's images already have a group "admin", and useradd refuses to make a second one.
if getent group "$U" >/dev/null; then GROUP="-g $U"; else GROUP=""; fi
id -u "$U" >/dev/null 2>&1 || useradd -m -s /bin/bash $GROUP "$U"
printf '%s:%s\n' "$U" {{ node.config.credentials.password | bash_q }} | chpasswd
usermod -aG sudo "$U"
# The first value wins in sshd, so this file has to sort before the ones of the image.
printf 'PasswordAuthentication yes\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/00-labforge.conf
systemctl enable ssh
systemctl restart ssh
{% for dc in dcs if "affiliate-accounts" in dc.config.roles %}
# How a real appliance checks its users against the domain: with a stored login of its own.
install -d -m 755 /opt/vpn
cat > /opt/vpn/ldap.conf <<'VPN'
# VPN appliance: user lookup in the company domain
server   = {{ dc.config.ip }}
domain   = labforge.local
bind_user = svc-vpn
bind_password = VpnBind!2024
VPN
{% endfor %}
""",
    ),
    "keycloak": _bash(
        "keycloak",
        "Keycloak as a service, with a staff portal that uses the accounts of the lab's domain",
        _APT_PREAMBLE + r"""
apt-get install -y openjdk-17-jre-headless curl
KC_VER="25.0.4"
cd /opt && curl -fsSLO "https://github.com/keycloak/keycloak/releases/download/${KC_VER}/keycloak-${KC_VER}.zip"
apt-get install -y unzip
[ -d "keycloak-${KC_VER}" ] || unzip -q "keycloak-${KC_VER}.zip"
ln -sfn "/opt/keycloak-${KC_VER}" /opt/keycloak
{% set dcs = (topology.nodes | selectattr("type.value", "equalto", "domain_controller") | list) %}
{% set dc = (dcs | first) if dcs and "help-desk-accounts" in dcs[0].config.roles else none %}
TRUST=""
{% if dc %}
DC_IP={{ dc.config.ip | bash_q }}
DC_FQDN={{ (dc.config.hostname | lower) | bash_q }}.labforge.local
grep -q "$DC_FQDN" /etc/hosts || echo "$DC_IP $DC_FQDN" >> /etc/hosts
# The domain controller restarts to become one and then makes its certificate. Password changes only
# work over an encrypted connection, so wait for that.
for _ in $(seq 1 120); do
  if timeout 10 openssl s_client -connect "$DC_FQDN:636" -servername "$DC_FQDN" </dev/null 2>/dev/null \
      | openssl x509 -outform PEM > /tmp/dc.pem 2>/dev/null && [ -s /tmp/dc.pem ]; then break; fi
  sleep 10
done
[ -s /tmp/dc.pem ] || { echo "ERROR: no encrypted LDAP on $DC_FQDN after 20 minutes"; exit 1; }
install -m 644 /tmp/dc.pem /opt/keycloak/conf/dc.pem
TRUST="--truststore-paths=/opt/keycloak/conf/dc.pem"
{% endif %}
KC_USER={{ node.config.credentials.username | bash_q }}
KC_PASS={{ node.config.credentials.password | bash_q }}
id -u keycloak >/dev/null 2>&1 || useradd -r -d /opt/keycloak -s /usr/sbin/nologin keycloak
chown -R keycloak: "/opt/keycloak-${KC_VER}"
printf 'KEYCLOAK_ADMIN=%s\nKEYCLOAK_ADMIN_PASSWORD="%s"\n' "$KC_USER" "$KC_PASS" > /etc/keycloak.env
chmod 600 /etc/keycloak.env
cat > /etc/systemd/system/keycloak.service <<UNIT
[Unit]
Description=Keycloak
After=network-online.target
Wants=network-online.target

[Service]
User=keycloak
EnvironmentFile=/etc/keycloak.env
ExecStart=/opt/keycloak/bin/kc.sh start-dev --spi-events-listener-jboss-logging-success-level=info $TRUST
SyslogIdentifier=keycloak
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable keycloak
systemctl restart keycloak
for _ in $(seq 1 60); do
  curl -sf -o /dev/null http://127.0.0.1:8080/realms/master && break
  sleep 5
done
curl -sf -o /dev/null http://127.0.0.1:8080/realms/master || { journalctl -u keycloak -n 40 --no-pager; exit 1; }

kc() { /opt/keycloak/bin/kcadm.sh "$@" --config /root/.kcadm.config; }
kc config credentials --server http://127.0.0.1:8080 --realm master --user "$KC_USER" --password "$KC_PASS"
if ! kc get realms/labforge >/dev/null 2>&1; then
  kc create realms -s realm=labforge -s enabled=true -s displayName='Staff portal'
  kc create clients -r labforge -s clientId=portal -s publicClient=true -s directAccessGrantsEnabled=true
{% if dc %}
  # The staff accounts come from the domain, and a new password set here is written back to it.
  kc create components -r labforge -s name=domain -s providerId=ldap \
    -s providerType=org.keycloak.storage.UserStorageProvider \
    -s 'config.vendor=["ad"]' -s 'config.editMode=["WRITABLE"]' -s 'config.enabled=["true"]' \
    -s 'config.importEnabled=["true"]' -s 'config.syncRegistrations=["false"]' -s 'config.priority=["0"]' \
    -s "config.connectionUrl=[\"ldaps://$DC_FQDN:636\"]" -s 'config.authType=["simple"]' \
    -s 'config.bindDn=["svc-keycloak@labforge.local"]' -s 'config.bindCredential=["KcBind!2025"]' \
    -s 'config.usersDn=["CN=Users,DC=labforge,DC=local"]' -s 'config.searchScope=["1"]' \
    -s 'config.usernameLDAPAttribute=["sAMAccountName"]' -s 'config.rdnLDAPAttribute=["cn"]' \
    -s 'config.uuidLDAPAttribute=["objectGUID"]' \
    -s 'config.userObjectClasses=["person, organizationalPerson, user"]' \
    -s 'config.customUserSearchFilter=["(department=Staff)"]'
{% endif %}
fi
{% if dc %}
# Proof that the portal really asks the domain.
for _ in $(seq 1 30); do
  curl -sf -o /dev/null http://127.0.0.1:8080/realms/labforge/protocol/openid-connect/token \
    -d grant_type=password -d client_id=portal -d username=liam.cho --data-urlencode 'password=Winter-Coat-41' && exit 0
  sleep 10
done
journalctl -u keycloak -n 40 --no-pager
echo "ERROR: a domain user cannot log in to the staff portal"
exit 1
{% endif %}
""",
    ),
    "vault": _bash(
        "vault",
        "HashiCorp Vault (single-node dev mode)",
        _APT_PREAMBLE + r"""
apt-get install -y gpg
wget -qO- https://apt.releases.hashicorp.com/gpg | gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com $(lsb_release -cs) main" > /etc/apt/sources.list.d/hashicorp.list
apt-get update -y && apt-get install -y vault
""",
    ),

    # ===================================================== ICS vendor labels
    # These are mostly *documentation* roles — actual vendor firmware can't
    # be auto-installed. The OpenPLC role above does the heavy lifting.
    "siemens-simatic": _bash(
        "siemens-simatic",
        "Marker — actual SIMATIC firmware can't be auto-provisioned (use OpenPLC).",
        '# siemens-simatic: see role "openplc" for an open-source S7 stand-in.\n',
    ),
    "schneider-modicon": _bash(
        "schneider-modicon",
        "Marker — use OpenPLC for the Modicon stand-in.",
        '# schneider-modicon: see role "openplc" for the simulator.\n',
    ),
    "rockwell-allenbradley": _bash(
        "rockwell-allenbradley",
        "Marker — use OpenPLC for a generic AB-style stand-in.",
        '# rockwell-allenbradley: see role "openplc" for the simulator.\n',
    ),

    # ============================================================== Markers
    "external": _bash("external", "Marker for external/internet node", "# external: nothing to install.\n"),
    # Camera brand tags (smart-factory). These exist so NVD search on the node (useRoleCves on the
    # frontend) matches real vendor advisories, same as the PLC vendor tags above; mediatx is the
    # role that actually runs a stream. There is no installable "camera firmware" package.
    "hikvision": _bash("hikvision", "Vendor tag for CVE lookup, not an installer", "# hikvision: vendor tag only, nothing to install here.\n"),
    "dahua": _bash("dahua", "Vendor tag for CVE lookup, not an installer", "# dahua: vendor tag only, nothing to install here.\n"),
    "domain-joined": _bash(
        "domain-joined",
        "Marker — domain join is done in the Windows provisioner.",
        '# domain-joined: only meaningful on Windows; see provision_windows.ps1.j2.\n',
    ),
    "AD-Domain-Services": _bash(
        "AD-Domain-Services",
        "Marker — handled by the Windows DC provisioner.",
        '# AD-Domain-Services: handled in the Windows provisioner for the DC node.\n',
    ),
    "DNS": _bash(
        "DNS",
        "Bind9 caching DNS resolver",
        _APT_PREAMBLE + "apt-get install -y bind9\nsystemctl enable --now named\n",
    ),
    # This role itself only ever installed wireless diagnostics (driver
    # stack, iw/wireless-tools, usbutils to confirm the device enumerated,
    # rfkill in case the guest boots soft-blocked) — never a dedicated
    # attack-tool install step. That was fine when this ran on top of a
    # bento/ubuntu base, where the attack toolchain (aircrack-ng, wifite,
    # hcxtools, hashcat, Reaver, Wireshark, Metasploit, ...) genuinely wasn't
    # present. KALI_ROLLING nodes now boot the real kalilinux/rolling box
    # (see generator.BOX_MAP), which ships all of that out of the box, so
    # this role's diagnostics-only installs remain correct as a backstop —
    # there's just nothing left for the user to separately install first.
    "wifi-pentest-env": _bash(
        "wifi-pentest-env",
        "Wireless diagnostics (iw, usbutils, rfkill) for a passed-through USB "
        "adapter — on a real kalilinux/rolling node, the attack toolchain is "
        "already part of the box image, not installed by this role.",
        _APT_PREAMBLE + (
            # One by one: the firmware package has another name on each system, and apt installs
            # nothing at all when one name is unknown.
            "for p in iw wireless-tools usbutils rfkill firmware-mediatek firmware-misc-nonfree linux-firmware; do\n"
            "  apt-get install -y \"$p\" >/dev/null 2>&1 || echo \"$p is not available here\"\n"
            "done\n"
            # The adapter was there before its firmware, so its driver has to start again.
            "if lsusb | grep -qi '0e8d:7610' && [ -z \"$(iw dev)\" ]; then\n"
            "  modprobe -r mt76x0u 2>/dev/null || true; modprobe mt76x0u || true\n"
            "  for i in $(seq 1 30); do [ -n \"$(iw dev)\" ] && break; sleep 1; done\n"
            "fi\n"
            "rfkill unblock all || true\n"
            "echo '--- USB devices visible to this VM ---'\n"
            "lsusb || true\n"
            "echo '--- Wireless interfaces visible to this VM ---'\n"
            "iw dev || echo 'No wireless interface detected yet — check the "
            "USB passthrough filter matches your adapter (see README).'\n"
        ),
    ),
    # Driver for the AltoBeam ATBM6012B-X USB dongle (007a:888b) so the hostapd
    # role below has a real nl80211 radio. Only works when the hypervisor can
    # hand the dongle to the guest (VMware yes, VirtualBox no — see
    # docs/labs/wifi/altobeam). The Vagrantfile upgrades the kernel and reboots
    # before this runs (headers for the box's stale kernel are gone from the
    # archive), so `uname -r` here already has matching headers. Key build
    # facts: CONFIG_ATBM_BLE + CONFIG_ATBM_BLE_WIFI_PLATFORM select the
    # WiFi+BLE combo firmware this chip needs, and wifi_bt_comb=1 enables it
    # at load time; without both the chip never finishes its startup
    # handshake.
    "atbm-wifi-driver": _bash(
        "atbm-wifi-driver",
        "AltoBeam ATBM6012B-X (007a:888b) nl80211 driver, built for kernel 6.1",
        _APT_PREAMBLE + (
            "apt-get install -y -qq usbutils iw build-essential git bc kmod "
            "\"linux-headers-$(uname -r)\"\n"
            "if ! lsusb 2>/dev/null | grep -qi '007a:888b'; then\n"
            "  echo '[atbm-wifi-driver] no AltoBeam 007a:888b adapter visible to this VM — "
            "pass it through (VMware) and run: vagrant provision ' \n"
            "else\n"
            "  KVER=$(uname -r)\n"
            + ATBM_BUILD +
            # The driver opens its firmware by absolute path, and request_firmware
            # prepends /lib/firmware — hence the nested copy.
            "  mkdir -p /lib/firmware/lib/firmware\n"
            "  cp \"$SRC/firmware/firmware_usb_wifi_bt_comb.bin\" /lib/firmware/atbm6012bx_fw.bin\n"
            "  cp \"$SRC/firmware/firmware_usb_wifi_bt_comb.bin\" /lib/firmware/lib/firmware/atbm6012bx_fw.bin\n"
            "  echo 'options atbm6012bx wifi_bt_comb=1' > /etc/modprobe.d/atbm.conf\n"
            "  echo atbm6012bx > /etc/modules-load.d/atbm.conf\n"
            "  modprobe cfg80211 || true\n"
            "  lsmod | grep -q '^atbm6012bx' || modprobe atbm6012bx\n"
            "  for i in $(seq 1 40); do\n"
            "    [ -n \"$(ls /sys/class/net | grep -E '^wlan')\" ] && break\n"
            "    sleep 1\n"
            "  done\n"
            "  iw dev || echo '[atbm-wifi-driver] driver loaded but no wireless interface appeared — "
            "check dmesg | grep atbm_log'\n"
            # After later reboots hostapd can start before the dongle has
            # enumerated and the firmware has loaded; wait for wlan0 and re-add
            # the AP address the hostapd-second role assigns. This driver now
            # only runs on ap-second (ap-target moved to the Realtek adapter),
            # hence the 10.60.60.1 address matching hostapd-second's subnet,
            # not ap-target's old 10.50.50.1.
            "  mkdir -p /etc/systemd/system/hostapd.service.d\n"
            "  cat > /etc/systemd/system/hostapd.service.d/labforge-atbm.conf <<'EOF'\n"
            "[Service]\n"
            "ExecStartPre=/bin/sh -c 'for i in $(seq 1 60); do [ -e /sys/class/net/wlan0 ] && exit 0; sleep 1; done; exit 0'\n"
            "ExecStartPost=-/bin/sh -c 'ip addr add 10.60.60.1/24 dev wlan0'\n"
            "Restart=on-failure\n"
            "RestartSec=5\n"
            "EOF\n"
            # Scenario switching restarts hostapd back to back; systemd's default
            # 5-starts-in-10s limit would then refuse the sixth ("start-limit-hit").
            "  printf '[Unit]\\nStartLimitIntervalSec=0\\n' > "
            "/etc/systemd/system/hostapd.service.d/labforge-ratelimit.conf\n"
            "  systemctl daemon-reload || true\n"
            "fi\n"
        ),
    ),
    # Driver for the Realtek RTL8188FU USB dongle (0bda:f179) — this lab's
    # primary AP radio, replacing the AltoBeam here (AltoBeam now lives on
    # ap-second for two-BSSID scenarios). Mainline rtl8xxxu only gained AP
    # mode for this chip in kernel 6.5, hardware crypto + AP/STA concurrency
    # in 6.9, and MFP (required for WPA3-SAE/OWE) in 6.10 — all newer than
    # Debian 12's own archive, which is why this node's needs_backports_kernel
    # flag (Vagrantfile.j2) pulls 6.12 from bookworm-backports and reboots
    # before this role runs. Debian's firmware-realtek package (20230210-5 at
    # last check) predates this chip's upstream support and doesn't ship
    # rtl8188fufw.bin, so that one firmware file is fetched separately from
    # the community driver repo the mainline port was itself based on
    # (kelebek333/rtl8188fu) — only the firmware blob, not its kernel module;
    # the actual driver stays the in-tree, better-maintained rtl8xxxu.
    "rtl8188fu-wifi-driver": _bash(
        "rtl8188fu-wifi-driver",
        "Realtek RTL8188FU (0bda:f179) AP-mode driver via mainline rtl8xxxu (needs kernel 6.10+)",
        _APT_PREAMBLE + (
            "apt-get install -y -qq usbutils iw python3\n"
            "cat > /usr/local/sbin/labforge-rtl-up <<'EOF'\n"
            + _RTL_UP +
            "EOF\n"
            "chmod 755 /usr/local/sbin/labforge-rtl-up\n"
            # After the reboot VMware can take a moment to hand the adapter over.
            "for i in $(seq 1 30); do lsusb 2>/dev/null | grep -qi '0bda:f179' && break; sleep 1; done\n"
            "if ! lsusb 2>/dev/null | grep -qi '0bda:f179'; then\n"
            "  echo '[rtl8188fu-wifi-driver] no Realtek RTL8188FU (0bda:f179) adapter visible to "
            "this VM — pass it through (VMware) and run: vagrant provision '\n"
            "else\n"
            "  if [ ! -f /lib/firmware/rtlwifi/rtl8188fufw.bin ]; then\n"
            "    echo '[rtl8188fu-wifi-driver] fetching rtl8188fufw.bin (missing from the "
            "firmware-realtek package on this box)'\n"
            "    rm -rf /tmp/rtl8188fu-fw\n"
            "    for i in 1 2 3 4 5 6; do git clone -q --depth 1 https://github.com/kelebek333/rtl8188fu.git "
            "/tmp/rtl8188fu-fw && break; sleep 20; done\n"
            "    install -D -m644 /tmp/rtl8188fu-fw/firmware/rtl8188fufw.bin "
            "/lib/firmware/rtlwifi/rtl8188fufw.bin\n"
            "  fi\n"
            "  /usr/local/sbin/labforge-rtl-up || echo '[rtl8188fu-wifi-driver] the adapter did not "
            "start — check dmesg | grep rtl8xxxu'\n"
            "  iw dev || true\n"
            # Same rationale as atbm-wifi-driver's matching drop-in: hostapd can
            # start before the dongle has enumerated after a reboot/resume. It can also
            # be stuck, so hostapd starts it with labforge-rtl-up, which waits and switches it off if needed.
            "  mkdir -p /etc/systemd/system/hostapd.service.d\n"
            "  cat > /etc/systemd/system/hostapd.service.d/labforge-rtl.conf <<'EOF'\n"
            "[Service]\n"
            "ExecStartPre=-/usr/local/sbin/labforge-rtl-up\n"
            "ExecStartPost=-/bin/sh -c 'ip addr add 10.50.50.1/24 dev wlan0'\n"
            "Restart=on-failure\n"
            "RestartSec=5\n"
            "EOF\n"
            "  printf '[Unit]\\nStartLimitIntervalSec=0\\n' > "
            "/etc/systemd/system/hostapd.service.d/labforge-ratelimit.conf\n"
            "  systemctl daemon-reload || true\n"
            "fi\n"
        ),
    ),
    # Turns a passed-through USB wireless adapter into a real access point.
    # Ships a safe default (open SSID, 2.4GHz) so the node boots to something
    # working; the point of this role is that you then edit
    # /etc/hostapd/hostapd.conf yourself to switch between WEP/WPA2/WPA3/WPS
    # for each demo segment and `systemctl restart hostapd`. Logs
    # association/deauth/EAPOL activity to syslog so a wazuh/elastic agent
    # on this same node can ship it upstream — that's the whole point of
    # pairing this role with a SIEM role in the same lab.
    "hostapd": _bash(
        "hostapd",
        "hostapd + dnsmasq turning a passed-through USB adapter into a real AP",
        _APT_PREAMBLE + (
            # usbutils (for lsusb) is NOT in bento/debian-12's base image —
            # verified on a real box. Without it, the Realtek detection
            # below (`lsusb | grep ...`) silently finds nothing (command not
            # found on stderr, grep never matches) and skips straight past
            # the DKMS rebuild this exact chipset needs, with no indication
            # anything was skipped — the user just lands on "no wireless
            # interface found" with none of the guidance that branch exists
            # to give. iw/wireless-tools/rfkill were already being
            # installed; usbutils was the missing one.
            "apt-get install -y hostapd dnsmasq iw wireless-tools rfkill usbutils\n"
            "rfkill unblock all || true\n"
            "systemctl unmask hostapd || true\n"
            "systemctl stop dnsmasq || true\n"
            # Known-bad driver workaround: cheap USB dongles using the Realtek
            # RTL8188EU chipset (USB ID 0bda:0179) ship with Debian's bundled
            # "r8188eu" module, which only exposes legacy Wireless Extensions
            # — modern hostapd requires nl80211, so this chip silently can't
            # run an AP under the stock driver. Swap in the actively
            # maintained aircrack-ng community fork, which supports AP mode
            # over nl80211. Building it needs a kernel/headers upgrade (the
            # box's shipped kernel is usually older than what's in the current
            # apt archive, which only keeps headers for recent point
            # releases), so this builds the module for whichever kernel ends
            # up installed rather than rebooting mid-provision — an
            # uncoordinated reboot here would drop vagrant's SSH session and
            # read as a failed build even though the fix worked. Idempotent:
            # skips straight through once the driver is already built for the
            # currently-installed kernel.\n"
            "if lsusb 2>/dev/null | grep -qi '0bda:0179'; then\n"
            "  apt-get install -y -qq linux-image-amd64 linux-headers-amd64 "
            "build-essential dkms git bc >/dev/null 2>&1 || true\n"
            "  TARGET_KERNEL=$(ls /lib/modules 2>/dev/null | sort -V | tail -1)\n"
            "  if [ -n \"$TARGET_KERNEL\" ] && [ -d \"/lib/modules/$TARGET_KERNEL/build\" ]; then\n"
            "    if ! dkms status 2>/dev/null | grep -q \"8188eu/5.3.9, $TARGET_KERNEL,.*installed\"; then\n"
            "      echo \"[hostapd role] Realtek RTL8188EU (0bda:0179) detected — "
            "the stock driver only supports legacy Wireless Extensions, which "
            "hostapd can't use. Building the aircrack-ng nl80211 driver for "
            "kernel $TARGET_KERNEL...\"\n"
            "      echo 'blacklist r8188eu' > /etc/modprobe.d/blacklist-r8188eu.conf\n"
            "      [ -d /usr/src/rtl8188eus ] || git clone -q "
            "https://github.com/aircrack-ng/rtl8188eus.git /usr/src/rtl8188eus\n"
            # dkms-install.sh registers the module (dkms add) then builds for
            # whatever `uname -r` is RIGHT NOW — not $TARGET_KERNEL. Verified
            # on real hardware: right after installing a new kernel package,
            # the box is still running the OLD one until a reboot, so that
            # implicit build fails ("kernel headers ... cannot be found")
            # for the running kernel, which never got its own headers
            # installed (only the new target kernel's did). The explicit
            # `dkms install -k $TARGET_KERNEL` below is what actually builds
            # against the headers this script just installed; it's the one
            # that matters, and runs regardless of whether the implicit one
            # above failed.\n"
            "      (cd /usr/src/rtl8188eus && bash dkms-install.sh) || true\n"
            "      dkms install -m 8188eu -v 5.3.9 -k \"$TARGET_KERNEL\" --force "
            "2>/dev/null || true\n"
            "    fi\n"
            "    if dkms status 2>/dev/null | grep -q \"8188eu/5.3.9, $TARGET_KERNEL,.*installed\"; then\n"
            "      if [ \"$(uname -r)\" != \"$TARGET_KERNEL\" ]; then\n"
            "        echo \"[hostapd role] Driver ready for kernel $TARGET_KERNEL "
            "(this VM is still running $(uname -r)). Reboot this VM once — "
            "vagrant reload <hostname>, or Halt then Start from the dashboard "
            "— then run: vagrant provision <hostname>. hostapd will then use "
            "the adapter correctly.\"\n"
            "      else\n"
            "        modprobe 8188eu 2>/dev/null || true\n"
            "      fi\n"
            "    else\n"
            "      echo '[hostapd role] Driver build for the Realtek adapter "
            "did not finish — check /var/lib/dkms/8188eu/5.3.9/build/make.log "
            "on this VM. Continuing with whatever driver is already loaded.'\n"
            "    fi\n"
            "  fi\n"
            "fi\n"
            # `iw dev` itself can fail outright, not just succeed with an
            # empty list — nl80211 can be genuinely unavailable (no
            # wireless kernel support at all, as in a plain container,
            # which is exactly how this line's own test caught it). Under
            # this script's `set -e -o pipefail`, an unguarded failure here
            # would abort the whole role before ever reaching the graceful
            # "no interface" message below — `|| true` is what makes that
            # message actually reachable instead of a silent abort.
            # The `$2 !~ /^mon\./` exclusion matters on a re-provision where
            # hostapd is already running: hostapd itself creates a
            # `mon.<iface>` companion monitor interface for TX-status
            # handling on nl80211 drivers, and that interface can sort
            # before the real one in `iw dev`'s output. Without the filter,
            # this picks `mon.wlan0` instead of `wlan0`, writes
            # `interface=mon.wlan0` into hostapd.conf, and hostapd fails to
            # start with "Driver does not support authentication/association
            # or connect commands" — reproduced live on ap-second's second
            # provisioning pass.\n"
            + _WIFI_IFACE +
            "if [ -z \"$IFACE\" ]; then\n"
            "  echo 'No wireless interface found yet — pass the USB adapter through "
            "(see README) then re-run: systemctl restart hostapd dnsmasq' \n"
            # The settings are written all the same, so the access point starts once the adapter is there.
            "  IFACE=wlan0\n"
            "fi\n"
            "mkdir -p /etc/udev/rules.d /etc/systemd/system\n"
            # Only one interface may use the adapter's address. A second one (made by an older version for
            # the OWE-transition scenario) kept a Realtek adapter from ever starting its access point:
            # "Could not set interface wlan0 flags (UP): Name not unique on network". That scenario now
            # makes its own second interface when it is chosen (build_runner.apply_wifi_scenario).
            "iw dev \"${IFACE}1\" del 2>/dev/null || true\n"
            "cat > /etc/hostapd/hostapd.conf <<EOF\n"
            "interface=$IFACE\n"
            "driver=nl80211\n"
            "ssid=LabForge-Demo-AP\n"
            "hw_mode=g\n"
            "channel=6\n"
            "wpa=2\n"
            "wpa_passphrase=LabForgeDemo123\n"
            "wpa_key_mgmt=WPA-PSK\n"
            "rsn_pairwise=CCMP\n"
            "logger_syslog=-1\n"
            "logger_syslog_level=2\n"
            "EOF\n"
            "sed -i 's|#DAEMON_CONF.*|DAEMON_CONF=\"/etc/hostapd/hostapd.conf\"|' "
            "/etc/default/hostapd || true\n"
            "cat > /etc/dnsmasq.conf <<EOF\n"
            "interface=$IFACE\n"
            "dhcp-range=10.50.50.10,10.50.50.100,12h\n"
            "EOF\n"
            "ip addr add 10.50.50.1/24 dev \"$IFACE\" 2>/dev/null || true\n"
            + _AP_ADAPTER_CAME_BACK +
            "systemctl enable --now hostapd || echo '[!] hostapd failed to start — "
            "check journalctl -u hostapd, a common cause is the adapter not "
            "supporting AP mode (iw list | grep -A5 \"Supported interface modes\")'\n"
            "systemctl enable --now dnsmasq || true\n"
            # Rolling capture so a demo segment's traffic (deauth, EAPOL,
            # association) can be downloaded and reviewed afterward, not just
            # watched scroll by in the log. One continuous capture file is
            # simpler and more honest than per-segment files that need
            # the presenter to remember to restart them between segments.
            "apt-get install -y -qq tcpdump >/dev/null 2>&1 || true\n"
            "mkdir -p /var/log/labforge\n"
            "cat > /etc/systemd/system/labforge-wifi-capture.service <<EOF\n"
            "[Unit]\n"
            "Description=LabForge rolling capture of the hostapd interface\n"
            "After=hostapd.service\n"
            # tcpdump ends while the interface is down (a slow start, a change of scenario). Without
            # these two, five quick tries are used up in a second and the capture never comes back.
            "StartLimitIntervalSec=0\n"
            "[Service]\n"
            "RestartSec=3\n"
            "ExecStart=/usr/bin/tcpdump -i $IFACE -w /var/log/labforge/capture.pcap "
            "-U -Z root\n"
            "Restart=on-failure\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
            "EOF\n"
            "systemctl daemon-reload || true\n"
            "systemctl enable --now labforge-wifi-capture || true\n"
        ),
    ),
    # Same as the hostapd role above, verbatim except for the SSID and
    # wireless-side subnet — exists so ap-second (the AltoBeam, freed up once
    # the Realtek took over ap-target's AP role) comes up broadcasting
    # something visibly distinct from ap-target by default, rather than two
    # physically separate VMs both claiming "LabForge-Demo-AP" on first boot.
    # A real evil-twin segment would deliberately reconfigure this node's
    # hostapd.conf to match ap-target's SSID — that's a manual/narrated step,
    # not something this role or the scenario-switch API does automatically
    # (see the plan: ap-second is intentionally not wired into
    # apply_wifi_scenario's state machine).
    "hostapd-second": _bash(
        "hostapd-second",
        "hostapd + dnsmasq for a second, independent AP (distinct default SSID/subnet)",
        _APT_PREAMBLE + (
            "apt-get install -y hostapd dnsmasq iw wireless-tools rfkill usbutils wpasupplicant\n"
            "rfkill unblock all || true\n"
            "systemctl unmask hostapd || true\n"
            "systemctl stop dnsmasq || true\n"
            + _WIFI_IFACE +
            "if [ -z \"$IFACE\" ]; then\n"
            "  echo 'No wireless interface found yet — pass the USB adapter through "
            "(see README) then re-run: systemctl restart hostapd dnsmasq' \n"
            # The settings are written all the same, so the access point starts once the adapter is there.
            "  IFACE=wlan0\n"
            "fi\n"
            "mkdir -p /etc/udev/rules.d /etc/systemd/system\n"
            "cat > /etc/hostapd/hostapd.conf <<EOF\n"
            "interface=$IFACE\n"
            "driver=nl80211\n"
            "ssid=LabForge-Second-AP\n"
            "hw_mode=g\n"
            "channel=11\n"
            "wpa=2\n"
            "wpa_passphrase=LabForgeDemo123\n"
            "wpa_key_mgmt=WPA-PSK\n"
            "rsn_pairwise=CCMP\n"
            "logger_syslog=-1\n"
            "logger_syslog_level=2\n"
            "EOF\n"
            "sed -i 's|#DAEMON_CONF.*|DAEMON_CONF=\"/etc/hostapd/hostapd.conf\"|' "
            "/etc/default/hostapd || true\n"
            "cat > /etc/dnsmasq.conf <<EOF\n"
            "interface=$IFACE\n"
            "dhcp-range=10.60.60.10,10.60.60.100,12h\n"
            "EOF\n"
            "ip addr add 10.60.60.1/24 dev \"$IFACE\" 2>/dev/null || true\n"
            + _AP_ADAPTER_CAME_BACK +
            "systemctl enable --now hostapd || echo '[!] hostapd failed to start — "
            "check journalctl -u hostapd, a common cause is the adapter not "
            "supporting AP mode (iw list | grep -A5 \"Supported interface modes\")'\n"
            "systemctl enable --now dnsmasq || true\n"
            "apt-get install -y -qq tcpdump >/dev/null 2>&1 || true\n"
            "mkdir -p /var/log/labforge\n"
            "cat > /etc/systemd/system/labforge-wifi-capture.service <<EOF\n"
            "[Unit]\n"
            "Description=LabForge rolling capture of the hostapd interface\n"
            "After=hostapd.service\n"
            # tcpdump ends while the interface is down (a slow start, a change of scenario). Without
            # these two, five quick tries are used up in a second and the capture never comes back.
            "StartLimitIntervalSec=0\n"
            "[Service]\n"
            "RestartSec=3\n"
            "ExecStart=/usr/bin/tcpdump -i $IFACE -w /var/log/labforge/capture.pcap "
            "-U -Z root\n"
            "Restart=on-failure\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
            "EOF\n"
            "systemctl daemon-reload || true\n"
            "systemctl enable --now labforge-wifi-capture || true\n"
        ),
    ),
    # A second wireless adapter passed through to its own VM, configured as a
    # plain station that associates to the hostapd role's default AP
    # (LabForge-Demo-AP / LabForgeDemo123). Exists so a deauth/handshake-
    # capture demo always has a real client to bite, without needing an
    # audience member to connect their phone first. Needs its own USB
    # adapter — if none is attached it says so and stops, same pattern as
    # every other USB-passthrough role here, rather than silently doing
    # nothing.
    "wifi-client": _bash(
        "wifi-client",
        "wpa_supplicant station that auto-associates to the hostapd role's demo AP",
        _APT_PREAMBLE + (
            "apt-get install -y wpasupplicant iw wireless-tools rfkill isc-dhcp-client\n"
            "rfkill unblock all || true\n"
            # See the hostapd role's matching comment: `iw dev` can fail
            # outright (nl80211 unavailable), and without `|| true` that
            # would abort this role under `set -e -o pipefail` before the
            # graceful message below ever runs.\n"
            + _WIFI_IFACE +
            "if [ -z \"$IFACE\" ]; then\n"
            "  echo 'No wireless interface found yet — pass a second USB adapter "
            "through to this node (see README) then re-run: "
            "wpa_supplicant -B -i <iface> -c /etc/wpa_supplicant/labforge-client.conf "
            "&& dhclient <iface>'\n"
            "  exit 0\n"
            "fi\n"
            "cat > /etc/wpa_supplicant/labforge-client.conf <<EOF\n"
            "ctrl_interface=/var/run/wpa_supplicant\n"
            "network={\n"
            "  ssid=\"LabForge-Demo-AP\"\n"
            "  psk=\"LabForgeDemo123\"\n"
            "}\n"
            "EOF\n"
            "cat > /etc/systemd/system/labforge-wifi-client.service <<EOF\n"
            "[Unit]\n"
            "Description=LabForge auto-associating wifi station\n"
            "After=network.target\n"
            "[Service]\n"
            "ExecStart=/sbin/wpa_supplicant -i $IFACE -c "
            "/etc/wpa_supplicant/labforge-client.conf\n"
            "ExecStartPost=/sbin/dhclient $IFACE\n"
            "Restart=on-failure\n"
            "RestartSec=5\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
            "EOF\n"
            "systemctl daemon-reload || true\n"
            "systemctl enable --now labforge-wifi-client || echo '[!] wpa_supplicant "
            "failed to start — check journalctl -u labforge-wifi-client'\n"
        ),
    ),
    # FreeRADIUS AAA backend for WPA2/WPA3-Enterprise (802.1x). Pairs with the
    # hostapd role's "wpa2-enterprise" / "wpa3-enterprise" scenarios (see
    # build_runner.WIFI_SCENARIOS), which look this node up by role name to
    # fill in auth_server_addr automatically — no manual IP wiring needed.
    # One shared NAS secret for every AP in the lab (LabForgeRadius123) and
    # one test identity (labforge / LabForgeDemo123) for PEAP/MSCHAPv2 and
    # EAP-MD5 demos, same "safe default so the node boots to something
    # working" pattern as the hostapd role's default PSK.
    "freeradius": _bash(
        "freeradius",
        "FreeRADIUS AAA server for WPA2/WPA3-Enterprise (802.1x) against the hostapd role",
        _APT_PREAMBLE + (
            "apt-get install -y freeradius freeradius-utils\n"
            "systemctl stop freeradius || true\n"
            "USERS=/etc/freeradius/3.0/users\n"
            "if [ -f \"$USERS\" ] && ! grep -q '^labforge ' \"$USERS\"; then\n"
            "  printf '%s\\n' 'labforge Cleartext-Password := \"LabForgeDemo123\"' >> \"$USERS\"\n"
            "fi\n"
            "CLIENTS=/etc/freeradius/3.0/clients.conf\n"
            "if [ -f \"$CLIENTS\" ] && ! grep -q 'labforge-aps' \"$CLIENTS\"; then\n"
            "  printf '%s\\n' '' 'client labforge-aps {' '  ipaddr = 0.0.0.0/0' "
            "'  secret = LabForgeRadius123' '}' >> \"$CLIENTS\"\n"
            "fi\n"
            # Debian's packaged eap.conf already enables md5, mschapv2, peap,
            # ttls, and tls out of the box — that alone covers EAP Downgrade,
            # PEAP Relay, and EAP-MD5 cracking against the 'labforge' identity
            # above with no further config. BUT it wires tls-common to the
            # system's snakeoil cert and the SYSTEM CA bundle
            # (ca-certificates.crt) — verified against a real install: the
            # package's own postinst does NOT run `certs/bootstrap`, so
            # /etc/freeradius/3.0/certs/*.pem never exist unless something
            # generates them, and even once they do, the default ca_file
            # would still validate client certs against the system trust
            # store, not a CA this lab controls. EAP-TLS needs a client to
            # present a cert THIS server will actually accept, so: generate
            # our own CA/server/client cert set (idempotent — skip if already
            # bootstrapped, so a re-provision mid-webinar doesn't invalidate
            # a cert the presenter already copied out), then repoint
            # tls-common's ca_file/certificate_file/private_key_file at them.
            # Both steps must happen BEFORE the service starts below, or
            # it comes up still trusting the old chain.\n"
            "CERTDIR=/etc/freeradius/3.0/certs\n"
            "if [ ! -f \"$CERTDIR/ca.pem\" ]; then\n"
            "  ( cd \"$CERTDIR\" && sh ./bootstrap ) || echo '[freeradius role] cert "
            "bootstrap failed — see the output above; EAP-TLS will not work until it "
            "succeeds'\n"
            "fi\n"
            # radiusd drops privileges to the unprivileged 'freerad' user at
            # runtime (Debian's default.conf: user = freerad). bootstrap
            # writes root:root 640 — fine for the stock snakeoil cert/key
            # (root:ssl-cert, with freerad in the ssl-cert group) but NOT
            # for these files once eap.conf below points at them instead —
            # verified on a real install: without this, radiusd fails to
            # start with 'Failed reading certificate file ... Permission
            # denied', config check and all. World-readable is fine for a
            # lab's throwaway CA, not something to carry into production.\n"
            "chmod 644 \"$CERTDIR\"/ca.pem \"$CERTDIR\"/server.pem \"$CERTDIR\"/client.pem "
            "2>/dev/null || true\n"
            # Matches the key/value with optional quotes and any amount of
            # whitespace, since Debian's shipped file uses unquoted paths
            # (verified on a real install — quoted patterns silently never
            # matched here, which is exactly the kind of bug that looks
            # fine in a code review and does nothing at runtime) while
            # other freeradius config files in this same package DO quote
            # their values. Idempotent by construction: once a line no
            # longer matches the snakeoil/system-bundle path, sed leaves it
            # alone on every later run.\n"
            "EAPCONF=/etc/freeradius/3.0/mods-available/eap\n"
            "if [ -f \"$EAPCONF\" ]; then\n"
            "  sed -i -E \\\n"
            "    -e \"s#private_key_file[[:space:]]*=[[:space:]]*.?/etc/ssl/private/"
            "ssl-cert-snakeoil.key.?#private_key_file = $CERTDIR/server.pem#\" \\\n"
            "    -e \"s#certificate_file[[:space:]]*=[[:space:]]*.?/etc/ssl/certs/"
            "ssl-cert-snakeoil.pem.?#certificate_file = $CERTDIR/server.pem#\" \\\n"
            "    -e \"s#ca_file[[:space:]]*=[[:space:]]*.?/etc/ssl/certs/"
            "ca-certificates.crt.?#ca_file = $CERTDIR/ca.pem#\" \\\n"
            "    \"$EAPCONF\"\n"
            "  if grep -q \"ca_file = $CERTDIR/ca.pem\" \"$EAPCONF\"; then\n"
            "    echo '[freeradius role] eap.conf now trusts this labs own CA for "
            "EAP-TLS instead of the system trust store'\n"
            "  else\n"
            "    echo '[freeradius role] could not repoint eap.conf to this labs CA "
            "— the ca_file line did not match what this role expected. EAP-TLS will "
            "validate against the system trust store instead, check "
            "'\"$EAPCONF\"' by hand'\n"
            "  fi\n"
            "fi\n"
            # Debian's packaged radiusd.conf ships `auth = no`, so by default
            # nothing ever logs "Login OK: [user] (from client ...)" anywhere
            # — not the journal, not radius.log — even though authentication
            # is genuinely succeeding. Verified on a real install: the walkthrough's
            # "tail the RADIUS log and watch it happen live" moment is silent
            # without this flipped on.\n"
            "RADIUSDCONF=/etc/freeradius/3.0/radiusd.conf\n"
            "sed -i -E 's/^(\\s*auth\\s*=\\s*)no/\\1yes/' \"$RADIUSDCONF\" 2>/dev/null || true\n"
            "systemctl enable --now freeradius || echo '[!] freeradius failed to "
            "start — check journalctl -u freeradius'\n"
            # Copy the client identity out of the root-only certs dir so the
            # webinar presenter can actually fetch it (scp/vagrant-upload to
            # kali-wifi) for the 'Attacking EAP-TLS Authentication' segment,
            # without hunting through /etc/freeradius on stage.\n"
            "EXPORT=/opt/labforge/freeradius-client-certs\n"
            "if [ -f \"$CERTDIR/client.pem\" ]; then\n"
            "  mkdir -p \"$EXPORT\"\n"
            "  cp -f \"$CERTDIR\"/ca.pem \"$CERTDIR\"/client.pem \"$CERTDIR\"/client.key "
            "\"$EXPORT\"/ 2>/dev/null || true\n"
            "  chmod 644 \"$EXPORT\"/* 2>/dev/null || true\n"
            "  echo \"[freeradius role] EAP-TLS CA + client cert (passphrase: whatever) "
            "exported to $EXPORT\"\n"
            "else\n"
            "  echo '[freeradius role] cert bootstrap did not produce client.pem — "
            "EAP-TLS export skipped, see the bootstrap output above'\n"
            "fi\n"
        ),
    ),
    # Intentionally vulnerable captive-portal webapp — the attack target for
    # the "Bypassing Wi-Fi Captive Portals" segment. Pairs on the SAME node
    # as the hostapd role: that role's $IFACE is reused here for the NAT
    # redirect, so an unauthenticated client associated to the AP gets
    # bounced to this portal on any plain-HTTP request, like a real walled
    # garden. The app itself is deliberately broken (string-built SQL, an
    # unescaped reflected-XSS field, a path-traversal file upload, and a
    # Host-header-only admin gate) — never deploy this outside a lab.
    "captive-portal": _bash(
        "captive-portal",
        "Intentionally vulnerable captive-portal webapp (XSS/SQLi/upload/host-header) "
        "+ NAT redirect off the hostapd role's interface",
        _APT_PREAMBLE + (
            "apt-get install -y python3-flask iptables\n"
            "mkdir -p /opt/labforge/captive-portal/static/uploads\n"
            "cat > /opt/labforge/captive-portal/app.py <<'PYEOF'\n"
            "# LabForge captive portal — deliberately vulnerable, lab use only.\n"
            "import os\n"
            "import sqlite3\n"
            "\n"
            "from flask import Flask, request\n"
            "\n"
            "app = Flask(__name__)\n"
            "BASE = os.path.dirname(os.path.abspath(__file__))\n"
            "DB = os.path.join(BASE, 'portal.db')\n"
            "AUTH_FILE = os.path.join(BASE, 'authorized.txt')\n"
            "UPLOAD_DIR = os.path.join(BASE, 'static', 'uploads')\n"
            "\n"
            "def _db():\n"
            "    con = sqlite3.connect(DB)\n"
            "    con.execute('CREATE TABLE IF NOT EXISTS users (mac TEXT, name TEXT)')\n"
            "    return con\n"
            "\n"
            "def _is_authorized(mac):\n"
            "    if not os.path.exists(AUTH_FILE):\n"
            "        return False\n"
            "    with open(AUTH_FILE) as f:\n"
            "        return mac in [line.strip() for line in f]\n"
            "\n"
            "LEASES = '/var/lib/misc/dnsmasq.leases'\n"
            "\n"
            "def _client_mac(ip):\n"
            "    # Real captive portals never ask the guest to type in their own\n"
            "    # MAC address - the gateway already knows it from its own DHCP\n"
            "    # lease table (dnsmasq here, same as CoovaChilli/pfSense captive\n"
            "    # portals in the wild). dnsmasq.leases lines look like:\n"
            "    #   <expiry-epoch> <mac> <ip> <hostname> <client-id>\n"
            "    # This is display-only, pre-filling a hidden field - /login below\n"
            "    # still trusts whatever MAC the submitted form actually carries,\n"
            "    # so forging it (curl, Burp, a modified form) is still the bypass.\n"
            "    try:\n"
            "        with open(LEASES) as f:\n"
            "            for line in f:\n"
            "                parts = line.split()\n"
            "                if len(parts) >= 3 and parts[2] == ip:\n"
            "                    return parts[1]\n"
            "    except OSError:\n"
            "        pass\n"
            "    return ''\n"
            "\n"
            "@app.route('/')\n"
            "def index():\n"
            "    # Reflected XSS: 'name' is echoed back with no escaping. Wrapping it\n"
            "    # in a styled div changes nothing about the vuln — it is still raw\n"
            "    # string concatenation with no output encoding.\n"
            "    name = request.args.get('name', '')\n"
            "    greeting = ('<div class=\"greeting\">Welcome back, ' + name + '!</div>') if name else ''\n"
            "    mac = _client_mac(request.remote_addr)\n"
            "    return (\n"
            "        '<!doctype html><html><head><meta charset=\"utf-8\">'\n"
            "        '<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">'\n"
            "        '<title>Lounge WiFi</title><style>'\n"
            "        'body{margin:0;font-family:-apple-system,Segoe UI,Roboto,sans-serif;'\n"
            "        'background:linear-gradient(135deg,#0f2027,#203a43,#2c5364);min-height:100vh;'\n"
            "        'display:flex;align-items:center;justify-content:center}'\n"
            "        '.card{background:#fff;border-radius:16px;box-shadow:0 20px 60px rgba(0,0,0,.35);'\n"
            "        'max-width:380px;width:92%;padding:32px 28px;text-align:center;'\n"
            "        'font-family:inherit}'\n"
            "        '.badge{width:52px;height:52px;border-radius:50%;background:#2c5364;color:#fff;'\n"
            "        'display:flex;align-items:center;justify-content:center;margin:0 auto 10px;'\n"
            "        'font-size:12px;font-weight:700;letter-spacing:.5px}'\n"
            "        'h1{font-size:20px;margin:4px 0 2px;color:#1a1a1a}'\n"
            "        '.sub{color:#667;font-size:13px;margin-bottom:22px}'\n"
            "        '.greeting{background:#eef6ff;color:#1a5fb4;border-radius:8px;padding:8px 12px;'\n"
            "        'font-size:13px;margin-bottom:16px}'\n"
            "        'label{display:block;text-align:left;font-size:12px;color:#556;margin:14px 0 4px;'\n"
            "        'font-weight:600}'\n"
            "        'input[type=text]{width:100%;padding:10px 12px;border:1px solid #dde;'\n"
            "        'border-radius:8px;font-size:14px;box-sizing:border-box}'\n"
            "        '.terms{display:flex;align-items:flex-start;gap:8px;margin:18px 0;font-size:12px;'\n"
            "        'color:#667;text-align:left}'\n"
            "        'button{width:100%;background:#2c5364;color:#fff;border:none;padding:12px;'\n"
            "        'border-radius:8px;font-size:15px;font-weight:600;cursor:pointer;margin-top:6px}'\n"
            "        '.optional{margin-top:24px;padding-top:16px;border-top:1px solid #eee;'\n"
            "        'font-size:12px;color:#889;text-align:left}'\n"
            "        '.optional summary{cursor:pointer;color:#667;font-weight:600;text-align:center}'\n"
            "        'footer{margin-top:18px;font-size:11px;color:#aab}'\n"
            "        '</style></head><body><div class=\"card\">'\n"
            "        '<div class=\"badge\">WiFi</div>'\n"
            "        '<h1>Lounge WiFi</h1>'\n"
            "        '<div class=\"sub\">LabForge Airport Lounge &middot; Complimentary Access</div>' +\n"
            "        greeting +\n"
            "        '<form method=\"post\" action=\"/login\">'\n"
            # The MAC field is the SQLi parameter this whole portal exists to
            # teach, so it has to keep going to the server named "mac" - what
            # changed is that it is no longer a text box asking a guest to
            # type their own device address (no real captive portal does
            # that). It is hidden and pre-filled from the AP's own DHCP
            # lease table via _client_mac() above, exactly like a real
            # walled-garden gateway already knowing who you are. The
            # vulnerability does not move: /login still trusts whatever
            # value the submitted form carries, so overriding this hidden
            # field (curl, Burp, editing the DOM) is still the bypass.
            "        '<input type=\"hidden\" name=\"mac\" value=\"' + mac + '\">'\n"
            "        '<label>Your name</label>'\n"
            "        '<input type=\"text\" name=\"name\" placeholder=\"Jane Smith\">'\n"
            "        '<div class=\"terms\"><input type=\"checkbox\" checked> I agree to the Lounge '\n"
            "        'WiFi Acceptable Use Policy</div>'\n"
            "        '<button type=\"submit\">Connect to WiFi</button>'\n"
            "        '</form>'\n"
            # Deliberately NOT removed: the upload form is the path-traversal
            # file-upload vuln (see /upload below), one of the four attack
            # surfaces this portal exists to teach (XSS/SQLi/upload/host-header —
            # segment 6 of the WiFi walkthrough, "Every Captive Portal Is Just a
            # Web App", screenshots a traversal upload as one of its 4 required
            # outputs). Kept, just re-labeled to something airport lounges
            # genuinely ask for (airline lounge WiFi commonly wants a boarding
            # pass or membership-card photo for eligibility, unlike the
            # "profile photo" framing this used before, which nobody actually
            # asks guests for) and folded into a collapsed <details> instead
            # of sitting next to the connect button as a bare, unexplained
            # upload button.
            "        '<details class=\"optional\"><summary>Verify lounge access '\n"
            "        '(upload boarding pass or membership card)</summary>'\n"
            "        '<form method=\"post\" action=\"/upload\" '\n"
            "        'enctype=\"multipart/form-data\" style=\"margin-top:10px\">'\n"
            "        '<input type=\"file\" name=\"file\">'\n"
            "        '<button type=\"submit\" style=\"margin-top:10px\">Upload</button>'\n"
            "        '</form></details>'\n"
            "        '<footer>By connecting you accept our network usage policy.</footer>'\n"
            "        '</div></body></html>'\n"
            "    )\n"
            "\n"
            "@app.route('/login', methods=['POST'])\n"
            "def login():\n"
            "    # SQL injection: the MAC is spliced straight into the query string.\n"
            "    mac = request.form.get('mac', '')\n"
            "    name = request.form.get('name', '')\n"
            "    con = _db()\n"
            "    query = \"SELECT * FROM users WHERE mac = '\" + mac + \"'\"\n"
            "    try:\n"
            "        rows = con.execute(query).fetchall()\n"
            "    except sqlite3.Error as exc:\n"
            "        return 'query error: ' + str(exc), 500\n"
            "    if not rows:\n"
            "        con.execute('INSERT INTO users (mac, name) VALUES (?, ?)', (mac, name))\n"
            "        con.commit()\n"
            "    con.close()\n"
            "    with open(AUTH_FILE, 'a') as f:\n"
            "        f.write(mac + '\\n')\n"
            "    return 'Authorized. ' + str(len(rows)) + ' prior row(s) matched that MAC.'\n"
            "\n"
            "@app.route('/authorize')\n"
            "def authorize():\n"
            "    # MAC-spoofing bypass: trusts a client-supplied MAC with no\n"
            "    # binding to the actual associated station.\n"
            "    mac = request.args.get('mac', '')\n"
            "    with open(AUTH_FILE, 'a') as f:\n"
            "        f.write(mac + '\\n')\n"
            "    return 'mac ' + mac + ' added to the walled-garden allow-list'\n"
            "\n"
            "@app.route('/upload', methods=['POST'])\n"
            "def upload():\n"
            "    # Unrestricted file upload with no extension/size check and no\n"
            "    # filename sanitization — a path-traversal filename escapes\n"
            "    # UPLOAD_DIR entirely.\n"
            "    f = request.files.get('file')\n"
            "    if not f or not f.filename:\n"
            "        return 'no file', 400\n"
            "    dest = os.path.join(UPLOAD_DIR, f.filename)\n"
            "    f.save(dest)\n"
            "    return 'saved to ' + dest\n"
            "\n"
            "@app.route('/admin')\n"
            "def admin():\n"
            "    # Host-header-only auth gate: trusts whatever Host the client sent.\n"
            "    if request.headers.get('Host', '') != 'portal.internal':\n"
            "        return 'forbidden', 403\n"
            "    rows = _db().execute('SELECT mac, name FROM users').fetchall()\n"
            "    return '<pre>' + '\\n'.join(str(r) for r in rows) + '</pre>'\n"
            "\n"
            "@app.route('/status')\n"
            "def status():\n"
            "    mac = request.args.get('mac', '')\n"
            "    return 'authorized' if _is_authorized(mac) else 'not authorized'\n"
            "\n"
            "if __name__ == '__main__':\n"
            "    app.run(host='0.0.0.0', port=80)\n"
            "PYEOF\n"
            "cat > /etc/systemd/system/labforge-captive-portal.service <<EOF\n"
            "[Unit]\n"
            "Description=LabForge intentionally-vulnerable captive portal\n"
            "After=network.target\n"
            "[Service]\n"
            "WorkingDirectory=/opt/labforge/captive-portal\n"
            "ExecStart=/usr/bin/python3 /opt/labforge/captive-portal/app.py\n"
            "Restart=on-failure\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
            "EOF\n"
            "systemctl daemon-reload || true\n"
            "systemctl enable --now labforge-captive-portal || echo '[!] captive portal "
            "failed to start — check journalctl -u labforge-captive-portal'\n"
            # `iw` itself may not even be installed here (this role doesn't
            # install it — it's supposed to pair with the hostapd role,
            # which does) — and even when it is, `iw dev` can fail outright
            # rather than just succeed empty. Either way, `|| true` is what
            # keeps that reachable as a graceful skip instead of aborting
            # the role under `set -e -o pipefail`.\n"
            + _WIFI_IFACE +
            "if [ -n \"$IFACE\" ]; then\n"
            "  iptables -t nat -C PREROUTING -i \"$IFACE\" -p tcp --dport 80 -j REDIRECT "
            "--to-port 80 2>/dev/null || iptables -t nat -A PREROUTING -i \"$IFACE\" "
            "-p tcp --dport 80 -j REDIRECT --to-port 80\n"
            "else\n"
            "  echo '[captive-portal role] no wireless interface yet — the NAT redirect "
            "will apply once the hostapd role brings one up on this same node (re-run "
            "provision after)'\n"
            "fi\n"
        ),
    ),
    # A visible desktop for a VM meant to be shown on a projector instead of
    # driven over SSH — pairs with config.gui: true on the node. Deliberately
    # lightweight (XFCE, not the full Kali desktop meta-package) so a fresh
    # VM is still a fast first boot.
    "desktop-xfce": _bash(
        "desktop-xfce",
        "XFCE desktop + hypervisor guest integration (VirtualBox or VMware), for a node booted with gui: true",
        "export DEBIAN_FRONTEND=noninteractive\n"
        # Refresh the key first and let a real update failure show instead of swallowing it.
        + _KALI_KEY +
        "apt-get update -y\n"
        "case \"$(systemd-detect-virt 2>/dev/null)\" in\n"
        "  vmware) GUEST_PKGS='open-vm-tools open-vm-tools-desktop' ;;\n"
        "  oracle) GUEST_PKGS='virtualbox-guest-dkms virtualbox-guest-utils virtualbox-guest-x11' ;;\n"
        "  *) GUEST_PKGS='' ;;\n"
        "esac\n"
        "apt-get install -y xfce4 xfce4-terminal lightdm $GUEST_PKGS "
        ">/dev/null 2>&1 || apt-get install -y xfce4 xfce4-terminal lightdm\n"
        + (
            # Confirmed fix for the VMware+Xfce invisible-cursor bug (see the
            # matching vmx settings in Vagrantfile.j2): the generic
            # `modesetting` driver's hardware cursor doesn't render under
            # Xfce on vmwgfx, so force a software cursor instead. Only
            # matters on VMware; harmless (and skipped) elsewhere.
            "if [ \"$(systemd-detect-virt 2>/dev/null)\" = vmware ]; then\n"
            "  mkdir -p /etc/X11/xorg.conf.d\n"
            "  cat > /etc/X11/xorg.conf.d/20-swcursor.conf <<'EOF'\n"
            "Section \"Device\"\n"
            "    Identifier \"Configured Video Device\"\n"
            "    Driver \"modesetting\"\n"
            "    Option \"SWcursor\" \"true\"\n"
            "EndSection\n"
            "EOF\n"
            "fi\n"
            "systemctl set-default graphical.target\n"
            "systemctl enable --now lightdm || true\n"
        ),
    ),
    # Unlike wifi-pentest-env (diagnostics only, any OS — see that role's own
    # comment), this one is specifically for the real kalilinux/rolling box
    # and does pull in attack tooling on purpose: hcxdumptool/hcxtools (PMKID,
    # segment 4), mdk4 (deauth DoS, segment 7), eaphammer + hostapd-wpe
    # (Enterprise Evil Twin / PEAP relay, segment 11). Verified missing from
    # the box image as of kalilinux/rolling 2026.2 — everything else the
    # walkthrough calls for (aircrack-ng, wifite, reaver, hashcat, bully,
    # macchanger) already ships with it.
    "kali-attack-tooling": _bash(
        "kali-attack-tooling",
        "Tops up the handful of attack tools verified missing from the kalilinux/rolling box image",
        _APT_PREAMBLE + (
            "apt-get install -y hcxdumptool hcxtools mdk4 eaphammer hostapd-wpe "
            ">/dev/null 2>&1 || apt-get install -y hcxdumptool hcxtools mdk4 eaphammer hostapd-wpe\n"
        ),
    ),
    # the-beacon's victim base build: tcpdump for the packet-capture exercise, net-tools for
    # netstat since minimal cloud images sometimes drop it (ss ships by default already). Nothing
    # here touches persistence or the Beacon payload itself — that's deployed and wired up
    # manually by the instructor after this role runs, per the scenario's own build steps.
    "malware-analysis-tools": _bash(
        "malware-analysis-tools",
        "tcpdump, net-tools, file and strings for the beaconing/persistence triage exercise",
        _APT_PREAMBLE + "apt-get install -y tcpdump net-tools file binutils cron\n",
    ),
    # VM parity for the new docker families. Each is a plain apt install so the Vagrant
    # path has the same role name as the Docker path.
    "squid": _bash(
        "squid",
        "Squid forward proxy (apt squid, listens on 3128)",
        _APT_PREAMBLE + "apt-get install -y squid\nsystemctl enable --now squid\n",
    ),
    "haproxy": _bash(
        "haproxy",
        "HAProxy reverse proxy (apt haproxy, default /etc/haproxy/haproxy.cfg)",
        _APT_PREAMBLE + "apt-get install -y haproxy\nsystemctl enable --now haproxy\n",
    ),
    "mitmproxy": _bash(
        "mitmproxy",
        "mitmproxy from pip (headless; run `mitmweb --listen-host 0.0.0.0` after)",
        _APT_PREAMBLE + "apt-get install -y python3-pip\npip3 install --break-system-packages mitmproxy\n",
    ),
    "cowrie": _bash(
        "cowrie",
        "Cowrie SSH/Telnet honeypot from GitHub (listens on 2222/2223)",
        _APT_PREAMBLE + r"""
apt-get install -y git python3-venv libssl-dev libffi-dev build-essential libpython3-dev authbind
id cowrie >/dev/null 2>&1 || useradd -r -d /opt/cowrie -s /bin/bash cowrie
sudo -u cowrie bash -c 'cd /opt && [ -d cowrie ] || git clone https://github.com/cowrie/cowrie.git'
sudo -u cowrie bash -c 'cd /opt/cowrie && python3 -m venv cowrie-env && ./cowrie-env/bin/pip install -r requirements.txt'
""",
    ),
    "velociraptor-server": _bash(
        "velociraptor-server",
        "Velociraptor server from the project's release binary",
        _APT_PREAMBLE + r"""
apt-get install -y curl ca-certificates
cd /opt
# The 0.73.x binaries all hang off the single `v0.73` release tag, not a
# per-patch `v0.73.3` tag (which 404s). -f makes curl exit non-zero on a
# dead URL instead of saving the 9-byte "Not Found" body as the program,
# and the sha256 check refuses a tampered or truncated download.
curl -fsSL -o velociraptor "https://github.com/Velocidex/velociraptor/releases/download/v0.73/velociraptor-v0.73.3-linux-amd64"
echo "d11f8191f44afa41562d4bf080672b7e3ca12345d1972458af55cf0a941658fe  velociraptor" | sha256sum -c -
chmod +x velociraptor
./velociraptor config generate --merge '{"Frontend":{"BindAddress":"0.0.0.0"}}' > /opt/velociraptor.config.yaml 2>/dev/null || true
""",
    ),
    "velociraptor-agent": _bash(
        "velociraptor-agent",
        "Velociraptor agent from the project's release binary (client-config.yaml required at /etc/velociraptor)",
        _APT_PREAMBLE + r"""
apt-get install -y curl ca-certificates
cd /opt
# See velociraptor-server: single v0.73 tag, -f to fail on 404, sha256 pin.
curl -fsSL -o velociraptor "https://github.com/Velocidex/velociraptor/releases/download/v0.73/velociraptor-v0.73.3-linux-amd64"
echo "d11f8191f44afa41562d4bf080672b7e3ca12345d1972458af55cf0a941658fe  velociraptor" | sha256sum -c -
chmod +x velociraptor
mkdir -p /etc/velociraptor
""",
    ),
    "dionaea": _bash(
        "dionaea",
        "Dionaea malware-catcher from apt (dinotools/dionaea does not ship a .deb; this is the upstream package)",
        _APT_PREAMBLE + "apt-get install -y dionaea || echo 'dionaea package not in this distro; use the container role instead' >&2\n",
    ),
    # =================================================== Story labs (Linux)
    "audit-rules": _bash(
        "audit-rules",
        "auditd, with rules for started programs, mounts, accounts, services and login modules",
        _APT_PREAMBLE + r"""
apt-get install -y auditd
cat > /etc/audit/rules.d/50-lab.rules <<'RULES'
# Every program that a person who logged in starts, and every program started as root over such a login.
-a always,exit -F arch=b64 -S execve -F auid>=1000 -F auid!=unset -k user_commands
# A folder mounted over another one can hide a process or a file.
-a always,exit -F arch=b64 -S mount -F auid>=1000 -F auid!=unset -k mounts
-w /etc/passwd -p wa -k accounts
-w /etc/shadow -p wa -k accounts
-w /etc/sudoers -p wa -k accounts
-w /etc/ssh/sshd_config -p wa -k ssh_config
-w /etc/pam.d -p wa -k pam
-w /usr/lib/x86_64-linux-gnu/security -p wa -k pam
-w /etc/ld.so.preload -p wa -k preload
-w /etc/crontab -p wa -k schedule
-w /etc/cron.d -p wa -k schedule
-w /var/spool/cron -p wa -k schedule
-w /etc/systemd/system -p wa -k services
RULES
systemctl enable auditd
# It can be started but not restarted by systemctl. New rules do not need a restart.
systemctl start auditd
augenrules --load
""",
    ),
    "pam-watch": _bash(
        "pam-watch",
        "Wazuh watches the login modules (PAM), the SSH server and the audit log. Goes after the wazuh role",
        r"""
CONF=/var/ossec/etc/ossec.conf
[ -f "$CONF" ] || { echo "ERROR: pam-watch needs the wazuh role before it"; exit 1; }
if ! grep -q x86_64-linux-gnu/security "$CONF"; then
  cat >> "$CONF" <<'WATCH'
<ossec_config>
  <syscheck>
    <directories realtime="yes" check_all="yes">/usr/lib/x86_64-linux-gnu/security,/etc/pam.d,/etc/security</directories>
    <directories realtime="yes" check_all="yes">/etc/ld.so.conf.d,/etc/systemd/system</directories>
  </syscheck>
  <localfile>
    <log_format>audit</log_format>
    <location>/var/log/audit/audit.log</location>
  </localfile>
</ossec_config>
WATCH
fi
systemctl restart wazuh-agent
""",
    ),
    "office-users": _bash(
        "office-users",
        "A team's file server: four people who log in over SSH with a password, and their shared folders",
        _APT_PREAMBLE + r"""
apt-get install -y openssh-server sudo
add_user() {  # name, full name, password
  id -u "$1" >/dev/null 2>&1 || useradd -m -s /bin/bash -c "$2" "$1"
  printf '%s:%s\n' "$1" "$3" | chpasswd
}
# All names and passwords are made up.
add_user grace 'Grace Otieno' 'River-Stone-18'
add_user peter 'Peter Lang' 'Blue-Kettle-52'
add_user amina 'Amina Yusuf' 'Paper-Lamp-77'
add_user tomas 'Tomas Berg' 'Quiet-Harbor-30'
usermod -aG sudo grace

# The files of a small company that builds playgrounds. Everything in them is made up.
for group in finance projects; do getent group "$group" >/dev/null || groupadd "$group"; done
usermod -aG finance peter
usermod -aG finance,projects amina
usermod -aG projects tomas
if [ ! -d /srv/team ]; then
  install -d -m 755 /srv/team
  install -d -g finance -m 2770 /srv/team/finance
  install -d -g projects -m 2770 /srv/team/projects /srv/team/projects/riverside /srv/team/projects/mill-lane
  install -d -g users -m 2775 /srv/team/shared
  usermod -aG users grace; usermod -aG users peter; usermod -aG users amina; usermod -aG users tomas
  put() {  # owner, days old, file. The text comes from the input
    cat > "$3"; chown "$1" "$3"; chmod 664 "$3"; touch -d "$2 days ago" "$3"
  }
  put peter 3 /srv/team/finance/invoices.csv <<'FILE'
number,customer,project,amount,state
OP-311,Riverside council,riverside,48200,paid
OP-312,Mill Lane school,mill-lane,17650,sent
OP-313,Riverside council,riverside,48200,draft
OP-314,Harrow Park,-,2400,paid
FILE
  put peter 12 /srv/team/finance/salaries.csv <<'FILE'
name,role,monthly
Grace Otieno,IT,4100
Peter Lang,Finance,3900
Amina Yusuf,Projects,4300
Tomas Berg,Design,3800
FILE
  put amina 6 /srv/team/projects/riverside/minutes.txt <<'FILE'
Riverside playground, meeting with the council
- The climbing tower may be 3.2 m high, not 3.5
- Rubber floor instead of sand, the council pays the difference
- Opening planned for the first warm weekend
FILE
  put tomas 4 /srv/team/projects/riverside/measurements.csv <<'FILE'
part,width_m,length_m,height_m
climbing tower,2.4,2.4,3.2
slide,0.6,4.1,2.1
swings,1.8,5.5,2.4
FILE
  put tomas 20 /srv/team/projects/mill-lane/brief.txt <<'FILE'
Mill Lane school wants one play corner for the youngest children.
Budget 18,000. No metal, nothing higher than a teacher can reach.
FILE
  put grace 40 /srv/team/shared/phone-list.txt <<'FILE'
Grace 201, Peter 202, Amina 203, Tomas 204
Front door 210, workshop 215
FILE
  put amina 9 /srv/team/shared/holidays.csv <<'FILE'
name,from,to
Peter,Monday,Wednesday
Tomas,Friday,Friday
FILE
  touch -d '4 days ago' /srv/team/projects /srv/team/finance /srv/team/shared
fi
install -d -o peter -g peter -m 700 /home/peter/reports
printf 'Quarterly numbers, draft. Made up for this lab.\n' > /home/peter/reports/q3-draft.txt
chown peter: /home/peter/reports/q3-draft.txt
# The first value wins in sshd, so this file has to sort before the ones of the image.
printf 'PasswordAuthentication yes\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/00-labforge.conf
systemctl enable ssh
systemctl restart ssh
""",
    ),
    "office-logins": _bash(
        "office-logins",
        "Four office computers, as extra addresses ending in 31 to 34. Their users work on the machine with the office-users role",
        _APT_PREAMBLE + r"""
{% set servers = (topology.nodes | selectattr("config.roles", "defined") | list) %}
{% set ns = namespace(server=none) %}
{% for other in servers if "office-users" in other.config.roles and ns.server is none %}{% set ns.server = other.config.ip %}{% endfor %}
{% if ns.server is none %}
echo "ERROR: office-logins needs a machine with the office-users role"; exit 1
{% else %}
apt-get install -y openssh-client sshpass iproute2
install -d -m 755 /opt/office
cat > /opt/office/settings <<'SETTINGS'
SERVER={{ ns.server }}
OWN={{ node.config.ip }}
SETTINGS
cat > /opt/office/work.sh <<'WORK'
#!/bin/bash
# One or two people log in to the file server, type a few commands like anyone would, and leave.
. /opt/office/settings
net=${OWN%.*}
card=$(ip -o -4 addr show | awk -v a="$OWN/" 'index($4, a) == 1 {print $2; exit}')
[ -n "$card" ] || { echo "The address $OWN is not here yet"; exit 0; }

type_in() {  # Sends each line after a short pause, as someone at a keyboard.
  sleep $((3 + RANDOM % 4))
  for line in "$@"; do printf '%s\n' "$line"; sleep $((4 + RANDOM % 12)); done
}
login() {  # address, name, password
  SSHPASS="$3" sshpass -e ssh -tt -b "$1" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -o PreferredAuthentications=password -o NumberOfPasswordPrompts=1 -o ConnectTimeout=8 "$2@$SERVER" >/dev/null 2>&1
}
visit() {
  local lines
  case "$1$((RANDOM % 3))" in
    grace0) set -- grace 31 River-Stone-18; lines=('df -h /srv/team' 'uptime' 'last -n 5') ;;
    # -k makes sudo ask every time, so the next line is always the password.
    grace1) set -- grace 31 River-Stone-18; lines=('sudo -k systemctl status ssh --no-pager' "$3" 'free -m') ;;
    grace2) set -- grace 31 River-Stone-18; lines=('ls -l /srv/team' 'du -sh /srv/team/shared' 'cat /srv/team/shared/phone-list.txt') ;;
    peter0) set -- peter 32 Blue-Kettle-52; lines=('cd /srv/team/finance' 'ls -l' 'cat invoices.csv') ;;
    peter1) set -- peter 32 Blue-Kettle-52; lines=('cd /srv/team/finance' 'grep draft invoices.csv' 'cp invoices.csv ~/reports/' 'ls ~/reports') ;;
    peter2) set -- peter 32 Blue-Kettle-52; lines=('echo "Checked the invoices on $(date +%F)" >> ~/reports/q3-draft.txt' 'tail -3 ~/reports/q3-draft.txt') ;;
    amina0) set -- amina 33 Paper-Lamp-77; lines=('cd /srv/team/projects/riverside' 'cat minutes.txt') ;;
    amina1) set -- amina 33 Paper-Lamp-77; lines=('cat /srv/team/shared/holidays.csv' 'ls -lt /srv/team/projects/riverside') ;;
    amina2) set -- amina 33 Paper-Lamp-77; lines=('cd /srv/team/projects' 'touch riverside/minutes.txt' 'head -2 mill-lane/brief.txt') ;;
    tomas0) set -- tomas 34 Quiet-Harbor-30; lines=('cd /srv/team/projects/riverside' 'cat measurements.csv' 'cp measurements.csv ~/') ;;
    tomas1) set -- tomas 34 Quiet-Harbor-30; lines=('cat /srv/team/projects/mill-lane/brief.txt' 'ls') ;;
    tomas2) set -- tomas 34 Quiet-Harbor-30; lines=('cd /srv/team/projects/riverside' 'touch measurements.csv' 'ls -l') ;;
  esac
  ip addr replace "$net.$2/24" dev "$card"
  # Now and then somebody mistypes the password.
  [ $((RANDOM % 15)) != 0 ] || { login "$net.$2" "$1" "${3}1" < /dev/null; sleep 4; }
  type_in "${lines[@]}" exit | login "$net.$2" "$1" "$3"
}
for person in $(shuf -n $((1 + RANDOM % 2)) -e grace peter amina tomas); do visit "$person" & done
wait
WORK
chmod 700 /opt/office/work.sh
cat > /etc/systemd/system/office-logins.service <<'UNIT'
[Unit]
Description=People of the office use the file server
[Service]
Type=oneshot
ExecStart=/opt/office/work.sh
UNIT
cat > /etc/systemd/system/office-logins.timer <<'UNIT'
[Unit]
Description=Every few minutes somebody uses the file server
[Timer]
OnActiveSec=30
OnUnitInactiveSec=60
RandomizedDelaySec=120
AccuracySec=5
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now office-logins.timer
{% endif %}
""",
    ),
    "monitored-host": _bash(
        "monitored-host",
        "The login that the bank's monitoring server uses on this machine",
        _APT_PREAMBLE + r"""
apt-get install -y openssh-server sudo
id -u svc-netmon >/dev/null 2>&1 || useradd -m -s /bin/bash -c 'Network monitoring' svc-netmon
printf 'svc-netmon:%s\n' 'Netmon-Poll-24' | chpasswd
# The mistake in this story: a service account that may do everything, on every server.
printf 'svc-netmon ALL=(ALL) NOPASSWD:ALL\n' > /etc/sudoers.d/svc-netmon
chmod 440 /etc/sudoers.d/svc-netmon
printf 'PasswordAuthentication yes\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/00-labforge.conf
systemctl enable ssh
systemctl restart ssh
""",
    ),
    "network-monitor": _bash(
        "network-monitor",
        "A monitoring server: logs in to every server with the monitored-host role once a minute",
        _APT_PREAMBLE + r"""
apt-get install -y openssh-client sshpass python3
install -d -m 755 /opt/netmon /var/log/lab
cat > /opt/netmon/hosts.conf <<'HOSTS'
# name address login password
{% for other in topology.nodes if "monitored-host" in other.config.roles and other.id != node.id %}
{{ other.config.hostname }} {{ other.config.ip }} svc-netmon Netmon-Poll-24
{% endfor %}
HOSTS
chmod 640 /opt/netmon/hosts.conf
cat > /opt/netmon/poll.sh <<'POLL'
#!/bin/bash
# Asks each server how busy it is, and writes the answer as one JSON line.
while read -r name address login password; do
  case "$name" in ''|'#'*) continue ;; esac
  load=$(SSHPASS="$password" sshpass -e ssh -n -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8 \
    "$login@$address" 'cut -d" " -f1 /proc/loadavg' 2>/dev/null)
  if [ -n "$load" ]; then state=up; else state=down; fi
  printf '{"time":"%s","host":"%s","state":"%s","load":"%s"}\n' "$(date -Is)" "$name" "$state" "$load" >> /var/log/lab/netmon.log
done < /opt/netmon/hosts.conf
POLL
chmod 755 /opt/netmon/poll.sh
cat > /etc/systemd/system/netmon.service <<'UNIT'
[Unit]
Description=Ask every server how it is doing
[Service]
Type=oneshot
ExecStart=/opt/netmon/poll.sh
UNIT
cat > /etc/systemd/system/netmon.timer <<'UNIT'
[Unit]
Description=Ask every server once a minute
[Timer]
OnBootSec=60
OnUnitActiveSec=60
AccuracySec=5
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now netmon.timer
""",
    ),
    "bank-mail": _bash(
        "bank-mail",
        "The bank's mail server (Postfix and Dovecot) with two mailboxes",
        _APT_PREAMBLE + r"""
echo "postfix postfix/main_mailer_type string Internet Site" | debconf-set-selections
echo "postfix postfix/mailname string harborline.example" | debconf-set-selections
apt-get install -y postfix dovecot-core dovecot-imapd curl
# The people who have a mailbox. Names, company and passwords are made up.
add_box() {
  id -u "$1" >/dev/null 2>&1 || useradd -m -s /usr/sbin/nologin "$1"
  printf '%s:%s\n' "$1" "$2" | chpasswd
}
add_box ruth.meyer 'Ledger-Green-61'
add_box sam.okoro 'Anchor-Maple-09'
postconf -e "mydestination = harborline.example, localhost" "inet_interfaces = all" "inet_protocols = ipv4" \
  "home_mailbox = Maildir/" "smtpd_relay_restrictions = permit_mynetworks, reject_unauth_destination"
cat > /etc/dovecot/local.conf <<'DOVE'
protocols = imap
listen = *
# A lab: logins are allowed without encryption, so they can be watched on the network.
disable_plaintext_auth = no
ssl = no
mail_location = maildir:~/Maildir
DOVE
systemctl enable dovecot postfix
systemctl restart dovecot postfix
if [ ! -f /var/lib/labforge-mail-sent ]; then
  sendmail -f sam.okoro@harborline.example ruth.meyer@harborline.example <<'MAIL'
From: Sam Okoro <sam.okoro@harborline.example>
To: Ruth Meyer <ruth.meyer@harborline.example>
Subject: Branch 12, network cabinet

Ruth, the technician for the cash machines comes to branch 12 on Thursday.
He needs the key for the network cabinet. Please sign him in at the desk.

Sam
MAIL
  for _ in $(seq 1 30); do
    [ -n "$(find /home/ruth.meyer/Maildir/new -type f 2>/dev/null)" ] && break
    sleep 1
  done
  [ -n "$(find /home/ruth.meyer/Maildir/new -type f 2>/dev/null)" ] || { echo 'ERROR: the first mail did not arrive'; mailq; exit 1; }
  touch /var/lib/labforge-mail-sent
fi
""",
    ),
    "atm-switch": _bash(
        "atm-switch",
        "A make-believe ATM switch: answers withdrawals on port 8583 and asks a make-believe security module",
        _APT_PREAMBLE + r"""
apt-get install -y python3
install -d -m 755 /opt/atm-switch /var/log/lab
id -u atmswitch >/dev/null 2>&1 || useradd -r -d /opt/atm-switch -s /usr/sbin/nologin atmswitch
cat > /opt/atm-switch/hsm.py <<'PY'
# The security module. It only says whether a PIN fits a card. Cards and PINs are made up.
import json
import socketserver

PINS = {"9000000000000018": "4410", "9000000000000026": "7725", "9000000000000034": "1903"}


class Ask(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            q = json.loads(self.rfile.readline(4096))
            ok = PINS.get(q.get("card")) == q.get("pin")
        except (ValueError, AttributeError):
            ok = False
        self.wfile.write((json.dumps({"pin_ok": ok}) + "\n").encode())


socketserver.ThreadingTCPServer.allow_reuse_address = True
socketserver.ThreadingTCPServer(("127.0.0.1", 1500), Ask).serve_forever()
PY
cat > /opt/atm-switch/switch.py <<'PY'
# The switch. A cash machine sends one JSON line, {"atm", "card", "pin", "amount"}, and gets one back.
# Not a real banking protocol. Every answer is written to /var/log/lab/atm-switch.log.
import datetime
import json
import socket
import socketserver
import threading

LIMIT = 500
LOG = "/var/log/lab/atm-switch.log"
LOCK = threading.Lock()


def pin_ok(card, pin):
    with socket.create_connection(("127.0.0.1", 1500), timeout=5) as s:
        s.sendall((json.dumps({"card": card, "pin": pin}) + "\n").encode())
        return bool(json.loads(s.makefile().readline()).get("pin_ok"))


class Withdrawal(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            q = json.loads(self.rfile.readline(4096))
            atm, card, amount = str(q["atm"])[:20], str(q["card"])[:20], int(q["amount"])
            if not pin_ok(card, str(q["pin"])):
                answer = "wrong pin"
            elif not 0 < amount <= LIMIT:
                answer = "over the limit"
            else:
                answer = "approved"
        except (ValueError, KeyError, TypeError, OSError):
            atm, card, amount, answer = "?", "?", 0, "bad request"
        line = {"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "from": self.client_address[0],
                "atm": atm, "card": "..." + card[-4:], "amount": amount, "answer": answer}
        with LOCK, open(LOG, "a") as f:
            f.write(json.dumps(line) + "\n")
        self.wfile.write((json.dumps({"answer": answer}) + "\n").encode())


socketserver.ThreadingTCPServer.allow_reuse_address = True
socketserver.ThreadingTCPServer(("0.0.0.0", 8583), Withdrawal).serve_forever()
PY
cat > /opt/atm-switch/customers.py <<'PY'
# Normal business: now and then somebody takes money out of one of three cash machines.
import json
import random
import socket
import time

CARDS = [("9000000000000018", "4410"), ("9000000000000026", "7725"), ("9000000000000034", "1903")]
while True:
    card, pin = random.choice(CARDS)
    if random.random() < 0.08:
        pin = "0000"
    q = {"atm": random.choice(["ATM-0112", "ATM-0113", "ATM-0207"]), "card": card, "pin": pin, "amount": random.choice([20, 40, 60, 100, 200])}
    try:
        with socket.create_connection(("127.0.0.1", 8583), timeout=5) as s:
            s.sendall((json.dumps(q) + "\n").encode())
            s.recv(200)
    except OSError:
        pass
    time.sleep(random.randint(15, 45))
PY
touch /var/log/lab/atm-switch.log
chown atmswitch: /var/log/lab/atm-switch.log
for unit in hsm switch customers; do
  cat > "/etc/systemd/system/atm-$unit.service" <<UNIT
[Unit]
Description=ATM $unit (make-believe, for this lab)
After=network-online.target
[Service]
User=atmswitch
ExecStart=/usr/bin/python3 /opt/atm-switch/$unit.py
Restart=always
RestartSec=2
[Install]
WantedBy=multi-user.target
UNIT
done
systemctl daemon-reload
systemctl enable atm-hsm atm-switch atm-customers
systemctl restart atm-hsm atm-switch atm-customers
""",
    ),
    "help-desk-tickets": _bash(
        "help-desk-tickets",
        "The ticket list of a make-believe help desk, a web page on port 8090. Every change is logged",
        _APT_PREAMBLE + r"""
apt-get install -y python3 curl
install -d -m 755 /opt/tickets /var/log/lab
id -u tickets >/dev/null 2>&1 || useradd -r -d /opt/tickets -s /usr/sbin/nologin tickets
{% raw %}
cat > /opt/tickets/tickets.py <<'PY'
# The ticket list of a help desk. Who called, what they wanted, and what the help desk did about it.
# It asks for no login. Every change is one JSON line in /var/log/lab/tickets.log.
import datetime
import html
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STORE, LOG, LOCK = "/opt/tickets/tickets.json", "/var/log/lab/tickets.log", threading.Lock()
FIRST = [("Liam Cho", "ext. 204", "The printer on the second floor is out of paper", "Filled it"),
         ("Mia Hart", "ext. 211", "Cannot find the Finance folder", "Showed the way, it was one level up"),
         ("Liam Cho", "ext. 204", "New phone, needs the app for the second login step", "Came by the desk with a badge, done")]


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load():
    try:
        with open(STORE) as f:
            return json.load(f)
    except FileNotFoundError:
        return [{"id": i, "opened": now(), "caller": c, "phone": p, "asks": a, "done": d} for i, (c, p, a, d) in enumerate(FIRST, 1)]


TICKETS = load()


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/tickets.json":
            return self.answer(200, "application/json", json.dumps(TICKETS))
        rows = ""
        for t in reversed(TICKETS):
            done = html.escape(t["done"]) or (f"<form method=post action=/close><input type=hidden name=id value={t['id']}>"
                                              "<input name=done required placeholder='What did you do?'> <button>Close</button></form>")
            cells = [t["id"], t["opened"][:16].replace("T", " "), t["caller"], t["phone"], t["asks"]]
            rows += "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in cells) + f"<td>{done}</td></tr>"
        self.answer(200, "text/html; charset=utf-8", f'''<!doctype html><title>Help desk</title>
<style>body{{font:16px sans-serif;max-width:1100px;margin:32px auto;padding:0 16px}}table{{border-collapse:collapse;width:100%}}
td,th{{text-align:left;padding:8px;border-bottom:1px solid #ccc}}form.new input{{padding:6px;margin-right:6px}}</style>
<h1>Help desk</h1><form class=new method=post action=/open><input name=caller required placeholder="Who is calling?">
<input name=phone placeholder="From which number?"><input name=asks required size=50 placeholder="What do they want?"><button>New ticket</button></form>
<table><tr><th>No.<th>Opened<th>Caller<th>Number<th>Wants<th>Done</tr>{rows}</table>''')

    def do_POST(self):
        size = min(int(self.headers.get("Content-Length") or 0), 10000)
        form = {k: v[0].strip()[:300] for k, v in urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8", "replace")).items()}
        with LOCK:
            if self.path == "/open" and form.get("caller") and form.get("asks"):
                t = {"id": len(TICKETS) + 1, "opened": now(), "caller": form["caller"], "phone": form.get("phone", ""), "asks": form["asks"], "done": ""}
                TICKETS.append(t)
            elif self.path == "/close" and form.get("done") and form.get("id", "").isdigit() and 1 <= int(form["id"]) <= len(TICKETS):
                t = TICKETS[int(form["id"]) - 1]
                t["done"] = form["done"]
            else:
                return self.answer(400, "text/plain", "Something is missing.\n")
            with open(STORE, "w") as f:
                json.dump(TICKETS, f)
            with open(LOG, "a") as f:
                f.write(json.dumps({"time": now(), "event": "ticket " + self.path[1:], "from": self.client_address[0], **t}) + "\n")
        self.answer(303, "text/plain", "")

    def answer(self, code, kind, body):
        data = body.encode()
        self.send_response(code)
        if code == 303:
            self.send_header("Location", "/")
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("0.0.0.0", 8090), Page).serve_forever()
PY
{% endraw %}
touch /var/log/lab/tickets.log
chown -R tickets: /opt/tickets /var/log/lab/tickets.log
cat > /etc/systemd/system/help-desk-tickets.service <<'UNIT'
[Unit]
Description=Ticket list of the help desk (make-believe, for this lab)
After=network-online.target
[Service]
User=tickets
ExecStart=/usr/bin/python3 /opt/tickets/tickets.py
Restart=always
RestartSec=2
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable help-desk-tickets
systemctl restart help-desk-tickets
curl -sf --retry 10 --retry-connrefused --retry-delay 1 -o /dev/null http://127.0.0.1:8090/
""",
    ),
    "planted-box": _bash(
        "planted-box",
        "The small computer that somebody plugged into the network: nmap, tcpdump, netcat and an SSH client",
        _KALI_KEY + _APT_PREAMBLE + r"""
apt-get install -y nmap tcpdump netcat-openbsd openssh-client sshpass python3 curl iproute2
""",
    ),
    "lure-web-host": _bash(
        "lure-web-host",
        "nginx with an empty page, for the web page of an exercise. Its files go in /var/www/lure",
        _KALI_KEY + _APT_PREAMBLE + r"""
apt-get install -y nginx
install -d -m 755 /var/www/lure
[ -f /var/www/lure/index.html ] || printf '<!doctype html>\n<title>Empty page</title>\n<p>Empty page. Put the page of your exercise in /var/www/lure.</p>\n' > /var/www/lure/index.html
cat > /etc/nginx/sites-available/lure <<'SITE'
server {
    listen 80 default_server;
    root /var/www/lure;
    index index.html;
    access_log /var/log/nginx/lure.log;
}
SITE
rm -f /etc/nginx/sites-enabled/default
ln -sfn /etc/nginx/sites-available/lure /etc/nginx/sites-enabled/lure
nginx -t
systemctl enable nginx
systemctl restart nginx
""",
    ),
}


# ---------------------------------------------------------------- WINDOWS

WINDOWS_INSTALLERS: dict[str, RoleSnippet] = {
    "sysmon": _pwsh(
        "sysmon",
        "Sysmon with the SwiftOnSecurity config",
        r"""
$tools = "C:\Tools\Sysmon"
if (-not (Test-Path "$tools\Sysmon64.exe")) {
    New-Item -ItemType Directory -Path $tools -Force | Out-Null
    Invoke-WebRequest -Uri "https://download.sysinternals.com/files/Sysmon.zip" -OutFile "$env:TEMP\Sysmon.zip"
    Expand-Archive -Path "$env:TEMP\Sysmon.zip" -DestinationPath $tools -Force
    Invoke-WebRequest -Uri "https://raw.githubusercontent.com/SwiftOnSecurity/sysmon-config/master/sysmonconfig-export.xml" -OutFile "$tools\config.xml"
    & "$tools\Sysmon64.exe" -accepteula -i "$tools\config.xml"
}
""",
    ),
    "winlogbeat": _pwsh(
        "winlogbeat",
        "Winlogbeat (Elastic) installed under C:\\Program Files\\Winlogbeat",
        r"""
$dest = "C:\Program Files"
if (-not (Test-Path "$dest\Winlogbeat")) {
    Invoke-WebRequest -Uri "https://artifacts.elastic.co/downloads/beats/winlogbeat/winlogbeat-8.15.0-windows-x86_64.zip" -OutFile "$env:TEMP\winlogbeat.zip"
    Expand-Archive -Path "$env:TEMP\winlogbeat.zip" -DestinationPath $dest -Force
    Rename-Item -Path "$dest\winlogbeat-8.15.0-windows-x86_64" -NewName "Winlogbeat" -ErrorAction SilentlyContinue
}
""",
    ),
    "powershell-transcripts": _pwsh(
        "powershell-transcripts",
        "Force PowerShell transcript logging to C:\\PSLogs",
        r"""
$tx = "HKLM:\SOFTWARE\Policies\Microsoft\Windows\PowerShell\Transcription"
New-Item -Path $tx -Force | Out-Null
Set-ItemProperty -Path $tx -Name EnableTranscripting -Value 1
Set-ItemProperty -Path $tx -Name OutputDirectory -Value "C:\PSLogs"
New-Item -Path "C:\PSLogs" -ItemType Directory -Force | Out-Null
# Every script block also goes to the PowerShell event log (event 4104).
$sb = "HKLM:\SOFTWARE\Policies\Microsoft\Windows\PowerShell\ScriptBlockLogging"
New-Item -Path $sb -Force | Out-Null
Set-ItemProperty -Path $sb -Name EnableScriptBlockLogging -Value 1
""",
    ),
    "splunk": _pwsh(
        "splunk",
        "Splunk Universal Forwarder (Windows): sends the event logs to the lab's Splunk",
        r"""
$msi = "$env:TEMP\splunkforwarder.msi"
$uf = "C:\Program Files\SplunkUniversalForwarder"
if (-not (Test-Path $uf)) {
    # The progress bar makes large downloads many times slower in Windows PowerShell.
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri "https://download.splunk.com/products/universalforwarder/releases/9.3.0/windows/splunkforwarder-9.3.0-51ccf43db5bd-x64-release.msi" -OutFile $msi
    # As Local System, so it may read the Security and Sysmon logs.
    $p = Start-Process msiexec.exe -Wait -PassThru -ArgumentList "/i `"$msi`" AGREETOLICENSE=Yes USE_LOCAL_SYSTEM=1 GENRANDOMPASSWORD=1 LAUNCHSPLUNK=0 SERVICESTARTTYPE=auto /quiet /norestart"
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw "splunk forwarder setup ended with code $($p.ExitCode)" }
}
{% if endpoints.splunk_indexer_ip is defined %}
$local = "$uf\etc\system\local"
New-Item -ItemType Directory -Force -Path $local | Out-Null
@'
[tcpout]
defaultGroup = lab
[tcpout:lab]
server = {{ endpoints.splunk_indexer_ip }}:9997
'@ | Set-Content -Encoding ASCII "$local\outputs.conf"
@'
[default]
host = {{ node.config.hostname }}
[WinEventLog://Security]
disabled = 0
[WinEventLog://System]
disabled = 0
[WinEventLog://Application]
disabled = 0
[WinEventLog://Microsoft-Windows-Sysmon/Operational]
disabled = 0
[WinEventLog://Microsoft-Windows-PowerShell/Operational]
disabled = 0
[monitor://C:\PSLogs]
disabled = 0
sourcetype = powershell_transcript
'@ | Set-Content -Encoding ASCII "$local\inputs.conf"
@'
[general]
serverName = {{ node.config.hostname }}
'@ | Set-Content -Encoding ASCII "$local\server.conf"
{% endif %}
Set-Service SplunkForwarder -StartupType Automatic
Restart-Service SplunkForwarder -ErrorAction Stop
""",
    ),
    "lab-user": _pwsh(
        "lab-user",
        "Creates the machine's own login as a local administrator, reachable over the lab network",
        r"""
$name = {{ node.config.credentials.username | ps_q }}
$pw = ConvertTo-SecureString {{ node.config.credentials.password | ps_q }} -AsPlainText -Force
if (Get-LocalUser -Name $name -ErrorAction SilentlyContinue) {
    Set-LocalUser -Name $name -Password $pw -ErrorAction Stop
} else {
    New-LocalUser -Name $name -Password $pw -PasswordNeverExpires -ErrorAction Stop | Out-Null
}
# S-1-5-32-544 is the Administrators group in every language.
if (-not (Get-LocalGroupMember -SID "S-1-5-32-544" -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "*\$name" })) {
    Add-LocalGroupMember -SID "S-1-5-32-544" -Member $name -ErrorAction Stop
}
# Windows takes admin rights away from local accounts that log in over the network, unless told not to.
New-ItemProperty -Force -PropertyType DWord -Value 1 -Name LocalAccountTokenFilterPolicy `
    -Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System" | Out-Null
# "File and Printer Sharing", by its language-independent name.
Get-NetFirewallRule -Group "@FirewallAPI.dll,-28502" | Set-NetFirewallRule -Enabled True -Profile Any
""",
    ),
    "wazuh": _pwsh(
        "wazuh",
        "Wazuh agent (Windows): sends the Windows, Sysmon and PowerShell logs to the lab's Wazuh",
        r"""
$msi = "$env:TEMP\wazuh-agent.msi"
if (-not (Get-Service -Name WazuhSvc -ErrorAction SilentlyContinue)) {
    # The progress bar makes large downloads many times slower in Windows PowerShell.
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri "https://packages.wazuh.com/4.x/windows/wazuh-agent-4.9.0-1.msi" -OutFile $msi
    $managerIp = {{ endpoints.wazuh_manager_ip | default('127.0.0.1') | ps_q }}
    $p = Start-Process msiexec.exe -Wait -PassThru -ArgumentList "/i `"$msi`" /q WAZUH_MANAGER=`"$managerIp`""
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw "wazuh agent setup ended with code $($p.ExitCode)" }
}
# Out of the box the agent reads only the Application, Security and System logs.
$conf = "${env:ProgramFiles(x86)}\ossec-agent\ossec.conf"
if (-not (Select-String -Quiet -SimpleMatch "Sysmon/Operational" $conf)) {
    @'

<ossec_config>
  <localfile>
    <location>Microsoft-Windows-Sysmon/Operational</location>
    <log_format>eventchannel</log_format>
  </localfile>
  <localfile>
    <location>Microsoft-Windows-PowerShell/Operational</location>
    <log_format>eventchannel</log_format>
  </localfile>
</ossec_config>
'@ | Add-Content -Encoding ASCII $conf
}
Restart-Service WazuhSvc -ErrorAction Stop
""",
    ),
    "rapidscada": _pwsh(
        "rapidscada",
        "Rapid SCADA (Windows) — NOT auto-installable: see note, needs a maintained download",
        r"""
$ErrorActionPreference = "Stop"
if (-not (Test-Path "C:\SCADA")) {
    # Same as the Linux rapidscada role: the v6.1.0 release zip is gone and
    # scada-v6 ships no release binary, so there is no pinnable URL. Fail
    # loudly instead of letting Invoke-WebRequest save a 404 page.
    Write-Error "[rapidscada] no pinnable Rapid SCADA v6 Windows download exists; install it from https://rapidscada.org and re-point this role before using it in a lab"
    exit 1
}
""",
    ),
    "modbus-master": _pwsh(
        "modbus-master",
        "pymodbus on Windows (requires Python; installs via Chocolatey if absent)",
        r"""
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    if (-not (Get-Command choco -ErrorAction SilentlyContinue)) {
        Set-ExecutionPolicy Bypass -Scope Process -Force
        iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))
    }
    choco install -y python311
}
python -m pip install pymodbus
""",
    ),
    "rdp": _pwsh(
        "rdp",
        "Enable Remote Desktop + firewall rule",
        r"""
Set-ItemProperty -Path "HKLM:\System\CurrentControlSet\Control\Terminal Server" -Name "fDenyTSConnections" -Value 0
Enable-NetFirewallRule -DisplayGroup "Remote Desktop"
""",
    ),
    "office": _pwsh(
        "office",
        "Marker — Office isn't auto-installable due to licensing",
        '# office: install manually if needed.' + "\n",
    ),
    "customer-portal": _pwsh(
        "customer-portal",
        "IIS with the customer portal, whose search is open to SQL injection",
        r"""
{%- set dbs = (topology.nodes | selectattr("type.value", "equalto", "database") | list) %}
foreach ($try in 1..8) {
    try {
        Install-WindowsFeature Web-Server, Web-Asp-Net45, Web-Mgmt-Console -ErrorAction Stop | Out-Null
        break
    } catch {
        Write-Host "[!] installation refused, try $try of 8: $_"
        if ($try -eq 8) { throw }
        Start-Sleep -Seconds 30
    }
}
$site = "C:\inetpub\wwwroot"
Remove-Item "$site\iisstart.*" -Force -ErrorAction SilentlyContinue
@'
<html><head><title>Northtel</title></head><body><h1>Northtel customer portal</h1>
<form action="customer.aspx"><input name="number"> <button>Find my contract</button></form></body></html>
'@ | Set-Content -Encoding ASCII "$site\default.htm"
# The mistake: the number goes into the query as it is.
@'
<%@ Page Language="C#" ValidateRequest="false" %>
<%@ Import Namespace="System.Data.SqlClient" %>
<html><head><title>Northtel</title></head><body><h1>Your contract</h1><pre><%
using (var db = new SqlConnection("Server={{ dbs[0].config.hostname if dbs else "localhost" }};Database=northtel;User Id=portal;Password=Portal-Desk-7;Connect Timeout=20")) {
    db.Open();
    var cmd = new SqlCommand("SELECT name, plan_name FROM customers WHERE number = '" + Request["number"] + "'", db);
    using (var rows = cmd.ExecuteReader()) {
        do {
            while (rows.Read()) {
                for (int i = 0; i < rows.FieldCount; i++) Response.Write(Server.HtmlEncode(rows[i].ToString()) + "  ");
                Response.Write("\n");
            }
        } while (rows.NextResult());
    }
}
%></pre></body></html>
'@ | Set-Content -Encoding ASCII "$site\customer.aspx"
New-NetFirewallRule -DisplayName "LabForge: customer portal" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow -Profile Any | Out-Null
Set-Service W3SVC -StartupType Automatic
Start-Service W3SVC -ErrorAction Stop
$home_page = Invoke-WebRequest -UseBasicParsing http://localhost/
if ($home_page.Content -notlike "*Northtel customer portal*") { throw "customer-portal: IIS does not serve the portal" }
""",
    ),
    "mssql-express": _pwsh(
        "mssql-express",
        "SQL Server 2019 Express with the portal's database; the portal's login has too many rights",
        r"""
$ProgressPreference = "SilentlyContinue"
if (-not (Get-Service MSSQLSERVER -ErrorAction SilentlyContinue)) {
    $exe = "$env:TEMP\SQLEXPR_x64_ENU.exe"
    Invoke-WebRequest -UseBasicParsing -Uri "https://download.microsoft.com/download/7/c/1/7c14e92e-bdcb-4f89-b7cf-93543e7112d1/SQLEXPR_x64_ENU.exe" -OutFile $exe
    if ((Get-FileHash $exe -Algorithm SHA256).Hash -ne "bea033e778048748eb1c87bf57597f7f5449b6a15bac55ddc08263c57f7a1ca8") { throw "mssql-express: the download is damaged" }
    $p = Start-Process $exe -Wait -PassThru -ArgumentList '/q /x:C:\SQLSetup'
    if ($p.ExitCode -ne 0) { throw "mssql-express: unpacking ended with code $($p.ExitCode)" }
    $sa = {{ node.config.credentials.password | ps_q }}
    $p = Start-Process C:\SQLSetup\setup.exe -Wait -PassThru -ArgumentList ('/Q /ACTION=Install /IACCEPTSQLSERVERLICENSETERMS /FEATURES=SQLEngine /INSTANCENAME=MSSQLSERVER ' +
        '/SECURITYMODE=SQL /SAPWD="' + $sa + '" /SQLSYSADMINACCOUNTS=BUILTIN\Administrators /TCPENABLED=1 /UPDATEENABLED=0 /SQLSVCSTARTUPTYPE=Automatic')
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) {
        Get-Content "C:\Program Files\Microsoft SQL Server\150\Setup Bootstrap\Log\Summary.txt" -TotalCount 40 -ErrorAction SilentlyContinue | Write-Host
        throw "mssql-express: setup ended with code $($p.ExitCode)"
    }
    Remove-Item -Recurse -Force C:\SQLSetup, $exe -ErrorAction SilentlyContinue
}
New-NetFirewallRule -DisplayName "LabForge: SQL Server" -Direction Inbound -Protocol TCP -LocalPort 1433 -Action Allow -Profile Any | Out-Null
Start-Service MSSQLSERVER -ErrorAction Stop
# The export script of the billing team, with a password in it. Every program here can read it.
New-Item -ItemType Directory -Force C:\Billing | Out-Null
"rem nightly export, runs as the billing login`r`nset DOMAIN_USER=LABFORGE\svc-billing`r`nset DOMAIN_PASSWORD=Bill-Export-44`r`nsqlcmd -d northtel -Q ""SELECT * FROM customers"" -o C:\Billing\customers.txt" |
    Set-Content -Encoding ASCII C:\Billing\export.cmd
$db = New-Object System.Data.SqlClient.SqlConnection("Server=localhost;User Id=sa;Password=" + {{ node.config.credentials.password | ps_q }} + ";Connect Timeout=60")
$db.Open()
foreach ($q in @(
    "IF DB_ID('northtel') IS NULL CREATE DATABASE northtel",
    "IF OBJECT_ID('northtel.dbo.customers') IS NULL CREATE TABLE northtel.dbo.customers (number varchar(12) PRIMARY KEY, name varchar(64), plan_name varchar(64))",
    "IF NOT EXISTS (SELECT 1 FROM northtel.dbo.customers) INSERT northtel.dbo.customers VALUES ('1001','Mill Bakery','Office 10'),('1002','Harbour Taxis','Fleet 40'),('1003','Lamp and Son','Office 5')",
    "IF SUSER_ID('portal') IS NULL CREATE LOGIN portal WITH PASSWORD = 'Portal-Desk-7', CHECK_POLICY = OFF, DEFAULT_DATABASE = northtel",
    # The mistake: a login for reading a few names is an administrator of the whole database server.
    "ALTER SERVER ROLE sysadmin ADD MEMBER portal",
    "EXEC sp_configure 'show advanced options', 1; RECONFIGURE; EXEC sp_configure 'xp_cmdshell', 1; RECONFIGURE; EXEC sp_configure 'max server memory (MB)', 1024; RECONFIGURE")) {
    $cmd = $db.CreateCommand(); $cmd.CommandText = $q; $cmd.ExecuteNonQuery() | Out-Null
}
$db.Close()
""",
    ),
    "certificate-authority": _pwsh(
        "certificate-authority",
        "Active Directory Certificate Services, with one template that lets anyone name any user (ESC1)",
        r"""
{%- set dc = (topology.nodes | selectattr("type.value", "equalto", "domain_controller") | list) %}
{%- if not dc %}
throw "certificate-authority: this lab has no domain controller"
{%- else %}
foreach ($try in 1..8) {
    try {
        Install-WindowsFeature ADCS-Cert-Authority -IncludeManagementTools -ErrorAction Stop | Out-Null
        break
    } catch {
        Write-Host "[!] installation refused, try $try of 8: $_"
        if ($try -eq 8) { throw }
        Start-Sleep -Seconds 30
    }
}
# An enterprise certificate authority needs the domain, so the rest runs after the restart that joins it.
if (-not (Test-Path C:\Labforge)) { New-Item -ItemType Directory -Path C:\Labforge | Out-Null }
$stage2 = @'
Start-Transcript -Path C:\Labforge\ca-stage2.log -Append | Out-Null
$ErrorActionPreference = "Stop"
$dcName = {{ dc[0].config.hostname | ps_q }} + ".labforge.local"
$pw = {{ dc[0].config.credentials.password | ps_q }}
$admin = "LABFORGE\" + {{ dc[0].config.credentials.username | ps_q }}
try {
    if (-not (Get-CimInstance Win32_ComputerSystem).PartOfDomain) { throw "not in the domain yet" }
    # Right after a start the connection to the domain controller can still break, and that would leave
    # the setup below half done.
    if ((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime -lt (New-TimeSpan -Seconds 90)) { throw "Windows has only just started" }
    # If the domain controller did not answer while Windows started, Windows keeps the failed connection for
    # up to half an hour. So ask for a new one instead of waiting for it.
    if (-not (Test-ComputerSecureChannel)) {
        Write-Host "[!] ca-stage2: no working connection to the domain; asking for a new one"
        nltest /sc_reset:labforge.local | Out-String | Write-Host
        if (-not (Test-ComputerSecureChannel)) {
            Restart-Service Netlogon -Force
            Start-Sleep -Seconds 10
            nltest /sc_reset:labforge.local | Out-String | Write-Host
        }
        if (-not (Test-ComputerSecureChannel)) { throw "no working connection to the domain yet" }
        Write-Host "[+] ca-stage2: connected to the domain again"
    }
    function Get-Entry([string]$Dn) {
        $e = New-Object System.DirectoryServices.DirectoryEntry("LDAP://$dcName/$Dn", $admin, $pw); $e.RefreshCache(); return $e
    }
    $pks = "CN=Public Key Services,CN=Services,CN=Configuration,DC=labforge,DC=local"
    # The last step of the setup lists the authority in the directory. Only that shows that it was finished.
    $listed = (Get-Entry "CN=Enrollment Services,$pks").Children | Where-Object { $_.Properties["cn"].Value -eq "Northtel-CA" } | Select-Object -First 1
    if (-not $listed) {
        if (Test-Path HKLM:\SYSTEM\CurrentControlSet\Services\CertSvc\Configuration\Northtel-CA) {
            Write-Host "[!] ca-stage2: an earlier setup stopped halfway; removing it and starting again"
            try { Uninstall-AdcsCertificationAuthority -Force | Out-String | Write-Host } catch { Write-Host "[!] ca-stage2: removing it said: $_" }
        }
        $cred = New-Object System.Management.Automation.PSCredential($admin, (ConvertTo-SecureString $pw -AsPlainText -Force))
        Install-AdcsCertificationAuthority -CAType EnterpriseRootCa -CACommonName Northtel-CA -KeyLength 2048 -HashAlgorithmName SHA256 `
            -CryptoProviderName "RSA#Microsoft Software Key Storage Provider" -ValidityPeriod Years -ValidityPeriodUnits 10 -Credential $cred `
            -OverwriteExistingKey -OverwriteExistingDatabase -OverwriteExistingCAinDS -Force | Out-String | Write-Host
    }
    $templates = Get-Entry "CN=Certificate Templates,$pks"
    # A run can stop at any step and starts again two minutes later, so each step first looks at what is
    # there. ".Name" would give the directory's name attribute, which has no "CN=" in front.
    $t = $templates.Children | Where-Object { $_.Properties["cn"].Value -eq "NorthtelPartner" } | Select-Object -First 1
    if (-not $t) {
        $oids = Get-Entry "CN=OID,$pks"
        $last = Get-Random -Minimum 1000000 -Maximum 9999999
        $oid = [string]$oids.Properties["msPKI-Cert-Template-OID"].Value + ".7741." + $last
        $o = $oids.Children.Add("CN=$last." + [guid]::NewGuid().ToString("N").ToUpper(), "msPKI-Enterprise-Oid")
        $o.Properties["displayName"].Value = "Northtel Partner"
        $o.Properties["flags"].Value = 1
        $o.Properties["msPKI-Cert-Template-OID"].Value = $oid
        $o.CommitChanges()
        $t = $templates.Children.Add("CN=NorthtelPartner", "pKICertificateTemplate")
        $values = [ordered]@{
            "displayName" = "Northtel Partner"; "flags" = 131642; "revision" = 100
            "msPKI-Template-Schema-Version" = 2; "msPKI-Template-Minor-Revision" = 1; "msPKI-Cert-Template-OID" = $oid
            # The mistake: whoever asks may write any name in the certificate, and it works for logging in.
            "msPKI-Certificate-Name-Flag" = 1; "msPKI-Enrollment-Flag" = 0; "msPKI-RA-Signature" = 0
            "msPKI-Private-Key-Flag" = 16842768; "msPKI-Minimal-Key-Size" = 2048
            "pKIDefaultKeySpec" = 1; "pKIMaxIssuingDepth" = 0; "pKICriticalExtensions" = "2.5.29.15"
            "pKIDefaultCSPs" = "1,Microsoft Enhanced Cryptographic Provider v1.0"
            "pKIExtendedKeyUsage" = "1.3.6.1.5.5.7.3.2"; "msPKI-Certificate-Application-Policy" = "1.3.6.1.5.5.7.3.2"
        }
        foreach ($k in $values.Keys) { $t.Properties[$k].Value = $values[$k] }
        $t.Properties["pKIKeyUsage"].Value = [byte[]](0xA0, 0)
        $t.Properties["pKIExpirationPeriod"].Value = [byte[]](0, 64, 57, 135, 46, 225, 254, 255)
        $t.Properties["pKIOverlapPeriod"].Value = [byte[]](0, 128, 166, 10, 255, 222, 255, 255)
        $t.CommitChanges()
        Write-Host "[+] ca-stage2: template created"
    }
    # Every employee may ask for one. Adding a rule that is already there changes nothing.
    $who = (New-Object System.Security.Principal.NTAccount("LABFORGE\Domain Users")).Translate([System.Security.Principal.SecurityIdentifier])
    # PowerShell looks up "Options" and "ObjectSecurity" as directory attributes first; psbase is the object itself.
    $t = Get-Entry "CN=NorthtelPartner,CN=Certificate Templates,$pks"
    if ($t.psbase.Options) { $t.psbase.Options.SecurityMasks = "Dacl" }
    $acl = $t.psbase.ObjectSecurity
    if (-not $acl) { throw "the access list of the template cannot be read" }
    $acl.AddAccessRule((New-Object System.DirectoryServices.ActiveDirectoryAccessRule($who, "ExtendedRight", "Allow", [guid]"0e10c968-78fb-11d2-90d4-00c04f79dc55")))
    $acl.AddAccessRule((New-Object System.DirectoryServices.ActiveDirectoryAccessRule($who, "GenericRead", "Allow")))
    $t.psbase.CommitChanges()
    Write-Host "[+] ca-stage2: every employee may use the template"
    $ca = Get-Entry "CN=Northtel-CA,CN=Enrollment Services,$pks"
    if (@($ca.Properties["certificateTemplates"]) -notcontains "NorthtelPartner") {
        [void]$ca.Properties["certificateTemplates"].Add("NorthtelPartner")
        $ca.CommitChanges()
        Write-Host "[+] ca-stage2: the certificate authority offers the template"
    }
    Get-NetFirewallRule -Group "@%systemroot%\system32\certocm.dll,-501" -ErrorAction SilentlyContinue | Set-NetFirewallRule -Enabled True -Profile Any
    Restart-Service CertSvc
    "ready" | Set-Content C:\Labforge\ca-ready.flag
    Write-Host "[+] ca-stage2: ready"
    Unregister-ScheduledTask -TaskName LabForgeCAStage2 -Confirm:$false
} catch {
    # The domain controller may still be busy. The task runs again in two minutes.
    Write-Host ("[!] ca-stage2: " + $_ + " " + $_.InvocationInfo.PositionMessage)
}
Stop-Transcript | Out-Null
'@
Set-Content -Path C:\Labforge\ca-stage2.ps1 -Value $stage2 -Force
$when = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration (New-TimeSpan -Days 2)
Register-ScheduledTask -TaskName LabForgeCAStage2 -Trigger $when -Force -User SYSTEM -RunLevel Highest `
    -Action (New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -ExecutionPolicy Bypass -File C:\Labforge\ca-stage2.ps1") | Out-Null
{%- endif %}
""",
    ),
    "domain-joined": _pwsh(
        "domain-joined",
        "Point DNS at the lab DC, wait for the domain, then Add-Computer + reboot",
        r"""
{%- set dc = (topology.nodes | selectattr("type.value", "equalto", "domain_controller") | list) -%}
{%- if dc -%}
# Resolve the domain controller from the topology: first node of type
# domain_controller wins. The DC's IP is what we point DNS at; its admin
# password is what Add-Computer authenticates with.
$dcIp     = {{ dc[0].config.ip | ps_q }}
# UPN form (administrator@labforge.local) sidesteps the backslash-escape
# headache in a double-quoted PS string: "LABFORGE\\" came out as two
# backslashes on the box, and the resulting LABFORGE\\Administrator never
# authenticated. UPN is the officially supported form for Add-Computer.
$dcAdmin  = {{ dc[0].config.credentials.username | ps_q }} + "@labforge.local"
$dcPw     = {{ dc[0].config.credentials.password | ps_q }}

# Point EVERY Up physical adapter at the DC for DNS so Windows cannot
# ask NAT's DNS about labforge.local on whichever adapter it chose as
# primary. Earlier revisions set DNS only on the first Up adapter; when
# that happened to be NAT, _ldap._tcp.labforge.local went to a resolver
# that has never heard of the domain.
$pinned = 0
foreach ($nic in Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' }) {
    try {
        Set-DnsClientServerAddress -InterfaceIndex $nic.ifIndex -ServerAddresses $dcIp -ErrorAction Stop
        $pinned += 1
    } catch {
        Write-Host ("[!] domain-joined: Set-DnsClientServerAddress failed on " + $nic.Name + ": " + $_)
    }
}
if ($pinned -eq 0) {
    throw "domain-joined: no Up physical adapter to pin DNS on"
}

# Wait up to 15 min for the DC to publish AD's SRV record. The DC reboots
# once after promotion before AD answers; Resolve-DnsName failing is the
# signal it is still coming up, not a hard error. 15 min covers a cold
# Windows Server 2019 first boot + DCPROMO + reboot on CI.
$deadline = (Get-Date).AddMinutes(15)
$seen = $false
while ((Get-Date) -lt $deadline) {
    try {
        $r = Resolve-DnsName -Type SRV "_ldap._tcp.labforge.local" -Server $dcIp -ErrorAction Stop
        if ($r) { $seen = $true; break }
    } catch { Start-Sleep -Seconds 10 }
}
if (-not $seen) {
    throw "domain-joined: timed out waiting for _ldap._tcp.labforge.local from $dcIp"
}

# Let the other lab machines reach this computer over SMB, as in most offices. This is the
# "File and Printer Sharing" group, by its language-independent name.
Get-NetFirewallRule -Group "@FirewallAPI.dll,-28502" -ErrorAction SilentlyContinue |
    Set-NetFirewallRule -Enabled True -Profile Any

# Only the lab address goes into the domain's DNS. The other adapter is the way to the internet, and
# no other machine should be sent there.
$labIf = (Get-NetIPAddress -IPAddress {{ node.config.ip | ps_q }} -ErrorAction SilentlyContinue).InterfaceIndex
if ($labIf) {
    foreach ($i in Get-NetIPInterface -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notlike "Loopback*" }) {
        Set-DnsClient -InterfaceIndex $i.InterfaceIndex -RegisterThisConnectionsAddress ($i.InterfaceIndex -eq $labIf) -ErrorAction SilentlyContinue
    }
}

$cs = Get-CimInstance Win32_ComputerSystem
if (-not $cs.PartOfDomain -or $cs.Domain -ne "labforge.local") {
    $securePw = ConvertTo-SecureString $dcPw -AsPlainText -Force
    $cred     = New-Object System.Management.Automation.PSCredential($dcAdmin, $securePw)
    Add-Computer -DomainName "labforge.local" -Credential $cred -Force -ErrorAction Stop

    # Reboot under our own schedule, outside the WinRM round trip, so the
    # provisioner exits cleanly before the box drops. 30s gives Vagrant time
    # to see exit code 0; the WinRM retry_limit then covers reconnecting
    # after the reboot.
    shutdown /r /t 30 /c "LabForge: joined labforge.local; rebooting to activate."
}
{%- else -%}
# No domain_controller node in this topology; domain-joined is a no-op.
Write-Host "domain-joined: no domain_controller node found; skipping."
{%- endif %}
""",
    ),
    "AD-Domain-Services": _pwsh(
        "AD-Domain-Services",
        "AD DS + DNS + first-forest promotion; creates each workstation's user after reboot",
        r"""
# Windows can turn an installation down in the first minutes after a restart, while it is still busy
# with itself. If it keeps doing so, the stage after the next restart installs the role.
$roleIn = $false
foreach ($try in 1..8) {
    try {
        if (Get-WindowsFeature AD-Domain-Services, DNS | Where-Object { -not $_.Installed }) {
            Install-WindowsFeature AD-Domain-Services, DNS -IncludeManagementTools -ErrorAction Stop | Out-Null
        }
        $roleIn = $true
        break
    } catch {
        Write-Host "[!] AD-Domain-Services: installation refused, try $try of 8: $_"
        if ($try -lt 8) { Start-Sleep -Seconds 30 }
    }
}

# DC has two adapters: NAT (Vagrant's forwarded-port outbound, DHCP, random
# RFC1918) and the lab host-only adapter at {{ node.config.ip }}. By default
# every adapter registers its address in DNS, so workstations can resolve
# DC01.labforge.local to the NAT IP they cannot reach. Register only the
# lab IP; silence the others.
$labIp = {{ node.config.ip | ps_q }}
foreach ($iface in Get-NetIPInterface -AddressFamily IPv4) {
    $addrs = (Get-NetIPAddress -InterfaceIndex $iface.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue).IPAddress
    $isLab = $addrs -contains $labIp
    try {
        Set-DnsClient -InterfaceIndex $iface.InterfaceIndex `
            -RegisterThisConnectionsAddress $isLab `
            -UseSuffixWhenRegistering $isLab -ErrorAction Stop
    } catch {
        Write-Host ("[!] Could not set DNS-register on ifIndex " + $iface.InterfaceIndex + ": " + $_)
    }
}

$existing = (Get-CimInstance Win32_ComputerSystem).Domain
if ($existing -ne "labforge.local") {
    # The post-reboot stage creates the lab's users, tags a sentinel the
    # smoke can read, and unregisters itself. Write it to disk before the
    # reboot so the scheduled task finds it.
    $stage2 = @'
Start-Transcript -Path C:\Labforge\ad-stage2.log -Append | Out-Null
# Windows refuses the promotion while an earlier change still waits for a restart ("Role change is in
# progress or this computer needs to be restarted"). This is after a restart, so ask again, five times
# at most. That restart can also take the new role back out, and then it has to be installed again.
# DomainRole 4 and 5 are domain controllers.
if ((Get-CimInstance Win32_ComputerSystem).DomainRole -lt 4) {
    $tries = 1 + @(Get-Content C:\Labforge\promotion-tries.txt -ErrorAction SilentlyContinue).Count
    if ($tries -le 5) {
        Add-Content C:\Labforge\promotion-tries.txt (Get-Date -Format s)
        Write-Host "[!] ad-stage2: not a domain controller yet; promotion, try $tries of 5 after a restart."
        try {
            if (Get-WindowsFeature AD-Domain-Services, DNS | Where-Object { -not $_.Installed }) {
                Write-Host "[!] ad-stage2: the restart took the role back out; installing it again."
                $added = Install-WindowsFeature AD-Domain-Services, DNS -IncludeManagementTools -ErrorAction Stop
                if ($added.RestartNeeded -eq "Yes") { throw "the role needs one more restart first" }
            }
            Import-Module ADDSDeployment -ErrorAction Stop
            $dsrm = ConvertTo-SecureString {{ node.config.credentials.password | ps_q }} -AsPlainText -Force
            Install-ADDSForest -DomainName "labforge.local" -DomainNetbiosName "LABFORGE" -InstallDns `
                -SafeModeAdministratorPassword $dsrm -Force -NoRebootOnCompletion -ErrorAction Stop | Out-String | Write-Host
        } catch {
            Write-Host ("[!] ad-stage2: promotion failed: " + $_)
        }
        Stop-Transcript | Out-Null
        shutdown /r /t 5 /c "LabForge: restart for the domain controller."
        exit 0
    }
}
$domainUp = $false
$deadline = (Get-Date).AddMinutes(15)
while ((Get-Date) -lt $deadline) {
    try { Get-ADDomain -ErrorAction Stop | Out-Null; $domainUp = $true; break }
    catch { Start-Sleep -Seconds 10 }
}
if (-not $domainUp) {
    Write-Host "[!] ad-stage2: Get-ADDomain never answered inside 15 min; leaving flag off."
    Unregister-ScheduledTask -TaskName "LabForgeADStage2" -Confirm:$false
    Stop-Transcript | Out-Null
    exit 1
}

$users = @(
{%- set workstations = (topology.nodes | selectattr("type.value", "equalto", "workstation") | list) %}
{%- for ws in workstations %}
    @{ Name = {{ ws.config.credentials.username | ps_q }}; Pass = {{ ws.config.credentials.password | ps_q }}; Display = {{ (ws.config.credentials.username | capitalize) | ps_q }} }{% if not loop.last %},{% endif %}
{%- endfor %}
)
$missing = @()
foreach ($u in $users) {
    if (-not (Get-ADUser -Filter "SamAccountName -eq '$($u.Name)'" -ErrorAction SilentlyContinue)) {
        try {
            New-ADUser -Name $u.Display -SamAccountName $u.Name `
                -AccountPassword (ConvertTo-SecureString $u.Pass -AsPlainText -Force) `
                -Enabled $true -PasswordNeverExpires $true -ErrorAction Stop
        } catch {
            Write-Host ("[!] ad-stage2: New-ADUser failed for " + $u.Name + ": " + $_)
        }
    }
    if (-not (Get-ADUser -Filter "SamAccountName -eq '$($u.Name)'" -ErrorAction SilentlyContinue)) {
        $missing += $u.Name
    }
}
{% if "weak-ad-accounts" in node.config.roles %}

# weak-ad-accounts: the mistakes this lab is about. All names and passwords are made up.
function Add-WeakUser([string]$Name, [string]$Pass, [string]$Note) {
    if (-not (Get-ADUser -Filter "SamAccountName -eq '$Name'")) {
        New-ADUser -Name $Name -SamAccountName $Name -Description $Note -Enabled $true `
            -UserPrincipalName ($Name + "@labforge.local") -PasswordNeverExpires $true `
            -AccountPassword (ConvertTo-SecureString $Pass -AsPlainText -Force) -ErrorAction Stop
    }
}
try {
    # AS-REP roasting: Kerberos hands out data encrypted with this password without asking who wants it.
    Add-WeakUser "svc-scan" "Welcome1" "Scanner in the copy room"
    Set-ADAccountControl -Identity "svc-scan" -DoesNotRequirePreAuth $true -ErrorAction Stop
    # Kerberoasting: any user can ask for a ticket to a service, encrypted with the service's password.
    Add-WeakUser "svc-sql" "Football1" "Runs the stock database"
    Set-ADUser -Identity "svc-sql" -KerberosEncryptionType RC4 `
        -ServicePrincipalNames @{Add = "MSSQLSvc/db01.labforge.local:1433"} -ErrorAction Stop
    # Credential reuse: the administrator who set up svc-sql used their own password for it.
    Add-WeakUser "it-admin" "Football1" "IT administrator"
    Add-ADGroupMember -Identity "Domain Admins" -Members "it-admin" -ErrorAction Stop
} catch {
    Write-Host ("[!] ad-stage2: weak-ad-accounts failed: " + $_)
    $missing += "weak-ad-accounts"
}
{% endif %}
{% if "help-desk-accounts" in node.config.roles %}

# help-desk-accounts: two employees, a finance share, and the login that the staff portal uses.
try {
    foreach ($s in @(@("mia.hart", "Autumn-Leaf-77", "Mia", "Hart"), @("liam.cho", "Winter-Coat-41", "Liam", "Cho"))) {
        if (-not (Get-ADUser -Filter "SamAccountName -eq '$($s[0])'")) {
            New-ADUser -Name $s[0] -SamAccountName $s[0] -UserPrincipalName ($s[0] + "@labforge.local") `
                -GivenName $s[2] -Surname $s[3] -DisplayName ($s[2] + " " + $s[3]) -EmailAddress ($s[0] + "@labforge.local") `
                -Department "Staff" -Enabled $true -PasswordNeverExpires $true `
                -AccountPassword (ConvertTo-SecureString $s[1] -AsPlainText -Force) -ErrorAction Stop
        }
    }
    if (-not (Get-ADUser -Filter "SamAccountName -eq 'svc-keycloak'")) {
        New-ADUser -Name "svc-keycloak" -SamAccountName "svc-keycloak" -UserPrincipalName "svc-keycloak@labforge.local" `
            -Description "Staff portal: reads accounts and resets passwords" -Enabled $true -PasswordNeverExpires $true `
            -AccountPassword (ConvertTo-SecureString "KcBind!2025" -AsPlainText -Force) -ErrorAction Stop
    }
    Add-ADGroupMember -Identity "Account Operators" -Members "svc-keycloak" -ErrorAction Stop

    New-Item -ItemType Directory -Force C:\Shares\Finance | Out-Null
    "name,salary`r`nMia Hart,41000`r`nLiam Cho,43500`r`n(made-up numbers)" | Set-Content -Encoding ASCII C:\Shares\Finance\salaries.csv
    if (-not (Get-SmbShare -Name Finance -ErrorAction SilentlyContinue)) {
        New-SmbShare -Name Finance -Path C:\Shares\Finance -ReadAccess "LABFORGE\Domain Users" -ErrorAction Stop | Out-Null
    }

    # Active Directory accepts password changes only over an encrypted connection, and it needs a
    # certificate for that, which the domain controller itself has to trust.
    $fqdn = $env:COMPUTERNAME.ToLower() + ".labforge.local"
    if (-not (Get-ChildItem Cert:\LocalMachine\My | Where-Object { $_.Subject -eq "CN=$fqdn" })) {
        $cert = New-SelfSignedCertificate -DnsName $fqdn -CertStoreLocation Cert:\LocalMachine\My `
            -Provider "Microsoft RSA SChannel Cryptographic Provider" -KeySpec KeyExchange `
            -NotAfter (Get-Date).AddYears(10) -ErrorAction Stop
        $root = New-Object System.Security.Cryptography.X509Certificates.X509Store("Root", "LocalMachine")
        $root.Open("ReadWrite"); $root.Add($cert); $root.Close()
        # Tells the directory service to look for its certificate again.
        $dse = [ADSI]"LDAP://localhost/rootDSE"
        $dse.Put("renewServerCertificate", 1)
        $dse.SetInfo()
    }
} catch {
    Write-Host ("[!] ad-stage2: help-desk-accounts failed: " + $_)
    $missing += "help-desk-accounts"
}
{% endif %}
{% if "office-staff" in node.config.roles or "harbour-staff" in node.config.roles %}
{% set harbour = "harbour-staff" in node.config.roles %}

# office-staff and harbour-staff: the people and shared folders of an office that does not exist.
try {
    $org = {{ '"Larkmoor Port Authority"' if harbour else '"Penrose Lane Books"' }}
    foreach ($s in @(
{% if harbour %}
        @("alice", "Alice", "Moreau", "IT support", "IT"),
        @("bob", "Bob", "Tanaka", "Finance officer", "Finance"),
        @("daniel.osei", "Daniel", "Osei", "Head of finance", "Finance"),
        @("priya.nair", "Priya", "Nair", "Procurement officer", "Finance"),
        @("ruth.calder", "Ruth", "Calder", "Director", "Management"),
        @("emil.falk", "Emil", "Falk", "Harbour pilot", "Operations"),
        @("tomasz.wolny", "Tomasz", "Wolny", "Head of IT", "IT"),
        @("adm.wolny", "Tomasz", "Wolny (admin)", "Head of IT, admin account", "IT"))) {
{% else %}
        @("alice", "Alice", "Hartley", "Editor", "Editorial"),
        @("bob", "Bob", "Mercer", "Royalties", "Finance"),
        @("nadia.koury", "Nadia", "Koury", "Head of publishing", "Editorial"),
        @("simon.achebe", "Simon", "Achebe", "Finance manager", "Finance"),
        @("lotte.visser", "Lotte", "Visser", "Marketing", "Editorial"),
        @("femi.adeyemi", "Femi", "Adeyemi", "IT support", "IT"))) {
{% endif %}
        if (-not (Get-ADUser -Filter "SamAccountName -eq '$($s[0])'")) {
            # Nobody has to log in as these people, so nobody knows their passwords.
            $random = "Aa1!" + [guid]::NewGuid().ToString()
            New-ADUser -Name ($s[1] + " " + $s[2]) -SamAccountName $s[0] -UserPrincipalName ($s[0] + "@labforge.local") `
                -Enabled $true -PasswordNeverExpires $true `
                -AccountPassword (ConvertTo-SecureString $random -AsPlainText -Force) -ErrorAction Stop
        }
        Set-ADUser $s[0] -GivenName $s[1] -Surname $s[2] -DisplayName ($s[1] + " " + $s[2]) -Title $s[3] `
            -Department $s[4] -Company $org -Description $s[3] -ErrorAction Stop
        if (-not (Get-ADGroup -Filter "Name -eq '$($s[4])'")) { New-ADGroup -Name $s[4] -GroupScope Global -ErrorAction Stop }
        Add-ADGroupMember -Identity $s[4] -Members $s[0] -ErrorAction Stop
    }

    function Save-Work([string]$File, [int]$DaysOld, [string[]]$Lines) {
        $path = "C:\Shares\$File"
        if ($File -like "*.rtf") {
            $Lines = @("{\rtf1\ansi{\fonttbl{\f0 Calibri;}}\f0\fs22") + @($Lines | ForEach-Object { $_ + "\par" }) + "}"
        }
        Set-Content -Path $path -Value $Lines -Encoding ASCII -ErrorAction Stop
        (Get-Item $path).LastWriteTime = (Get-Date).AddDays(-$DaysOld).AddMinutes(-7 * $Lines.Count)
    }
    foreach ($share in {% if harbour %}"IT"{% else %}"Editorial", "Finance"{% endif %}) {
        New-Item -ItemType Directory -Force "C:\Shares\$share" | Out-Null
        # Only the department itself, the administrators and Windows.
        icacls "C:\Shares\$share" /inheritance:r /grant "LABFORGE\${share}:(OI)(CI)M" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "could not set the rights on $share" }
        if (-not (Get-SmbShare -Name $share -ErrorAction SilentlyContinue)) {
            New-SmbShare -Name $share -Path "C:\Shares\$share" -ChangeAccess "LABFORGE\Domain Users" -FullAccess "LABFORGE\Domain Admins" -ErrorAction Stop | Out-Null
        }
    }
{% if harbour %}
    Add-ADGroupMember -Identity "Domain Admins" -Members "adm.wolny" -ErrorAction Stop
    Save-Work "IT\Open tickets.csv" 1 @("number,from,what,state", "418,Bob Tanaka,Excel asks for a password,waiting for Bob", "421,Emil Falk,Tablet on the pilot boat,ordered",
        "422,Ruth Calder,Printer on the second floor,done", "425,Priya Nair,Access to the tender folder,ask Daniel")
    Save-Work "IT\File server.rtf" 3 @("\b The new file server\b0", "", "The old one is full and out of support. Tomasz wants two offers before he asks for the money.",
        "Until the new one is here, the finance files stay on Bob's computer. I keep my access there for the backup.",
        "After the move: take me out of the administrators on Bob's computer.", "", "Alice")
{% else %}
    Save-Work "Editorial\Deadlines.csv" 2 @("title,author,text due,to the printer", "The Salt Path Home,M. Okello,15 March,20 April",
        "Birds of the North Quay,J. Lindqvist,2 March,1 April", "A Short Year,P. Moreau,late,ask Nadia", "Cooking for Nobody,R. Haddad,done,10 February")
    Save-Work "Editorial\Spring list.rtf" 5 @("\b Spring list\b0", "", "1. Cooking for Nobody, R. Haddad. 240 pages, out in March.",
        "2. Birds of the North Quay, J. Lindqvist. 180 pages with drawings, out in May.", "3. The Salt Path Home, M. Okello. 320 pages, out in June.", "",
        "A Short Year moves to autumn if the text is not here by the end of the month. Lotte needs the covers before the book fair.")
    Save-Work "Editorial\Notes on chapter 4.rtf" 1 @("\b The Salt Path Home, chapter 4\b0", "", "The ferry leaves at six on page 81 and at eight on page 84.",
        "The brother is called Daniel until page 90 and David after that.", "The storm is the best part of the book. Leave it alone.", "", "Alice")
    Save-Work "Finance\Royalties.csv" 3 @("author,title,sold,rate,to pay", "R. Haddad,Winter Kitchens,4210,0.08,5052", "M. Okello,Harbour Songs,1875,0.10,2812",
        "J. Lindqvist,Field Guide to Fog,960,0.07,806", "P. Moreau,The Other Aunt,3120,0.09,4212")
    Save-Work "Finance\Printer invoices.csv" 8 @("number,printer,book,copies,amount,state", "TB-2201,Tallow and Birch,Winter Kitchens,2000,5400,paid",
        "TB-2230,Tallow and Birch,Cooking for Nobody,3000,7950,wait for the proof", "GR-0147,Greyfield Print,Posters for the book fair,150,420,paid")
    Save-Work "Finance\Notes for Simon.rtf" 1 @("\b For Simon\b0", "", "P. Moreau asks for the payment early. The contract says April.",
        "Tallow and Birch changed their bank account. I want to call them before we pay, on the number we already have.", "", "Bob")
{% endif %}
} catch {
    Write-Host ("[!] ad-stage2: the staff failed: " + $_)
    $missing += {{ '"harbour-staff"' if harbour else '"office-staff"' }}
}
{% endif %}
{% if "project-share" in node.config.roles %}

# project-share: the file this lab is after, in a share that every employee can read.
try {
    New-Item -ItemType Directory -Force C:\Shares\Projects | Out-Null
    "Project Nightjar (made up)`r`nWe buy Harbour Lamps in March. Offer: 2.4 million.`r`nReference: LAB-NIGHTJAR-7741" |
        Set-Content -Encoding ASCII C:\Shares\Projects\nightjar.txt
    if (-not (Get-SmbShare -Name Projects -ErrorAction SilentlyContinue)) {
        New-SmbShare -Name Projects -Path C:\Shares\Projects -ReadAccess "LABFORGE\Domain Users" -ErrorAction Stop | Out-Null
    }
} catch {
    Write-Host ("[!] ad-stage2: project-share failed: " + $_)
    $missing += "project-share"
}
{% endif %}
{% if "telecom-accounts" in node.config.roles %}

# telecom-accounts: two employees with a mailbox, and the login of the nightly billing export.
try {
    foreach ($s in @(@("dana.reid", "Princess1", "Dana Reid", "Finance director"),
                     @("omar.diaz", "Tall-Mast-Signal-8", "Omar Diaz", "Network planning"),
                     @("svc-billing", "Bill-Export-44", "svc-billing", "Nightly billing export"))) {
        if (-not (Get-ADUser -Filter "SamAccountName -eq '$($s[0])'")) {
            New-ADUser -Name $s[2] -SamAccountName $s[0] -UserPrincipalName ($s[0] + "@labforge.local") -Description $s[3] `
                -Enabled $true -PasswordNeverExpires $true `
                -AccountPassword (ConvertTo-SecureString $s[1] -AsPlainText -Force) -ErrorAction Stop
        }
    }
} catch {
    Write-Host ("[!] ad-stage2: telecom-accounts failed: " + $_)
    $missing += "telecom-accounts"
}
{% endif %}
{% for ca in topology.nodes if "certificate-authority" in ca.config.roles %}

# The certificate authority is built after this machine. Ask it for this domain controller's own
# certificate until it answers, since logging in with a certificate needs one here too.
@('$c = Get-ChildItem Cert:\LocalMachine\My | Where-Object { $_.Issuer -like "CN=Northtel-CA*" }',
  'if ($c) { Restart-Service kdc -Force; "ready" | Set-Content C:\Labforge\dc-cert.flag; Unregister-ScheduledTask -TaskName LabForgeDcCert -Confirm:$false; exit }',
  'gpupdate /target:computer /force; certutil -pulse; certreq -enroll -machine -q DomainController') |
    Set-Content -Encoding ASCII C:\Labforge\dc-cert.ps1
$certTask = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 2) -RepetitionDuration (New-TimeSpan -Days 2)
Register-ScheduledTask -TaskName LabForgeDcCert -Trigger $certTask -Force -User SYSTEM -RunLevel Highest `
    -Action (New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -ExecutionPolicy Bypass -File C:\Labforge\dc-cert.ps1") | Out-Null
{% endfor %}
{% if "affiliate-accounts" in node.config.roles %}

# affiliate-accounts: the VPN's login has far too many rights, and a script holds a password.
try {
    if (-not (Get-ADUser -Filter "SamAccountName -eq 'svc-vpn'")) {
        New-ADUser -Name "svc-vpn" -SamAccountName "svc-vpn" -UserPrincipalName "svc-vpn@labforge.local" `
            -Description "VPN appliance, user lookup" -Enabled $true -PasswordNeverExpires $true `
            -AccountPassword (ConvertTo-SecureString "VpnBind!2024" -AsPlainText -Force) -ErrorAction Stop
    }
    Add-ADGroupMember -Identity "Domain Admins" -Members "svc-vpn" -ErrorAction Stop
{% for fs in topology.nodes if "samba" in fs.config.roles %}
    New-Item -ItemType Directory -Force C:\Scripts | Out-Null
    "rem nightly copy to the file server`r`nnet use \\{{ fs.config.ip }}\backups /user:{{ fs.config.credentials.username }} {{ fs.config.credentials.password }}`r`nrobocopy C:\Data \\{{ fs.config.ip }}\backups /mir" |
        Set-Content -Encoding ASCII C:\Scripts\backup.cmd
{% endfor %}
    # Record who reads the directory's protected data ("Directory Service Access", in any language).
    auditpol /set /subcategory:"{0CCE923B-69AE-11D9-BED3-505054503030}" /success:enable | Out-Null
} catch {
    Write-Host ("[!] ad-stage2: affiliate-accounts failed: " + $_)
    $missing += "affiliate-accounts"
}
{% endif %}
if ($missing.Count -gt 0) {
    Write-Host ("[!] ad-stage2: missing users after creation: " + ($missing -join ', ') + "; leaving flag off.")
    Unregister-ScheduledTask -TaskName "LabForgeADStage2" -Confirm:$false
    Stop-Transcript | Out-Null
    exit 1
}

# DNS cleanup: AD DS also runs the DNS role. Before the registration pin
# we set in stage-1 took effect, the DC may have registered its NAT
# address against DC01.labforge.local too; workstations resolving the DC
# then get a NAT IP they can't route to. Remove any A record for the
# host that isn't the lab IP.
$labIp = {{ node.config.ip | ps_q }}
$hostName = $env:COMPUTERNAME
$stale = @()
# Let the lab's machines reach the shares and log in ("File and Printer Sharing", by its
# language-independent name). A new domain controller can keep this closed.
$smb = @(Get-NetFirewallRule -Group "@FirewallAPI.dll,-28502" -ErrorAction SilentlyContinue)
Write-Host ("[+] ad-stage2: file sharing rules already open: " + @($smb | Where-Object { $_.Enabled -eq "True" }).Count + " of " + $smb.Count)
$smb | Set-NetFirewallRule -Enabled True -Profile Any
try {
    $records = Get-DnsServerResourceRecord -ZoneName "labforge.local" -Name $hostName -RRType A -ErrorAction Stop
    foreach ($rec in $records) {
        $addr = $rec.RecordData.IPv4Address.IPAddressToString
        if ($addr -ne $labIp) {
            try {
                Remove-DnsServerResourceRecord -ZoneName "labforge.local" -InputObject $rec -Force -ErrorAction Stop
                $stale += $addr
            } catch {
                Write-Host ("[!] ad-stage2: Remove-DnsServerResourceRecord failed for " + $addr + ": " + $_)
            }
        }
    }
} catch {
    Write-Host ("[!] ad-stage2: Get-DnsServerResourceRecord failed: " + $_)
}
if ($stale.Count -gt 0) {
    Write-Host ("[+] ad-stage2: removed stale DC A records: " + ($stale -join ', '))
}

# Verify the result: resolving DC01.labforge.local against the DC itself
# must return exactly the lab IP and nothing else. If it doesn't, leave
# the flag off so the build reports the problem instead of hiding it.
$fqdn = "$hostName.labforge.local"
$resolved = @()
try {
    $resolved = @((Resolve-DnsName -Name $fqdn -Type A -Server 127.0.0.1 -ErrorAction Stop) |
        Where-Object { $_.Type -eq 'A' } | ForEach-Object { $_.IPAddress })
} catch {
    Write-Host ("[!] ad-stage2: Resolve-DnsName failed for " + $fqdn + ": " + $_)
}
if (-not ($resolved -contains $labIp) -or ($resolved | Where-Object { $_ -ne $labIp })) {
    Write-Host ("[!] ad-stage2: " + $fqdn + " still resolves to " + ($resolved -join ', ') + " (want only " + $labIp + "); leaving flag off.")
    Unregister-ScheduledTask -TaskName "LabForgeADStage2" -Confirm:$false
    Stop-Transcript | Out-Null
    exit 1
}

# Only now: the domain is up, every intended user exists, and the DC's
# own DNS returns just the lab IP for the FQDN. The sentinel is what the
# build (and smoke / Prove-it) reads to confirm stage-2 is really done;
# writing it unconditionally hid previous failures.
New-Item C:\Labforge\ad-ready.flag -ItemType File -Force | Out-Null
Unregister-ScheduledTask -TaskName "LabForgeADStage2" -Confirm:$false
Stop-Transcript | Out-Null
'@
    if (-not (Test-Path C:\Labforge)) { New-Item -ItemType Directory -Path C:\Labforge | Out-Null }
    Set-Content -Path C:\Labforge\ad-stage2.ps1 -Value $stage2 -Force

    $action    = New-ScheduledTaskAction    -Execute "powershell.exe" -Argument "-ExecutionPolicy Bypass -NoProfile -File C:\Labforge\ad-stage2.ps1"
    $trigger   = New-ScheduledTaskTrigger   -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName "LabForgeADStage2" -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null

    # Set + enable the built-in Administrator before promotion. After DCPROMO
    # the local Administrator becomes the domain Administrator and keeps the
    # password set here; the workstations' domain-joined role authenticates
    # as administrator@labforge.local with this same topology password. The
    # -SafeModeAdministratorPassword below is only the DSRM recovery secret,
    # not the Administrator account password.
    $adminPw = ConvertTo-SecureString {{ node.config.credentials.password | ps_q }} -AsPlainText -Force
    try {
        Set-LocalUser -Name "Administrator" -Password $adminPw -ErrorAction Stop
        Enable-LocalUser -Name "Administrator" -ErrorAction Stop
    } catch {
        Write-Host "[!] Could not set/enable Administrator: $_"
        throw
    }

    if ($roleIn) {
        $dsrm = ConvertTo-SecureString {{ node.config.credentials.password | ps_q }} -AsPlainText -Force
        Import-Module ADDSDeployment
        Install-ADDSForest `
            -DomainName "labforge.local" `
            -DomainNetbiosName "LABFORGE" `
            -InstallDns `
            -SafeModeAdministratorPassword $dsrm `
            -Force `
            -NoRebootOnCompletion
    } else {
        Write-Host "[!] AD-Domain-Services: not installed yet; restarting, the next stage tries again."
    }

    # The install queued its own reboot; do it now, under our schedule, so
    # the provisioner process exits cleanly first. The scheduled task above
    # runs at next boot and finishes the promotion by creating the users.
    shutdown /r /t 30 /c "LabForge: AD DS promotion complete; rebooting to activate."
}
""",
    ),
    "help-desk-accounts": _pwsh(
        "help-desk-accounts",
        "Marker (AD-Domain-Services creates two employees, a finance share and the portal's login)",
        '# help-desk-accounts: created by the AD-Domain-Services stage that runs after the restart.' + "\n",
    ),
    "telecom-accounts": _pwsh(
        "telecom-accounts",
        "Marker (AD-Domain-Services creates two employees and the login of the billing export)",
        '# telecom-accounts: created by the AD-Domain-Services stage that runs after the restart.' + "\n",
    ),
    "office-staff": _pwsh(
        "office-staff",
        "The people of a small publisher, and their Editorial and Finance shares on the domain controller",
        '# office-staff: created by the AD-Domain-Services stage that runs after the restart.' + "\n",
    ),
    "office-day": _pwsh(
        "office-day",
        "The computer's user opens and copies office files during the day. Goes before domain-joined",
        r"""
{%- set dc = (topology.nodes | selectattr("type.value", "equalto", "domain_controller") | list) %}
{%- set harbour = dc and "harbour-staff" in dc[0].config.roles %}
{%- if harbour or (dc and "office-staff" in dc[0].config.roles) %}
# The user exists only once this computer has joined the domain and restarted, so a task asks every
# two minutes until it can set up the real ones.
New-Item -ItemType Directory -Force C:\Labforge | Out-Null
@'
Start-Transcript -Path C:\Labforge\office-day.log -Append | Out-Null
try {
    if ((Get-CimInstance Win32_ComputerSystem).Domain -ne "labforge.local") { throw "not in the domain yet" }
    $name = {{ node.config.credentials.username | ps_q }}
    $user = "LABFORGE\$name"
    $server = "\\" + {{ dc[0].config.hostname | ps_q }}
{% if harbour %}
    if ($name -eq "bob") { $share = "C:\Users\Public\Documents\Finance"; $table = "to do.txt"; $text = "Memo first payment Varley.docx" }
    else { $share = "$server\IT"; $table = "Open tickets.csv"; $text = "File server.rtf" }
{% else %}
    if ($name -eq "bob") { $share = "$server\Finance"; $table = "Royalties.csv"; $text = "Notes for Simon.rtf" }
    else { $share = "$server\Editorial"; $table = "Deadlines.csv"; $text = "Notes on chapter 4.rtf" }
{% endif %}
    $sid = (New-Object System.Security.Principal.NTAccount($user)).Translate([System.Security.Principal.SecurityIdentifier]).Value
    # S-1-5-32-559 is "Performance Log Users". Its members may run scheduled tasks, and nothing else of use.
    net localgroup (Get-LocalGroup -SID "S-1-5-32-559").Name $user /add 2>$null | Out-Null
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 4) -StartWhenAvailable `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $work = @(
        @("Read the table", 1, 16, "notepad.exe", "`"$share\$table`""),
        @("Work on the text", 2, 27, "C:\Program Files\Windows NT\Accessories\wordpad.exe", "`"$share\$text`""),
        @("Copy of the folder", 3, 45, "cmd.exe", "/c robocopy `"$share`" `"%USERPROFILE%\Documents\Work`" /E /R:1 /W:5"))
    foreach ($w in $work) {
        $when = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes($w[1]) -RepetitionInterval (New-TimeSpan -Minutes $w[2])
        Register-ScheduledTask -TaskPath "\Office\" -TaskName $w[0] -Trigger $when -Settings $settings -Force `
            -Action (New-ScheduledTaskAction -Execute $w[3] -Argument $w[4]) `
            -User $user -Password {{ node.config.credentials.password | ps_q }} -ErrorAction Stop | Out-Null
    }
    Write-Host "[+] office-day: $user ($sid) works with $share"
    Unregister-ScheduledTask -TaskName LabForgeOfficeDay -Confirm:$false
} catch {
    Write-Host ("[!] office-day: " + $_ + "; trying again in two minutes")
}
Stop-Transcript | Out-Null
'@ | Set-Content -Encoding ASCII C:\Labforge\office-day.ps1 -ErrorAction Stop
$again = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName LabForgeOfficeDay -Trigger $again -Force -User SYSTEM -RunLevel Highest -ErrorAction Stop `
    -Action (New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -ExecutionPolicy Bypass -File C:\Labforge\office-day.ps1") | Out-Null
{%- else %}
throw "office-day needs a domain controller with the office-staff or harbour-staff role"
{%- endif %}
""",
    ),
    "harbour-staff": _pwsh(
        "harbour-staff",
        "The people of a made-up port authority and the share of its IT department, on the domain controller",
        '# harbour-staff: created by the AD-Domain-Services stage that runs after the restart.' + "\n",
    ),
    "harbour-pc": _pwsh(
        "harbour-pc",
        "A computer of the port authority: Bob's holds the finance files, Alice's has 7-Zip, and Alice is an administrator on both. Goes before domain-joined",
        r"""
& {
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force C:\Labforge | Out-Null

# Record new programs, and new and changed scheduled tasks ("Process Creation" and "Other Object Access
# Events", in any language).
foreach ($guid in "{0CCE922B-69AE-11D9-BED3-505054503030}", "{0CCE9227-69AE-11D9-BED3-505054503030}") {
    auditpol /set /subcategory:"$guid" /success:enable | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "harbour-pc: could not turn on auditing for $guid" }
}
# IT looks after the computers from a distance: the remote registry, and "Remote Scheduled Tasks
# Management" by its language-independent name.
Set-Service -Name RemoteRegistry -StartupType Automatic
Start-Service -Name RemoteRegistry
Get-NetFirewallRule -Group "@FirewallAPI.dll,-33252" | Set-NetFirewallRule -Enabled True -Profile Any
{%- if node.config.credentials.username == "bob" %}

@'
__HARBOUR_FILES__
'@ | Set-Content -Encoding ASCII C:\Labforge\finance-files.b64
@'
# Writes Bob's finance files, with dates that fit today. It runs when Windows starts and once a day, and
# does something only after three days, so the files never grow too old for the story.
$ErrorActionPreference = "Stop"
$mark = "C:\Labforge\finance-files.txt"
$folder = "C:\Users\Public\Documents\Finance"
if ((Test-Path $mark) -and (Get-Item $mark).LastWriteTime -gt (Get-Date).AddDays(-3) -and (Get-Item $mark).LastWriteTime -lt (Get-Date).AddDays(1)) { exit 0 }
Add-Type -AssemblyName System.IO.Compression
$now = Get-Date
$english = [Globalization.CultureInfo]::InvariantCulture
function Get-WorkDay([int]$Ago) {
    $d = $now.AddDays(-$Ago)
    while ($d.DayOfWeek -in "Saturday", "Sunday") { $d = $d.AddDays(-1) }
    $d
}
$budget = $now.AddDays(-60).Year + 1
$fill = [Text.RegularExpressions.MatchEvaluator]{
    param($m)
    $n = [int]$m.Groups[2].Value
    $text = switch -CaseSensitive ($m.Groups[1].Value) {
        "D" { (Get-WorkDay $n).ToString("d MMMM yyyy", $english) }
        "I" { (Get-WorkDay $n).ToString("yyyy-MM-dd", $english) }
        "F" { $now.AddDays($n).ToString("d MMMM yyyy", $english) }
        "M" { $now.AddDays(1 - $now.Day).AddMonths(-$n).ToString("MMMM", $english) }
        "Y" { [string]($budget - $n) }
        "Z" { [string]$now.AddDays(-$n).Year }
    }
    if ($m.Groups[3].Length) { $text.PadRight($m.Length) } else { $text }
}
function Set-Dates([string]$Text) { [regex]::Replace($Text, "@([DIFMYZ])(\d+)@(~*)", $fill) }
function Read-Entry($Entry) {
    $in = $Entry.Open(); $out = New-Object IO.MemoryStream
    try { $in.CopyTo($out); , $out.ToArray() } finally { $in.Dispose() }
}
# One byte is one letter here, in both directions. All the marks are plain letters.
$bytes = [Text.Encoding]::GetEncoding(28591)
$data = [Convert]::FromBase64String(((Get-Content C:\Labforge\finance-files.b64) -join ""))
$zip = New-Object IO.Compression.ZipArchive((New-Object IO.MemoryStream(, $data)))
$work = @{}
foreach ($e in $zip.Entries) { $work[$e.FullName] = Read-Entry $e }
New-Item -ItemType Directory -Force $folder | Out-Null
# The names carry dates too, so the earlier set goes first.
Get-Content $mark -ErrorAction SilentlyContinue | Where-Object { $_ } | ForEach-Object { Remove-Item -LiteralPath "$folder\$_" -Force -ErrorAction SilentlyContinue }
$names = @()
$i = 0
foreach ($line in $bytes.GetString($work["ages.txt"]) -split "`r`n") {
    $ago, $mask = $line -split "\|", 2
    $name = Set-Dates $mask
    $content = $work[$mask]
    if ($name -match "\.(docx|xlsx)$") {
        # Office files are zip files themselves.
        $old = New-Object IO.Compression.ZipArchive((New-Object IO.MemoryStream(, $content)))
        $store = New-Object IO.MemoryStream
        $new = New-Object IO.Compression.ZipArchive($store, [IO.Compression.ZipArchiveMode]::Create, $true)
        foreach ($part in $old.Entries) {
            $raw = $bytes.GetBytes((Set-Dates $bytes.GetString((Read-Entry $part))))
            $to = $new.CreateEntry($part.FullName).Open()
            $to.Write($raw, 0, $raw.Length); $to.Dispose()
        }
        $new.Dispose(); $old.Dispose()
        $content = $store.ToArray()
    } else {
        $content = $bytes.GetBytes((Set-Dates $bytes.GetString($content)))
    }
    $path = "$folder\$name"
    [IO.File]::WriteAllBytes($path, $content)
    $when = (Get-WorkDay ([int]$ago)).Date.AddHours(9 + ($i * 2) % 8).AddMinutes(($i * 17 + 6) % 60)
    $file = Get-Item -LiteralPath $path
    $file.CreationTime = $when.AddMinutes(-40)
    $file.LastWriteTime = $when
    $names += $name
    $i++
}
Set-Content -Path $mark -Value $names -Encoding ASCII
'@ | Set-Content -Encoding ASCII C:\Labforge\finance-files.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\Labforge\finance-files.ps1
if ($LASTEXITCODE -ne 0) { throw "harbour-pc: the finance files were not written" }
Register-ScheduledTask -TaskName LabForgeFinanceFiles -Force -User SYSTEM -RunLevel Highest `
    -Trigger (New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -Daily -At "06:10") `
    -Action (New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -ExecutionPolicy Bypass -File C:\Labforge\finance-files.ps1") | Out-Null
{%- else %}

if (-not (Test-Path "C:\Program Files\7-Zip\7z.exe")) {
    $ProgressPreference = "SilentlyContinue"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $msi = "$env:TEMP\7zip.msi"
    Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/ip7z/7zip/releases/download/24.09/7z2409-x64.msi" -OutFile $msi
    if ((Get-FileHash $msi -Algorithm SHA256).Hash -ne "ec6af1ea0367d16dde6639a89a080a524cebc4d4bedfe00ed0cac4b865a918d8") { throw "harbour-pc: the 7-Zip download is not the expected file" }
    $p = Start-Process msiexec.exe -Wait -PassThru -ArgumentList "/i `"$msi`" /qn /norestart"
    if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw "harbour-pc: 7-Zip setup ended with code $($p.ExitCode)" }
}
{%- endif %}

# Alice's account is known here only after this computer has joined the domain and restarted, so a task
# asks every two minutes until it can make her an administrator.
@'
Start-Transcript -Path C:\Labforge\harbour-pc.log -Append | Out-Null
try {
    if ((Get-CimInstance Win32_ComputerSystem).Domain -ne "labforge.local") { throw "not in the domain yet" }
    $sid = (New-Object System.Security.Principal.NTAccount("LABFORGE\alice")).Translate([System.Security.Principal.SecurityIdentifier]).Value
    $group = (Get-LocalGroup -SID "S-1-5-32-544").Name
    net localgroup $group LABFORGE\alice /add 2>$null | Out-Null
    if (-not ((net localgroup $group) -match "LABFORGE\\alice")) { throw "alice is not an administrator yet" }
    Write-Host "[+] harbour-pc: LABFORGE\alice ($sid) is an administrator here"
    Unregister-ScheduledTask -TaskName LabForgeHarbourPc -Confirm:$false
} catch {
    Write-Host ("[!] harbour-pc: " + $_ + "; trying again in two minutes")
}
Stop-Transcript | Out-Null
'@ | Set-Content -Encoding ASCII C:\Labforge\harbour-pc.ps1
$again = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 2)
Register-ScheduledTask -TaskName LabForgeHarbourPc -Trigger $again -Force -User SYSTEM -RunLevel Highest `
    -Action (New-ScheduledTaskAction -Execute powershell.exe -Argument "-NoProfile -ExecutionPolicy Bypass -File C:\Labforge\harbour-pc.ps1") | Out-Null
}
""".replace("__HARBOUR_FILES__", harbour_files.payload()),
    ),
    "project-share": _pwsh(
        "project-share",
        "A Projects share on the domain controller with one made-up secret file",
        '# project-share: created by the AD-Domain-Services stage that runs after the restart.' + "\n",
    ),
    "affiliate-accounts": _pwsh(
        "affiliate-accounts",
        "Marker (AD-Domain-Services creates the VPN's login, with too many rights)",
        '# affiliate-accounts: created by the AD-Domain-Services stage that runs after the restart.' + "\n",
    ),
    "weak-ad-accounts": _pwsh(
        "weak-ad-accounts",
        "Marker (AD-Domain-Services plants the weak accounts once the domain is up)",
        '# weak-ad-accounts: created by the AD-Domain-Services stage that runs after the restart.' + "\n",
    ),
    "DNS": _pwsh(
        "DNS",
        "Marker (DNS comes with AD-Domain-Services)",
        '# DNS: bundled with AD DS install.' + "\n",
    ),
    "lure-site-name": _pwsh(
        "lure-site-name",
        "Makes the name news-reader.example lead to the lab's machine with the lure-web-host role",
        r"""
{%- set hosts = (topology.nodes | selectattr("config.roles", "defined") | list) %}
{%- for other in hosts if "lure-web-host" in other.config.roles %}
$file = "$env:SystemRoot\System32\drivers\etc\hosts"
$line = {{ (other.config.ip ~ " news-reader.example") | ps_q }}
$keep = @(Get-Content $file -ErrorAction SilentlyContinue | Where-Object { $_ -notmatch "news-reader\.example" })
Set-Content -Path $file -Value ($keep + $line) -Encoding ASCII -ErrorAction Stop
ipconfig /flushdns | Out-Null
{%- endfor %}
""",
    ),
}

# Role names used by a bundled template that are really just a more specific name for an
# installer above. Without these, the role silently gets no installer at all (it falls through to
# the "no curated installer" stub) even though the near-identical bare name works fine — this bit
# both the dfir-lab ('splunk-enterprise@9.3.0', only 'splunk' was registered) and telecom-ad-rts
# ('pfsense-emulator', only 'pfsense' was registered; red-team-range's firewall already used
# 'pfsense' correctly, same stand-in box, same intent).
LINUX_INSTALLERS["pfsense-emulator"] = LINUX_INSTALLERS["pfsense"]


def linux_snippet(role_id: str) -> RoleSnippet | None:
    return LINUX_INSTALLERS.get(role_id)


def windows_snippet(role_id: str) -> RoleSnippet | None:
    return WINDOWS_INSTALLERS.get(role_id)


__all__ = [
    "LINUX_INSTALLERS",
    "WINDOWS_INSTALLERS",
    "RoleSnippet",
    "linux_snippet",
    "windows_snippet",
]

"""The WiFi Lab template targets VMware: USB passthrough lands in vmx keys, and
each of its two AP nodes (Realtek ap-target, AltoBeam ap-second) gets its own
chipset-specific kernel upgrade + reboot ahead of provisioning."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from labforge_schema import LabConfig

from labforge_core.provisioners import role_installers
from labforge_core.services.generator import generate_artifacts

TEMPLATE = Path(__file__).resolve().parents[3] / "packages" / "schema" / "templates" / "wifi-lab.json"


def _artifacts():
    return generate_artifacts(LabConfig.model_validate(json.loads(TEMPLATE.read_text(encoding="utf-8"))))


def test_wifi_lab_uses_vmware_with_usb_autoconnect():
    vf = _artifacts().vagrantfile
    assert "m.vm.provider :vmware_desktop" in vf
    assert 'v.vmx["usb.autoConnect.device0"] = "0x007a:0x888b"' in vf
    assert 'v.vmx["usb.autoConnect.device0"] = "0x0e8d:0x7610"' in vf
    # VirtualBox-only attributes must not leak into the VMware provider block
    assert "v.memory" not in vf and "usbfilter" not in vf


def test_each_ap_node_gets_its_own_kernel_upgrade_reboot():
    # Two real APs now, two different chipsets: ap-target (Realtek) needs the
    # backports-kernel path, ap-second (AltoBeam) needs the original
    # kernel-upgrade path — each gets its own reboot block.
    vf = _artifacts().vagrantfile
    assert vf.count('type: "shell", privileged: true, reboot: true') == 2
    ap_target = vf.split('config.vm.define "ap-target"')[1].split("config.vm.define")[0]
    assert "backports-kernel-upgrade" in ap_target
    ap_second = vf.split('config.vm.define "ap-second"')[1].split("config.vm.define")[0]
    assert "kernel-upgrade" in ap_second
    assert "backports-kernel-upgrade" not in ap_second


def test_ap_second_provisioner_builds_the_combo_driver():
    # The AltoBeam combo-driver role lives on ap-second now, not ap-target.
    script = _artifacts().provisioner_scripts["provision_ap-second.sh"]
    assert "wifi_bt_comb=1" in script
    assert "CONFIG_ATBM_BLE_WIFI_PLATFORM=y" in script
    assert "380838e871c793ff4feb19bd584d9508b162b835" in script


def test_the_driver_patch_applies_to_files_with_windows_line_endings():
    # Upstream uses CRLF and the stored patch LF, so a plain `git apply` is refused.
    script = _artifacts().provisioner_scripts["provision_ap-second.sh"]
    assert "apply --ignore-whitespace /tmp/atbm-kernel-6.1.patch" in script


def test_a_short_network_fault_does_not_end_the_build():
    vf = _artifacts().vagrantfile
    assert vf.count("download did not work, trying again") == 2
    assert vf.count("&& exit 0") == 2
    for script in _artifacts().provisioner_scripts.values():
        assert 'Acquire::Retries "8";' in script


def _downloads(tmp_path, body: str, apt: str, curl: str = 'echo "$@"') -> subprocess.CompletedProcess:
    """Run the download functions of a real script with a made up apt-get and curl."""
    script = next(text for name, text in _artifacts().provisioner_scripts.items() if "ap-target" in name)
    functions = script[script.index("apt-get() {"):script.index("# Hostname")].replace("/run/labforge-no-network", str(tmp_path / "gone"))
    for name, text in (("apt-get", apt), ("curl", curl), ("sleep", "exit 0")):
        (tmp_path / name).write_text(f"#!/bin/bash\n{text}\n")
        (tmp_path / name).chmod(0o755)
    return subprocess.run(["bash", "-c", f"set -e\n{functions}\n{body}"], capture_output=True, text=True,
                          env={"PATH": f"{tmp_path}:/usr/bin:/bin", "N": str(tmp_path / "n")}, timeout=60)


def test_apt_starts_again_only_when_the_network_was_the_problem(tmp_path):
    count = 'echo x >> "$N"; tries=$(wc -l < "$N"); '
    refused = count + '[ "$tries" -ge 4 ] && exit 0; echo "E: Failed to fetch http://x connect (111: Connection refused)" >&2; exit 100'
    done = _downloads(tmp_path, "apt-get install -y iw; echo installed", refused)
    assert done.returncode == 0 and "installed" in done.stdout
    assert (tmp_path / "n").read_text().count("x") == 4

    (tmp_path / "n").unlink()
    done = _downloads(tmp_path, "apt-get install -y nosuch; echo installed", count + 'echo "E: Unable to locate package nosuch" >&2; exit 100')
    assert done.returncode == 100 and "installed" not in done.stdout
    assert (tmp_path / "n").read_text().count("x") == 1

    (tmp_path / "n").unlink()
    gone = count + 'echo "E: Failed to fetch http://x" >&2; exit 100'
    done = _downloads(tmp_path, "apt-get install -y iw || true; apt-get install -y iw", gone)
    assert done.returncode == 100
    assert (tmp_path / "n").read_text().count("x") == 11


def test_only_internet_addresses_are_tried_again(tmp_path):
    done = _downloads(tmp_path, "curl -s https://example.com/a; curl -s https://localhost:55000/; curl -s http://fw01/", "exit 0")
    far, near, lab = done.stdout.splitlines()
    assert "--retry-connrefused" in far
    assert near == "-s https://localhost:55000/" and lab == "-s http://fw01/"


def test_one_unknown_package_does_not_stop_the_kali_adapter_setup():
    script = _artifacts().provisioner_scripts["provision_kali-wifi.sh"]
    assert "firmware-mediatek" in script
    assert 'apt-get install -y "$p"' in script


def test_ap_target_provisioner_builds_the_realtek_driver():
    script = _artifacts().provisioner_scripts["provision_ap-target.sh"]
    assert "rtl8188fufw.bin" in script
    assert "rtl8xxxu" in script
    assert "kelebek333" in script


def test_portable_vmware_boxes_choose_current_native_architecture():
    vf = _artifacts().vagrantfile
    assert vf.count("m.vm.box_architecture = box_architecture") == 5
    assert 'when "x86_64", "amd64", "x64"\n    "amd64"' in vf
    assert 'when "arm64", "aarch64"\n    "arm64"' in vf


def test_kali_wifi_gets_the_attack_tooling_topup():
    script = _artifacts().provisioner_scripts["provision_kali-wifi.sh"]
    for pkg in ("hcxdumptool", "hcxtools", "mdk4", "eaphammer", "hostapd-wpe"):
        assert pkg in script


def test_vmware_gui_node_gets_both_cursor_fixes():
    vf = _artifacts().vagrantfile
    assert 'v.vmx["mks.enable3d"] = "FALSE"' in vf
    assert 'v.vmx["mks.noHostCursor"] = "TRUE"' in vf
    kali_script = _artifacts().provisioner_scripts["provision_kali-wifi.sh"]
    assert "20-swcursor.conf" in kali_script
    assert 'Option "SWcursor" "true"' in kali_script


def test_the_adapters_own_interface_is_used_when_there_are_two():
    # `iw dev` lists the newest interface first, and the OWE-transition scenario adds wlan01 to wlan0.
    listing = "phy#0\n\tInterface wlan01\n\t\ttype AP\n\tInterface mon.wlan0\n\tInterface wlan0\n\t\ttype AP\n"
    script = f"iw() {{ printf '%s' '{listing}'; }}\n{role_installers._WIFI_IFACE}echo $IFACE"
    done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], capture_output=True, text=True, check=True)
    assert done.stdout == "wlan0\n"
    for role in ("hostapd", "hostapd-second", "wifi-client", "captive-portal"):
        assert role_installers._WIFI_IFACE in role_installers.LINUX_INSTALLERS[role].script


def test_every_machine_has_checks():
    assert set(_artifacts().verify_scripts) == {"kali-wifi", "ap-target", "ap-second", "radius", "siem"}


def test_the_capture_keeps_trying_until_the_access_point_is_up():
    for role in ("hostapd", "hostapd-second"):
        unit = role_installers.LINUX_INSTALLERS[role].script.split("labforge-wifi-capture.service <<EOF")[1]
        unit, service = unit.split("EOF")[0].split("[Service]")
        assert "StartLimitIntervalSec=0" in unit and "RestartSec=3" in service


def test_an_access_point_broadcasts_again_when_its_adapter_is_plugged_back_in():
    for host in ("ap-target", "ap-second"):
        script = _artifacts().provisioner_scripts[f"provision_{host}.sh"]
        rule = script.split("90-labforge-ap.rules <<EOF\n")[1].split("EOF")[0]
        # Only the adapter's own interface: the scenarios add and remove a second one.
        assert 'ACTION=="add"' in rule and 'KERNEL=="$IFACE"' in rule
        # try-restart leaves an access point alone that was stopped on purpose.
        assert "try-restart hostapd.service" in rule
        assert script.index("90-labforge-ap.rules") < script.index("systemctl enable --now hostapd")


def _hears(tmp_path, kind: str, scan: str) -> str:
    import yaml

    pack = Path(role_installers.__file__).parents[1] / "packs" / "library" / "wifi-kali-ready" / "pack.yaml"
    check = next(c for c in yaml.safe_load(pack.read_text())["verify"] if c["name"] == "Kali hears Wi-Fi networks")
    iw = f'case "$*" in dev) echo "Interface wlan9";; *info) echo "type {kind}";; *scan) {scan};; esac'
    for name, text in (("iw", iw), ("ip", "exit 0"), ("sleep", "exit 0")):
        (tmp_path / name).write_text(f"#!/bin/bash\n{text}\n")
        (tmp_path / name).chmod(0o755)
    return subprocess.run(["sh", "-c", check["command"]], capture_output=True, text=True,
                          env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, timeout=30).stdout


def test_prove_it_notices_an_adapter_that_receives_nothing(tmp_path):
    assert _hears(tmp_path, "managed", "echo 'BSS a'; echo 'BSS b'") == "hears 2 networks\n"
    assert "unplug this adapter" in _hears(tmp_path, "managed", "exit 0")
    # Slow is not deaf either: a scan of both bands takes 17 seconds on some adapters.
    pack = Path(role_installers.__file__).parents[1] / "packs" / "library" / "wifi-kali-ready" / "pack.yaml"
    assert "timeout 35 iw dev" in pack.read_text()
    # A scan that fails is not a deaf adapter, so it gives its own reason.
    busy = _hears(tmp_path, "managed", "echo 'command failed: Device or resource busy (-16)' >&2; exit 240")
    assert busy == "the scan failed (240): command failed: Device or resource busy (-16)\n"


def test_the_exercise_uses_the_adapter_and_not_hostapds_own_interface(tmp_path):
    # On some adapters hostapd adds mon.wlan0, which sorts before wlan0 and goes away when hostapd stops.
    (tmp_path / "iw").write_text("#!/bin/sh\nprintf 'Interface mon.wlan0\\nInterface wlan0\\n'\n")
    (tmp_path / "iw").chmod(0o755)
    root = Path(role_installers.__file__).parents[2]
    steps = (root.parents[1] / "scripts" / "e2e" / "steps" / "wifi-lab.json").read_text().replace('\\"', '"')
    pack = (root / "labforge_core" / "packs" / "library" / "wifi-kali-ready" / "pack.yaml").read_text()
    picks = re.findall(r"W=(\$\(iw dev .*?head -1\))", steps + pack)
    assert len(picks) >= 8
    for pick in set(picks):
        out = subprocess.run(["sh", "-c", f"echo {pick}"], capture_output=True, text=True,
                             env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, timeout=10).stdout
        assert out == "wlan0\n", pick


class _Chip:
    """The Realtek chip as read on a real one: the driver can only start it when it is off."""

    def __init__(self):
        self.regs = {0x03: 0x14, 0x05: 0x01, 0x1F: 0x07, 0x4E: 0x80, 0x80: 0x05, 0xC4: 0x47}

    def read(self, address):
        return self.regs.get(address, 0)

    def write(self, address, value):
        self.regs[address] = value & 0xFF
        if address == 0x05 and value & 0x02:
            self.regs[address] &= ~0x03


def _starter(tmp_path, monkeypatch, chip, broken=False):
    script: dict = {"__name__": "labforge_rtl_up"}
    exec(compile(role_installers._RTL_UP, "labforge-rtl-up", "exec"), script)
    wlan, ran = tmp_path / "wlan0", []

    def run(*command):
        ran.append(command[0])
        if command[0] == "modprobe" and not chip.read(0x05) & 0x01 and not broken:
            wlan.touch()

    real_open = open
    script.update(WLAN=str(wlan), adapter=lambda: "/dev/bus/usb/001/002", run=run,
                  switch_off_adapter=lambda _node: script["switch_off"](chip.read, chip.write),
                  open=lambda _path, mode: real_open(tmp_path / "lock", mode))
    monkeypatch.setattr(script["time"], "sleep", lambda _seconds: None)
    return script["main"], ran


def test_an_adapter_that_is_still_on_is_switched_off_and_started_again(tmp_path, monkeypatch):
    # Seen on a real one: the chip was still on from the lab before, and every start ended in "Failed power on".
    chip = _Chip()
    main, ran = _starter(tmp_path, monkeypatch, chip)
    assert main() == 0
    assert ran == ["modprobe", "rmmod", "modprobe"]
    # What the real chip read after the same steps: radio off, processor stopped, suspended.
    assert (chip.regs[0x03], chip.regs[0x05], chip.regs[0x1F], chip.regs[0xC4]) == (0x10, 0x08, 0, 0x57)
    assert main() == 0 and len(ran) == 3  # already up: nothing is touched


def test_an_adapter_that_is_off_starts_without_a_reset_and_a_dead_one_ends(tmp_path, monkeypatch):
    chip = _Chip()
    chip.regs[0x05] = 0
    main, ran = _starter(tmp_path, monkeypatch, chip)
    assert main() == 0 and ran == ["modprobe"]
    (tmp_path / "wlan0").unlink()
    main, ran = _starter(tmp_path, monkeypatch, chip, broken=True)
    assert main() == 1 and ran == ["modprobe", "rmmod", "modprobe", "rmmod", "modprobe"]


def test_the_access_point_starts_the_adapter_itself_after_a_restart():
    script = role_installers.LINUX_INSTALLERS["rtl8188fu-wifi-driver"].script
    assert "ExecStartPre=-/usr/local/sbin/labforge-rtl-up" in script


def test_the_firmware_is_there_before_the_new_kernel_loads_the_driver():
    vagrantfile = _artifacts().vagrantfile
    step = vagrantfile.split('"backports-kernel-upgrade"')[1].split("SCRIPT'\n")[1].split("SCRIPT\n")[0]
    assert step.index("/lib/firmware/rtlwifi/rtl8188fufw.bin") < step.index("exit 0")
    assert "labforge-rtl-up" in vagrantfile.split('config.vm.define "ap-target"')[1].split('"usb-radio-recover"')[1]


def test_an_access_point_gets_its_settings_even_if_the_adapter_comes_later():
    for role in ("hostapd", "hostapd-second"):
        missing = role_installers.LINUX_INSTALLERS[role].script.split("No wireless interface found yet")[1].split("\nfi\n")[0]
        assert "IFACE=wlan0" in missing and "exit" not in missing


def test_curl_starts_again_when_the_connection_was_cut(tmp_path):
    # archive.apache.org, 29 December: "SSL_connect: Connection reset by peer", which --retry does not cover.
    count = 'echo x >> "$N"; tries=$(wc -l < "$N"); '
    done = _downloads(tmp_path, "curl https://example.org/a", "exit 0", count + '[ "$tries" -ge 3 ] && { echo body; exit 0; }; exit 35')
    assert (done.returncode, done.stdout.strip()) == (0, "body")
    for code, tries in ((35, 4), (22, 1)):
        (tmp_path / "n").unlink()
        done = _downloads(tmp_path, "curl https://example.org/a", "exit 0", count + f"exit {code}")
        assert done.returncode == code and (tmp_path / "n").read_text().count("x") == tries

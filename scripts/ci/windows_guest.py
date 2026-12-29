"""Run a LabForge Windows setup script in a real Windows guest on a Linux runner (dockur/windows, KVM).

GitHub has no VMware, so this stands in for one Windows machine of a lab: the guest is renamed and
restarted, as Vagrant does, and then runs the script LabForge wrote for that machine.
"""

from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

NET = "lf-guest"
KALI = "lf-guest-kali"

# First logon. The guest has its own address, so that one goes in place of the lab's.
FIRST_BOOT = r"""
$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' })[0].IPAddress
New-Item -ItemType Directory -Force C:\Labforge | Out-Null
# The clock of the guest runs on UTC, and Kerberos refuses a machine that is hours off.
tzutil /s UTC
@STATIC@
(Get-Content -Raw C:\OEM\setup.ps1).Replace('@LAB_IP@', $ip) | Set-Content -Encoding UTF8 C:\Labforge\setup.ps1
# The Vagrant boxes come with WinRM on.
Enable-PSRemoting -Force -SkipNetworkProfileCheck | Out-Null
Get-NetFirewallRule -Name 'WINRM-HTTP-In-TCP*' | Set-NetFirewallRule -Enabled True -RemoteAddress Any
# In the lab the other machines are on the guest's own subnet. Here the container forwards them to it.
Get-NetFirewallRule -Group '@FirewallAPI.dll,-28502' | Set-NetFirewallRule -RemoteAddress Any
'@HOLD@schtasks /delete /tn LabForgeSetup /f
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Labforge\setup.ps1' | Set-Content -Encoding ASCII C:\Labforge\setup.cmd
schtasks /create /tn LabForgeSetup /sc onstart /ru SYSTEM /rl HIGHEST /tr C:\Labforge\setup.cmd /f
'(netsh advfirewall show currentprofile & netstat -ano -p tcp | findstr LISTENING | findstr /r ":88 :135 :139 :389 :445 :5985"
wevtutil qe Security /c:4 /rd:true /f:text /q:"*[System[(EventID=4625)]]"
powershell -NoProfile -Command "Get-NetFirewallPortFilter -Protocol TCP | Where-Object LocalPort -eq 445 | Get-NetFirewallRule | ForEach-Object { $a = $_ | Get-NetFirewallAddressFilter; $_.Name, $_.Direction, $_.Enabled, $_.Profile, $_.Action, $a.RemoteAddress -join [char]32 }") > C:\Labforge\net.log 2>&1
for %%f in (provision.log ad-stage2.log ad-ready.flag net.log) do copy /y C:\Labforge\%%f \\host.lan\Data\' | Set-Content -Encoding ASCII C:\Labforge\logs.cmd
schtasks /create /tn LabForgeLogs /sc minute /mo 1 /ru SYSTEM /tr C:\Labforge\logs.cmd /f
Rename-Computer -NewName @HOSTNAME@ -Force
Restart-Computer -Force
"""


# A guest with an address of its own on the lab's network, instead of one behind its container.
STATIC = r"""
$nic = (Get-NetAdapter -Physical | Sort-Object ifIndex)[0]
Set-NetIPInterface -InterfaceIndex $nic.ifIndex -Dhcp Disabled
Get-NetIPAddress -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Remove-NetIPAddress -Confirm:$false
New-NetIPAddress -InterfaceIndex $nic.ifIndex -IPAddress @IP@ -PrefixLength 24 -DefaultGateway @GATEWAY@ | Out-Null
Set-DnsClientServerAddress -InterfaceIndex $nic.ifIndex -ServerAddresses 1.1.1.1, 8.8.8.8
Set-NetConnectionProfile -InterfaceIndex $nic.ifIndex -NetworkCategory Private -ErrorAction SilentlyContinue
# The Vagrant boxes let their local administrator use C$ over the network.
reg add HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System /v LocalAccountTokenFilterPolicy /t REG_DWORD /d 1 /f
Get-NetFirewallRule -Group "@FirewallAPI.dll,-28502" | Set-NetFirewallRule -Enabled True -Profile Any
"""
# Its setup waits until the test says so, as Vagrant builds the machines in the lab's order.
HOLD = r""":wait
if not exist C:\Labforge\go (ping -n 6 127.0.0.1 >nul & goto wait)
"""
# In the container: a bridge with the container's place on the lab's network and the guest's adapter.
BRIDGED = """set -e
dev=$(ip -o -4 addr | awk -v a="$LAB_IP/" 'index($4, a) == 1 {print $2; exit}')
ip addr flush dev "$dev"
ip route replace default via "$WAY_OUT"
ip link add labbr type bridge
ip tuntap add labtap mode tap
ip link set "$dev" master labbr
ip link set labtap master labbr
ip link set labbr up; ip link set labtap up; ip link set "$dev" up
exec /usr/bin/tini -s /run/entry.sh
"""
# The image keeps file sharing (139 and 445) from outside for its own shared folder. In the lab the
# other machines reach the guest's. The guest still gets to the shared folder.
OPEN_FILE_SHARING = """for port in 139 445; do
  iptables -t nat -D QEMU_DNAT -p tcp --dport $port -m comment --comment QEMU_DNAT -j RETURN || exit 1
done
"""
# What is on the guest's screen, asked from the emulator.
PICTURE = """set -e
sock=$(find /run /dev/shm /tmp -name monitor.sock 2>/dev/null | head -1)
rm -f /tmp/screen.png
(echo 'screendump /tmp/screen.png -f png'; sleep 3) | nc -N -U -w 5 "$sock" >/dev/null
test -s /tmp/screen.png
"""
PICTURES = Path("ci-pictures")
# A guest that shows nothing at all for this long does not come up any more (usual: under 15).
SILENT_MINUTES = 45


def sh(*argv: str, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, text=True, capture_output=True, check=False, **kw)


def kali(script: str, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    return sh("docker", "exec", "-i", KALI, "bash", "-s", input=script, timeout=timeout)


def as_the_app(checks: str) -> str:
    """The app runs the check scripts with sh, and dash is not bash: its echo changes backslashes."""
    return f"sh <<'END_OF_CHECKS'\n{checks}\nEND_OF_CHECKS\n"


def address(container: str) -> str:
    return sh("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", container).stdout.strip()


def make_network(subnet: str = "", gateway: str = "", kali_ip: str = "") -> str:
    """Create the test network and start Kali. Returns the runner's own address on it.

    With the lab's own subnet, every machine can have the address it has in the lab."""
    sh("docker", "network", "create", *(["--subnet", subnet, "--gateway", gateway] if subnet else []), NET)
    fixed = ["--ip", kali_ip] if kali_ip else []
    # Kali's nmap does not start without this right, which every virtual machine has.
    print(sh("docker", "run", "-d", "--name", KALI, "--network", NET, *fixed, "--cap-add", "NET_ADMIN", "kalilinux/kali-rolling", "sleep", "infinity").stderr)
    print(kali("apt-get update -qq && apt-get install -y -qq smbclient sudo iproute2 curl >/dev/null 2>&1; echo kali $?").stdout)
    return sh("docker", "network", "inspect", "-f", "{{(index .IPAM.Config 0).Gateway}}", NET).stdout.strip()


def text(path: Path) -> str:
    raw = path.read_bytes() if path.exists() else b""
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", errors="replace")


def play(steps: list[dict], on, records=None) -> list[str]:
    """Play the exercise of a lab. ``on(host, script)`` runs a script on one of its machines."""
    failed = []
    for step in steps:
        out = on(step["on_node"], step["command"]) if step.get("command") else None
        if records and out:
            records.save(step["on_node"], step["title"], step["command"], out.stdout + out.stderr)
        check, end = step["verify"], time.monotonic() + 120
        while not (good := on(check["on_node"], check["command"]).returncode == 0) and time.monotonic() < end:
            time.sleep(3)
        print("ok  " if good else "FAIL", step["title"], "" if good or out is None else (out.stdout + out.stderr)[-1500:])
        if not good:
            failed.append(step["title"])
    return failed


class Guest:
    def __init__(self, workdir: Path, *, version: str, hostname: str, setup: str, lab_ip: str, login: str, ram: str,
                 ip: str = "", bridged_to: str = "", iso: Path | None = None) -> None:
        """``bridged_to`` is the gateway of the lab's network: the guest itself then has the address ``ip``."""
        self.name, self.login = f"lf-guest-{hostname.lower()}", login
        oem, self.shared, storage = (workdir / hostname / d for d in ("oem", "shared", "storage"))
        for d in (oem, self.shared, storage):
            d.mkdir(parents=True, exist_ok=True)
        (oem / "setup.ps1").write_text(setup.replace(lab_ip, "@LAB_IP@"), encoding="utf-8-sig", newline="\r\n")
        static = STATIC.replace("@IP@", ip).replace("@GATEWAY@", bridged_to) if bridged_to else ""
        first = FIRST_BOOT.replace("@HOSTNAME@", hostname).replace("@STATIC@", static)
        if bridged_to:
            # The address may not be there yet when the script asks for it.
            first = first.replace("(Get-Content -Raw C:\\OEM\\setup.ps1).Replace('@LAB_IP@', $ip)",
                                  f"(Get-Content -Raw C:\\OEM\\setup.ps1).Replace('@LAB_IP@', '{ip}')")
        (oem / "first.ps1").write_text(first.replace("@HOLD@", HOLD if bridged_to else ""), encoding="utf-8", newline="\r\n")
        (oem / "install.bat").write_text(
            "powershell -NoProfile -ExecutionPolicy Bypass -File C:\\OEM\\first.ps1 > C:\\first.log 2>&1\r\n"
            "copy /y C:\\first.log \\\\host.lan\\Data\\first.log\r\n", encoding="ascii", newline="")
        if bridged_to:
            self._bridged(storage, oem, version, ram, ip, iso, hostname)
            return
        run = sh(
            "docker", "run", "-d", "--name", self.name, "--network", NET, *(["--ip", ip] if ip else []),
            "--device", "/dev/kvm", "--device", "/dev/net/tun",
            "--cap-add", "NET_ADMIN", "-e", f"VERSION={version}", "-e", f"RAM_SIZE={ram}", "-e", "CPU_CORES=3",
            "-e", "DISK_SIZE=40G", "-e", "RAM_CHECK=N", "-v", f"{storage}:/storage", "-v", f"{oem}:/oem",
            "-v", f"{self.shared}:/shared", "--stop-timeout", "120", "dockurr/windows:latest")
        if run.returncode:
            raise RuntimeError(run.stderr)
        self.ip = address(self.name)
        self.shares_files = False

    def _bridged(self, storage: Path, oem: Path, version: str, ram: str, ip: str, iso: Path | None, hostname: str) -> None:
        way_out = sh("docker", "network", "inspect", "-f", "{{(index .IPAM.Config 0).Gateway}}", "bridge").stdout.strip()
        mac = "52:54:00:6c:77:" + f"{int(ip.rsplit('.', 1)[1]):02x}"
        for argv in (
            ("docker", "create", "--name", self.name, "--device", "/dev/kvm", "--device", "/dev/net/tun",
             "--cap-add", "NET_ADMIN", "-e", f"VERSION={version}", "-e", f"RAM_SIZE={ram}", "-e", "CPU_CORES=2",
             "-e", "DISK_SIZE=40G", "-e", "RAM_CHECK=N", "-e", "NETWORK=N", "-e", "USERNAME=vagrant", "-e", "PASSWORD=vagrant",
             "-e", f"LAB_IP={ip}", "-e", f"WAY_OUT={way_out}", "-e",
             f"ARGUMENTS=-netdev tap,id=lab,ifname=labtap,script=no,downscript=no -device virtio-net-pci,netdev=lab,mac={mac}",
             "-v", f"{storage}:/storage", "-v", f"{oem}:/oem", *(["-v", f"{iso}:/boot.iso:ro"] if iso else []),
             "--stop-timeout", "60", "--entrypoint", "/bin/bash", "dockurr/windows:latest", "-c", BRIDGED),
            ("docker", "network", "connect", "--ip", ip, NET, self.name),
            ("docker", "start", self.name),
        ):
            done = sh(*argv)
            if done.returncode:
                raise RuntimeError(f"{hostname}: {done.stderr}")
        self.ip = ip
        self.shares_files = True

    def go(self) -> bool:
        """Let a bridged guest start its setup. False if it does not answer yet."""
        flag = self.shared.parent / "go"
        flag.write_text("go")
        return any(sh("smbclient", f"//{self.ip}/C$", "-t", "10", "-U", login, "-c", f"put {flag} Labforge/go").returncode == 0
                   for login in (self.login, "vagrant%vagrant"))

    def stop(self) -> None:
        sh("docker", "stop", self.name)

    def picture(self, label: str) -> None:
        """Keep the guest's screen, for a setup that stops without a word."""
        PICTURES.mkdir(exist_ok=True)
        to = PICTURES / f"{self.name}-{label}.png"
        made = sh("docker", "exec", self.name, "bash", "-c", PICTURE)
        if made.returncode == 0:
            made = sh("docker", "cp", f"{self.name}:/tmp/screen.png", str(to))
        print(f"{self.name} screen: {to if made.returncode == 0 else 'no picture ' + (made.stderr or made.stdout).strip()[:300]}", flush=True)

    def open_file_sharing(self) -> None:
        if not self.shares_files:
            # Refused until the container has set up its network.
            opened = sh("docker", "exec", self.name, "bash", "-c", OPEN_FILE_SHARING)
            self.shares_files = opened.returncode == 0
            print(f"{self.name} file sharing from outside: {'open' if self.shares_files else opened.stderr.strip()}", flush=True)

    def wait(self, minutes: int, done: str, marker: str = "") -> bool:
        """Wait until the file ``done`` exists in the guest and contains ``marker``."""
        start = time.monotonic()
        end, rounds, answer = start + minutes * 60, 0, ""
        while time.monotonic() < end:
            if (self.shared / done).exists() and marker in text(self.shared / done):
                # The guest can be done before the first round here, and the other machines need its files.
                self.open_file_sharing()
                if self.shares_files:
                    return True
            time.sleep(60)
            state = sh("docker", "inspect", "-f", "{{.State.Status}}, exit {{.State.ExitCode}}, out of memory: {{.State.OOMKilled}}", self.name)
            if state.returncode == 0 and state.stdout.startswith(("exited", "dead")):
                said = sh("docker", "logs", "--tail", "60", self.name)
                print(f"{self.name} stopped by itself: {state.stdout.strip()}\n{(said.stdout + said.stderr)[-5000:]}", flush=True)
                print(sh("free", "-m").stdout + sh("df", "-h", "/", "/mnt").stdout, flush=True)
                return False
            self.open_file_sharing()
            # Not every guest can write to the shared folder, so ask the guest over SMB as well.
            for name in ("provision.log", "ad-stage2.log", "ad-ready.flag", "ca-stage2.log", "net.log"):
                # From the runner itself: a lab may keep Kali away from its Windows machines.
                copy = self.shared.parent / name
                for login in (self.login, "vagrant%vagrant"):
                    got = sh("smbclient", f"//{self.ip}/C$", "-t", "10", "-U", login, "-c", f"get Labforge/{name} {copy}")
                    if got.returncode == 0 and copy.exists():
                        sh("sudo", "mv", str(copy), str(self.shared / name))
                        break
                    answer = (got.stdout + got.stderr).strip()
            names = ", ".join(sorted(p.name for p in self.shared.iterdir()))
            last = sh("docker", "logs", "--tail", "1", self.name)
            print(f"{time.strftime('%T')} {self.name} shared: [{names}] {(last.stdout + last.stderr).strip()[:160]}", flush=True)
            rounds += 1
            if not names and rounds % 10 == 0:
                print(f"{self.name} says nothing yet; asked over SMB: {answer[-300:]}", flush=True)
                self.picture(f"{rounds}-min")
            if not names and time.monotonic() - start > SILENT_MINUTES * 60:
                print(f"{self.name} said nothing for {SILENT_MINUTES} minutes, so it is given up", flush=True)
                break
        self.picture("end")
        return False

    def show_logs(self, logs: tuple[str, ...] = ("first.log", "provision.log", "ad-stage2.log", "ca-stage2.log")) -> None:
        for log in logs:
            if (self.shared / log).exists():
                whole = text(self.shared / log)
                print(f"===== {self.name} {log}\n{whole[-6000:]}")
                # A task that runs again and again pushes its first error out of the end of the log.
                early = dict.fromkeys(re.findall(r"(?m)^\[[!+]\] .*(?:\n(?!\*|\[).*){0,2}", whole[:-6000]))
                if early:
                    print(f"----- {self.name} {log}, messages before that\n" + "\n".join(early)[:4000])

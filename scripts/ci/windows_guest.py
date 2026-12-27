"""Run a LabForge Windows setup script in a real Windows guest on a Linux runner (dockur/windows, KVM).

GitHub has no VMware, so this stands in for one Windows machine of a lab: the guest is renamed and
restarted, as Vagrant does, and then runs the script LabForge wrote for that machine.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

NET = "lf-guest"
KALI = "lf-guest-kali"

# First logon. The guest has its own address, so that one goes in place of the lab's.
FIRST_BOOT = r"""
$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' })[0].IPAddress
New-Item -ItemType Directory -Force C:\Labforge | Out-Null
(Get-Content -Raw C:\OEM\setup.ps1).Replace('@LAB_IP@', $ip) | Set-Content -Encoding UTF8 C:\Labforge\setup.ps1
# The Vagrant boxes come with WinRM on.
Enable-PSRemoting -Force -SkipNetworkProfileCheck | Out-Null
Get-NetFirewallRule -Name 'WINRM-HTTP-In-TCP*' | Set-NetFirewallRule -Enabled True -RemoteAddress Any
'schtasks /delete /tn LabForgeSetup /f
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Labforge\setup.ps1' | Set-Content -Encoding ASCII C:\Labforge\setup.cmd
schtasks /create /tn LabForgeSetup /sc onstart /ru SYSTEM /rl HIGHEST /tr C:\Labforge\setup.cmd /f
'(netsh advfirewall show currentprofile & netstat -ano -p tcp | findstr LISTENING | findstr /r ":88 :135 :139 :389 :445 :5985"
wevtutil qe Security /c:4 /rd:true /f:text /q:"*[System[(EventID=4625)]]") > C:\Labforge\net.log 2>&1
for %%f in (provision.log ad-stage2.log ad-ready.flag net.log) do copy /y C:\Labforge\%%f \\host.lan\Data\' | Set-Content -Encoding ASCII C:\Labforge\logs.cmd
schtasks /create /tn LabForgeLogs /sc minute /mo 1 /ru SYSTEM /tr C:\Labforge\logs.cmd /f
Rename-Computer -NewName @HOSTNAME@ -Force
Restart-Computer -Force
"""


def sh(*argv: str, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, text=True, capture_output=True, check=False, **kw)


def kali(script: str, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    return sh("docker", "exec", "-i", KALI, "bash", "-s", input=script, timeout=timeout)


def address(container: str) -> str:
    return sh("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", container).stdout.strip()


def make_network(subnet: str = "", gateway: str = "", kali_ip: str = "") -> str:
    """Create the test network and start Kali. Returns the runner's own address on it.

    With the lab's own subnet, every machine can have the address it has in the lab."""
    sh("docker", "network", "create", *(["--subnet", subnet, "--gateway", gateway] if subnet else []), NET)
    fixed = ["--ip", kali_ip] if kali_ip else []
    print(sh("docker", "run", "-d", "--name", KALI, "--network", NET, *fixed, "kalilinux/kali-rolling", "sleep", "infinity").stderr)
    print(kali("apt-get update -qq && apt-get install -y -qq smbclient sudo iproute2 curl >/dev/null 2>&1; echo kali $?").stdout)
    return sh("docker", "network", "inspect", "-f", "{{(index .IPAM.Config 0).Gateway}}", NET).stdout.strip()


def text(path: Path) -> str:
    raw = path.read_bytes() if path.exists() else b""
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", errors="replace")


def play(steps: list[dict], on) -> list[str]:
    """Play the exercise of a lab. ``on(host, script)`` runs a script on one of its machines."""
    failed = []
    for step in steps:
        out = on(step["on_node"], step["command"]) if step.get("command") else None
        check, end = step["verify"], time.monotonic() + 120
        while not (good := on(check["on_node"], check["command"]).returncode == 0) and time.monotonic() < end:
            time.sleep(3)
        print("ok  " if good else "FAIL", step["title"], "" if good or out is None else (out.stdout + out.stderr)[-1500:])
        if not good:
            failed.append(step["title"])
    return failed


class Guest:
    def __init__(self, workdir: Path, *, version: str, hostname: str, setup: str, lab_ip: str, login: str, ram: str,
                 ip: str = "") -> None:
        self.name, self.login = f"lf-guest-{hostname.lower()}", login
        oem, self.shared, storage = (workdir / hostname / d for d in ("oem", "shared", "storage"))
        for d in (oem, self.shared, storage):
            d.mkdir(parents=True, exist_ok=True)
        (oem / "setup.ps1").write_text(setup.replace(lab_ip, "@LAB_IP@"), encoding="utf-8-sig", newline="\r\n")
        (oem / "first.ps1").write_text(FIRST_BOOT.replace("@HOSTNAME@", hostname), encoding="utf-8", newline="\r\n")
        (oem / "install.bat").write_text(
            "powershell -NoProfile -ExecutionPolicy Bypass -File C:\\OEM\\first.ps1 > C:\\first.log 2>&1\r\n"
            "copy /y C:\\first.log \\\\host.lan\\Data\\first.log\r\n", encoding="ascii", newline="")
        run = sh(
            "docker", "run", "-d", "--name", self.name, "--network", NET, *(["--ip", ip] if ip else []),
            "--device", "/dev/kvm", "--device", "/dev/net/tun",
            "--cap-add", "NET_ADMIN", "-e", f"VERSION={version}", "-e", f"RAM_SIZE={ram}", "-e", "CPU_CORES=3",
            "-e", "DISK_SIZE=40G", "-e", "RAM_CHECK=N", "-v", f"{storage}:/storage", "-v", f"{oem}:/oem",
            "-v", f"{self.shared}:/shared", "--stop-timeout", "120", "dockurr/windows:latest")
        if run.returncode:
            raise RuntimeError(run.stderr)
        self.ip = address(self.name)

    def wait(self, minutes: int, done: str, marker: str = "") -> bool:
        """Wait until the file ``done`` exists in the guest and contains ``marker``."""
        end = time.monotonic() + minutes * 60
        while time.monotonic() < end:
            if (self.shared / done).exists() and marker in text(self.shared / done):
                return True
            time.sleep(60)
            # Not every guest can write to the shared folder, so ask the guest over SMB as well.
            for name in ("provision.log", "ad-stage2.log", "ad-ready.flag"):
                # From the runner itself: a lab may keep Kali away from its Windows machines.
                copy = self.shared.parent / name
                got = sh("smbclient", f"//{self.ip}/C$", "-t", "10", "-U", self.login,
                         "-c", f"get Labforge/{name} {copy}")
                if got.returncode == 0 and copy.exists():
                    sh("sudo", "mv", str(copy), str(self.shared / name))
            names = ", ".join(sorted(p.name for p in self.shared.iterdir()))
            last = sh("docker", "logs", "--tail", "1", self.name)
            print(f"{time.strftime('%T')} shared: [{names}] {(last.stdout + last.stderr).strip()[:160]}", flush=True)
        return False

    def show_logs(self, logs: tuple[str, ...] = ("first.log", "provision.log", "ad-stage2.log")) -> None:
        for log in logs:
            if (self.shared / log).exists():
                print(f"===== {log}\n{text(self.shared / log)[-6000:]}")

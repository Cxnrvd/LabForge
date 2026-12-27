"""An Ubuntu 22.04 (or other cloud image) virtual machine (KVM) on the Docker network of a Windows guest test."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from windows_guest import NET, sh

IMAGE = "https://cloud-images.ubuntu.com/jammy/current/jammy-server-cloudimg-amd64.img"


def _run(*argv: str) -> None:
    done = sh(*argv)
    if done.returncode:
        raise RuntimeError(f"{argv}: {done.stdout}{done.stderr}")


class LinuxGuest:
    count = 0

    def __init__(self, workdir: Path, *, hostname: str, ip: str, gateway: str, ram_mb: int, cpus: int,
                 image: str = IMAGE) -> None:
        LinuxGuest.count += 1
        n, self.ip, self.hostname = LinuxGuest.count, ip, hostname
        workdir.mkdir(parents=True, exist_ok=True)
        base, self.key = workdir / image.rsplit("/", 1)[1], workdir / "key"
        if not base.exists():
            _run("curl", "-fsSL", "--retry", "3", "-o", str(base), image)
            _run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.key))
        here = workdir / hostname
        here.mkdir()
        disk, seed, self.pid = here / "disk.qcow2", here / "seed.img", here / "pid"
        _run("qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", str(base), str(disk), "25G")
        mac = f"52:54:00:6c:66:{n:02x}"
        (here / "user").write_text(
            f"#cloud-config\nhostname: {hostname}\nusers:\n  - name: vagrant\n    shell: /bin/bash\n"
            f"    sudo: ALL=(ALL) NOPASSWD:ALL\n    ssh_authorized_keys: ['{Path(f'{self.key}.pub').read_text().strip()}']\n")
        (here / "net").write_text(
            f"version: 2\nethernets:\n  lab:\n    match: {{macaddress: '{mac}'}}\n    addresses: [{ip}/24]\n"
            f"    routes: [{{to: default, via: {gateway}}}]\n    nameservers: {{addresses: [1.1.1.1, 8.8.8.8]}}\n")
        _run("cloud-localds", "-N", str(here / "net"), str(seed), str(here / "user"))
        bridge = "br-" + sh("docker", "network", "inspect", "-f", "{{.Id}}", NET).stdout[:12]
        tap = f"lftap{n}"
        _run("sudo", "ip", "tuntap", "add", tap, "mode", "tap")
        _run("sudo", "ip", "link", "set", tap, "master", bridge, "up")
        _run("sudo", "qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-m", str(ram_mb), "-smp", str(cpus),
             "-display", "none", "-daemonize", "-pidfile", str(self.pid), "-serial", f"file:{here / 'console.log'}",
             "-drive", f"file={disk},if=virtio", "-drive", f"file={seed},if=virtio,format=raw",
             "-netdev", f"tap,id=n,ifname={tap},script=no,downscript=no", "-device", f"virtio-net-pci,netdev=n,mac={mac}")

    def run(self, script: str, timeout: int = 3000) -> subprocess.CompletedProcess[str]:
        """Run a script as root in the machine."""
        return sh("ssh", "-i", str(self.key), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                  "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=30", "-o", "BatchMode=yes",
                  f"vagrant@{self.ip}", "sudo", "bash", "-s", input=script, timeout=timeout)

    def ready(self, minutes: int = 6) -> bool:
        end = time.monotonic() + minutes * 60
        while time.monotonic() < end:
            if self.run("cloud-init status --wait >/dev/null; curl -sI -m 20 http://archive.ubuntu.com >/dev/null && echo up",
                        timeout=400).stdout.strip() == "up":
                return True
            time.sleep(5)
        return False

    def stop(self) -> None:
        _run("sudo", "sh", "-c", f"kill $(cat {self.pid})")

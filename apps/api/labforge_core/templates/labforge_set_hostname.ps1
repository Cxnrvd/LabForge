param([string]$Hostname)
# Rename this VM and reboot so the new name is live before the role provisioner
# runs. Vagrant's own Windows hostname cap on vmware_desktop ("Setting hostname..."
# then its built-in shutdown /r /t 5) raises WinRM connection refused with no
# retry on reconnect (observed on 1f13f1e); winrm.max_tries, winrm.retry_delay
# and VAGRANT_MAX_REBOOT_RETRY_DURATION do not cover that code path.
#
# S32's workaround used shutdown /r /t 30 + exit 0. Observed on 1cf59c6: Vagrant
# took the exit 0 as success and started the next provisioner immediately; the
# 30 s reboot fired during the role script, killing the WinRM session mid-run and
# Vagrant destroyed the VM. S49 fixes that: idempotent early exit on a
# machine that already has the right name (so a retried script after the reboot
# finishes without re-renaming), then an immediate shutdown /r /t 0, then a
# long Start-Sleep that keeps the PowerShell process alive until the OS tears
# it down. The current WinRM shell drops with the reboot (not mid-way through a
# later provisioner), and Vagrant retries this same command after reconnect;
# that retry sees $env:COMPUTERNAME = $Hostname and exits 0 without any work.
$ErrorActionPreference = "Stop"
if ($env:COMPUTERNAME -eq $Hostname) {
    Write-Host "[+] hostname already $Hostname"
    exit 0
}
Rename-Computer -NewName $Hostname -Force -ErrorAction Stop
Write-Host "[+] renamed from $env:COMPUTERNAME to $Hostname; forcing reboot now"
shutdown /r /t 0 /f /c "LabForge: renamed to $Hostname; rebooting."
# Block until the OS kills us. If the reboot were somehow cancelled and we
# fell through here, exiting 0 would hand Vagrant a success for a machine
# whose COMPUTERNAME still does not match $Hostname, and the next provisioner
# would then run on the pre-rename host. 10 minutes is well past any real
# shutdown-grace Windows uses on the gusztavvargadr boxes (seen as 5-20 s).
Start-Sleep -Seconds 600

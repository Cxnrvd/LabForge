param([string]$Hostname)
# Vagrant's own Windows hostname step on vmware_desktop ("Setting hostname..."
# then a built-in `shutdown /r /t 5` reboot) raises WinRM connection refused
# with NO retry on reconnect (see debug log of 1f13f1e). The plugin simply
# doesn't retry ECONNREFUSED on that code path, so winrm.max_tries,
# winrm.retry_delay and VAGRANT_MAX_REBOOT_RETRY_DURATION don't cover it.
# Do the rename ourselves instead, with a 30-second reboot delay so Vagrant
# sees exit 0 before the box drops; then winrm.max_tries covers reconnect.
# The same pattern already works for the AD DCPROMO and domain-join reboots.
$ErrorActionPreference = "Stop"
$cur = $env:COMPUTERNAME
if ($cur -eq $Hostname) {
    Write-Host "[+] hostname already $Hostname"
    exit 0
}
Rename-Computer -NewName $Hostname -Force -ErrorAction Stop
Write-Host "[+] renamed from $cur to $Hostname; rebooting in 30 s"
shutdown /r /t 30 /c "LabForge: renamed to $Hostname; rebooting."

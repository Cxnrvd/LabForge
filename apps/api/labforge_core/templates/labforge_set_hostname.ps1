param([string]$Hostname)
# Rename this VM. Reboot is Vagrant's job: the provisioner is declared with
# reboot: true in Vagrantfile.j2, which calls the Windows guest cap to shut
# down and restart, and Vagrant then waits for WinRM (bounded by
# VAGRANT_MAX_REBOOT_RETRY_DURATION, set to 900 for Windows topologies in
# build_runner.py). S32 and S49 both tried to drive the reboot from inside
# the script; S32's 30-second delay ran into the next provisioner and
# S49's immediate shutdown returned Windows exit 267014 which Vagrant
# treated as a failed command. This is the pattern Vagrant's own
# kernel-upgrade step uses on Linux, and it ships in-tree.
$ErrorActionPreference = "Stop"
if ($env:COMPUTERNAME -eq $Hostname) {
    Write-Host "[+] hostname already $Hostname"
    exit 0
}
Rename-Computer -NewName $Hostname -Force -ErrorAction Stop
Write-Host "[+] renamed from $env:COMPUTERNAME to $Hostname; Vagrant will reboot"
exit 0

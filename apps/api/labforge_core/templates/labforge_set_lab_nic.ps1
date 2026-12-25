param([string]$Mac, [string]$Ip, [int]$Prefix, [string]$Hostname)
# Vagrant's plugins/guests/windows/cap/configure_networks.rb skips setting the
# in-guest IP for private_network adapters on vmware_desktop. We pin a stable
# MAC in the .vmx (generator._lab_mac) and set the IP ourselves.
#
# S40 rewrite: every earlier design (inline, then 15 s deferred, then 60 s
# deferred) hit the same race. Vagrant starts the NEXT provisioner within one
# second of this one returning exit 0, and that new WinRM session attaches to
# whatever stale address vmrun still reports. When the scheduled IP flip
# fires, it kills Vagrant's live session mid-command, and Vagrant hangs
# forever on "Waiting for output..." (seen on 3e09e48 DC01 and bd64784 WKS01).
# The Restart-Service VMTools trick helped but didn't close the window
# reliably.
#
# This version moves IP flip + rename + reboot into one AtStartup task that
# runs after we initiate the reboot ourselves. Order of events:
#   1. We register the AtStartup task.
#   2. We shutdown /r /t 10 and exit 0.
#   3. Vagrant sees exit 0, loses WinRM on reboot. winrm.max_tries covers
#      reconnect (60 tries x 10 s = 10 min, matching DCPROMO and domain-join).
#   4. Guest boots. The AtStartup task runs under SYSTEM before WinRM is
#      listening, disables DHCP on the lab adapter, sets the static IP,
#      renames the computer, restarts VMware Tools (so vmrun picks up the
#      new address), unregisters itself, and `shutdown /r /t 5`s so Windows
#      applies the rename.
#   5. Guest boots a second time with the new hostname and static IP.
#   6. Vagrant's WinRM retry lands on the new IP (vmrun now returns it);
#      labforge-set-hostname sees the rename is already done and exits 0;
#      the role provisioner runs on a correctly-configured box.
$ErrorActionPreference = "Stop"
$want = ($Mac -replace '[:-]', '').ToUpper()
$nic  = $null
$deadline = (Get-Date).AddSeconds(120)
while (-not $nic -and (Get-Date) -lt $deadline) {
    $nic = Get-NetAdapter | Where-Object { ($_.MacAddress -replace '[:-]', '').ToUpper() -eq $want }
    if (-not $nic) { Start-Sleep -Seconds 5 }
}
if (-not $nic) { Write-Host "[!] lab adapter $Mac not found"; exit 1 }

# Idempotent fast path: if the IP is already Preferred on this NIC AND the
# hostname is already right, there's nothing to do. This also covers the
# case where we come back through this provisioner on a re-up after the
# AtStartup task has already done its job.
$current = Get-NetIPAddress -InterfaceIndex $nic.ifIndex -IPAddress $Ip -ErrorAction SilentlyContinue
if ($current -and "$($current.AddressState)" -eq "Preferred" -and $env:COMPUTERNAME -eq $Hostname) {
    Write-Host "[+] $($nic.Name) already has $Ip/$Prefix and hostname is $Hostname; nothing to do"
    exit 0
}

$ifIndex = $nic.ifIndex
$logPath = "C:\Windows\Temp\labforge_lab_nic_$ifIndex.log"
$scriptPath = "C:\Windows\Temp\labforge_lab_nic_$ifIndex.ps1"
$taskName = "labforge-lab-nic-$ifIndex"

$payload = @"
`$ErrorActionPreference = 'Continue'
Start-Transcript -Path '$logPath' -Force | Out-Null
try {
    # Disable power management so a slow second boot can't trigger S1.
    powercfg -change -standby-timeout-ac 0 2>&1 | Out-Null
    powercfg -change -standby-timeout-dc 0 2>&1 | Out-Null
    powercfg -change -hibernate-timeout-ac 0 2>&1 | Out-Null
    powercfg -change -hibernate-timeout-dc 0 2>&1 | Out-Null
    powercfg -change -monitor-timeout-ac 0 2>&1 | Out-Null
    powercfg -change -monitor-timeout-dc 0 2>&1 | Out-Null
    powercfg -h off 2>&1 | Out-Null

    Set-NetIPInterface -InterfaceIndex $ifIndex -AddressFamily IPv4 -Dhcp Disabled -ErrorAction SilentlyContinue
    Get-NetIPAddress -InterfaceIndex $ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Remove-NetIPAddress -Confirm:`$false -ErrorAction SilentlyContinue
    New-NetIPAddress -InterfaceIndex $ifIndex -IPAddress '$Ip' -PrefixLength $Prefix -ErrorAction SilentlyContinue | Out-Null

    `$ok = `$false
    `$lastState = 'missing'
    for (`$i = 0; `$i -lt 60 -and -not `$ok; `$i++) {
        `$a = Get-NetIPAddress -InterfaceIndex $ifIndex -IPAddress '$Ip' -ErrorAction SilentlyContinue
        if (`$a) { `$lastState = "`$(`$a.AddressState)" }
        if (`$a -and `$lastState -eq 'Preferred') { `$ok = `$true } else { Start-Sleep -Seconds 1 }
    }
    if (-not `$ok) {
        Write-Output "[!] $Ip never became active on if$ifIndex (AddressState=`$lastState)"
    } else {
        Write-Output "[+] if$ifIndex has $Ip/$Prefix"
    }

    if (`$env:COMPUTERNAME -ne '$Hostname') {
        try {
            Rename-Computer -NewName '$Hostname' -Force -ErrorAction Stop
            Write-Output "[+] renamed from `$env:COMPUTERNAME to $Hostname"
        } catch {
            Write-Output "[!] rename to $Hostname failed: `$_"
        }
    } else {
        Write-Output "[+] hostname already $Hostname"
    }

    # Nudge VMware Tools so vmrun returns the new IP sooner (also happens on
    # reboot, which is why this is belt-and-suspenders).
    try { Restart-Service -Name 'VMTools' -Force -ErrorAction Stop } catch {
        try { Restart-Service -Name 'VMwareToolboxCmd' -Force -ErrorAction Stop } catch { }
    }
} finally {
    Stop-Transcript | Out-Null
}

# Delete the task so it doesn't fire on every subsequent boot.
schtasks /Delete /TN '$taskName' /F | Out-Null

# Second reboot so the rename sticks; Vagrant's winrm.max_tries covers it.
shutdown /r /t 5 /c "LabForge: lab NIC applied, rebooting to finalize rename."
"@

Set-Content -Path $scriptPath -Value $payload -Encoding UTF8 -Force

Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue

$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument ("-NoProfile -ExecutionPolicy Bypass -File `"" + $scriptPath + "`"")
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null

Write-Host "[+] registered $taskName (AtStartup); will apply $Ip and rename to $Hostname"
Write-Host "[+] rebooting now so the task runs before Vagrant reconnects"
shutdown /r /t 10 /c "LabForge: rebooting to apply lab NIC settings."
exit 0

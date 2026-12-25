param([string]$Mac, [string]$Ip, [int]$Prefix)
# Vagrant's plugins/guests/windows/cap/configure_networks.rb skips setting the
# in-guest IP for private_network adapters on vmware_desktop. The vmnet and
# adapter are created; only the IP is missing. We pin a stable MAC in the .vmx
# (generator._lab_mac) and set the IP ourselves.
#
# Catch, learned the hard way on 1e03504: on vmware_desktop, Vagrant's WinRM
# session often attaches to the host-only (lab) adapter's DHCP IP rather than
# the NAT one, because vagrant-vmware-desktop picks whatever vmrun
# getGuestIPAddress returns first. That means if this script changes the IP
# inline on that same adapter, the TCP session carrying stdout dies mid-write,
# Vagrant hangs forever on "Waiting for output...", and the build is stuck,
# not failed. Observed: labforge-lab-nic-1 on DC01 ran, set the right
# address, hostname+role never reached, wsmprovhost still alive 20 min later.
#
# Fix: write the reconfigure payload to disk and hand it off to a one-shot
# SYSTEM scheduled task that starts 10 s after we exit. We return exit 0 at
# once so Vagrant closes the shell cleanly; the task then disables DHCP,
# removes the old address, sets the static one, and writes the result to a
# log that we can read via WinRM once it reconnects. Vagrant's winrm.max_tries
# + winrm.retry_delay cover the reconnect (same pattern as AD DCPROMO and
# the Windows rename reboot).
$ErrorActionPreference = "Stop"
$want = ($Mac -replace '[:-]', '').ToUpper()
$nic  = $null
$deadline = (Get-Date).AddSeconds(120)
while (-not $nic -and (Get-Date) -lt $deadline) {
    $nic = Get-NetAdapter | Where-Object { ($_.MacAddress -replace '[:-]', '').ToUpper() -eq $want }
    if (-not $nic) { Start-Sleep -Seconds 5 }
}
if (-not $nic) { Write-Host "[!] lab adapter $Mac not found"; exit 1 }

# Idempotent: if the IP is already Preferred on this NIC, there is nothing to
# reconfigure. This path runs inline, synchronously, because it doesn't touch
# the connection Vagrant is using.
$current = Get-NetIPAddress -InterfaceIndex $nic.ifIndex -IPAddress $Ip -ErrorAction SilentlyContinue
if ($current -and "$($current.AddressState)" -eq "Preferred") {
    Write-Host "[+] $($nic.Name) already has $Ip/$Prefix (Preferred); nothing to do"
    exit 0
}

$ifIndex = $nic.ifIndex
$logPath = "C:\\Windows\\Temp\\labforge_lab_nic_$ifIndex.log"
$scriptPath = "C:\\Windows\\Temp\\labforge_lab_nic_$ifIndex.ps1"

$payload = @"
`$ErrorActionPreference = 'Stop'
Start-Transcript -Path '$logPath' -Force | Out-Null
try {
    # Disable Windows power management BEFORE the IP changes. On e093baa,
    # Vagrant's WinRM session on 192.168.95.<DHCP> hung in cleanup after
    # this task ran (TCP died with the DHCP address), and the Windows 10
    # box put itself into ACPI S1 11 min later. With sleep off the guest
    # stays awake even if Vagrant's session takes minutes to time out.
    powercfg -change -standby-timeout-ac 0 2>&1 | Out-Null
    powercfg -change -standby-timeout-dc 0 2>&1 | Out-Null
    powercfg -change -hibernate-timeout-ac 0 2>&1 | Out-Null
    powercfg -change -hibernate-timeout-dc 0 2>&1 | Out-Null
    powercfg -change -monitor-timeout-ac 0 2>&1 | Out-Null
    powercfg -change -monitor-timeout-dc 0 2>&1 | Out-Null
    powercfg -h off 2>&1 | Out-Null
    Set-NetIPInterface -InterfaceIndex $ifIndex -AddressFamily IPv4 -Dhcp Disabled
    Get-NetIPAddress -InterfaceIndex $ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Remove-NetIPAddress -Confirm:`$false -ErrorAction SilentlyContinue
    New-NetIPAddress -InterfaceIndex $ifIndex -IPAddress '$Ip' -PrefixLength $Prefix | Out-Null
    `$ok = `$false
    `$lastState = 'missing'
    for (`$i = 0; `$i -lt 30 -and -not `$ok; `$i++) {
        `$a = Get-NetIPAddress -InterfaceIndex $ifIndex -IPAddress '$Ip' -ErrorAction SilentlyContinue
        if (`$a) { `$lastState = "`$(`$a.AddressState)" }
        if (`$a -and `$lastState -eq 'Preferred') { `$ok = `$true } else { Start-Sleep -Seconds 1 }
    }
    if (-not `$ok) {
        # AddressState=Duplicate means another host on the same vmnet answers
        # for this IP (Windows DAD caught it); AddressState=Tentative means
        # DAD never completed. Common on a shared host where an unrelated lab
        # is running on the same subnet.
        Write-Output "[!] $Ip never became active on if$ifIndex (AddressState=`$lastState)"
        exit 1
    }
    Write-Output "[+] if$ifIndex has $Ip/$Prefix"
    # Force VMware Tools to re-report the guest's interfaces. Without this,
    # vmrun getGuestIPAddress keeps handing Vagrant the old DHCP lease
    # (observed on 3e09e48 DC01: cache held 192.168.95.132 after we moved
    # to 192.168.95.10, Vagrant retried the dead address forever). Service
    # name is VMTools on VMware Workstation's standard installer; try both
    # that and the newer VMwareToolboxCmd service for safety.
    try { Restart-Service -Name 'VMTools' -Force -ErrorAction Stop } catch {
        try { Restart-Service -Name 'VMwareToolboxCmd' -Force -ErrorAction Stop } catch {
            Write-Output "[~] could not restart VMware Tools; vmrun may still see the old IP"
        }
    }
    Write-Output "[+] VMware Tools restarted; vmrun should see $Ip next time"
    exit 0
} finally {
    Stop-Transcript | Out-Null
}
"@

Set-Content -Path $scriptPath -Value $payload -Encoding UTF8 -Force

# One-shot scheduled task, SYSTEM, highest privileges, 15 s in the future
# so Vagrant can close the current shell cleanly first.
#
# Catch from S33: under $ErrorActionPreference='Stop', any native command
# whose stderr is redirected (2>$null) becomes a terminating
# NativeCommandError in Windows PowerShell 5.1, and schtasks.exe /Delete on
# a task that doesn't exist writes exactly that. First run then died before
# /Create even ran. Use the ScheduledTasks module cmdlets instead, which are
# PowerShell-native and respect -ErrorAction on missing tasks.
$taskName = "labforge-lab-nic-$ifIndex"
# 60 s not 15 s: on e093baa Vagrant's WinRM session cleanup took longer
# than the 15 s delay, so the IP changed while the shell was still being
# torn down. The 60 s window leaves cleanup time; worst case the overall
# build gets 45 s slower, which is a bargain next to another 30 min hang.
$runAt = (Get-Date).AddSeconds(60)

Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue

$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument ("-NoProfile -ExecutionPolicy Bypass -File `"" + $scriptPath + "`"")
$trigger = New-ScheduledTaskTrigger -Once -At $runAt
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null

Write-Host "[+] scheduled $taskName to apply $Ip on $($nic.Name) at $($runAt.ToString('HH:mm:ss')); log: $logPath"
Write-Host "[+] exiting so Vagrant can reconnect once the new IP is up"
exit 0

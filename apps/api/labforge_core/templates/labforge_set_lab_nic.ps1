param([string]$Mac, [string]$Ip, [int]$Prefix)
# Vagrant's plugins/guests/windows/cap/configure_networks.rb skips setting the
# in-guest IP for private_network adapters on vmware_desktop. We pin a stable
# MAC in the .vmx (generator._lab_mac) and set the IP ourselves.
#
# S41 put Vagrant's WinRM path onto the NAT adapter (ssh_info_public = true
# and enable_vmrun_ip_lookup = false, together). That means reconfiguring
# the lab adapter no longer touches the TCP session carrying this script's
# output, so this can go back to the straightforward synchronous shape it
# had in S24, before S33's scheduled-task workaround.
$ErrorActionPreference = "Stop"
# Say what went wrong, and wait a moment: Vagrant loses the last lines of a script that ends at once.
trap {
    Write-Host "[!] $($_.InvocationInfo.MyCommand): $_"
    Start-Sleep -Seconds 3
    exit 1
}

# Keep the guest awake while Vagrant works (S38). Default Windows 10 power
# plan can send the VM to ACPI S1 while the build is still running.
powercfg -change -standby-timeout-ac 0 2>&1 | Out-Null
powercfg -change -standby-timeout-dc 0 2>&1 | Out-Null
powercfg -change -hibernate-timeout-ac 0 2>&1 | Out-Null
powercfg -change -hibernate-timeout-dc 0 2>&1 | Out-Null
powercfg -change -monitor-timeout-ac 0 2>&1 | Out-Null
powercfg -change -monitor-timeout-dc 0 2>&1 | Out-Null
powercfg -h off 2>&1 | Out-Null

$want = ($Mac -replace '[:-]', '').ToUpper()
$nic  = $null
$deadline = (Get-Date).AddSeconds(120)
while (-not $nic -and (Get-Date) -lt $deadline) {
    $nic = Get-NetAdapter | Where-Object { ($_.MacAddress -replace '[:-]', '').ToUpper() -eq $want }
    if (-not $nic) { Start-Sleep -Seconds 5 }
}
if (-not $nic) { Write-Host "[!] lab adapter $Mac not found"; Start-Sleep -Seconds 3; exit 1 }

$have = @(Get-NetIPAddress -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue)
if ($have.IPAddress -notcontains $Ip) {
    Set-NetIPInterface -InterfaceIndex $nic.ifIndex -AddressFamily IPv4 -Dhcp Disabled
    $have | Remove-NetIPAddress -Confirm:$false -ErrorAction SilentlyContinue
    New-NetIPAddress -InterfaceIndex $nic.ifIndex -IPAddress $Ip -PrefixLength $Prefix | Out-Null
}

$ok = $false
$lastState = "missing"
for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
    $a = Get-NetIPAddress -InterfaceIndex $nic.ifIndex -IPAddress $Ip -ErrorAction SilentlyContinue
    if ($a) { $lastState = "$($a.AddressState)" }
    if ($a -and $lastState -eq "Preferred") { $ok = $true } else { Start-Sleep -Seconds 1 }
}
if (-not $ok) {
    # AddressState=Duplicate means another host on the same vmnet answers
    # for $Ip (Windows DAD caught it); Tentative means DAD never completed.
    Write-Host "[!] $Ip never became active on $($nic.Name) (AddressState=$lastState)"
    Start-Sleep -Seconds 3
    exit 1
}
Write-Host "[+] $($nic.Name) has $Ip/$Prefix"

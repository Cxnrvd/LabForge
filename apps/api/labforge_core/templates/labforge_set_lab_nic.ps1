param([string]$Mac, [string]$Ip, [int]$Prefix)
# Vagrant's own plugins/guests/windows/cap/configure_networks.rb skips setting
# private_network IPs inside Windows guests on vmware_desktop. The vmnet is
# created and the adapter attached; only the in-guest IP is missing. Each lab
# adapter carries a stable MAC pinned in the .vmx (see generator._lab_mac).
# This script picks the matching adapter by MAC, sets the lab IP on it, and
# leaves the NAT adapter alone so NAT stays the default route. Idempotent:
# running again changes nothing.
$ErrorActionPreference = "Stop"
$want = ($Mac -replace '[:-]', '').ToUpper()
$nic  = $null
$deadline = (Get-Date).AddSeconds(120)
while (-not $nic -and (Get-Date) -lt $deadline) {
    $nic = Get-NetAdapter | Where-Object { ($_.MacAddress -replace '[:-]', '').ToUpper() -eq $want }
    if (-not $nic) { Start-Sleep -Seconds 5 }
}
if (-not $nic) { Write-Host "[!] lab adapter $Mac not found"; exit 1 }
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
    # for $Ip (Windows DAD caught it). Common on a shared host where an
    # unrelated VMware lab is already running with the same lab IP.
    Write-Host "[!] $Ip never became active on $($nic.Name) (AddressState=$lastState)"
    exit 1
}
Write-Host "[+] $($nic.Name) has $Ip/$Prefix"

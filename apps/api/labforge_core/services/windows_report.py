"""The in-guest report service for a Windows lab machine.

A tiny PowerShell HTTP listener on port 55900 that answers ``GET /report`` with a JSON object
of read-only facts about the guest: Windows build, installed hotfix KBs, Network Level
Authentication setting, Remote Desktop port state, and the Netlogon secure-channel policy.
LabForge publishes 55900 on loopback the same way it does RDP, so Prove it on the host can
read it with an ordinary HTTP request. The guest only reports; it exploits nothing.
"""

from __future__ import annotations

REPORT_PORT = 55900

# One PowerShell script. It runs once at boot (install.bat hands it off), binds to 0.0.0.0:55900,
# and serves the report. On the Windows guest the firewall rule opens the port. Everything here is
# read-only: no registry writes, no exploit code, no outbound call.
_REPORT_PS1 = r"""$ErrorActionPreference = 'Continue'
New-NetFirewallRule -DisplayName 'LabForge report' -Direction Inbound -LocalPort 55900 -Protocol TCP -Action Allow -ErrorAction SilentlyContinue | Out-Null

function Facts {
  $o = [ordered]@{}
  $o.generated_at = (Get-Date).ToUniversalTime().ToString('o')
  try {
    $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $o.product = [string]$cv.ProductName
    $o.build = [int]$cv.CurrentBuildNumber
    $o.ubr = [int]$cv.UBR
    $o.release_id = [string]$cv.ReleaseId
  } catch { $o.product = ''; $o.build = 0; $o.ubr = 0; $o.release_id = '' }
  try {
    $o.hotfixes = @(Get-HotFix | ForEach-Object { $_.HotFixID })
  } catch { $o.hotfixes = @() }
  try {
    $rdp = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp' -ErrorAction Stop
    $o.nla_enabled = [bool]$rdp.UserAuthentication
    $o.rdp_security_layer = [int]$rdp.SecurityLayer
  } catch { $o.nla_enabled = $null; $o.rdp_security_layer = $null }
  try {
    $ts = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -ErrorAction Stop
    $o.rdp_disabled = [bool]$ts.fDenyTSConnections
  } catch { $o.rdp_disabled = $null }
  try {
    $o.rdp_port_listening = [bool](Get-NetTCPConnection -LocalPort 3389 -State Listen -ErrorAction SilentlyContinue)
  } catch { $o.rdp_port_listening = $null }
  try {
    $nl = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\Netlogon\Parameters' -ErrorAction Stop
    $o.netlogon_full_secure_channel = $null
    if ($nl.PSObject.Properties.Name -contains 'FullSecureChannelProtection') {
      $o.netlogon_full_secure_channel = [bool]$nl.FullSecureChannelProtection
    }
    $o.netlogon_vulnerable_channel_allow_list = @($nl.VulnerableChannelAllowList)
  } catch { $o.netlogon_full_secure_channel = $null; $o.netlogon_vulnerable_channel_allow_list = @() }
  try {
    $o.firewall_profiles = @(Get-NetFirewallProfile | ForEach-Object { @{ name = $_.Name; enabled = [bool]$_.Enabled } })
  } catch { $o.firewall_profiles = @() }
  return $o
}

$listener = New-Object System.Net.HttpListener
$listener.Prefixes.Add('http://+:55900/')
try { $listener.Start() } catch {
  'LabForge report could not open 55900: ' + $_ | Out-File -Append 'C:\labforge-setup.log'
  exit 1
}
'LabForge report listening on 55900' | Out-File -Append 'C:\labforge-setup.log'

while ($true) {
  try {
    $ctx = $listener.GetContext()
    $path = $ctx.Request.Url.AbsolutePath
    $body = ''
    if ($path -eq '/report') {
      $body = Facts | ConvertTo-Json -Depth 4 -Compress
      $ctx.Response.ContentType = 'application/json; charset=utf-8'
      $ctx.Response.StatusCode = 200
    } else {
      $body = '{"error":"not found"}'
      $ctx.Response.ContentType = 'application/json; charset=utf-8'
      $ctx.Response.StatusCode = 404
    }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
    $ctx.Response.ContentLength64 = $bytes.Length
    $ctx.Response.OutputStream.Write($bytes, 0, $bytes.Length)
    $ctx.Response.OutputStream.Close()
  } catch {
    'LabForge report error: ' + $_ | Out-File -Append 'C:\labforge-setup.log'
  }
}
"""


def report_ps1() -> str:
    """The PowerShell service script that answers ``GET /report`` inside a Windows guest."""
    return _REPORT_PS1.replace("\n", "\r\n")


def report_launcher_bat() -> str:
    """A .bat wrapper that starts the report service in the background on first boot."""
    return "\r\n".join([
        "@echo off",
        "rem LabForge: start the read-only report service in the background.",
        'start "" /B powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0report.ps1"',
        "",
    ])


def parse_report(body: str) -> dict[str, object]:
    """Parse the JSON body; empty dict if it isn't valid JSON. Keeps the known keys only."""
    import json

    try:
        data = json.loads(body)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    allowed = {
        "generated_at", "product", "build", "ubr", "release_id", "hotfixes",
        "nla_enabled", "rdp_security_layer", "rdp_disabled", "rdp_port_listening",
        "netlogon_full_secure_channel", "netlogon_vulnerable_channel_allow_list",
        "firewall_profiles",
    }
    return {k: v for k, v in data.items() if k in allowed}

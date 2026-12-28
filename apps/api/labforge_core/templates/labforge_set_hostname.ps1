param([string]$Hostname)
# Rename this machine and restart it, but not while Vagrant is connected: Windows can refuse logins
# between a rename and the restart, and Vagrant ends the build when that happens. So this script only
# starts a task that waits, renames and restarts. The labforge-renamed step in the Vagrantfile then
# waits for the new name.
$ErrorActionPreference = "Stop"
# Say what went wrong, and wait a moment: Vagrant loses the last lines of a script that ends at once.
trap {
    Write-Host "[!] $($_.InvocationInfo.MyCommand): $_"
    Start-Sleep -Seconds 3
    exit 1
}
$short = $Hostname.Substring(0, [Math]::Min(15, $Hostname.Length))
if ([Environment]::MachineName -eq $short) {
    Write-Host "[+] hostname already $Hostname"
    exit 0
}
if ((Get-ScheduledTask -TaskName "LabForgeRename" -ErrorAction SilentlyContinue).State -eq "Running") {
    Write-Host "[+] the change to $Hostname is already on its way"
    exit 0
}
if (-not (Test-Path C:\Labforge)) { New-Item -ItemType Directory -Path C:\Labforge | Out-Null }
$body = @'
param([string]$Hostname)
Start-Transcript -Path C:\Labforge\rename.log -Append | Out-Null
Start-Sleep -Seconds 20
foreach ($try in 1..10) {
    try {
        Rename-Computer -NewName $Hostname -Force -ErrorAction Stop
        break
    } catch {
        Write-Host "[!] rename, try $try of 10: $_"
        Start-Sleep -Seconds 15
    }
}
Unregister-ScheduledTask -TaskName "LabForgeRename" -Confirm:$false -ErrorAction SilentlyContinue
Stop-Transcript | Out-Null
shutdown /r /t 0 /f
'@
Set-Content -Path C:\Labforge\rename.ps1 -Value $body -Force
$action    = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-ExecutionPolicy Bypass -NoProfile -File C:\Labforge\rename.ps1 -Hostname $Hostname"
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "LabForgeRename" -Action $action -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "LabForgeRename"
Write-Host "[+] $([Environment]::MachineName) becomes $Hostname and restarts in 20 seconds"
exit 0

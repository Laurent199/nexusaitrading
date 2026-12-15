<#
.SYNOPSIS
  Prepares a Windows Server VPS as a NEXUS hosted MT5 fleet node.

Run in an elevated PowerShell window while logged in as the Windows user that
will own the MT5 terminals. Do not run the fleet as SYSTEM: MetaTrader is a GUI
application and must run in an interactive user session.
#>
param(
  [string]$RepoUrl = "https://github.com/Laurent199/nexusaitrading.git",
  [string]$InstallDir = "D:\Nexus",
  [string]$FleetDir = "D:\NexusFleet",
  [string]$ApiBase = "https://api.nexusautotrading.online/api/v1",
  [string]$NodeId = "node-1",
  [string]$PublicBaseUrl = "https://mt5fleet.nexusautotrading.online",
  [string]$ProvisioningToken = "",
  [string]$Mt5TemplatePath = "C:\Program Files\MetaTrader 5",
  [int]$MaxInstances = 20
)

$ErrorActionPreference = "Stop"

function Require-Command($name, $wingetId) {
  if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
    Write-Host "$name not found; installing $wingetId with winget..."
    winget install --id $wingetId -e --accept-package-agreements --accept-source-agreements
  }
}

Require-Command git Git.Git
Require-Command python Python.Python.3.12

# winget installs do not always update the current shell's PATH.
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")

if (-not (Test-Path (Join-Path $Mt5TemplatePath "terminal64.exe"))) {
  throw "Install MetaTrader 5 first and set -Mt5TemplatePath. Expected $Mt5TemplatePath\terminal64.exe"
}

if (-not (Test-Path $InstallDir)) {
  git clone $RepoUrl $InstallDir
} else {
  git -C $InstallDir pull --ff-only
}

$fleetSource = Join-Path $InstallDir "integrations\mt5\fleet"
$venvPython = Join-Path $fleetSource ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
  python -m venv (Join-Path $fleetSource ".venv")
}
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r (Join-Path $fleetSource "requirements.txt")

New-Item -ItemType Directory -Force -Path $FleetDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $FleetDir "logs") | Out-Null

$configPath = Join-Path $fleetSource "fleet_config.json"
if (-not (Test-Path $configPath)) {
  if (-not $ProvisioningToken) {
    throw "Pass -ProvisioningToken the first time so the fleet can authenticate to the API"
  }
  $config = [ordered]@{
    api_base = $ApiBase
    node_id = $NodeId
    provisioning_token = $ProvisioningToken
    public_base_url = $PublicBaseUrl
    fleet_dir = $FleetDir
    mt5_template_path = $Mt5TemplatePath
    bridge_script = Join-Path $InstallDir "integrations\mt5\python_bridge\bridge.py"
    python_executable = $venvPython
    gateway_host = "127.0.0.1"
    gateway_port = 19000
    first_bridge_port = 19100
    max_instances = $MaxInstances
    poll_seconds = 20
    startup_timeout_seconds = 90
  }
  ($config | ConvertTo-Json -Depth 4) | Set-Content -Encoding UTF8 $configPath
  Write-Host "Wrote $configPath"
} else {
  Write-Host "Keeping existing $configPath"
}

# Restart on interactive logon. This intentionally uses the current user, not SYSTEM.
$action = New-ScheduledTaskAction -Execute $venvPython -Argument "`"$fleetSource\fleet_manager.py`"" -WorkingDirectory $fleetSource
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Days 3650)
Register-ScheduledTask -TaskName "NexusHostedMT5Fleet" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null

Write-Host ""
Write-Host "Fleet node installed. Next steps:"
Write-Host "1. Configure Cloudflare Tunnel hostname $PublicBaseUrl to http://localhost:19000"
Write-Host "2. Start the task: Start-ScheduledTask -TaskName NexusHostedMT5Fleet"
Write-Host "3. Check $FleetDir\logs and the fleet console/API provisioning status"
Write-Host "4. Ensure this Windows user remains logged in after reboot; session 0 cannot host MT5 terminals"

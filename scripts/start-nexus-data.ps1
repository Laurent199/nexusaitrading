# NEXUS — data pipeline services (collector, predictor, evaluator).
# Safe to run alongside start-all.ps1; kills nothing, just launches missing pieces.
# Run:  powershell -ExecutionPolicy Bypass -File scripts\start-nexus-data.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$api  = Join-Path $root 'apps\api'
$venvPy = Join-Path $api '.venv\Scripts\python.exe'
$logs = Join-Path $root 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null

# Load apps/api/.env so children inherit DATABASE_URL, MT5_*, etc.
Get-Content (Join-Path $api '.env') | ForEach-Object {
    if ($_ -match '^\s*([^#=]+?)\s*=\s*(.*)$') {
        [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process')
    }
}

function Start-Nexus($name, $file, $cmdArgs, $workdir, $extraEnv) {
    $out = Join-Path $logs "$name.log"
    if ($extraEnv) {
        foreach ($kv in $extraEnv) {
            $k, $v = $kv -split '=', 2
            [Environment]::SetEnvironmentVariable($k, $v, 'Process')
        }
    }
    Start-Process -FilePath $file -ArgumentList $cmdArgs `
        -WorkingDirectory $workdir `
        -RedirectStandardOutput $out -RedirectStandardError "$out.err" `
        -WindowStyle Hidden
    Write-Host "started $name  (log: $out)"
}

Start-Nexus 'collector-mt5' $venvPy '-u ../../services/market-data/collectors/collector.py' $api @('COLLECT_PROVIDER=mt5')
Start-Nexus 'predictor'    $venvPy '-u ../../services/ai-engine/inference/predictor.py --interval 60' $api
Start-Nexus 'evaluator'   $venvPy '../../services/performance/signal_evaluation/evaluate.py --interval 300' $api

Write-Host "`nData pipeline launched. Logs in $logs"

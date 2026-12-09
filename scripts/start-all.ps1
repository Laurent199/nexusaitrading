# NEXUS — start every service in one shot.
# Each process gets its own console window and a log file under logs/.
# Run:  powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$api  = Join-Path $root 'apps\api'
$venvPy = Join-Path $api '.venv\Scripts\python.exe'
$logs = Join-Path $root 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null

# Load apps/api/.env into this session so children inherit it
Get-Content (Join-Path $api '.env') | ForEach-Object {
    if ($_ -match '^\s*([^#=]+?)\s*=\s*(.*)$') {
        [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process')
    }
}

function Start-Nexus($name, $file, $args, $workdir) {
    $out = Join-Path $logs "$name.log"
    Start-Process -FilePath $file -ArgumentList $args `
        -WorkingDirectory $workdir `
        -RedirectStandardOutput $out -RedirectStandardError "$out.err" `
        -WindowStyle Hidden
    Write-Host "started $name  (log: $out)"
}

# --- Core ---
Start-Nexus 'api' $venvPy '-m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload' $api
Start-Nexus 'web' 'cmd.exe' '/c npm run dev' $root
Start-Nexus 'bridge' $venvPy 'bridge.py' (Join-Path $root 'integrations\mt5\python_bridge')

# --- Market data ---
Start-Nexus 'collector-td' $venvPy '../../services/market-data/collectors/collector.py' $api
Start-Nexus 'collector-mt5' 'cmd.exe' '/c set COLLECT_PROVIDER=mt5&& "' + $venvPy + '" ../../services/market-data/collectors/collector.py' $api

# --- AI + performance ---
Start-Nexus 'predictor' $venvPy '../../services/ai-engine/inference/predictor.py --interval 60' $api
Start-Nexus 'evaluator' $venvPy '../../services/performance/signal_evaluation/evaluate.py --interval 300' $api

# --- Execution (Sprint 5) ---
Start-Nexus 'executor' $venvPy '../../services/execution/signal_executor/executor.py' $api
Start-Nexus 'reconcile' $venvPy '../../services/execution/reconciliation/reconcile.py' $api

Write-Host "`nAll services launched. Dashboard: http://localhost:3000  API: http://localhost:8000"

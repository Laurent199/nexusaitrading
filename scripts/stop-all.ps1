# NEXUS — stop every service started by start-all.ps1.
# Matches processes by command line; safe to run anytime.

$patterns = @(
    'uvicorn app.main:app',
    'next dev',
    'bridge.py',
    'collectors/collector.py',
    'collectors\collector.py',
    'inference/predictor.py',
    'signal_evaluation/evaluate.py',
    'signal_executor/executor.py',
    'reconciliation/reconcile.py'
)

$procs = Get-CimInstance Win32_Process | Where-Object {
    $cmd = $_.CommandLine
    $cmd -and ($patterns | Where-Object { $cmd -like "*$_*" })
}

foreach ($p in $procs) {
    Write-Host "stopping PID $($p.ProcessId): $($p.CommandLine.Substring(0, [Math]::Min(90, $p.CommandLine.Length)))"
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
Write-Host "done"

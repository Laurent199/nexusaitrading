"""Pipeline watchdog: keeps Nexus services alive.

Checks every minute that each pipeline component has exactly one running
instance; restarts anything dead, kills duplicates. Logs to logs/watchdog.log.

Run once (it survives reboots only if added to Task Scheduler):
    python scripts/watchdog.py
"""

import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
API_DIR = REPO / "apps" / "api"
VENV_PY = API_DIR / ".venv" / "Scripts" / "python.exe"
LOG = REPO / "logs" / "watchdog.log"

SERVICES = [
    # name, script relative to apps/api, match pattern in cmdline
    ("collector", "../../services/market-data/collectors/collector.py", "collectors/collector.py"),
    ("predictor", "../../services/ai-engine/inference/predictor.py", "inference/predictor.py"),
    ("reconciler", "../../services/execution/reconciliation/reconcile.py", "reconciliation/reconcile.py"),
    ("guardian", "../../services/execution/guardian/guardian.py", "guardian/guardian.py"),
    ("news-sync", "../../services/execution/news_sync.py", "execution/news_sync.py"),
    ("executor", "../../services/execution/signal_executor/executor.py", "signal_executor/executor.py"),
]
CHECK_INTERVAL = 60


def log(msg):
    line = f"[watchdog] {datetime.now(timezone.utc).isoformat()} {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def find_pythons(pattern):
    """PIDs of python processes whose command line contains the script pattern."""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process | Where-Object { $_.Name -like '*python*' } "
             "| ForEach-Object { \"$($_.ProcessId)|$($_.CommandLine)\" }"],
            text=True, timeout=30,
        )
    except Exception:
        return []
    norm = pattern.replace("/", "\\").lower()
    pids = []
    for line in out.splitlines():
        if "|" not in line:
            continue
        pid, cmd = line.split("|", 1)
        if norm in cmd.replace("/", "\\").lower():
            pids.append(int(pid))
    return pids


def start(service, script):
    log(f"starting {service}")
    subprocess.Popen(
        [str(VENV_PY), "-u", script],
        cwd=str(API_DIR),
        stdout=open(REPO / "logs" / f"{service}.log", "a"),
        stderr=open(REPO / "logs" / f"{service}.err.log", "a"),
        creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
    )


def load_env():
    env_file = API_DIR / ".env"
    if not env_file.exists():
        return
    import os
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def main():
    load_env()
    log("watchdog online")
    while True:
        for name, script, pattern in SERVICES:
            pids = find_pythons(pattern)
            if len(pids) > 2:
                # venv launcher + child per instance = 2 pids per instance; >2 means duplicates
                for pid in sorted(pids)[:-2]:
                    log(f"killing duplicate {name} pid {pid}")
                    subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-Process -Id {pid} -Force"],
                                   capture_output=True)
            elif len(pids) == 0:
                log(f"{name} is DOWN — restarting")
                start(name, script)
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()

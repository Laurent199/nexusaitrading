"""Research batch: H1 triple-barrier for every symbol, each paired with a
shuffled-label control, then holdout backtests for both. The control is the
lie detector: if noise matches the real model, the edge is market drift.

Run from apps/api:
    .venv/Scripts/python ../../services/ai-engine/training/research_batch.py
"""

import asyncio
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
API = REPO / "apps" / "api"
PY = API / ".venv" / "Scripts" / "python.exe"
TRAIN_END = "2026-09-01"   # holdout = Sep-Dec, never trained on
SYMBOLS = ["XAU/USD", "EUR/USD", "GBP/USD", "USD/JPY"]
TF = "H1"


def run(script, args, tag):
    cmd = [str(PY), str(REPO / "services" / "ai-engine" / "training" / script), *args]
    print(f"\n===== {tag} =====", flush=True)
    r = subprocess.run(cmd, cwd=str(API), capture_output=True, text=True, timeout=3600)
    tail = (r.stdout or "")[-1500:]
    print(tail, flush=True)
    if r.returncode != 0:
        print(f"STDERR: {(r.stderr or '')[-800:]}", flush=True)
    return r.stdout or ""


def artifact_path(stdout):
    for line in stdout.splitlines():
        if line.startswith("saved:"):
            return line.split("saved:", 1)[1].strip()
    return None


def main():
    summary = []
    for sym in SYMBOLS:
        noslash = sym.replace("/", "")
        for kind, script in (("REAL", "train_tb.py"), ("CONTROL", "control_shuffle.py")):
            out = run(script, ["--symbol", sym, "--timeframe", TF, "--train-end", TRAIN_END], f"{sym} {TF} {kind}")
            art = artifact_path(out)
            if not art:
                summary.append((sym, kind, "TRAIN FAILED", ""))
                continue
            bt = subprocess.run(
                [str(PY), str(REPO / "services" / "ai-engine" / "backtesting" / "backtest.py"),
                 "--symbol", sym, "--timeframe", TF, "--since", TRAIN_END, "--artifact", art],
                cwd=str(API), capture_output=True, text=True, timeout=3600,
            )
            bt_out = (bt.stdout or "")[-1200:]
            print(bt_out, flush=True)
            pf_lines = [l for l in bt_out.splitlines() if "profit factor" in l.lower() or "PF" in l]
            summary.append((sym, kind, "ok", " | ".join(pf_lines[-3:]) if pf_lines else bt_out.splitlines()[-1] if bt_out else ""))

    print("\n\n===== RESEARCH SUMMARY (out-of-sample holdout) =====", flush=True)
    for sym, kind, status, pf in summary:
        print(f"{sym:10s} {kind:8s} {status:12s} {pf}", flush=True)


if __name__ == "__main__":
    main()

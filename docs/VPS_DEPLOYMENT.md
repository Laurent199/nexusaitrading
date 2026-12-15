# VPS Deployment — 24/5 unattended operation

The local pipeline only runs while your PC is on. This guide moves the
always-on components to a Windows VPS so trading, protection, and
journaling survive reboots, sleep, and power cuts.

> This is the original **single-operator/single-account** VPS guide. For the
> managed multi-user model where customers do not run MT5 locally, use
> `docs/HOSTED_MT5_VPS.md` instead.

## What runs where

| Component | Machine | Why |
|---|---|---|
| MT5 terminal + python bridge | VPS | needs to sit next to the broker session |
| MT5 agent (cloudflared tunnel) | VPS | exposes the bridge to the Render API |
| collector / predictor / reconciler / guardian / news-sync | VPS | must run 24/5 |
| watchdog | VPS (auto-started) | keeps all of the above alive |
| Web API + website | Render (unchanged) | already hosted |
| Postgres | Neon (unchanged) | already hosted |

Nothing on the VPS holds the production API — if the VPS dies, the website
stays up; only execution pauses.

## 1. Provision

Any Windows Server VPS with 2 vCPU / 4 GB RAM is enough (MT5 + Python is
light). Contabo, Hetzner, OVH, AWS Lightsail all work; pick a region close
to your broker's server for lower execution latency (HFM servers are
typically EU — check with your broker).

Budget: ~$5-10/month.

## 2. Initial setup (RDP in)

```powershell
# Python 3.10+ from python.org — check "Add to PATH" during install
# Git for Windows from git-scm.com
git clone <your-repo-url> D:\Nexus
cd D:\Nexus\apps\api
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

Copy `apps/api/.env` from your dev machine to the VPS (it is gitignored —
transfer it over RDP clipboard or a secure channel, never commit it).
The VPS only needs: `DATABASE_URL`, `MT5_BRIDGE_URL`/`MT5_BRIDGE_TOKEN`
(if used), `TELEGRAM_*`, `RECONCILE_USE_GLOBAL_MT5_BRIDGE=true`,
`GUARDIAN_USE_GLOBAL_MT5_BRIDGE=true`.

## 3. Install and log into MT5

1. Download HFM's MT5 terminal installer on the VPS and install.
2. Log in with the trading account credentials; enable **Algo Trading**
   (toolbar button must be green).
3. Keep the terminal running — the python bridge attaches to it.

## 4. Bridge + agent

```powershell
# terminal 1 — the bridge (attach to the running MT5)
cd D:\Nexus\integrations\mt5\python_bridge
pip install -r requirements.txt
python bridge.py

# terminal 2 — the agent (exposes the bridge through the tunnel)
cd D:\Nexus\integrations\mt5\agent
python agent.py
```

Verify `agent.json` contains the tunnel URL the Render API expects, then
test from anywhere:

```powershell
curl "<tunnel-url>/health"
```

## 5. Start the pipeline under the watchdog

```powershell
cd D:\Nexus
python scripts\watchdog.py
```

The watchdog spawns and supervises collector, predictor, reconciler,
guardian, and news-sync. Check `logs\watchdog.log` — every service should
report exactly one running instance.

## 6. Survive reboots — Task Scheduler

The watchdog only protects against process crashes. To survive VPS reboots,
register two startup tasks (run once, as Administrator):

```powershell
# MT5 terminal first, so the bridge can attach. Use the interactive user —
# not SYSTEM/session 0 — because terminal64.exe is a GUI application.
schtasks /create /tn "Nexus-MT5" /tr "C:\Program Files\HFM MT5\terminal64.exe" /sc onlogon /ru "$env:USERNAME" /rl limited

# then the pipeline watchdog (delay gives MT5 time to open)
schtasks /create /tn "Nexus-Watchdog" /tr "python D:\Nexus\scripts\watchdog.py" /sc onlogon /ru "$env:USERNAME" /rl limited
```

(Adjust the MT5 install path.) These tasks start at interactive logon, so the
VPS must log in the trading user after reboot. For the bridge/agent, the cleanest pattern
is adding them to the watchdog's `SERVICES` list so they are supervised
like everything else — do this before moving to the VPS.

## 7. Hardening checklist

- [ ] Windows automatic login or `logon` scheduling configured so MT5 can start unattended, or use a service wrapper like NSSM
- [ ] Windows Update set to manual — surprise reboots during high-impact news are how accounts die; patch on weekends
- [ ] RDP port restricted / strong password / ideally VPN-only access
- [ ] `.env` permissions tightened (it carries DB credentials)
- [ ] MT5 investor password nowhere on the box — master password only in `.env`
- [ ] Telegram alerts verified after move: close a small test position and confirm the ping

## 8. Cutover checklist

1. Set everything up on the VPS while the local pipeline still runs
2. Verify the VPS bridge answers and the agent tunnel is live
3. Stop the local watchdog and local agent (avoid duplicate tunnels —
   the agent connection is unique per tunnel)
4. Start the VPS watchdog; confirm fills/positions visible in the dashboard
5. Fire a minimum-size webhook test signal end-to-end
6. Only then shut down the local MT5/bridge

## Cost of NOT doing this

Observed failure modes from the live-test phase: PC sleep killed the
pipeline overnight (silent, discovered hours later); a MetaQuotes restart
of the terminal broke the bridge with no auto-recovery; duplicate service
processes after manual restarts. The watchdog fixes the last one; only a
VPS fixes the first two.

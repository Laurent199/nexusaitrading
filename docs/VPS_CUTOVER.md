# VPS cutover runbook — Contabo node-1

Tailored to this exact setup. Two jobs run on the one VPS:

1. **Your personal trading infrastructure** — MT5 terminal (live account
   261161136), bridge :18765, pipeline services + watchdog. Frees your PC.
2. **The hosted fleet** — fleet manager + gateway :19000 for customer accounts.

Both share one Cloudflare tunnel with two hostnames — no second tunnel needed.

```
bridge.nexusautotrading.online   → 127.0.0.1:18765  (your personal bridge)
mt5fleet.nexusautotrading.online → 127.0.0.1:19000  (fleet gateway)
```

Capacity note: at 4 vCPU / 8 GB, budget ~1 GB for Windows + your personal
infrastructure, leaving room for ~10-14 fleet slots. Set `MaxInstances 12`
initially, not 20.

---

## Phase 0 — before the email arrives (on your PC, now)

Collect these into one folder you can paste from in the RDP session:

- `C:\Users\kizzo\.cloudflared\cert.pem`
- `C:\Users\kizzo\.cloudflared\14d18ddc-933e-4bf2-b20a-60762fe1104d.json`
- `D:\Apps\NexusTradingsignal\apps\api\.env`
- The fleet provisioning token you put in Render env vars
  (`HOSTED_MT5_PROVISIONING_TOKEN`) — you saved it nowhere else

The tunnel cert.pem is NOT needed for running an existing tunnel (only for
creating new ones), but copy it anyway.

## Phase 1 — first RDP session (15 minutes)

1. `Win+R` → `mstsc` → VPS IP → Administrator + your password
2. In the VPS: install MT5 **from HFM's own site** (not MetaQuotes generic):
   open Edge, go to hfm.com → Platforms → MT5 for Windows. Install to the
   default path. Do NOT log in yet — this is the clean template the fleet clones.
3. In the template terminal: close all charts, disable news (Tools → Options),
   then close MT5 completely.
4. Open an elevated PowerShell and run the fleet installer:

```powershell
cd $env:TEMP
# fetch the repo once so the installer is available
git clone https://github.com/Laurent199/nexusaitrading.git D:\Nexus
powershell -ExecutionPolicy Bypass -File D:\Nexus\infrastructure\deployment\install-hosted-mt5-vps.ps1 `
  -RepoUrl "https://github.com/Laurent199/nexusaitrading.git" `
  -InstallDir "D:\Nexus" `
  -FleetDir "D:\NexusFleet" `
  -NodeId "node-1" `
  -PublicBaseUrl "https://mt5fleet.nexusautotrading.online" `
  -ProvisioningToken "<paste-the-token-from-render>" `
  -MaxInstances 12
```

## Phase 2 — cloudflared (10 minutes, needs your browser)

```powershell
winget install --id Cloudflare.cloudflared -e
# copy cert.pem + the tunnel json from your PC (RDP clipboard or shared drive)
mkdir $env:USERPROFILE\.cloudflared
# paste both files there, then write the config:
```

Create `C:\Users\Administrator\.cloudflared\config.yml`:

```yaml
tunnel: 14d18ddc-933e-4bf2-b20a-60762fe1104d
credentials-file: C:\Users\Administrator\.cloudflared\14d18ddc-933e-4bf2-b20a-60762fe1104d.json
ingress:
  - hostname: bridge.nexusautotrading.online
    service: http://127.0.0.1:18765
  - hostname: mt5fleet.nexusautotrading.online
    service: http://127.0.0.1:19000
  - service: http_status:404
```

Then:

```powershell
cloudflared tunnel route dns 14d18ddc-933e-4bf2-b20a-60762fe1104d mt5fleet.nexusautotrading.online
cloudflared service install
```

The DNS-route command needs `cert.pem` present (it talks to the Cloudflare API).
`bridge.nexusautotrading.online` already has its DNS route from when you first
made the tunnel — do not recreate it.

## Phase 3 — your personal pipeline on the VPS (15 minutes)

1. Copy `apps/api/.env` content into `D:\Nexus\apps\api\.env` (paste via RDP)
2. Create the venv and install deps:

```powershell
cd D:\Nexus\apps\api
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

3. Log into MT5 with the live account (261161136, HFMarketsGlobal-Live20),
   enable Algo Trading (toolbar button green), keep terminal open
4. Start bridge + agent manually once to verify:

```powershell
cd D:\Nexus\integrations\mt5\python_bridge
pip install -r requirements.txt
# set MT5_PATH/BRIDGE env as in agent.json, then:
curl http://127.0.0.1:18765/health   # expect account login 261161136
```

5. Point the pipeline at the VPS loopback bridge: in the VPS copy of `.env`,
   `MT5_BRIDGE_URL=http://127.0.0.1:18765` (already correct)
6. Start the watchdog — it spawns collector/predictor/reconciler/guardian/
   news-sync/executor(shadow):

```powershell
cd D:\Nexus
D:\Nexus\apps\api\.venv\Scripts\python.exe -u scripts\watchdog.py
```

7. Bridge + watchdog auto-start: the install script already registered the
   fleet as a logon task; register two more for your personal stack —
   BUT the design doc is explicit: **interactive logon tasks only, never
   SYSTEM**. MT5/Python-bridge fail in session 0. Configure automatic logon
   for the fleet user (or use your provider's persistent console session).

## Phase 4 — cutover (order matters)

1. Verify on the VPS: `curl http://127.0.0.1:18765/health` shows your account
2. Verify tunnel: `curl https://bridge.nexusautotrading.online/health` — cloudflared
   replicas race, so this may already answer from EITHER machine
3. Verify fleet gateway: `curl https://mt5fleet.nexusautotrading.online/health`
   → `{"status":"ok","instances":0}`
4. **Stop the bridge, agent, MT5, watchdog, and cloudflared on your PC** —
   in that order. The tunnel now serves only the VPS.
5. Fire one webhook test signal or place a minimum manual order through the UI;
   confirm it lands in the VPS terminal
6. Guardian test: open a tiny manual position in the VPS MT5 without SL —
   watch it get bracketed within 30s in `D:\Nexus\logs\guardian.log`

## Phase 5 — fleet validation with a DEMO account first

The fleet gate forbids demo hosted accounts now — so validate with a second
live-capable demo path instead: temporarily connect YOUR OWN demo account as
environment=live is wrong... see note below.

Actually: validate the fleet mechanics using the internal API flow exactly as
the doc's section 5 describes, but with a demo account connected by a test
user whose row you flip in the DB (hosting is gated at connect-time, so a
direct DB insert for the test account is the honest test harness):

```sql
-- after connecting the demo account as self-hosted, flip it for the test:
UPDATE trading_accounts SET hosting_mode='hosted', provisioning_status='requested'
WHERE account_reference='<demo-login>';
```

Then watch `D:\NexusFleet\logs\` — within two poll cycles a slot should
provision, terminal+bridge start, and the account goes `connected` in the UI.
Smallest possible order open+close, then delete the test account and confirm
the slot retires.

## Rollback

If anything fails: restart bridge + agent + watchdog on your PC. The tunnel
replica on your PC resumes serving within seconds. Nothing is destructive —
the VPS can be rebuilt from scratch with this document alone.


---

## Addendum — what actually happened on node-1 (2026-12-15), corrections to the above

1. **No D: drive on Contabo Cloud VPS 4** — the D: that appears is the empty DVD
   drive. Everything lives on `C:\`: `C:\Nexus` (repo), `C:\NexusFleet` (fleet).
   73 GB free is plenty.
2. **Repo is `Laurent97/nexusaitrading`** — `Laurent199` is a stale duplicate.
   The VPS clone must point at Laurent97 (`git remote set-url origin`).
3. **cloudflared as a Windows service does not work** (service runs as SYSTEM,
   looks for config in systemprofile, and the service registration itself
   failed to start). Instead: scheduled task `NexusCloudflaredTunnel`,
   interactive logon, `--config C:\Users\Administrator\.cloudflared\config.yml tunnel run`.
   Same pattern as the fleet task.
4. **fleet_config.json BOM crash** — PowerShell `Set-Content -Encoding UTF8`
   writes a BOM; fixed in fleet_manager.py by reading `utf-8-sig`.
5. **Pipeline services read config from process env, not dotenv** — watchdog now
   loads `apps/api/.env` itself (commit after ca598d6). Without this every
   service crash-loops with `DATABASE_URL is not set`.
6. **ML deps + models are not in the repo** — the VPS needs
   `pip install joblib scikit-learn lightgbm xgboost` in the api venv, and
   `models/artifacts/` (gitignored, ~20 MB) copied from the PC via RDP
   clipboard as a zip.
7. **The bridge `/health` hides account info without the bearer token** —
   `account: null` is correct for unauthenticated probes, not a bug.
8. **venv python = launcher + child pair** — process counts are 2x what you'd
   expect (12 processes for 6 services). Scheduled tasks tracking the launcher
   may show `Ready` while the child keeps running. Verify by effect
   (curl the health endpoints), not by task state.
9. Four logon tasks on the VPS: `NexusCloudflaredTunnel`, `NexusHostedMT5Fleet`,
   `NexusMT5Bridge`, `NexusPipelineWatchdog`.
10. **Autologon is still required** — none of the tasks start after a reboot
    until `Administrator` logs in interactively. Configure autologon
    (netplwiz / registry AutologonCount) or use Contabo's VNC console to log
    in after every reboot. Without this, a Windows-update reboot takes the
    whole trading system down silently.

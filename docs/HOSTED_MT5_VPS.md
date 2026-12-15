# Hosted MT5 VPS fleet — users do not run local terminals

This deployment model lets users auto-trade through NEXUS without keeping a PC
or their own VPS online. NEXUS runs one isolated, portable MetaTrader 5
terminal plus one Python bridge per hosted trading account on a managed Windows
VPS fleet.

## Architecture

```text
User browser
   │  1. submits MT5 login/server/master password, chooses NEXUS Cloud VPS
   ▼
Render API ── stores credentials encrypted in Postgres
   ▲  2. fleet controller polls with HOSTED_MT5_PROVISIONING_TOKEN
   │     and receives only active hosted MT5/FTMO accounts
   │
Windows VPS fleet node
   ├─ fleet_manager.py
   │   ├─ slot-001: portable MT5 terminal + loopback bridge :19100
   │   ├─ slot-002: portable MT5 terminal + loopback bridge :19101
   │   └─ ...
   └─ fleet gateway :19000
        /a/<account-id>/order → 127.0.0.1:<slot-port>/order
   ▲
   └─ Cloudflare Tunnel → https://mt5fleet.nexusautotrading.online
```

After provisioning, the fleet writes a per-account `bridge_url` and random
`bridge_token` back to the API. Normal order execution then uses the existing
`MT5Adapter` path — no change is needed in the executor, guardian, or webhook
flow.

## Hard requirements and limitations

- **Windows is required.** MetaTrader5 Python integration does not run on
  Linux/Docker.
- **One terminal instance per trading account.** A single MT5 terminal can be
  logged into only one account at a time. Do not try to multiplex accounts
  through one terminal.
- **Interactive Windows session required.** MT5 is still a GUI application.
  Run the fleet as a normal Windows user at logon, not as SYSTEM/session 0.
- **Credential custody changes.** In hosted mode the API must decrypt and send
  the user's master/trading password to the VPS. Passwords are encrypted in
  Postgres, but NEXUS infrastructure can use them. This is materially different
  from the self-hosted agent model.
- **Broker/prop-firm terms.** Some brokers and prop firms restrict credential
  sharing, copy trading, or third-party automation. Confirm terms before
  enabling live users.
- **Regulatory review.** Executing trades in customer accounts can be regulated
  as copy trading, portfolio management, or investment advice depending on
  jurisdiction. Get legal advice before commercial launch.

## Capacity planning

Start conservatively and measure real memory/CPU with your broker terminals:

| VPS size | Practical starting capacity |
|---|---:|
| 2 vCPU / 4 GB | 5-8 MT5 accounts |
| 4 vCPU / 8 GB | 12-20 MT5 accounts |
| 8 vCPU / 16 GB | 25-40 MT5 accounts |

MT5 memory use varies by broker, symbols, charts/history, and terminal build.
Set `max_instances` below what the node can reliably handle. Add another VPS
and fleet controller when the first node reaches capacity; use a unique
`node_id` and `public_base_url` per node (for example `eu-1` /
`mt5fleet-eu-1`, `eu-2` / `mt5fleet-eu-2`). The API deterministically shards
accounts across the IDs in `HOSTED_MT5_NODES`; keep that list identical on
every node. Adding a node rebalances some accounts and causes a short
re-provisioning interruption for the accounts that move.

## 1. Apply the API migration and configure Render

Apply the migration to Postgres:

```sql
-- apps/api/migrations/014_hosted_mt5.sql
```

On Render, set:

| Environment variable | Purpose |
|---|---|
| `HOSTED_MT5_PROVISIONING_TOKEN` | long random secret shared only with fleet nodes |
| `HOSTED_MT5_NODES` | comma-separated stable node IDs, for example `eu-1` or `eu-1,eu-2` |
| `BROKER_CREDENTIALS_ENCRYPTION_KEY` | existing credential encryption key; must remain stable |
| `TRADING_ENABLED` / `EXECUTION_MODE` | according to your rollout stage |

Generate the provisioning token:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Do **not** point `MT5_BRIDGE_URL` at the fleet gateway as a substitute for
hosted accounts. That global setting is still for your single market-data or
legacy bridge. Hosted accounts use their own encrypted per-account endpoint.

## 2. Provision the Windows VPS

Recommended first node: Windows Server 2022, 4 vCPU, 8 GB RAM, 80+ GB SSD,
region close to the primary broker server.

Initial manual steps:

1. Create a non-admin or least-privilege Windows user such as `nexusfleet`.
2. Log in over RDP as that user.
3. Install MetaTrader 5 once. This installation is only the clean template;
   do not log it into a customer account. The default template path is
   `C:\Program Files\MetaTrader 5`.
4. In the template terminal, disable unneeded plugins/news/widgets, then close
   it. The fleet copies this template per account.
5. Install Cloudflare `cloudflared` if it is not already installed.

## 3. Install the fleet controller

Copy `infrastructure/deployment/install-hosted-mt5-vps.ps1` values as needed,
then run in elevated PowerShell as the Windows user that will own MT5:

```powershell
powershell -ExecutionPolicy Bypass -File .\infrastructure\deployment\install-hosted-mt5-vps.ps1 `
  -RepoUrl "https://github.com/Laurent199/nexusaitrading.git" `
  -InstallDir "D:\Nexus" `
  -FleetDir "D:\NexusFleet" `
  -ApiBase "https://api.nexusautotrading.online/api/v1" `
  -NodeId "node-1" `
  -PublicBaseUrl "https://mt5fleet.nexusautotrading.online" `
  -ProvisioningToken "<same-long-random-token-as-render>" `
  -MaxInstances 20
```

The script:

- clones or updates the repo,
- creates `integrations/mt5/fleet/.venv`,
- installs Python dependencies,
- writes `fleet_config.json` on first run,
- registers `NexusHostedMT5Fleet` as an interactive-logon scheduled task.

Inspect and edit `D:\Nexus\integrations\mt5\fleet\fleet_config.json` before
starting if paths differ.

## 4. Expose the fleet gateway through Cloudflare Tunnel

The gateway listens only on loopback port 19000. A named Cloudflare tunnel
provides TLS and avoids opening inbound VPS firewall ports.

On the VPS:

```powershell
cloudflared tunnel login
cloudflared tunnel create nexus-hosted-mt5
```

Create `C:\Users\<fleet-user>\.cloudflared\config.yml` (use the JSON filename
created by the previous command):

```yaml
tunnel: nexus-hosted-mt5
credentials-file: C:\Users\<fleet-user>\.cloudflared\<tunnel-id>.json
ingress:
  - hostname: mt5fleet.nexusautotrading.online
    service: http://127.0.0.1:19000
  - service: http_status:404
```

Then:

```powershell
cloudflared tunnel route dns nexus-hosted-mt5 mt5fleet.nexusautotrading.online
cloudflared service install
```

Start or restart the cloudflared service after editing the config.

The fleet gateway itself has no admin API. It only forwards `/a/<account-id>/…`
to the account's loopback bridge. Each bridge still requires its own random
bearer token for account data and order endpoints.

## 5. Start and verify

```powershell
Start-ScheduledTask -TaskName NexusHostedMT5Fleet
curl.exe https://mt5fleet.nexusautotrading.online/health
```

Expected gateway response:

```json
{"status":"ok","instances":0}
```

Then connect a **demo** MT5 account from the web UI using
**NEXUS Cloud VPS — no local MT5**. Within one or two poll cycles the account
should show `cloud ready` / `connected`. Check these logs if not:

- `D:\NexusFleet\logs\slot-001-bridge.log`
- `D:\NexusFleet\logs\slot-001-bridge.err.log`
- the scheduled task output / fleet console
- API logs for `/internal/hosted-mt5/*` authorization failures

End-to-end demo validation:

1. Verify account equity/login appear in NEXUS.
2. Place the smallest possible manual demo order.
3. Confirm it appears in the correct MT5 terminal/account.
4. Close it from NEXUS.
5. Enable auto-trading only after manual open/close succeeds.

## 6. Reboot behavior

The scheduled task starts at interactive logon. Therefore the VPS must log the
fleet user in after reboot. Options:

- use your VPS provider's persistent console/VDI session mechanism,
- configure automatic logon for a dedicated low-privilege user,
- or use a Windows watchdog/service wrapper that can create an interactive
  session (validate carefully; many service wrappers still start GUI apps in
  session 0 and will not work).

Do not register MT5 or the fleet manager as a SYSTEM scheduled task. Windows
session isolation commonly prevents GUI terminal processes and the Python MT5
module from attaching correctly.

## 7. Security checklist

- [ ] Render `HOSTED_MT5_PROVISIONING_TOKEN` is at least 32 random hex bytes.
- [ ] Token exists only in Render env and `fleet_config.json`; never in Git.
- [ ] VPS firewall has no inbound rule for ports 19000/19100+; Cloudflare uses outbound tunneling.
- [ ] RDP restricted by IP/VPN where possible; MFA at the cloud/provider layer.
- [ ] Fleet Windows user is low-privilege; broker credentials are not typed into shared terminals manually.
- [ ] Windows Update reboots are controlled and outside market-sensitive periods.
- [ ] `D:\NexusFleet` ACLs are limited to the fleet user and administrators.
- [ ] Customers explicitly consent to hosted credential custody.
- [ ] Live rollout starts with a small number of users and manual kill-switch procedures tested.

## 8. Operations

### Add capacity

Edit `max_instances` in `fleet_config.json` and restart the scheduled task.
Stay within measured resource headroom.

### Move a user off hosted mode

Removing the trading account in NEXUS removes it from the control-plane list;
the fleet stops its terminal/bridge and moves the slot directory under
`D:\NexusFleet\retired` so a future customer never inherits terminal state.
Review and delete retired directories manually when they are no longer needed
for audit or troubleshooting.

### Upgrade code

```powershell
cd D:\Nexus
git pull --ff-only
Stop-ScheduledTask -TaskName NexusHostedMT5Fleet
Start-ScheduledTask -TaskName NexusHostedMT5Fleet
```

The controller reuses existing slot mappings from `D:\NexusFleet\fleet_state.json`.

### Split fleets by broker/region

Use separate VPS nodes when you need different broker-branded terminal
templates or lower latency to different broker regions. Each node gets a unique
`node_id`, hostname, and cloudflared tunnel but shares the same provisioning
token. Set `HOSTED_MT5_NODES` on the API to the full stable ID list, then pass
each node its own `-NodeId` during installation.

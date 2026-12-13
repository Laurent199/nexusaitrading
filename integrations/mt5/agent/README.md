# NEXUS MT5 Agent

Self-contained broker bridge that lets a NEXUS user trade their **own**
MetaTrader 5 account — no shared server bridge required. The agent runs on
the Windows PC where MT5 is installed, exposes the bridge through an
automatic Cloudflare tunnel, and registers itself with the user's NEXUS
account. Orders placed in the app then execute on *their* MT5 account.

## Requirements

- Windows PC with **MetaTrader 5** installed
- MT5 terminal logged into the trading account (use the **master/trade**
  password, not the investor password)
- Python 3.10+ on PATH

## Setup

```bat
cd integrations\mt5\agent
copy agent.json.example agent.json
```

Edit `agent.json`:

| Field | What to put |
|---|---|
| `nexus_email` / `nexus_password` | Your NEXUS app login |
| `mt5_login` | MT5 account number |
| `mt5_password` | MT5 master/trade password (stays on this PC — never sent to NEXUS) |
| `mt5_server` | Broker server name, e.g. `BrokerName-Demo` |
| `mt5_path` | Path to `terminal64.exe` (default is standard install) |
| `local_port` | Local bridge port (default 18765) |
| `environment` | `demo` or `live` |

Then:

```bat
pip install -r requirements.txt
start_agent.bat
```

On first run the agent will:

1. Log into NEXUS and register the MT5 account if it doesn't exist.
2. Start the local bridge and wait for MT5 to connect.
3. Download `cloudflared` on first use (or find it on PATH) and open a
   temporary public tunnel — no Cloudflare account needed.
4. Register the tunnel URL + a generated bridge token on the account and
   run VERIFY automatically.

You should see `NEXUS account connected — equity ... Trading is live.`
Keep the window open while trading; close it to stop the agent.

## How it stays connected

- The agent watches the bridge and tunnel every 10 s. If the tunnel drops
  or its URL changes, it restarts it and re-registers automatically.
- The NEXUS API calls `connect()` before every order/position dispatch, so
  routing to your bridge is re-established even if the API restarts.
- `agent.json` stores your NEXUS password and the bridge token in plain
  text on this PC — keep the file private (it is git-ignored by convention;
  do not commit it).

## Troubleshooting

- **"Bridge failed to start"** — MT5 terminal isn't running/logged in, or
  `mt5_path`/`mt5_login`/`mt5_server` are wrong. Log into MT5 manually
  first, then re-run.
- **First run takes ~1 minute at "Tunnel live"** — normal. The agent waits
  for Cloudflare's edge to propagate the temporary URL before registering;
  don't close the window during this.
- **Tunnel URL keeps changing** — normal for quick tunnels; the agent
  re-registers automatically. If your PC sleeps, restart the agent.
- **Multiple MT5 accounts on one PC** — run a second agent folder with a
  different `local_port` and `agent.json`.

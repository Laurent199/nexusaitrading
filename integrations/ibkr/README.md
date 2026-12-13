# NEXUS IBKR Bridge

Run this process on the machine where TWS or IB Gateway is installed.

```powershell
cd integrations/ibkr
pip install -r requirements.txt
Copy-Item .env.example .env
python bridge.py
```

Enable API connections in TWS/IB Gateway and configure the NEXUS account with:

- Bridge URL: `http://127.0.0.1:9100` or a secure tunnel URL
- Bridge token: the `IBKR_BRIDGE_TOKEN` value
- Account ID: the IB account number
- Server: TWS/IB Gateway host
- Password field: not used by this bridge; authentication is handled by the running TWS/Gateway session

Use paper trading first. The bridge exposes account, positions, market orders, close-position, quote, and contract operations to the NEXUS HTTP adapter.

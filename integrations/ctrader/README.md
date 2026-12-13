# NEXUS cTrader Open API Bridge

Run this process on a host with outbound access to cTrader Open API.

```powershell
cd integrations/ctrader
pip install -r requirements.txt
Copy-Item .env.example .env
python bridge.py
```

Before connecting, create a Spotware Open API app and obtain:

- app/client ID
- app/client secret
- OAuth access token
- cTrader account ID (`ctid_trader_account_id`)

Configure the NEXUS account with the bridge URL and bridge token. Enter cTrader credentials through the account connection fields. Symbol names require `symbol_ids` mappings until symbol-name discovery is added.

Use the demo environment before live trading. The bridge exposes account, reconcile/positions, market orders, closes, quotes, and the normalized HTTP contract used by NEXUS.

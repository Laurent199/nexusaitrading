"""NEXUS IBKR bridge for TWS or IB Gateway.

Runs beside TWS/IB Gateway and exposes the normalized HTTP contract used by
services/execution/adapters/http_bridge.py.

Setup:
  pip install fastapi uvicorn ib-insync
  python bridge.py
"""

import os
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from ib_insync import Forex, IB, MarketOrder, Position, Stock, Trade


def _load_env() -> None:
    env_file = Path(__file__).with_name(".env")
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


_load_env()

HOST = os.environ.get("BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("BRIDGE_PORT", "9100"))
BRIDGE_TOKEN = os.environ.get("IBKR_BRIDGE_TOKEN", "")
TWS_HOST = os.environ.get("IBKR_HOST", "127.0.0.1")
TWS_PORT = int(os.environ.get("IBKR_PORT", "7497"))
CLIENT_ID = int(os.environ.get("IBKR_CLIENT_ID", "10"))

sessions: dict[str, IB] = {}

app = FastAPI(title="NEXUS IBKR Bridge")


def _auth(authorization: str | None = Header(default=None)) -> None:
    if BRIDGE_TOKEN and authorization != f"Bearer {BRIDGE_TOKEN}":
        raise HTTPException(401, "Invalid bridge token")


def _session(account_id: str) -> IB:
    ib = sessions.get(account_id)
    if ib is None or not ib.isConnected():
        raise HTTPException(503, "IBKR bridge is not connected")
    return ib


def _contract(symbol: str):
    clean = symbol.upper().replace("/", "")
    if len(clean) == 6 and clean[:3].isalpha() and clean[3:].isalpha():
        return Forex(clean)
    return Stock(clean, "SMART", "USD")


def _account_snapshot(ib: IB) -> dict[str, Any]:
    values = {v.tag: v.value for v in ib.accountValues()}
    account = ib.managedAccounts()[0] if ib.managedAccounts() else ""
    def number(name: str, default: float = 0.0) -> float:
        try:
            return float(values.get(name, default))
        except (TypeError, ValueError):
            return default

    return {
        "login": account,
        "account_id": account,
        "server": f"{TWS_HOST}:{TWS_PORT}",
        "balance": number("NetLiquidation", number("TotalCashValue")),
        "equity": number("NetLiquidation", number("TotalCashValue")),
        "cash": number("TotalCashValue"),
        "currency": values.get("Currency", "USD"),
    }


@app.get("/health", dependencies=[Depends(_auth)])
async def health() -> dict[str, Any]:
    return {"status": "ok", "sessions": len(sessions)}


@app.post("/accounts/{account_id}/connect", dependencies=[Depends(_auth)])
async def connect(account_id: str, body: dict[str, Any]) -> dict[str, Any]:
    creds = body.get("credentials") or {}
    host = str(creds.get("bridge_host") or TWS_HOST)
    raw_port = creds.get("bridge_port")
    if raw_port is None:
        raw_port = creds.get("server") if str(creds.get("server") or "").isdigit() else TWS_PORT
    port = int(raw_port)
    client_id = int(creds.get("client_id") or CLIENT_ID)

    ib = sessions.get(account_id)
    if ib is None:
        ib = IB()
    if ib.isConnected():
        ib.disconnect()
    ib.connect(host, port, clientId=client_id, timeout=15, readonly=False)
    if not ib.isConnected():
        raise HTTPException(503, "Could not connect to TWS/IB Gateway")

    sessions[account_id] = ib
    snapshot = _account_snapshot(ib)
    expected = str(creds.get("account_number") or creds.get("account_id") or "")
    if expected and snapshot["login"] and expected != snapshot["login"]:
        ib.disconnect()
        sessions.pop(account_id, None)
        raise HTTPException(409, f"IBKR is logged into account {snapshot['login']}, not {expected}")
    return snapshot


@app.post("/accounts/{account_id}/disconnect", dependencies=[Depends(_auth)])
async def disconnect(account_id: str) -> dict[str, bool]:
    ib = sessions.pop(account_id, None)
    if ib is not None and ib.isConnected():
        ib.disconnect()
    return {"ok": True}


@app.get("/accounts/{account_id}/account", dependencies=[Depends(_auth)])
async def account(account_id: str) -> dict[str, Any]:
    return _account_snapshot(_session(account_id))


@app.get("/accounts/{account_id}/positions", dependencies=[Depends(_auth)])
async def positions(account_id: str) -> dict[str, list[dict[str, Any]]]:
    ib = _session(account_id)
    out = []
    for position in ib.positions():
        if position.position == 0:
            continue
        out.append({
            "position_id": position.contract.conId,
            "ticket": position.contract.conId,
            "symbol": position.contract.symbol,
            "side": "BUY" if position.position > 0 else "SELL",
            "volume": abs(position.position),
            "average_cost": position.avgCost,
        })
    return {"positions": out}


@app.post("/accounts/{account_id}/orders", dependencies=[Depends(_auth)])
async def place_order(account_id: str, body: dict[str, Any]) -> dict[str, Any]:
    ib = _session(account_id)
    side = str(body.get("side", "BUY")).upper()
    volume = float(body.get("volume", 0))
    if side not in ("BUY", "SELL") or volume <= 0:
        raise HTTPException(400, "Invalid side or volume")

    contract = _contract(str(body["symbol"]))
    qualified = ib.qualifyContracts(contract)
    if not qualified:
        raise HTTPException(404, f"Contract not found: {body.get('symbol')}")

    order = MarketOrder(side, volume)
    trade: Trade = ib.placeOrder(qualified[0], order)
    for _ in range(100):
        ib.waitOnUpdate(timeout=0.1)
        if trade.orderStatus.status in ("Filled", "Cancelled", "ApiCancelled", "Inactive"):
            break

    status = trade.orderStatus.status
    if status != "Filled":
        return {"ok": False, "retcode": status, "comment": trade.orderStatus.status}

    return {
        "ok": True,
        "position_id": trade.order.orderId,
        "order": trade.order.orderId,
        "price": trade.orderStatus.avgFillPrice,
    }


@app.post("/accounts/{account_id}/positions/{position_id}/close", dependencies=[Depends(_auth)])
async def close_position(account_id: str, position_id: str) -> dict[str, Any]:
    ib = _session(account_id)
    try:
        con_id = int(position_id)
    except ValueError:
        raise HTTPException(400, "IBKR position ID must be a contract conId")

    for position in ib.positions():
        if position.contract.conId != con_id:
            continue
        contract = position.contract
        side = "SELL" if position.position > 0 else "BUY"
        trade = ib.placeOrder(contract, MarketOrder(side, abs(position.position)))
        ib.waitOnUpdate(timeout=2)
        return {
            "ok": trade.orderStatus.status in ("Filled", "Submitted", "PreSubmitted"),
            "deal": trade.order.orderId,
            "price": trade.orderStatus.avgFillPrice,
        }
    raise HTTPException(404, "IBKR position not found")


@app.get("/accounts/{account_id}/quotes/{symbol}", dependencies=[Depends(_auth)])
async def quote(account_id: str, symbol: str) -> dict[str, Any]:
    ib = _session(account_id)
    contract = _contract(symbol)
    qualified = ib.qualifyContracts(contract)
    if not qualified:
        raise HTTPException(404, f"Contract not found: {symbol}")
    ticker = ib.reqTickers(qualified[0])[0]
    return {"bid": ticker.bid, "ask": ticker.ask, "last": ticker.last, "time": 0}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)

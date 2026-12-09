"""NEXUS MT5 Python bridge.

Runs on the Windows host where the MetaTrader 5 terminal is installed and
logged in. Exposes a local HTTP API consumed by the market-data engine
(quotes/candles) and, in Sprint 5, the execution gateway (orders).

Requirements (on the bridge host):
    pip install fastapi uvicorn MetaTrader5

Run:
    python bridge.py            # listens on 127.0.0.1:9000 by default

Endpoints:
    GET  /health                     terminal + account status
    GET  /quote/{symbol}             latest tick (bid/ask/last/time)
    GET  /candles/{symbol}/{tf}?n=   OHLC candles, n bars back
    POST /order                      Sprint 5: token-authenticated orders
"""

import os
from contextlib import asynccontextmanager

import MetaTrader5 as mt5  # type: ignore
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

HOST = os.environ.get("BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("BRIDGE_PORT", "9000"))
BRIDGE_TOKEN = os.environ.get("MT5_BRIDGE_TOKEN", "")

# NEXUS timeframe -> MT5 timeframe constant
TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
    "D1": mt5.TIMEFRAME_D1,
}


def _normalize_symbol(symbol: str) -> str:
    """'EUR/USD' -> 'EURUSD'; already-broker symbols pass through."""
    return symbol.upper().replace("/", "").replace(".", "").replace("_", "")


def _require_mt5():
    term = mt5.terminal_info()
    if term is None:
        raise HTTPException(503, f"MT5 terminal unreachable: {mt5.last_error()}")
    return term


def _auth(authorization: str | None = Header(default=None)) -> None:
    if not BRIDGE_TOKEN:
        return
    if authorization != f"Bearer {BRIDGE_TOKEN}":
        raise HTTPException(401, "Invalid bridge token")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
    yield
    mt5.shutdown()


app = FastAPI(title="NEXUS MT5 Bridge", lifespan=lifespan)


@app.get("/health")
async def health():
    _require_mt5()
    account = mt5.account_info()
    return {
        "status": "ok",
        "terminal": mt5.terminal_info()._asdict() if mt5.terminal_info() else None,
        "account": {
            "login": account.login,
            "server": account.server,
            "balance": account.balance,
            "equity": account.equity,
        }
        if account
        else None,
    }


@app.get("/quote/{symbol}")
async def quote(symbol: str):
    _require_mt5()
    tick = mt5.symbol_info_tick(_normalize_symbol(symbol))
    if tick is None:
        raise HTTPException(404, f"No tick for {symbol}")
    return {
        "bid": tick.bid,
        "ask": tick.ask,
        "last": tick.last,
        "volume": tick.volume,
        "time": tick.time,
    }


@app.get("/candles/{symbol}/{timeframe}")
async def candles(symbol: str, timeframe: str, n: int = 500):
    _require_mt5()
    tf = TIMEFRAMES.get(timeframe.upper())
    if tf is None:
        raise HTTPException(400, f"Unsupported timeframe {timeframe}")
    rates = mt5.copy_rates_from_pos(_normalize_symbol(symbol), tf, 0, min(n, 10000))
    if rates is None or len(rates) == 0:
        raise HTTPException(404, f"No candles for {symbol} {timeframe}")
    return {
        "symbol": symbol.upper(),
        "timeframe": timeframe.upper(),
        "candles": [
            {
                "time": int(r["time"]),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "tick_volume": int(r["tick_volume"]),
            }
            for r in rates
        ],
    }


class OrderRequest(BaseModel):
    symbol: str
    side: str  # BUY | SELL
    volume: float
    sl: float | None = None
    tp: float | None = None
    order_type: str = "MARKET"


@app.post("/order", dependencies=[Depends(_auth)])
async def order(req: OrderRequest):
    """Sprint 5: dispatch validated orders from the execution gateway."""
    _require_mt5()
    raise HTTPException(501, "Order execution lands in Sprint 5")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)

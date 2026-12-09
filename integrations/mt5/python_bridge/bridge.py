"""NEXUS MT5 Python bridge.

Runs on the Windows host where the MetaTrader 5 terminal is installed.
Exposes a local HTTP API consumed by the market-data engine (quotes/
candles) and, in Sprint 5, the execution gateway (orders).

The MT5 terminal must be running and logged into the trading account
(manual login is the most reliable path). Credentials below are used as
a fallback via mt5.initialize(login=..., password=..., server=...).

Setup:
    pip install fastapi uvicorn MetaTrader5
    cp .env.example .env   # fill in account + token
    python bridge.py

Endpoints:
    GET  /health                     terminal + account status
    GET  /quote/{symbol}             latest tick (bid/ask/last/time)
    GET  /candles/{symbol}/{tf}?n=   OHLC candles, n bars back
    POST /order                      Sprint 5: token-authenticated orders
"""

import os
import time as _time
from contextlib import asynccontextmanager
from pathlib import Path

import MetaTrader5 as mt5  # type: ignore
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel


def _load_env() -> None:
    env_file = Path(__file__).with_name(".env")
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_env()

HOST = os.environ.get("BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("BRIDGE_PORT", "9000"))
BRIDGE_TOKEN = os.environ.get("MT5_BRIDGE_TOKEN", "") or os.environ.get("BRIDGE_TOKEN", "")
MT5_LOGIN = os.environ.get("MT5_LOGIN", "")
# Master (read-write) password — required for API sessions; the investor
# password is view-only and fails authorization.
MT5_PASSWORD = os.environ.get("MT5_TRADE_PASSWORD") or os.environ.get("MT5_PASSWORD", "")
MT5_SERVER = os.environ.get("MT5_SERVER", "")
MT5_PATH = os.environ.get("MT5_PATH", r"C:\Program Files\MetaTrader 5\terminal64.exe")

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
    return symbol.upper().replace("/", "").replace(".", "").replace("_", "")


def _symbol(name: str):
    """Resolve a broker symbol, adding it to Market Watch if needed."""
    sym = _normalize_symbol(name)
    info = mt5.symbol_info(sym)
    if info is None:
        # try common suffixes used by brokers
        for cand in (sym + "m", sym + ".a", sym + "_", "GOLD" if sym.startswith("XAU") else sym):
            if mt5.symbol_select(cand, True):
                sym = cand
                break
    mt5.symbol_select(sym, True)
    return sym


def _require_mt5():
    term = mt5.terminal_info()
    if term is None:
        raise HTTPException(503, f"MT5 terminal unreachable: {mt5.last_error()}")
    return term


_offset_cache = {"offset": 0, "at": 0.0}


def _server_offset_seconds() -> int:
    """MT5 bar/tick epochs are on the broker's server clock (e.g. EET = UTC+2),
    not true UTC. Estimate the offset by comparing a live tick's epoch to
    system UTC, snapped to the nearest 30 minutes. Cached for 5 minutes."""
    now = _time.time()
    if now - _offset_cache["at"] < 300:
        return _offset_cache["offset"]
    offset = 0
    try:
        tick = mt5.symbol_info_tick(_symbol("EURUSD"))
        if tick is not None and tick.time:
            delta = tick.time - now
            snapped = int(round(delta / 1800) * 1800)
            if abs(snapped) <= 14 * 3600:
                offset = snapped
    except Exception:
        pass
    _offset_cache.update(offset=offset, at=now)
    return offset


def _auth(authorization: str | None = Header(default=None)) -> None:
    if not BRIDGE_TOKEN:
        return
    if authorization != f"Bearer {BRIDGE_TOKEN}":
        raise HTTPException(401, "Invalid bridge token")


@asynccontextmanager
async def lifespan(app: FastAPI):
    kwargs = {}
    if os.path.exists(MT5_PATH):
        kwargs["path"] = MT5_PATH
    # Prefer attaching to the already-logged-in terminal; fall back to
    # credential login if no session exists.
    if not mt5.initialize(**kwargs):
        first_err = mt5.last_error()
        if MT5_LOGIN and MT5_PASSWORD:
            kwargs.update(login=int(MT5_LOGIN), password=MT5_PASSWORD, server=MT5_SERVER)
            if not mt5.initialize(**kwargs):
                raise RuntimeError(f"MT5 initialize failed: attach={first_err} login={mt5.last_error()}")
        else:
            raise RuntimeError(f"MT5 initialize failed: {first_err}")
    yield
    mt5.shutdown()


app = FastAPI(title="NEXUS MT5 Bridge", lifespan=lifespan)


@app.get("/health")
async def health():
    _require_mt5()
    account = mt5.account_info()
    term = mt5.terminal_info()
    return {
        "status": "ok",
        "terminal": {"name": term.name, "build": term.build} if term else None,
        "account": {
            "login": account.login,
            "server": account.server,
            "balance": account.balance,
            "equity": account.equity,
            "currency": account.currency,
        }
        if account
        else None,
    }


@app.get("/quote/{symbol}")
async def quote(symbol: str):
    _require_mt5()
    tick = mt5.symbol_info_tick(_symbol(symbol))
    if tick is None:
        raise HTTPException(404, f"No tick for {symbol}")
    return {
        "bid": tick.bid,
        "ask": tick.ask,
        "last": tick.last,
        "volume": tick.volume,
        "time": tick.time - _server_offset_seconds(),
    }


@app.get("/candles/{symbol}/{timeframe}")
async def candles(symbol: str, timeframe: str, n: int = 500):
    _require_mt5()
    tf = TIMEFRAMES.get(timeframe.upper())
    if tf is None:
        raise HTTPException(400, f"Unsupported timeframe {timeframe}")
    rates = mt5.copy_rates_from_pos(_symbol(symbol), tf, 0, min(n, 10000))
    if rates is None or len(rates) == 0:
        raise HTTPException(404, f"No candles for {symbol} {timeframe}")
    offset = _server_offset_seconds()
    return {
        "symbol": symbol.upper(),
        "timeframe": timeframe.upper(),
        "candles": [
            {
                "time": int(r["time"]) - offset,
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

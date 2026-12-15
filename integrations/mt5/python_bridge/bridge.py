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

import hmac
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
MT5_PORTABLE = os.environ.get("MT5_PORTABLE", "").strip().lower() in {"1", "true", "yes"}
MT5_INIT_TIMEOUT_MS = int(os.environ.get("MT5_INIT_TIMEOUT_MS", "60000"))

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
    if not hmac.compare_digest(authorization or "", f"Bearer {BRIDGE_TOKEN}"):
        raise HTTPException(401, "Invalid bridge token")


def _initialize_kwargs() -> dict:
    kwargs = {"timeout": MT5_INIT_TIMEOUT_MS}
    if os.path.exists(MT5_PATH):
        kwargs["path"] = MT5_PATH
    if MT5_PORTABLE:
        kwargs["portable"] = True
    return kwargs


def _mt5_initialize(kwargs: dict) -> bool:
    """Initialize across MetaTrader5 package versions.

    timeout/portable are documented by current MetaQuotes versions, but older
    5.0.x builds accept only path/login/password/server. Fleet terminals are
    already launched with /portable, so legacy fallback is still safe there.
    """
    try:
        return bool(mt5.initialize(**kwargs))
    except TypeError:
        legacy = {
            key: value
            for key, value in kwargs.items()
            if key in {"path", "login", "password", "server"}
        }
        return bool(mt5.initialize(**legacy))


@asynccontextmanager
async def lifespan(app: FastAPI):
    kwargs = _initialize_kwargs()
    # Prefer attaching to the already-logged-in terminal; fall back to
    # credential login if no session exists.
    if not _mt5_initialize(kwargs):
        first_err = mt5.last_error()
        if MT5_LOGIN and MT5_PASSWORD:
            kwargs.update(login=int(MT5_LOGIN), password=MT5_PASSWORD, server=MT5_SERVER)
            if not _mt5_initialize(kwargs):
                raise RuntimeError(f"MT5 initialize failed: attach={first_err} login={mt5.last_error()}")
        else:
            raise RuntimeError(f"MT5 initialize failed: {first_err}")
    yield
    mt5.shutdown()


app = FastAPI(title="NEXUS MT5 Bridge", lifespan=lifespan)


@app.get("/health")
async def health(authorization: str | None = Header(default=None)):
    _require_mt5()
    authorized = not BRIDGE_TOKEN or hmac.compare_digest(authorization or "", f"Bearer {BRIDGE_TOKEN}")
    account = mt5.account_info() if authorized else None
    term = mt5.terminal_info()
    return {
        "status": "ok",
        "terminal": {
            "name": term.name,
            "build": term.build,
            "connected": bool(getattr(term, "connected", False)),
            "trade_allowed": bool(getattr(term, "trade_allowed", False)),
            "tradeapi_disabled": bool(getattr(term, "tradeapi_disabled", True)),
        }
        if term
        else None,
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


@app.get("/account", dependencies=[Depends(_auth)])
async def account():
    """Full MT5 account state — balance, equity, margin, floating P/L."""
    _require_mt5()
    term = mt5.terminal_info()
    acc = mt5.account_info()
    if acc is None:
        raise HTTPException(503, "No account info")
    return {
        "login": acc.login,
        "server": acc.server,
        "name": acc.name,
        "company": acc.company,
        "currency": acc.currency,
        "leverage": acc.leverage,
        "balance": acc.balance,
        "credit": acc.credit,
        "equity": acc.equity,
        "margin": acc.margin,
        "margin_free": acc.margin_free,
        "margin_level": acc.margin_level,
        "profit": acc.profit,
        "trade_allowed": bool(acc.trade_allowed),
        "terminal_trade_allowed": bool(getattr(term, "trade_allowed", False)) if term else False,
        "terminal_tradeapi_disabled": bool(getattr(term, "tradeapi_disabled", True)) if term else True,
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


def _filling_mode(symbol) -> int:
    # symbol.filling_mode bitmask: 1=FOK 2=IOC 4=RETURN
    fm = getattr(symbol, "filling_mode", 0) or 0
    for flag, const in (
        (4, mt5.ORDER_FILLING_RETURN),
        (2, mt5.ORDER_FILLING_IOC),
        (1, mt5.ORDER_FILLING_FOK),
    ):
        if fm & flag:
            return const
    return mt5.ORDER_FILLING_RETURN


def _send_market(symbol: str, side: str, volume: float, sl=None, tp=None, position: int | None = None):
    sym = _symbol(symbol)
    info = mt5.symbol_info(sym)
    tick = mt5.symbol_info_tick(sym)
    if info is None or tick is None:
        raise HTTPException(404, f"No market data for {symbol}")
    is_buy = side.upper() == "BUY"
    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": sym,
        "volume": float(volume),
        "type": mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL,
        "price": tick.ask if is_buy else tick.bid,
        "deviation": 50,
        "magic": 0,
        "comment": "NEXUS",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": _filling_mode(info),
    }
    if position is not None:
        request["position"] = position
    if sl is not None:
        request["sl"] = float(sl)
    if tp is not None:
        request["tp"] = float(tp)
    result = mt5.order_send(request)
    if result is None:
        raise HTTPException(502, f"order_send failed: {mt5.last_error()}")
    return {
        "retcode": result.retcode,
        "deal": result.deal,
        "order": result.order,
        "position_id": result.order or None,
        "price": result.price,
        "volume": result.volume,
        "comment": result.comment,
        "ok": result.retcode == mt5.TRADE_RETCODE_DONE,
    }


class ConnectRequest(BaseModel):
    account_number: str | None = None
    password: str | None = None
    server: str | None = None


class OrderRequest(BaseModel):
    symbol: str
    side: str  # BUY | SELL
    volume: float
    sl: float | None = None
    tp: float | None = None
    order_type: str = "MARKET"


@app.post("/connect", dependencies=[Depends(_auth)])
async def connect_terminal(req: ConnectRequest):
    """Log a terminal into the supplied MT5/FTMO account."""
    if not req.account_number or not req.password:
        raise HTTPException(400, "account_number and password are required")
    login = int(req.account_number)

    current_account = mt5.account_info()
    if (
        current_account is not None
        and str(current_account.login) == str(login)
        and (
            not req.server
            or str(current_account.server).casefold() == req.server.casefold()
        )
    ):
        return {"ok": True, "account": current_account._asdict()}

    if mt5.login(login, password=req.password, server=req.server or ""):
        account = mt5.account_info()
        return {"ok": True, "account": account._asdict() if account else None}

    login_error = mt5.last_error()
    if mt5.terminal_info() is not None:
        raise HTTPException(503, f"MT5 login failed: {login_error}")

    mt5.shutdown()
    kwargs = _initialize_kwargs()
    kwargs.update(login=login, password=req.password, server=req.server or "")
    if not _mt5_initialize(kwargs):
        raise HTTPException(503, f"MT5 login failed: {login_error}; initialize={mt5.last_error()}")
    account = mt5.account_info()
    return {"ok": True, "account": account._asdict() if account else None}


@app.post("/order", dependencies=[Depends(_auth)])
async def order(req: OrderRequest):
    """Dispatch a validated market order. Sprint 5 execution path."""
    _require_mt5()
    if req.order_type.upper() not in ("MARKET", "MARKET_ORDER"):
        raise HTTPException(400, "Only MARKET orders supported")
    out = _send_market(req.symbol, req.side, req.volume, req.sl, req.tp)
    if not out["ok"]:
        raise HTTPException(502, f"Broker rejected order: retcode={out['retcode']} {out['comment']}")
    return out


@app.post("/close/{ticket}", dependencies=[Depends(_auth)])
async def close_position(ticket: int):
    """Close an open MT5 position by ticket with an opposing market order."""
    _require_mt5()
    positions = mt5.positions_get(ticket=ticket)
    if not positions:
        deals = mt5.history_deals_get(position=ticket) or []
        exit_entries = {
            mt5.DEAL_ENTRY_OUT,
            mt5.DEAL_ENTRY_OUT_BY,
            mt5.DEAL_ENTRY_INOUT,
        }
        closed_deals = [deal for deal in deals if deal.entry in exit_entries]
        if closed_deals:
            last_exit = max(closed_deals, key=lambda deal: deal.time)
            return {
                "ok": True,
                "already_closed": True,
                "deal": last_exit.ticket,
                "price": last_exit.price,
                "comment": "Position was already closed by the broker",
            }
        raise HTTPException(404, f"Position {ticket} not found")
    pos = positions[0]
    side = "SELL" if pos.type == mt5.POSITION_TYPE_BUY else "BUY"
    return _send_market(pos.symbol, side, pos.volume, position=pos.ticket)


@app.post("/modify/{ticket}", dependencies=[Depends(_auth)])
async def modify_position(ticket: int, sl: float | None = None, tp: float | None = None):
    """Attach or update SL/TP on an open position (TRADE_ACTION_SLTP)."""
    _require_mt5()
    positions = mt5.positions_get(ticket=ticket)
    if not positions:
        raise HTTPException(404, f"Position {ticket} not found")
    pos = positions[0]
    request = {
        "action": mt5.TRADE_ACTION_SLTP,
        "position": pos.ticket,
        "symbol": pos.symbol,
        "sl": float(sl if sl is not None else pos.sl),
        "tp": float(tp if tp is not None else pos.tp),
    }
    result = mt5.order_send(request)
    if result is None:
        raise HTTPException(502, f"modify failed: {mt5.last_error()}")
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        raise HTTPException(502, f"modify rejected: retcode={result.retcode} {result.comment}")
    return {"ok": True, "ticket": pos.ticket, "sl": request["sl"], "tp": request["tp"]}


@app.get("/spec/{symbol}")
async def spec(symbol: str):
    """Symbol trading specs needed for risk-based position sizing."""
    _require_mt5()
    info = mt5.symbol_info(_symbol(symbol))
    if info is None:
        raise HTTPException(404, f"Unknown symbol {symbol}")
    return {
        "symbol": info.name,
        "digits": info.digits,
        "point": info.point,
        "trade_tick_size": info.trade_tick_size,
        "trade_tick_value": info.trade_tick_value,
        "trade_contract_size": info.trade_contract_size,
        "volume_min": info.volume_min,
        "volume_max": info.volume_max,
        "volume_step": info.volume_step,
    }


@app.get("/deals/{position_id}", dependencies=[Depends(_auth)])
async def position_deals(position_id: int):
    """All deals for one position — entry + exit(s). Used by reconciliation."""
    _require_mt5()
    offset = _server_offset_seconds()
    rows = mt5.history_deals_get(position=position_id) or []
    entry_map = {0: "IN", 1: "OUT", 2: "INOUT", 3: "OUT_BY"}
    type_map = {0: "BUY", 1: "SELL"}
    return {
        "position_id": position_id,
        "deals": [
            {
                "ticket": d.ticket,
                "order": d.order,
                "position_id": d.position_id,
                "symbol": d.symbol,
                "type": type_map.get(d.type, str(d.type)),
                "entry": entry_map.get(d.entry, str(d.entry)),
                "volume": d.volume,
                "price": d.price,
                "profit": d.profit,
                "commission": d.commission,
                "swap": d.swap,
                "reason": d.reason,
                "time": int(d.time - offset),
            }
            for d in rows
        ],
    }


@app.get("/deals", dependencies=[Depends(_auth)])
async def deals(hours: int = 24 * 14):
    """Recent deal history (entries + exits) for reconciliation."""
    _require_mt5()
    import datetime as _dt

    offset = _server_offset_seconds()
    # history_deals_get windows are unreliable across server/UTC frames —
    # query a padded window and filter precisely on UTC epoch client-side.
    server_now = _dt.datetime.utcnow() + _dt.timedelta(seconds=offset)
    cutoff = _time.time() - hours * 3600
    rows = mt5.history_deals_get(
        server_now - _dt.timedelta(hours=hours + 48),
        server_now + _dt.timedelta(hours=48),
    ) or []
    rows = [d for d in rows if int(d.time) - offset >= cutoff]
    entry_map = {0: "IN", 1: "OUT", 2: "INOUT", 3: "OUT_BY"}
    type_map = {0: "BUY", 1: "SELL"}
    return {
        "deals": [
            {
                "ticket": d.ticket,
                "order": d.order,
                "position_id": d.position_id,
                "symbol": d.symbol,
                "type": type_map.get(d.type, str(d.type)),
                "entry": entry_map.get(d.entry, str(d.entry)),
                "volume": d.volume,
                "price": d.price,
                "profit": d.profit,
                "commission": d.commission,
                "swap": d.swap,
                "fee": getattr(d, "fee", 0.0),
                "time": int(d.time - offset),
            }
            for d in rows
        ]
    }


@app.get("/positions", dependencies=[Depends(_auth)])
async def positions():
    _require_mt5()
    offset = _server_offset_seconds()
    rows = mt5.positions_get() or []
    return {
        "positions": [
            {
                "ticket": p.ticket,
                "symbol": p.symbol,
                "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                "volume": p.volume,
                "price_open": p.price_open,
                "price_current": p.price_current,
                "sl": p.sl,
                "tp": p.tp,
                "profit": p.profit,
                "swap": p.swap,
                "time": int(p.time - offset),
            }
            for p in rows
        ]
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=HOST, port=PORT)

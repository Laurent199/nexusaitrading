"""OANDA v20 REST adapter — per-account API token, no local bridge needed.

Each user supplies their own OANDA API token + account ID as credentials.
``connect()`` verifies the token against the account summary endpoint and
caches the session in a class-level store keyed by the NEXUS account UUID,
so every later adapter instance in the same process can serve that account
(the gateway creates fresh adapter instances per dispatch).

Supported credential keys (all strings):
    api_token / token / access_token   OANDA v20 bearer token (required)
    account_id / oanda_account / account_number   OANDA account ID (required)
    environment                        "practice" (default) or "live"
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping

import httpx

from execution.adapters.broker import BrokerInterface

PRACTICE_BASE = "https://api-fxpractice.oanda.com"
LIVE_BASE = "https://api-fxtrade.oanda.com"

_GRANULARITY = {
    "M1": "M1", "M5": "M5", "M15": "M15", "M30": "M30",
    "H1": "H1", "H4": "H4", "D1": "D",
}

# units per 1.0 "lot" for volume<->units conversion
_UNITS_PER_LOT = {"XAU": 100.0, "XAG": 100.0}  # metals: 100 oz / 5000 oz approx
_DEFAULT_UPL = 100_000.0


def _inst(symbol: str) -> str:
    return symbol.replace("/", "_").replace(".", "_").upper()


def _num(x: float | int | str) -> str:
    """Decimal string without float noise (OANDA wants strings)."""
    s = f"{float(x):.10f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def _parse_time(iso: str) -> int:
    try:
        return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())
    except Exception:
        return int(datetime.now(timezone.utc).timestamp())


class OandaAdapter(BrokerInterface):
    platform = "oanda"

    # account_id (NEXUS UUID str) -> {"base", "token", "account", "env"}
    _sessions: dict[str, dict[str, str]] = {}

    # ------------------------------------------------------------------ http
    @classmethod
    def _session(cls, account_id: str) -> dict[str, str]:
        sess = cls._sessions.get(str(account_id))
        if sess is None:
            raise RuntimeError("OANDA account is not connected — call connect() first")
        return sess

    async def _req(
        self,
        sess: dict[str, str],
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.request(
                method,
                f"{sess['base']}{path}",
                params=params,
                json=json_body,
                headers={"Authorization": f"Bearer {sess['token']}"},
            )
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    # --------------------------------------------------------------- connect
    async def connect(
        self, account_id: str, credentials: Mapping[str, str] | None = None
    ) -> dict[str, Any]:
        creds = dict(credentials or {})
        token = creds.get("api_token") or creds.get("token") or creds.get("access_token")
        acct = (
            creds.get("oanda_account")
            or creds.get("account_id")
            or creds.get("account_number")
        )
        if not token or not acct:
            raise RuntimeError("OANDA requires api_token and account_id credentials")
        env = (creds.get("environment") or "practice").strip().lower()
        base = LIVE_BASE if env in ("live", "real", "production") else PRACTICE_BASE

        sess = {"base": base, "token": token, "account": str(acct), "env": env}
        try:
            data = await self._req(sess, "GET", f"/v3/accounts/{acct}/summary")
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            raise RuntimeError(f"OANDA auth failed (HTTP {status}) — check token and account ID") from exc
        account = data.get("account") or {}
        if not account.get("id"):
            raise RuntimeError("OANDA token is valid but account was not found")

        self._sessions[str(account_id)] = sess
        balance = float(account.get("balance") or 0)
        unrealized = float(account.get("unrealizedPL") or 0)
        return {
            "login": str(account.get("id") or acct),
            "alias": account.get("alias"),
            "server": env,
            "currency": account.get("currency"),
            "balance": balance,
            "equity": balance + unrealized,
            "margin": float(account.get("marginUsed") or 0),
            "margin_free": float(account.get("marginAvailable") or 0),
            "profit": unrealized,
        }

    async def disconnect(self, account_id: str) -> None:
        self._sessions.pop(str(account_id), None)

    # -------------------------------------------------------------- account
    async def get_account_info(self, account_id: str) -> dict[str, Any] | None:
        sess = self._session(account_id)
        data = await self._req(sess, "GET", f"/v3/accounts/{sess['account']}/summary")
        a = data.get("account") or {}
        balance = float(a.get("balance") or 0)
        unrealized = float(a.get("unrealizedPL") or 0)
        return {
            "login": a.get("id"),
            "alias": a.get("alias"),
            "server": sess["env"],
            "currency": a.get("currency"),
            "balance": balance,
            "equity": balance + unrealized,
            "margin": float(a.get("marginUsed") or 0),
            "margin_free": float(a.get("marginAvailable") or 0),
            "profit": unrealized,
        }

    async def get_positions(self, account_id: str) -> list[dict[str, Any]]:
        sess = self._session(account_id)
        data = await self._req(sess, "GET", f"/v3/accounts/{sess['account']}/openPositions")
        rows: list[dict[str, Any]] = []
        for p in data.get("positions", []):
            price = float(p.get("price") or 0)
            for side, leg_name in (("BUY", "long"), ("SELL", "short")):
                leg = p.get(leg_name) or {}
                units = float(leg.get("units") or 0)
                if units == 0:
                    continue
                rows.append({
                    "ticket": p.get("id"),
                    "id": p.get("id"),
                    "position_id": p.get("id"),
                    "symbol": (p.get("instrument") or "").replace("_", "/"),
                    "type": side,
                    "side": side,
                    "volume": abs(units) / _UNITS_PER_LOT.get(
                        (p.get("instrument") or "")[:3], _DEFAULT_UPL
                    ),
                    "units": units,
                    "price_open": float(leg.get("averagePrice") or price),
                    "price_current": price,
                    "sl": (p.get("stopLossOrder") or {}).get("price"),
                    "tp": (p.get("takeProfitOrder") or {}).get("price"),
                    "profit": float(p.get("unrealizedPL") or 0),
                    "swap": float(p.get("financing") or 0),
                    "time": _parse_time(p.get("createTime", "")),
                })
        return rows

    # ---------------------------------------------------------------- orders
    async def place_order(
        self,
        account_id: str,
        symbol: str,
        side: str,
        volume: float,
        sl: float | None = None,
        tp: float | None = None,
    ) -> dict[str, Any]:
        sess = self._session(account_id)
        base_ccy = symbol.split("/")[0].upper() if "/" in symbol else symbol[:3].upper()
        units_per_lot = _UNITS_PER_LOT.get(base_ccy, _DEFAULT_UPL)
        units = int(round(volume * units_per_lot))
        if units <= 0:
            return {"ok": False, "error": f"volume {volume} too small for {symbol}"}
        signed = units if side.upper() == "BUY" else -units

        order: dict[str, Any] = {
            "type": "MARKET",
            "instrument": _inst(symbol),
            "units": str(signed),
            "timeInForce": "FOK",
            "positionFillOption": "DEFAULT",
            "tradeClientExtensions": {"tag": f"nexus-{str(account_id)[:8]}"},
        }
        if sl is not None:
            order["stopLossOnFill"] = {"price": _num(sl), "timeInForce": "GTC"}
        if tp is not None:
            order["takeProfitOnFill"] = {"price": _num(tp), "timeInForce": "GTC"}

        try:
            data = await self._req(
                sess, "POST", f"/v3/accounts/{sess['account']}/orders",
                json_body={"order": order},
            )
        except httpx.HTTPStatusError as exc:
            return {"ok": False, "error": exc.response.text[:300]}

        reject = data.get("orderRejectTransaction")
        if reject:
            reason = (reject.get("rejectReason") or "ORDER_REJECTED")
            return {"ok": False, "error": f"OANDA rejected order: {reason}"}
        if data.get("errorMessage"):
            return {"ok": False, "error": str(data["errorMessage"])}

        fill = data.get("orderFillTransaction") or {}
        create = data.get("orderCreateTransaction") or {}
        if not fill:
            state = create.get("state", "UNKNOWN")
            return {"ok": False, "error": f"order not filled (state={state})"}

        price = float(fill.get("price") or 0)
        trade_id = (fill.get("tradeOpened") or {}).get("tradeID")

        # Resolve the OANDA position id for this instrument+direction so the
        # position can be closed later. Composite ref "pos:trade" lets
        # reconciliation find the trade while close uses the position id.
        position_id = None
        try:
            pos_data = await self._req(
                sess, "GET", f"/v3/accounts/{sess['account']}/openPositions",
                params={"instrument": _inst(symbol), "state": "OPEN"},
            )
            want_long = signed > 0
            for p in pos_data.get("positions", []):
                leg = p.get("long") if want_long else p.get("short")
                if leg and abs(float(leg.get("units") or 0)) >= abs(signed):
                    position_id = p.get("id")
                    break
            if position_id is None and pos_data.get("positions"):
                position_id = pos_data["positions"][0].get("id")
        except httpx.HTTPError:
            pass

        ref = f"{position_id}:{trade_id}" if position_id and trade_id else (position_id or trade_id or fill.get("id"))
        return {
            "ok": True,
            "position_id": str(ref) if ref is not None else None,
            "order": fill.get("id"),
            "price": price,
            "units": signed,
            "comment": "filled",
        }

    async def close_position(self, account_id: str, position_id: str) -> dict[str, Any]:
        sess = self._session(account_id)
        pid = str(position_id).split(":")[0]
        try:
            data = await self._req(
                sess, "POST",
                f"/v3/accounts/{sess['account']}/positions/{pid}/close",
                json_body={"longUnits": "ALL", "shortUnits": "ALL"},
            )
        except httpx.HTTPStatusError as exc:
            return {"ok": False, "error": exc.response.text[:300]}
        if data.get("errorMessage"):
            return {"ok": False, "error": str(data["errorMessage"])}
        fill = data.get("orderFillTransaction") or {}
        reject = data.get("orderRejectTransaction")
        if reject and not fill:
            return {"ok": False, "error": f"OANDA rejected close: {reject.get('rejectReason')}"}
        return {
            "ok": True,
            "deal": fill.get("id"),
            "price": float(fill.get("price") or 0) or None,
            "comment": "closed",
        }

    # -------------------------------------------------------------- history
    async def get_position_deals(
        self, account_id: str, position_id: str
    ) -> list[dict[str, Any]]:
        """Synthesize reconcile-compatible deals from the OANDA trade record.

        broker_order_reference is stored as "positionID:tradeID"; the trade
        carries realizedPL/financing/closeTime once closed.
        """
        sess = self._session(account_id)
        parts = str(position_id).split(":")
        trade_id = parts[1] if len(parts) > 1 else None
        if not trade_id:
            return []
        try:
            data = await self._req(
                sess, "GET",
                f"/v3/accounts/{sess['account']}/trades/{trade_id}",
                params={"state": "CLOSED", "units": "ALL"},
            )
        except httpx.HTTPError:
            return []
        trade = data.get("trade") or {}
        if trade.get("state") != "CLOSED":
            return []
        realized = float(trade.get("realizedPL") or 0)
        financing = float(trade.get("financing") or 0)
        close_price = trade.get("averageClosePrice") or trade.get("price")
        return [{
            "entry": "OUT",
            "profit": realized,
            "commission": 0.0,
            "fee": 0.0,
            "swap": financing,
            "time": _parse_time(trade.get("closeTime") or ""),
            "price": float(close_price or 0),
        }]

    async def get_historical_data(
        self, account_id: str, symbol: str, timeframe: str, limit: int
    ) -> list[dict[str, Any]]:
        sess = self._session(account_id)
        granularity = _GRANULARITY.get(timeframe.upper(), "H1")
        data = await self._req(
            sess, "GET",
            f"/v3/instruments/{_inst(symbol)}/candles",
            params={
                "granularity": granularity,
                "count": min(limit, 5000),
                "price": "M",
            },
        )
        rows = []
        for c in data.get("candles", []):
            mid = c.get("mid") or {}
            if not mid:
                continue
            rows.append({
                "time": _parse_time(c.get("time", "")),
                "open": float(mid.get("o") or 0),
                "high": float(mid.get("h") or 0),
                "low": float(mid.get("l") or 0),
                "close": float(mid.get("c") or 0),
                "tick_volume": int(float(c.get("volume") or 0)),
            })
        return rows

    async def get_quote(self, account_id: str, symbol: str) -> dict[str, Any] | None:
        sess = self._session(account_id)
        data = await self._req(
            sess, "GET",
            f"/v3/accounts/{sess['account']}/pricing",
            params={"instruments": _inst(symbol)},
        )
        prices = data.get("prices") or []
        if not prices:
            return None
        p = prices[0]
        bids = p.get("bids") or []
        asks = p.get("asks") or []
        return {
            "symbol": symbol,
            "bid": float(bids[0]["price"]) if bids else None,
            "ask": float(asks[0]["price"]) if asks else None,
            "time": _parse_time(p.get("time", "")),
        }

    async def get_spec(self, symbol: str) -> dict[str, Any] | None:
        """Synthetic spec for the executor's risk sizing.

        trade_tick_value approximates the USD value of one tick per 1.0 lot
        (100k units; 100 units for metals). Exact for USD-quoted pairs;
        converted via OANDA pricing for other quote currencies when a
        session is available.
        """
        parts = symbol.replace("_", "/").split("/")
        if len(parts) != 2:
            return None
        base, quote = parts[0].upper(), parts[1].upper()
        decimals = 3 if quote == "JPY" else (2 if base in ("XAU", "XAG") else 5)
        tick_size = 10 ** (-decimals)
        units_per_lot = _UNITS_PER_LOT.get(base, _DEFAULT_UPL)

        # tick value in quote currency per 1.0 lot
        tick_value_quote = tick_size * units_per_lot
        tick_value_usd = tick_value_quote
        if quote != "USD":
            rate = await self._usd_rate(quote, symbol)
            if rate:
                tick_value_usd = tick_value_quote * rate

        return {
            "trade_tick_size": tick_size,
            "trade_tick_value": tick_value_usd,
            "volume_step": 0.01,
            "volume_min": 0.01,
            "volume_max": 100.0,
        }

    async def _usd_rate(self, quote: str, instrument: str) -> float | None:
        """USD value of 1 unit of `quote` currency, via OANDA pricing."""
        sess = next(iter(self._sessions.values()), None)
        if sess is None:
            return None
        candidates = [f"{quote}_USD", f"USD_{quote}"]
        try:
            for pair in candidates:
                if pair.replace("_", "/") == instrument.replace("_", "/"):
                    continue
                data = await self._req(
                    sess, "GET",
                    f"/v3/accounts/{sess['account']}/pricing",
                    params={"instruments": pair},
                )
                prices = data.get("prices") or []
                if not prices:
                    continue
                p = prices[0]
                mid = None
                if p.get("bids") and p.get("asks"):
                    mid = (float(p["bids"][0]["price"]) + float(p["asks"][0]["price"])) / 2
                if mid is None:
                    continue
                # {Q}_USD price = USD per 1 Q ; USD_{Q} price = Q per 1 USD
                return mid if pair.endswith("_USD") else 1.0 / mid
        except httpx.HTTPError:
            return None
        return None

"""NEXUS cTrader Open API bridge.

Requirements:
  pip install -r requirements.txt
  cTrader app Client ID/secret, OAuth access token, and cTrader account ID

Exposes the normalized HTTP contract used by the NEXUS execution gateway.
"""

import os
import threading
from concurrent.futures import Future, TimeoutError
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from twisted.internet import reactor

from ctrader_open_api import Client, EndPoints, TcpProtocol
from ctrader_open_api.messages.OpenApiMessages_pb2 import (
    ProtoOAAccountAuthReq,
    ProtoOAApplicationAuthReq,
    ProtoOAClosePositionReq,
    ProtoOANewOrderReq,
    ProtoOAReconcileReq,
    ProtoOASubscribeSpotsReq,
    ProtoOASymbolsListReq,
    ProtoOATraderReq,
)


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
PORT = int(os.environ.get("BRIDGE_PORT", "9200"))
BRIDGE_TOKEN = os.environ.get("CTRADER_BRIDGE_TOKEN", "")
ENVIRONMENT = os.environ.get("CTRADER_ENVIRONMENT", "demo").lower()

sessions: dict[str, "CTraderSession"] = {}
spots: dict[int, dict[str, float]] = {}

app = FastAPI(title="NEXUS cTrader Bridge")


def _auth(authorization: str | None = Header(default=None)) -> None:
    if BRIDGE_TOKEN and authorization != f"Bearer {BRIDGE_TOKEN}":
        raise HTTPException(401, "Invalid bridge token")


class CTraderSession:
    def __init__(self, access_token: str, client_id: str, client_secret: str, account_id: int, environment: str):
        self.access_token = access_token
        self.account_id = account_id
        self.client_id = client_id
        self.client_secret = client_secret
        host = EndPoints.PROTOBUF_LIVE_HOST if environment == "live" else EndPoints.PROTOBUF_DEMO_HOST
        self.client = Client(host, EndPoints.PROTOBUF_PORT, TcpProtocol)
        self.client.setConnectedCallback(self._connected)
        self.client.setDisconnectedCallback(self._disconnected)
        self.client.setMessageReceivedCallback(self._message_received)
        self.connected = False
        self.symbol_ids: dict[str, int] = {}

    def _connected(self, client: Any) -> None:
        self.connected = True

    def _disconnected(self, client: Any, reason: Any) -> None:
        self.connected = False

    def _message_received(self, client: Any, message: Any) -> None:
        try:
            from ctrader_open_api import Protobuf
            extracted = Protobuf.extract(message)
            payload = type(extracted).__name__
            if payload == "ProtoOASpotEvent":
                spots[int(extracted.symbolId)] = {
                    "bid": float(extracted.bid),
                    "ask": float(extracted.ask),
                    "time": float(extracted.timestamp),
                }
        except Exception:
            pass

    def start(self) -> None:
        self.client.startService()

    def stop(self) -> None:
        if self.connected:
            self.client.stopService()

    def send(self, request: Any, timeout: float = 15.0) -> Any:
        future: Future[Any] = Future()

        deferred = self.client.send(request, responseTimeoutInSeconds=int(timeout))

        def on_success(response: Any) -> Any:
            if not future.done():
                future.set_result(response)
            return response

        def on_error(failure: Any) -> Any:
            if not future.done():
                future.set_exception(RuntimeError(str(failure)))
            return failure

        deferred.addCallbacks(on_success, on_error)
        try:
            return future.result(timeout=timeout)
        except TimeoutError as exc:
            raise HTTPException(504, "cTrader Open API timed out") from exc

    def authenticate(self) -> None:
        app_req = ProtoOAApplicationAuthReq()
        app_req.clientId = self.client_id
        app_req.clientSecret = self.client_secret
        self.send(app_req)

        account_req = ProtoOAAccountAuthReq()
        account_req.ctidTraderAccountId = self.account_id
        account_req.accessToken = self.access_token
        self.send(account_req)

    def account(self) -> dict[str, Any]:
        req = ProtoOATraderReq(ctidTraderAccountId=self.account_id)
        res = self.send(req)
        trader = res.trader
        return {
            "login": trader.traderLogin,
            "account_id": str(trader.ctidTraderAccountId),
            "balance": float(trader.balance) / (10 ** trader.moneyDigits),
            "equity": float(trader.balance) / (10 ** trader.moneyDigits),
            "currency": "USD",
        }

    def reconcile(self) -> dict[str, Any]:
        req = ProtoOAReconcileReq(ctidTraderAccountId=self.account_id)
        return self.send(req)


def _reactor_thread() -> None:
    reactor.run(installSignalHandlers=False)


@app.on_event("startup")
def startup() -> None:
    thread = threading.Thread(target=_reactor_thread, name="nexus-ctrader-reactor", daemon=True)
    thread.start()


@app.get("/health", dependencies=[Depends(_auth)])
async def health() -> dict[str, Any]:
    return {"status": "ok", "sessions": len(sessions)}


@app.post("/accounts/{account_id}/connect", dependencies=[Depends(_auth)])
async def connect(account_id: str, body: dict[str, Any]) -> dict[str, Any]:
    creds = body.get("credentials") or {}
    access_token = str(creds.get("access_token") or "")
    client_id = str(creds.get("client_id") or "")
    client_secret = str(creds.get("client_secret") or "")
    ctid_account = str(creds.get("ctid_trader_account_id") or creds.get("account_id") or "")
    if not all((access_token, client_id, client_secret, ctid_account)):
        raise HTTPException(400, "cTrader requires client ID, client secret, access token, and cTrader account ID")

    session = CTraderSession(
        access_token=access_token,
        client_id=client_id,
        client_secret=client_secret,
        account_id=int(ctid_account),
        environment=str(creds.get("environment") or ENVIRONMENT),
    )
    session.start()
    session.authenticate()
    snapshot = session.account()

    symbol_map = creds.get("symbol_ids") or {}
    if isinstance(symbol_map, str):
        import json
        try:
            symbol_map = json.loads(symbol_map)
        except json.JSONDecodeError:
            symbol_map = {}
    if isinstance(symbol_map, dict):
        session.symbol_ids = {str(k).upper(): int(v) for k, v in symbol_map.items()}

    sessions[account_id] = session
    return snapshot


@app.post("/accounts/{account_id}/disconnect", dependencies=[Depends(_auth)])
async def disconnect(account_id: str) -> dict[str, bool]:
    session = sessions.pop(account_id, None)
    if session is not None:
        session.stop()
    return {"ok": True}


@app.get("/accounts/{account_id}/account", dependencies=[Depends(_auth)])
async def account(account_id: str) -> dict[str, Any]:
    session = sessions.get(account_id)
    if session is None:
        raise HTTPException(503, "cTrader bridge is not connected")
    return session.account()


@app.get("/accounts/{account_id}/positions", dependencies=[Depends(_auth)])
async def positions(account_id: str) -> dict[str, list[dict[str, Any]]]:
    session = sessions.get(account_id)
    if session is None:
        raise HTTPException(503, "cTrader bridge is not connected")
    reconcile = session.reconcile()
    out = []
    for position in reconcile.position:
        trade = position.tradeData
        out.append({
            "position_id": position.positionId,
            "ticket": position.positionId,
            "symbol_id": trade.symbolId,
            "side": "BUY" if trade.tradeSide == 1 else "SELL",
            "volume": float(trade.volume) / 10000000.0,
            "average_cost": position.price,
        })
    return {"positions": out}


@app.post("/accounts/{account_id}/orders", dependencies=[Depends(_auth)])
async def place_order(account_id: str, body: dict[str, Any]) -> dict[str, Any]:
    session = sessions.get(account_id)
    if session is None:
        raise HTTPException(503, "cTrader bridge is not connected")

    symbol = str(body.get("symbol", "")).upper().replace("/", "")
    symbol_id = session.symbol_ids.get(symbol)
    if symbol_id is None:
        try:
            symbol_id = int(symbol)
        except ValueError:
            raise HTTPException(400, "cTrader requires a symbol_id mapping or numeric symbol ID")

    side = str(body.get("side", "BUY")).upper()
    if side not in ("BUY", "SELL"):
        raise HTTPException(400, "Invalid cTrader side")

    req = ProtoOANewOrderReq(ctidTraderAccountId=session.account_id)
    req.symbolId = symbol_id
    req.orderType = 1
    req.tradeSide = 1 if side == "BUY" else 2
    req.volume = int(float(body.get("volume", 0)) * 10000000)
    req.comment = "NEXUS"

    res = session.send(req)
    return {
        "ok": True,
        "position_id": getattr(getattr(res, "position", None), "positionId", None),
        "order": getattr(getattr(res, "order", None), "orderId", None),
        "deal": getattr(getattr(res, "deal", None), "dealId", None),
        "price": getattr(getattr(res, "execution", None), "price", None),
    }


@app.post("/accounts/{account_id}/positions/{position_id}/close", dependencies=[Depends(_auth)])
async def close_position(account_id: str, position_id: str) -> dict[str, Any]:
    session = sessions.get(account_id)
    if session is None:
        raise HTTPException(503, "cTrader bridge is not connected")
    reconcile = session.reconcile()
    position_id_int = int(position_id)
    for position in reconcile.position:
        if position.positionId == position_id_int:
            req = ProtoOAClosePositionReq(
                ctidTraderAccountId=session.account_id,
                positionId=position_id_int,
                volume=position.tradeData.volume,
            )
            res = session.send(req)
            return {"ok": True, "deal": getattr(getattr(res, "deal", None), "dealId", None)}
    raise HTTPException(404, "cTrader position not found")


@app.get("/accounts/{account_id}/quotes/{symbol}", dependencies=[Depends(_auth)])
async def quote(account_id: str, symbol: str) -> dict[str, Any]:
    session = sessions.get(account_id)
    if session is None:
        raise HTTPException(503, "cTrader bridge is not connected")
    symbol_id = session.symbol_ids.get(symbol.upper().replace("/", ""))
    if symbol_id is None:
        try:
            symbol_id = int(symbol)
        except ValueError:
            raise HTTPException(400, "cTrader requires a numeric symbol ID or symbol_id mapping")
    req = ProtoOASubscribeSpotsReq(ctidTraderAccountId=session.account_id)
    req.symbolId.append(symbol_id)
    session.send(req)
    spot = spots.get(symbol_id)
    if spot is None:
        raise HTTPException(503, "No cTrader spot quote received yet")
    return spot


@app.get("/accounts/{account_id}/historical/{symbol}", dependencies=[Depends(_auth)])
async def historical(account_id: str, symbol: str) -> dict[str, list[dict[str, Any]]]:
    return {"candles": []}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)

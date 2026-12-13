"""Expert-advisor endpoints — MT4 has no Python API, so an on-terminal
MQL4 expert polls NEXUS for queued commands, executes them locally and
reports results back. Auth = per-account bridge token."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.security.broker_credentials import decrypt_credentials
from app.models.trading import EaCommand, Order, Trade, TradingAccount

router = APIRouter(prefix="/integrations", tags=["integrations"])


async def get_ea_account(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> TradingAccount:
    """Resolve the MT4 account whose bridge_token matches the Bearer token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    token = authorization.split(None, 1)[1].strip()
    accounts = (
        await db.scalars(
            select(TradingAccount).where(TradingAccount.platform == "mt4")
        )
    ).all()
    for account in accounts:
        creds = decrypt_credentials(account.broker_credentials_encrypted)
        if creds.get("bridge_token") and creds["bridge_token"] == token:
            return account
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid EA token")


class HeartbeatIn(BaseModel):
    login: int | None = None
    server: str | None = None
    name: str | None = None
    balance: float | None = None
    equity: float | None = None
    margin_free: float | None = None
    currency: str | None = None
    build: int | None = None


class CommandResultIn(BaseModel):
    command_id: uuid.UUID
    ok: bool
    ticket: int | None = None
    price: float | None = None
    error: str | None = None


@router.post("/ea/heartbeat")
async def ea_heartbeat(
    body: HeartbeatIn,
    account: TradingAccount = Depends(get_ea_account),
    db: AsyncSession = Depends(get_db),
):
    """EA liveness + account snapshot; also confirms the terminal login."""
    info = {
        "login": body.login,
        "server": body.server,
        "name": body.name,
        "balance": body.balance,
        "equity": body.equity,
        "margin_free": body.margin_free,
        "currency": body.currency,
        "build": body.build,
        "seen_at": datetime.now(timezone.utc).isoformat(),
    }
    account.ea_info = info
    account.last_ea_seen_at = datetime.now(timezone.utc)
    account.connection_status = "connected"
    # Auto-adopt the terminal's real login if it differs from the stored ref
    if body.login and str(body.login) != str(account.account_reference):
        account.account_reference = str(body.login)
    await db.commit()
    return {"ok": True, "account_id": str(account.id)}


@router.get("/ea/pending")
async def ea_pending(
    account: TradingAccount = Depends(get_ea_account),
    db: AsyncSession = Depends(get_db),
):
    """Return queued commands for this account and mark them as delivered."""
    commands = (
        await db.scalars(
            select(EaCommand)
            .where(EaCommand.account_id == account.id, EaCommand.status == "pending")
            .order_by(EaCommand.created_at)
            .limit(50)
        )
    ).all()
    out = []
    for cmd in commands:
        cmd.status = "sent"
        out.append(
            {
                "command_id": str(cmd.id),
                "kind": cmd.kind,
                "payload": cmd.payload,
                "created_at": cmd.created_at.isoformat() if cmd.created_at else None,
            }
        )
    await db.commit()
    return {"commands": out}


@router.post("/ea/result")
async def ea_result(
    body: CommandResultIn,
    account: TradingAccount = Depends(get_ea_account),
    db: AsyncSession = Depends(get_db),
):
    """EA reports execution outcome; updates order/trade state on success."""
    cmd = await db.get(EaCommand, body.command_id)
    if cmd is None or cmd.account_id != account.id:
        raise HTTPException(404, "Command not found")
    if cmd.status == "done":
        return {"ok": True, "duplicate": True}

    cmd.result = body.model_dump(mode="json", exclude={"command_id"})
    cmd.completed_at = datetime.now(timezone.utc)

    if body.ok:
        cmd.status = "done"
        if cmd.kind == "open":
            order_id = cmd.payload.get("order_id")
            if order_id:
                try:
                    order_uuid = uuid.UUID(str(order_id))
                except (ValueError, TypeError):
                    order_uuid = None
                if order_uuid:
                    order = await db.get(Order, order_uuid)
                    if order is not None and order.status in ("pending", "submitted"):
                        order.status = "filled"
                        order.broker_order_reference = str(body.ticket) if body.ticket else None
                        order.error = None
                        db.add(
                            Trade(
                                order_id=order.id,
                                entry_price=body.price,
                                opened_at=datetime.now(timezone.utc),
                            )
                        )
        elif cmd.kind == "close":
            pass  # close bookkeeping is done by the trading endpoints
    else:
        cmd.status = "failed"
        if cmd.kind == "open":
            order_id = cmd.payload.get("order_id")
            if order_id:
                try:
                    order_uuid = uuid.UUID(str(order_id))
                except (ValueError, TypeError):
                    order_uuid = None
                if order_uuid:
                    order = await db.get(Order, order_uuid)
                    if order is not None and order.status in ("pending", "submitted"):
                        order.status = "rejected"
                        order.error = body.error or "EA execution failed"

    await db.commit()
    return {"ok": True}


@router.post("/ea/commands/{command_id}/expire")
async def ea_expire(
    command_id: uuid.UUID,
    account: TradingAccount = Depends(get_ea_account),
    db: AsyncSession = Depends(get_db),
):
    """EA couldn't execute (e.g. market closed) — fail the command so the
    order doesn't hang in 'submitted' forever."""
    cmd = await db.get(EaCommand, command_id)
    if cmd is None or cmd.account_id != account.id:
        raise HTTPException(404, "Command not found")
    if cmd.status in ("pending", "sent"):
        cmd.status = "failed"
        cmd.result = {"error": "expired by EA"}
        cmd.completed_at = datetime.now(timezone.utc)
        if cmd.kind == "open":
            order_id = cmd.payload.get("order_id")
            if order_id:
                try:
                    order = await db.get(Order, uuid.UUID(str(order_id)))
                    if order is not None and order.status in ("pending", "submitted"):
                        order.status = "rejected"
                        order.error = "EA did not execute in time"
                except (ValueError, TypeError):
                    pass
        await db.commit()
    return {"ok": True}

"""Internal control plane for the hosted MT5 VPS fleet.

The fleet controller authenticates with HOSTED_MT5_PROVISIONING_TOKEN. These
endpoints intentionally never use user JWTs: only the VPS fleet may read
hosted broker credentials or write back bridge assignments.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.dependencies import get_db
from app.models import User
from app.models.trading import TradingAccount
from app.security.broker_credentials import decrypt_credentials, encrypt_credentials

router = APIRouter()


def _node_list() -> list[str]:
    configured = get_settings().hosted_mt5_nodes
    nodes = [item.strip() for item in configured.split(",") if item.strip()]
    return nodes or ["node-1"]


def _node_for_account(account_id: uuid.UUID) -> str:
    nodes = _node_list()
    digest = int(hashlib.sha256(str(account_id).encode()).hexdigest(), 16)
    return nodes[digest % len(nodes)]


def require_fleet_token(authorization: str | None = Header(default=None)) -> None:
    expected_token = get_settings().hosted_mt5_provisioning_token
    if not expected_token:
        raise HTTPException(503, "Hosted MT5 provisioning is not configured")
    supplied = (authorization or "").strip()
    expected = f"Bearer {expected_token}"
    if not hmac.compare_digest(supplied, expected):
        raise HTTPException(401, "Invalid fleet provisioning token")


class HostedAccountOut(BaseModel):
    account_id: uuid.UUID
    platform: str
    environment: str
    account_number: str
    server: str
    password: str
    provisioning_status: str


class FleetAssignment(BaseModel):
    account_id: uuid.UUID
    node_id: str | None = Field(default=None, max_length=80)
    status: Literal["ready", "error"]
    bridge_url: str | None = Field(default=None, max_length=500)
    bridge_token: str | None = Field(default=None, max_length=512)
    account_login: str | None = Field(default=None, max_length=100)
    account_server: str | None = Field(default=None, max_length=150)
    error: str | None = Field(default=None, max_length=1000)


class AssignmentBatch(BaseModel):
    assignments: list[FleetAssignment] = Field(max_length=200)


@router.get("/accounts", include_in_schema=False)
async def hosted_accounts(
    _: None = Depends(require_fleet_token),
    db: AsyncSession = Depends(get_db),
    node_id: str = Query(default="node-1", max_length=80),
):
    """Return active hosted MT5/FTMO accounts that the fleet must reconcile.

    This endpoint returns broker master passwords because the hosted fleet is
    the execution environment. It must only be exposed over HTTPS and guarded
    by a long random provisioning token.
    """
    rows = await db.execute(
        select(TradingAccount, User)
        .join(User, User.id == TradingAccount.user_id)
        .where(
            User.status == "active",
            TradingAccount.hosting_mode == "hosted",
            TradingAccount.platform.in_(("mt5", "ftmo")),
        )
    )
    nodes = _node_list()
    if node_id not in nodes:
        raise HTTPException(400, f"Unknown fleet node {node_id!r}; configured nodes: {', '.join(nodes)}")
    out: list[dict] = []
    for account, _user in rows.all():
        if _node_for_account(account.id) != node_id:
            continue
        try:
            credentials = decrypt_credentials(account.broker_credentials_encrypted)
        except RuntimeError:
            credentials = {}
        account_number = credentials.get("account_number") or account.account_reference or ""
        out.append(
            HostedAccountOut(
                account_id=account.id,
                platform=account.platform,
                environment=account.environment,
                account_number=account_number,
                server=credentials.get("server") or "",
                password=credentials.get("password") or "",
                provisioning_status=account.provisioning_status or "requested",
            ).model_dump(mode="json")
        )
    return {"accounts": out}


@router.post("/assignments", include_in_schema=False)
async def write_assignments(
    body: AssignmentBatch,
    _: None = Depends(require_fleet_token),
    db: AsyncSession = Depends(get_db),
):
    """Persist bridge URL/token assignments reported by the fleet controller."""
    updated = 0
    skipped: list[str] = []
    now = datetime.now(timezone.utc)
    for item in body.assignments:
        if item.node_id and item.node_id != _node_for_account(item.account_id):
            skipped.append(str(item.account_id))
            continue
        account = await db.get(TradingAccount, item.account_id)
        if account is None or account.hosting_mode != "hosted":
            skipped.append(str(item.account_id))
            continue

        account.provisioned_at = now
        if item.status == "error":
            account.provisioning_status = "error"
            account.provisioning_error = (item.error or "Fleet provisioning failed")[:1000]
            account.connection_status = "disconnected"
            updated += 1
            continue

        if not item.bridge_url or not item.bridge_token:
            skipped.append(str(item.account_id))
            continue

        credentials = decrypt_credentials(account.broker_credentials_encrypted)
        credentials["bridge_url"] = item.bridge_url.rstrip("/")
        credentials["bridge_token"] = item.bridge_token
        try:
            account.broker_credentials_encrypted = encrypt_credentials(credentials)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

        expected_login = (account.account_reference or "").strip()
        actual_login = (item.account_login or "").strip()
        if expected_login and actual_login and expected_login != actual_login:
            account.provisioning_status = "error"
            account.provisioning_error = (
                f"Hosted terminal is logged into account {actual_login}, not {expected_login}"
            )[:1000]
            account.connection_status = "mismatch"
        else:
            account.provisioning_status = "ready"
            account.provisioning_error = None
            account.connection_status = "connected" if actual_login else "pending"
        updated += 1

    await db.commit()
    return {"updated": updated, "skipped": skipped}

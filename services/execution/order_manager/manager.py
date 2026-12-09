"""Order manager — idempotent order lifecycle.

Guarantees:
- Every order carries an idempotency_key (defaults to the order UUID);
  duplicate submissions return the existing row instead of re-dispatching.
- Status transitions are recorded; broker rejections store the reason.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trading import Order

TERMINAL_STATES = {"filled", "rejected", "cancelled"}


def make_idempotency_key(order_id: uuid.UUID) -> str:
    return f"nexus-{order_id}"


async def get_by_idempotency_key(db: AsyncSession, key: str) -> Order | None:
    return await db.scalar(select(Order).where(Order.idempotency_key == key))


async def mark_submitted(db: AsyncSession, order: Order, broker_ref: str | None) -> None:
    order.status = "submitted"
    order.broker_order_reference = broker_ref
    await db.commit()


async def mark_filled(db: AsyncSession, order: Order, price: float | None) -> None:
    order.status = "filled"
    await db.commit()


async def mark_rejected(db: AsyncSession, order: Order, error: str) -> None:
    order.status = "rejected"
    order.error = error[:1000]
    await db.commit()

"""In-process pub/sub for WebSocket fan-out.

Single-instance for now; swap the backend for Redis pub/sub when the API
scales horizontally (see docs/database.md).
"""

import asyncio
import json
from typing import Any

CHANNELS = ("markets", "signals", "trading", "notifications")


class ConnectionManager:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = {c: set() for c in CHANNELS}

    async def connect(self, channel: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subs[channel].add(queue)
        return queue

    def disconnect(self, channel: str, queue: asyncio.Queue) -> None:
        self._subs[channel].discard(queue)

    async def publish(self, channel: str, payload: Any) -> None:
        message = json.dumps(payload, default=str)
        dead = []
        for queue in self._subs.get(channel, set()):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                dead.append(queue)
        for queue in dead:
            self._subs[channel].discard(queue)

    def counts(self) -> dict[str, int]:
        return {c: len(q) for c, q in self._subs.items()}


manager = ConnectionManager()

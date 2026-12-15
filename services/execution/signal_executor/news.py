"""Economic-calendar blackout for the signal executor.

Loads the weekly calendar feed, keeps the events whose impact is in the
configured set, and answers "is this symbol inside a blackout window now?".
The feed is cached: refreshed hourly, reused for up to a day if a refresh
fails, and reported as unavailable (None) after that so callers can fail
closed.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import httpx

CACHE_TTL = 3600
MAX_STALE = 24 * 3600
RETRY_AFTER = 300

_cache: dict = {"events": None, "fetched": 0.0, "tried": 0.0}


def parse_events(raw, impacts: set[str]) -> list[dict]:
    events = []
    for item in raw if isinstance(raw, list) else []:
        try:
            when = datetime.fromisoformat(str(item["date"]))
        except (KeyError, TypeError, ValueError):
            continue
        wanted = {i.lower() for i in impacts}
        if when.tzinfo is None or str(item.get("impact", "")).lower() not in wanted:
            continue
        events.append(
            {
                "currency": str(item.get("country", "")).upper(),
                "time": when.astimezone(timezone.utc),
                "title": str(item.get("title", "")),
                "impact": str(item.get("impact", "")),
            }
        )
    return events


def symbol_currencies(symbol: str) -> set[str]:
    compact = "".join(ch for ch in symbol.upper() if ch.isalpha())
    return {compact[:3], compact[3:6]} if len(compact) >= 6 else {compact}


def blackout_event(
    symbol: str, now: datetime, events: list[dict], before_min: int, after_min: int
) -> dict | None:
    """Return the event whose window covers `now` for either currency of `symbol`."""
    currencies = symbol_currencies(symbol)
    for event in events:
        if event["currency"] not in currencies:
            continue
        start = event["time"] - timedelta(minutes=before_min)
        end = event["time"] + timedelta(minutes=after_min)
        if start <= now <= end:
            return event
    return None


async def load_events(url: str, impacts: set[str]) -> list[dict] | None:
    """Cached calendar events, or None when no usable calendar is available."""
    now = time.time()
    fresh = _cache["events"] is not None and now - _cache["fetched"] < CACHE_TTL
    if not fresh and now - _cache["tried"] >= RETRY_AFTER:
        _cache["tried"] = now
        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NexusTrading/1.0"}
            async with httpx.AsyncClient(timeout=10, headers=headers) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                _cache.update(events=parse_events(resp.json(), impacts), fetched=now)
        except (httpx.HTTPError, ValueError):
            pass
    if _cache["events"] is None or now - _cache["fetched"] > MAX_STALE:
        return None
    return _cache["events"]

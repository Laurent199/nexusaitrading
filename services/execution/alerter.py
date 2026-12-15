"""Telegram alerting for trade and risk events.

Set in apps/api/.env (or the service environment):
    TELEGRAM_BOT_TOKEN=123456:ABC...   (from @BotFather)
    TELEGRAM_CHAT_ID=123456789         (your chat id — message the bot once, then
                                        check https://api.telegram.org/bot<token>/getUpdates)

Silently no-ops when unconfigured, so nothing breaks without it.
"""

import os
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_env = _REPO / "apps" / "api" / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

import httpx  # noqa: E402


def send(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    try:
        httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat, "text": text},
            timeout=10,
        )
        return True
    except Exception:
        return False


async def asend(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat, "text": text},
            )
        return True
    except Exception:
        return False

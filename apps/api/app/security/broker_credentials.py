"""Encrypt broker credentials before persisting them in the database."""

from __future__ import annotations

import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


def _cipher() -> Fernet:
    settings = get_settings()
    secret = settings.broker_credentials_encryption_key
    if not secret:
        raise RuntimeError("Set BROKER_CREDENTIALS_ENCRYPTION_KEY before saving broker credentials")
    key = base64.urlsafe_b64encode(
        hashlib.sha256(f"nexus-broker-credentials-v1:{secret}".encode()).digest()
    )
    return Fernet(key)


def encrypt_credentials(credentials: dict[str, str]) -> str | None:
    if not credentials:
        return None
    payload = json.dumps(credentials, separators=(",", ":")).encode()
    return _cipher().encrypt(payload).decode()


def decrypt_credentials(encrypted: str | None) -> dict[str, str]:
    if not encrypted:
        return {}
    try:
        return json.loads(_cipher().decrypt(encrypted.encode()))
    except (InvalidToken, json.JSONDecodeError) as exc:
        raise RuntimeError("Stored broker credentials cannot be decrypted") from exc
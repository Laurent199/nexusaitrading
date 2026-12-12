"""Grant or revoke the admin role for a user.

Usage (from repo root, with apps/api/.env configured):

    apps/api/.venv/Scripts/python scripts/grant_admin.py user@example.com admin
    apps/api/.venv/Scripts/python scripts/grant_admin.py user@example.com user

Requires DATABASE_URL (apps/api/.env is loaded automatically if present).
"""

import asyncio
import os
import sys
from pathlib import Path

import asyncpg


def _load_env() -> None:
    env_file = Path(__file__).resolve().parents[1] / "apps" / "api" / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip())


async def main() -> None:
    if len(sys.argv) != 3 or sys.argv[2] not in ("admin", "user"):
        sys.exit("usage: grant_admin.py <email> <admin|user>")
    email, role = sys.argv[1].strip().lower(), sys.argv[2]

    _load_env()
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        sys.exit("DATABASE_URL is not set")
    conn = await asyncpg.connect(url.replace("postgresql+asyncpg://", "postgresql://"))
    try:
        row = await conn.fetchrow(
            "UPDATE users SET role = $1 WHERE lower(email) = $2 RETURNING email, role",
            role,
            email,
        )
        if row is None:
            sys.exit(f"no user found with email {email}")
        print(f"{row['email']} -> role={row['role']}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())

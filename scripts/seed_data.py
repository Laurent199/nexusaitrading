"""Seed script: instruments + MT5 data source.

The authoritative seed lives in migrations/001_initial.sql. This script is
a convenience wrapper for local/dev databases reached via DATABASE_URL.

Usage:
    python scripts/seed_data.py
"""

import asyncio
import os

import asyncpg


async def main() -> None:
    dsn = os.environ.get(
        "DATABASE_URL",
        "postgresql://nexus:nexus@localhost:5432/nexus",
    )
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            """
            INSERT INTO instruments (symbol, base_currency, quote_currency, category) VALUES
                ('EUR/USD', 'EUR', 'USD', 'forex'),
                ('GBP/USD', 'GBP', 'USD', 'forex'),
                ('USD/JPY', 'USD', 'JPY', 'forex'),
                ('XAU/USD', 'XAU', 'USD', 'metal')
            ON CONFLICT (symbol) DO NOTHING;

            INSERT INTO data_sources (name, provider_type, configuration)
            VALUES ('mt5-bridge', 'mt5', '{}')
            ON CONFLICT DO NOTHING;
            """
        )
        print("Seed complete.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())

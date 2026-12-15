import json
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    api_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 60 * 24
    cors_origins: str = "http://localhost:3000"

    # Supabase / Postgres
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5432/nexus"
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""

    redis_url: str = "redis://localhost:6379/0"

    # Market data
    mt5_bridge_url: str = "http://localhost:9000"
    mt5_bridge_token: str = "change-me"
    broker_bridges: str = "{}"
    broker_credentials_encryption_key: str = ""
    hosted_mt5_provisioning_token: str = ""
    hosted_mt5_nodes: str = "node-1"
    external_feed_provider: str = "none"
    external_feed_api_key: str = ""
    twelve_data_api_key: str = ""

    # Trading safety — master kill switch, must stay false until validated
    trading_enabled: bool = False
    execution_mode: str = "manual"  # manual | confirmation | automatic

    # Billing / crypto payments
    payment_provider: str = "nowpayments"
    nowpayments_api_key: str = ""
    nowpayments_ipn_secret: str = ""
    coinbase_commerce_api_key: str = ""
    coinbase_commerce_webhook_secret: str = ""
    app_base_url: str = "http://localhost:8000"
    payment_success_url: str = "http://localhost:3000/pricing?paid=1"
    payment_cancel_url: str = "http://localhost:3000/pricing"
    topup_unit_price_usd: float = 1.0
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        for origin in (
            "https://www.nexusautotrading.online",
            "https://nexusautotrading.online",
        ):
            if origin not in origins:
                origins.append(origin)
        return origins

    @property
    def broker_bridge_map(self) -> dict[str, dict[str, str]]:
        try:
            value = json.loads(self.broker_bridges)
        except json.JSONDecodeError:
            return {}
        if not isinstance(value, dict):
            return {}
        return {
            str(platform).lower(): config
            for platform, config in value.items()
            if isinstance(config, dict) and isinstance(config.get("url"), str)
        }

    @property
    def effective_database_url(self) -> str:
        return self.database_url or "postgresql+asyncpg://postgres:password@localhost:5432/nexus"


@lru_cache
def get_settings() -> Settings:
    return Settings()

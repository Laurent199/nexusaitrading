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
    external_feed_provider: str = "none"
    external_feed_api_key: str = ""
    twelve_data_api_key: str = ""

    # Trading safety — master kill switch, must stay false until validated
    trading_enabled: bool = False
    execution_mode: str = "manual"  # manual | confirmation | automatic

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
    def effective_database_url(self) -> str:
        return self.database_url or "postgresql+asyncpg://postgres:password@localhost:5432/nexus"


@lru_cache
def get_settings() -> Settings:
    return Settings()

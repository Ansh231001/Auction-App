from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "SDCC Live Cricket Auction"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = "postgresql+asyncpg://auction:auction@localhost:5432/sdcc_auction"
    SECRET_KEY: str = "dev-change-me-in-production-use-64-char-random-secret"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    WS_ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    ORIGIN_REGEX: str = ""
    ALLOW_SAME_ORIGIN_PROXY: bool = True
    ALLOW_UNORIGINED_WS: bool = True  # allows native clients / tests without Origin header
    UPLOAD_DIR: str = "uploads"
    EXPIRY_SWEEP_INTERVAL_MS: int = 200
    RATE_LIMIT_PER_MINUTE: int = 240
    BID_RATE_LIMIT_PER_MINUTE: int = 120
    AUTO_CREATE_TABLES_ON_STARTUP: bool = True

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def ws_origin_list(self) -> List[str]:
        return [o.strip() for o in self.WS_ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def sync_database_url(self) -> str:
        if "+asyncpg" in self.DATABASE_URL:
            return self.DATABASE_URL.replace("+asyncpg", "+psycopg")
        if "+aiosqlite" in self.DATABASE_URL:
            return self.DATABASE_URL.replace("+aiosqlite", "")
        return self.DATABASE_URL

    @property
    def upload_path(self) -> Path:
        p = Path(self.UPLOAD_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()

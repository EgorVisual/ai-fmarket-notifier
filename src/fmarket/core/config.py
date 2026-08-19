"""Application configuration loaded from environment variables / .env file."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All tunables of the notifier. Values are read from environment variables
    or a local `.env` file (see `.env.example`)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    telegram_bot_token: str = ""
    database_url: str = "sqlite+aiosqlite:///./fmarket.db"

    top_n: int = 10
    min_turnover: float = 5_000_000.0

    poll_interval_minutes: int = 15
    snapshot_tolerance_minutes: int = 5

    moex_api_url: str = (
        "https://iss.moex.com/iss/engines/stock/markets/shares/boards/TQBR/securities.json"
    )
    moex_timeout_seconds: float = 20.0
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0

    timezone: str = "Europe/Moscow"
    session_start: str = "10:00"
    session_end: str = "18:45"

    log_level: str = "INFO"

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token)

    @classmethod
    @lru_cache
    def load(cls) -> "Settings":
        """Load the settings once per process (env/.env win over defaults)."""
        return cls()

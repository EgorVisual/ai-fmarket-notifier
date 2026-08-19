"""fmarket-notifier entry point.

Run with `poetry run fmarket` or `python -m fmarket`. The bot polls Telegram
commands while the APScheduler runs the MOEX digest cycle in the same event loop.
"""

from __future__ import annotations

import asyncio
import logging

from .core.clients.moex import MoexClient
from .core.config import Settings
from .core.database import Database
from .services.cycle import NotifierService
from .services.scheduler import CycleScheduler
from .services.telegram import TelegramBot


class Application:
    """Composes the whole app: DB, MOEX client, Telegram bot and the scheduler."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or Settings.load()
        self._logger = logging.getLogger(__name__)
        self._db: Database | None = None
        self._client: MoexClient | None = None
        self._telegram_bot: TelegramBot | None = None
        self._scheduler: CycleScheduler | None = None

    @staticmethod
    def _setup_logging(level: str) -> None:
        logging.basicConfig(
            level=level.upper(),
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )

    async def run(self) -> None:
        self._setup_logging(self._settings.log_level)

        if not self._settings.telegram_enabled:
            raise SystemExit(
                "TELEGRAM_BOT_TOKEN is not set. Add it to .env or the environment."
            )

        self._db = Database(self._settings.database_url)
        await self._db.create_all()
        self._logger.info("Database ready: %s", self._settings.database_url)

        self._client = MoexClient(
            self._settings.moex_api_url,
            timeout_seconds=self._settings.moex_timeout_seconds,
            max_retries=self._settings.max_retries,
            retry_backoff_seconds=self._settings.retry_backoff_seconds,
        )
        self._telegram_bot = TelegramBot(self._settings.telegram_bot_token, self._db)

        notifier = NotifierService(
            self._settings, self._db, self._client, self._telegram_bot
        )
        self._scheduler = CycleScheduler(
            self._settings.poll_interval_minutes,
            self._settings.timezone,
            notifier.run,
        )
        self._scheduler.start()

        try:
            await self._telegram_bot.dispatcher.start_polling(self._telegram_bot.bot)
        finally:
            await self._shutdown()

    async def _shutdown(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown()
        if self._client is not None:
            await self._client.aclose()
        if self._telegram_bot is not None:
            await self._telegram_bot.close()
        if self._db is not None:
            await self._db.close()

    def start(self) -> None:
        asyncio.run(self.run())


def run() -> None:
    Application().start()


if __name__ == "__main__":
    run()

"""One notification cycle: fetch -> store -> rank -> format -> send.

Method hierarchy: public `run` orchestrates the cycle; private helpers keep
each step small and testable.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from ..core.calendar import TradingCalendar
from ..core.clients.moex import MoexClientError
from ..core.config import Settings
from ..core.database import Database, SnapshotRepository, SubscriberRepository
from ..core.ports import BaseClient, BaseSender
from ..schemas import CycleResult
from .digest import DigestFormatter
from .ranking import RankingService

logger = logging.getLogger(__name__)


class NotifierService:
    """Orchestrates a full digest cycle.

    Responsibilities: check the trading session, fetch the TQBR snapshot,
    persist it, rank top movers, format the digest and send it to all active
    subscribers.
    """

    def __init__(
        self,
        settings: Settings,
        db: Database,
        client: BaseClient,
        sender: BaseSender,
    ) -> None:
        self._settings = settings
        self._db = db
        self._client = client
        self._sender = sender
        self._calendar = TradingCalendar(
            settings.timezone, settings.session_start, settings.session_end
        )
        self._snapshots = SnapshotRepository(db)
        self._subscribers = SubscriberRepository(db)
        self._ranking = RankingService(settings.min_turnover, settings.top_n)
        self._formatter = DigestFormatter(settings.min_turnover)

    async def run(self, now: datetime | None = None) -> CycleResult:
        started = time.monotonic()
        tz = ZoneInfo(self._settings.timezone)
        now = now.astimezone(tz) if now is not None else datetime.now(tz)

        if not self._calendar.is_trading_time(now):
            logger.info("Outside trading session (%s MSK), cycle skipped", now.strftime("%H:%M"))
            return CycleResult(skipped_reason="outside_trading_session")

        try:
            rows = await self._client.fetch_marketdata()
        except MoexClientError as exc:
            logger.error("Skipping cycle: %s", exc)
            return CycleResult(errors=[str(exc)], skipped_reason="moex_error")

        snapshot_ts = now.astimezone(ZoneInfo("UTC"))
        await self._snapshots.insert_many(rows, snapshot_ts)
        previous_prices = await self._snapshots.get_previous_prices(
            snapshot_ts,
            self._settings.poll_interval_minutes,
            self._settings.snapshot_tolerance_minutes,
            (row.secid for row in rows),
        )
        chat_ids = await self._subscribers.list_active_chat_ids()

        tops_15m, tops_day = self._ranking.compute_top_movers(rows, previous_prices)
        filtered_out = self._ranking.count_filtered_out(rows)

        message = self._formatter.format(tops_15m, tops_day, now)
        await self._send_to_subscribers(chat_ids, message)

        duration = time.monotonic() - started
        logger.info(
            "Cycle done: fetched=%d filtered=%d top15m=%d topday=%d sent_to=%d in %.2fs",
            len(rows),
            filtered_out,
            len(tops_15m),
            len(tops_day),
            len(chat_ids),
            duration,
        )
        return CycleResult(
            fetched=len(rows),
            filtered_out=filtered_out,
            subscribers=len(chat_ids),
            top_15m=len(tops_15m),
            top_day=len(tops_day),
            duration_seconds=duration,
        )

    async def _send_to_subscribers(self, chat_ids: list[int], message: str) -> None:
        for chat_id in chat_ids:
            try:
                await self._sender.send_message(chat_id, message)
            except Exception as exc:  # noqa: BLE001 - never crash the cycle on one chat
                logger.warning("Failed to send digest to chat_id=%s: %s", chat_id, exc)

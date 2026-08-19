"""APScheduler wiring: run the notification cycle every N minutes."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

logger = logging.getLogger(__name__)


class CycleScheduler:
    """Schedules the digest cycle job on an async APScheduler instance."""

    def __init__(
        self,
        interval_minutes: int,
        timezone: str,
        job: Callable[..., Awaitable[object]],
        *job_args: object,
        **job_kwargs: object,
    ) -> None:
        self.interval_minutes = interval_minutes
        self._scheduler = AsyncIOScheduler(timezone=timezone)
        self._scheduler.add_job(
            job,
            trigger="interval",
            minutes=interval_minutes,
            # Run the first cycle shortly after startup so a fresh day starts
            # building snapshots immediately instead of waiting a full interval.
            next_run_time=datetime.now() + timedelta(seconds=10),
            id="moex_cycle",
            args=job_args,
            kwargs=job_kwargs,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=60,
        )

    def start(self) -> None:
        self._scheduler.start()
        logger.info(
            "Scheduler started: every %d minute(s), first run in ~10s",
            self.interval_minutes,
        )

    def shutdown(self) -> None:
        self._scheduler.shutdown(wait=False)

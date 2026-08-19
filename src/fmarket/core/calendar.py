"""Simple MOEX trading-session calendar (weekdays + time window, no holidays)."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo


class TradingCalendar:
    """Checks whether a given moment falls inside the MOEX equity trading session.

    MVP scope: Monday-Friday between `start` and `end` in the configured
    timezone. Russian exchange holidays are intentionally not handled yet.
    """

    def __init__(self, tz: str, start: str = "10:00", end: str = "18:45") -> None:
        self.tz = ZoneInfo(tz)
        start_h, start_m = (int(p) for p in start.split(":"))
        end_h, end_m = (int(p) for p in end.split(":"))
        self.start = time(start_h, start_m)
        self.end = time(end_h, end_m)

    def is_trading_time(self, moment: datetime | None = None) -> bool:
        now = moment.astimezone(self.tz) if moment else datetime.now(self.tz)
        if now.weekday() >= 5:
            return False
        return self.start <= now.time() < self.end

"""Tests for the trading-session calendar and the full DB-backed pipeline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from fmarket.core.calendar import TradingCalendar
from fmarket.core.database import Database, SnapshotRepository, SubscriberRepository
from fmarket.schemas import MarketDataRow
from fmarket.services.cycle import NotifierService


class TestTradingCalendar:
    @pytest.fixture(autouse=True)
    def _cal(self):
        self.cal = TradingCalendar("Europe/Moscow", "10:00", "18:45")

    def test_weekday_inside_session(self):
        moment = datetime(2026, 8, 5, 14, 15, tzinfo=timezone.utc)  # Wed, 17:15 MSK
        assert self.cal.is_trading_time(moment) is True

    def test_before_open(self):
        moment = datetime(2026, 8, 5, 6, 0, tzinfo=timezone.utc)  # 09:00 MSK
        assert self.cal.is_trading_time(moment) is False

    def test_after_close(self):
        moment = datetime(2026, 8, 5, 16, 0, tzinfo=timezone.utc)  # 19:00 MSK
        assert self.cal.is_trading_time(moment) is False

    def test_weekend(self):
        moment = datetime(2026, 8, 8, 14, 0, tzinfo=timezone.utc)  # Saturday
        assert self.cal.is_trading_time(moment) is False


def _snapshot_row(secid: str, price: str, turnover: str = "10000000", day: str = "1.5"):
    return MarketDataRow(
        secid=secid,
        last_price=Decimal(price),
        val_today=Decimal(turnover),
        last_to_prev_price=Decimal(day),
        update_time="14:00:00",
    )


class TestSnapshotRepository:
    @pytest.mark.asyncio
    async def test_insert_is_idempotent(self):
        db = Database("sqlite+aiosqlite:///:memory:")
        await db.create_all()
        repo = SnapshotRepository(db)
        ts = datetime(2026, 8, 5, 14, 15, tzinfo=timezone.utc)
        rows = [_snapshot_row("SBER", "300.5"), _snapshot_row("GAZP", "150.0")]

        inserted = await repo.insert_many(rows, ts)
        assert inserted == 2
        again = await repo.insert_many(rows, ts)
        assert again == 0

        async with db.session() as session:
            from fmarket.core.database.models import PriceSnapshot
            from sqlalchemy import func, select

            count = await session.scalar(select(func.count()).select_from(PriceSnapshot))
            assert count == 2
        await db.close()

    @pytest.mark.asyncio
    async def test_previous_prices_window(self):
        db = Database("sqlite+aiosqlite:///:memory:")
        await db.create_all()
        repo = SnapshotRepository(db)
        base = datetime(2026, 8, 5, 14, 15, tzinfo=timezone.utc)
        prev_ts = base - timedelta(minutes=15)

        await repo.insert_many([_snapshot_row("SBER", "290.0")], prev_ts)
        await repo.insert_many([_snapshot_row("SBER", "300.0")], base)

        previous = await repo.get_previous_prices(
            base, interval_minutes=15, tolerance_minutes=5, secids=["SBER"]
        )
        assert previous == {"SBER": Decimal("290.0000")}
        await db.close()

    @pytest.mark.asyncio
    async def test_previous_prices_ignores_out_of_window(self):
        db = Database("sqlite+aiosqlite:///:memory:")
        await db.create_all()
        repo = SnapshotRepository(db)
        base = datetime(2026, 8, 5, 14, 15, tzinfo=timezone.utc)
        stale_ts = base - timedelta(minutes=60)

        await repo.insert_many([_snapshot_row("SBER", "290.0")], stale_ts)
        await repo.insert_many([_snapshot_row("SBER", "300.0")], base)

        previous = await repo.get_previous_prices(
            base, interval_minutes=15, tolerance_minutes=5, secids=["SBER"]
        )
        assert previous == {}
        await db.close()


class TestSubscriberRepository:
    @pytest.mark.asyncio
    async def test_subscribe_unsubscribe_cycle(self):
        db = Database("sqlite+aiosqlite:///:memory:")
        await db.create_all()
        repo = SubscriberRepository(db)

        assert await repo.subscribe(123) is True
        assert await repo.subscribe(123) is False
        assert await repo.list_active_chat_ids() == [123]
        assert await repo.unsubscribe(123) is True
        assert await repo.list_active_chat_ids() == []
        assert await repo.subscribe(123) is True
        assert await repo.list_active_chat_ids() == [123]
        await db.close()


class FakeMoexClient:
    def __init__(self, rows):
        self.rows = rows

    async def fetch_marketdata(self):
        return self.rows

    async def aclose(self):
        pass


class FakeBot:
    def __init__(self):
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text))


@pytest.mark.asyncio
async def test_run_cycle_end_to_end():
    from fmarket.core.config import Settings

    settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        telegram_bot_token="test",
        min_turnover=5_000_000,
        top_n=2,
        poll_interval_minutes=15,
    )
    db = Database(settings.database_url)
    await db.create_all()

    now = datetime(2026, 8, 5, 14, 15, tzinfo=ZoneInfo("Europe/Moscow"))  # Wed, in session
    prev_ts = now - timedelta(minutes=15)
    now_rows = [
        _snapshot_row("SBER", "300.0", day="2.0"),
        _snapshot_row("GAZP", "150.0", day="1.0"),
        _snapshot_row("RUB", "100.0", turnover="100", day="50.0"),  # illiquid
    ]

    repo = SnapshotRepository(db)
    await repo.insert_many([_snapshot_row("SBER", "290.0"), _snapshot_row("GAZP", "150.0")], prev_ts)
    sub_repo = SubscriberRepository(db)
    await sub_repo.subscribe(999)

    client = FakeMoexClient(now_rows)
    bot = FakeBot()

    service = NotifierService(settings, db, client, bot)
    result = await service.run(now=now)

    assert result.fetched == 3
    assert result.subscribers == 1
    assert result.top_15m == 2  # SBER +3.45%, GAZP flat 0%
    assert result.top_day == 2
    assert len(bot.sent) == 1
    chat_id, text = bot.sent[0]
    assert chat_id == 999
    assert "Рост за 15 мин" in text
    assert "SBER" in text
    assert "RUB" not in text
    assert "Фильтр: оборот > 5 млн ₽" in text

    await db.close()

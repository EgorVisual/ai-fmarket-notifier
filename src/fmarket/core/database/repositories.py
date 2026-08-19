"""Repositories: persistence queries for snapshots and subscribers.

Method hierarchy: `BaseRepository` owns the session lifecycle, concrete
repositories add their query methods on top.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ...schemas import MarketDataRow
from .engine import Database
from .models import PriceSnapshot, Subscriber


class BaseRepository:
    """Provides a session context manager; subclasses add query methods."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        async with self._db.session() as session:
            yield session


class SnapshotRepository(BaseRepository):
    """Stores price snapshots idempotently and locates previous cycle prices."""

    async def insert_many(
        self,
        rows: Sequence[MarketDataRow],
        snapshot_ts: datetime,
    ) -> int:
        """Insert a whole cycle snapshot. Duplicate (secid, snapshot_ts) rows are
        silently ignored so re-running a cycle never creates duplicates.

        All timestamps are normalized to UTC before storing so window queries
        compare like-for-like on every backend.
        """
        snapshot_ts = snapshot_ts.astimezone(timezone.utc)
        values = [
            {
                "secid": row.secid,
                "last_price": row.last_price,
                "val_today": row.val_today,
                "prev_close_change_pct": row.last_to_prev_price,
                "snapshot_ts": snapshot_ts,
            }
            for row in rows
        ]
        if not values:
            return 0
        async with self._session() as session:
            dialect = session.bind.dialect.name  # type: ignore[union-attr]
            if dialect == "postgresql":
                stmt = pg_insert(PriceSnapshot).values(values).on_conflict_do_nothing()
            else:
                stmt = sqlite_insert(PriceSnapshot).values(values).on_conflict_do_nothing()
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount or 0

    async def get_previous_prices(
        self,
        snapshot_ts: datetime,
        interval_minutes: int,
        tolerance_minutes: int,
        secids: Iterable[str],
    ) -> dict[str, Decimal]:
        """Return {secid: last_price} from the snapshot taken ~interval_minutes ago.

        Only snapshots whose timestamp is within [interval - tolerance,
        interval + tolerance] of `snapshot_ts` are considered. If a cycle was
        missed (e.g. API outage) the baseline is not used and the secid is
        simply absent from the result.
        """
        secid_list = list(secids)
        if not secid_list:
            return {}
        lower = snapshot_ts - timedelta(minutes=interval_minutes + tolerance_minutes)
        upper = snapshot_ts - timedelta(minutes=interval_minutes - tolerance_minutes)
        async with self._session() as session:
            rows = await session.execute(
                select(PriceSnapshot.secid, PriceSnapshot.last_price, PriceSnapshot.snapshot_ts)
                .where(PriceSnapshot.snapshot_ts >= lower)
                .where(PriceSnapshot.snapshot_ts <= upper)
                .where(PriceSnapshot.secid.in_(secid_list))
            )
            prices: dict[str, Decimal] = {}
            for secid, last_price, ts in rows.all():
                if last_price is None:
                    continue
                prices[secid] = last_price
            return prices


class SubscriberRepository(BaseRepository):
    """Manages Telegram subscribers and their subscription state."""

    async def list_active_chat_ids(self) -> list[int]:
        async with self._session() as session:
            rows = await session.execute(
                select(Subscriber.chat_id).where(Subscriber.is_active.is_(True))
            )
            return [row[0] for row in rows.all()]

    async def subscribe(self, chat_id: int) -> bool:
        async with self._session() as session:
            existing = await session.execute(
                select(Subscriber).where(Subscriber.chat_id == chat_id)
            )
            sub = existing.scalar_one_or_none()
            if sub is None:
                session.add(Subscriber(chat_id=chat_id, is_active=True))
                await session.commit()
                return True
            if not sub.is_active:
                sub.is_active = True
                await session.commit()
                return True
            return False

    async def unsubscribe(self, chat_id: int) -> bool:
        async with self._session() as session:
            existing = await session.execute(
                select(Subscriber).where(Subscriber.chat_id == chat_id)
            )
            sub = existing.scalar_one_or_none()
            if sub is None or not sub.is_active:
                return False
            sub.is_active = False
            await session.commit()
            return True

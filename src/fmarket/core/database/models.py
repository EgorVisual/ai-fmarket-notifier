"""ORM models (SQLAlchemy) for the persistent storage layer."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    TypeDecorator,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class BigSerial(TypeDecorator):
    """`BIGSERIAL` on PostgreSQL, plain autoincrement `INTEGER` on SQLite
    (which cannot autoincrement BIGINT columns)."""

    impl = BigInteger
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "sqlite":
            return dialect.type_descriptor(Integer())
        return dialect.type_descriptor(BigInteger())


class Base(DeclarativeBase):
    pass


class PriceSnapshot(Base):
    """One row = the price of one security at one cycle timestamp."""

    __tablename__ = "price_snapshots"

    id: Mapped[int] = mapped_column(BigSerial, primary_key=True, autoincrement=True)
    secid: Mapped[str] = mapped_column(String(20), nullable=False)
    last_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    val_today: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    prev_close_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    snapshot_ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("secid", "snapshot_ts", name="uq_snapshots_secid_ts"),
        Index("idx_snapshots_secid_ts", "secid", snapshot_ts.desc()),
    )


class Subscriber(Base):
    """Telegram chat subscribed to the digest."""

    __tablename__ = "subscribers"

    id: Mapped[int] = mapped_column(BigSerial, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

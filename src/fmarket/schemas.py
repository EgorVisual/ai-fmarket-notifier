"""Domain data-transfer objects shared across application layers.

All dataclasses used to move data between the core, services and adapters
live here so that no service file carries its own DTO definitions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class MarketDataRow:
    """One security from a TQBR marketdata snapshot (normalized fields)."""

    secid: str
    last_price: Decimal | None
    last_to_prev_price: Decimal | None
    val_today: Decimal | None
    update_time: str | None


@dataclass(frozen=True)
class RankedRow:
    """One security that survived the liquidity filter, with its scores."""

    secid: str
    growth_15m: float | None
    day_change_pct: float | None
    last_price: Decimal
    val_today: Decimal


@dataclass
class CycleResult:
    """Statistics of one notification cycle."""

    fetched: int = 0
    filtered_out: int = 0
    subscribers: int = 0
    top_15m: int = 0
    top_day: int = 0
    duration_seconds: float = 0.0
    skipped_reason: str | None = None
    errors: list[str] = field(default_factory=list)

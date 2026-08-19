"""Top-movers ranking: the core list-forming logic of the notifier.

Algorithm
---------
Input for one cycle: the full TQBR snapshot (one row per security) and the
``previous_prices`` map built from the snapshot taken one interval ago.

1. *Filter by tradability and liquidity.*
   A security is dropped if it has no current price (``last_price is None``,
   i.e. not traded yet) or its daily turnover ``val_today`` is below
   ``min_turnover``. The turnover guard prevents illiquid paper with a single
   large print from producing a meaningless % jump.

2. *Compute the 15-minute growth* for every remaining security:

   .. math:: growth_{15m} = \\frac{last_{now} - last_{prev}}{last_{prev}} \\times 100

   where ``last_prev`` comes from ``previous_prices``. If the previous
   snapshot is missing (first cycle of the day, missed cycle) ``growth_15m``
   stays ``None`` and the security only takes part in the day ranking.

3. *Rank two independent lists*, both sorted descending and truncated to
   ``top_n``:

   - by ``growth_15m`` — securities with a valid 15-minute growth only;
   - by ``day_change_pct`` (``LASTTOPREVPRICE`` from MOEX) — securities with
     a valid day change only.

The same security can appear in both lists. Pure logic — no I/O, fully
deterministic and unit-testable.
"""

from __future__ import annotations

from decimal import Decimal

from ..schemas import MarketDataRow, RankedRow


class GrowthCalculator:
    """Computes the percent change between two prices."""

    @staticmethod
    def calculate(
        last_now: Decimal | float | None,
        last_prev: Decimal | float | None,
    ) -> float | None:
        """Percent change between the current and the ~15-minutes-ago price.

        Returns None when either price is missing or the baseline is zero,
        in which case the caller must skip the 15-minute ranking for that secid.
        """
        if last_now is None or last_prev is None:
            return None
        prev = float(last_prev)
        if prev == 0.0:
            return None
        return (float(last_now) - prev) / prev * 100.0


class RankingService:
    """Builds the two top-N lists (by 15-min growth and by day change)."""

    def __init__(self, min_turnover: float, top_n: int) -> None:
        self.min_turnover = float(min_turnover)
        self.top_n = top_n
        self._growth_calculator = GrowthCalculator()

    def compute_top_movers(
        self,
        current_rows: list[MarketDataRow],
        previous_prices: dict[str, Decimal],
    ) -> tuple[list[RankedRow], list[RankedRow]]:
        """Rank current snapshot rows by 15-min growth and by day change.

        Rows without a price, or with `val_today` below `min_turnover`, are
        excluded entirely. `previous_prices` maps secid -> last price of the
        previous cycle; secids absent from it get `growth_15m = None` and only
        appear in the day-change list.
        """
        ranked = self._filter_and_score(current_rows, previous_prices)
        by_15m = sorted(
            (r for r in ranked if r.growth_15m is not None),
            key=lambda r: r.growth_15m,
            reverse=True,
        )[: self.top_n]
        by_day = sorted(
            (r for r in ranked if r.day_change_pct is not None),
            key=lambda r: r.day_change_pct,
            reverse=True,
        )[: self.top_n]
        return by_15m, by_day

    def count_filtered_out(self, rows: list[MarketDataRow]) -> int:
        """Number of snapshot rows excluded by the tradability/liquidity filter.

        The single source of truth for the filter — identical to the one used
        inside `compute_top_movers`, so the counts can never drift apart.
        """
        return sum(1 for row in rows if self._is_filtered_out(row))

    def _is_filtered_out(self, row: MarketDataRow) -> bool:
        return row.last_price is None or (
            row.val_today is None or float(row.val_today) < self.min_turnover
        )

    def _filter_and_score(
        self,
        current_rows: list[MarketDataRow],
        previous_prices: dict[str, Decimal],
    ) -> list[RankedRow]:
        """Apply the tradability/liquidity filters and score every survivor."""
        ranked: list[RankedRow] = []
        for row in current_rows:
            if self._is_filtered_out(row):
                continue
            prev = previous_prices.get(row.secid)
            growth_15m = self._growth_calculator.calculate(row.last_price, prev)
            ranked.append(
                RankedRow(
                    secid=row.secid,
                    growth_15m=growth_15m,
                    day_change_pct=(
                        float(row.last_to_prev_price)
                        if row.last_to_prev_price is not None
                        else None
                    ),
                    last_price=row.last_price,
                    val_today=row.val_today,
                )
            )
        return ranked

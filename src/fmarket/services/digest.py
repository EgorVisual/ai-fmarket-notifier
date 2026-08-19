"""Telegram message formatting for the top-movers digest."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from ..schemas import RankedRow

BULL = "\U0001f680"  # 🚀
CHART = "\U0001f4c8"  # 📈
CHART_BAR = "\U0001f4ca"  # 📊


class DigestFormatter:
    """Builds the Telegram message text from the two ranked lists."""

    def __init__(self, min_turnover: float) -> None:
        self.min_turnover = float(min_turnover)

    def format(
        self,
        tops_15m: list[RankedRow],
        tops_day: list[RankedRow],
        moment_msk: datetime,
    ) -> str:
        sections = [f"{CHART_BAR} Топ движения MOEX | {moment_msk:%H:%M} MSK"]
        sections += self._format_section(f"{BULL} Рост за 15 мин:", tops_15m, include_price=True)
        sections += self._format_section(f"{CHART} Рост за день:", tops_day, include_price=False)
        sections.append(f"Фильтр: оборот > {self._format_turnover_threshold()}")
        return "\n".join(sections)

    def _format_section(
        self,
        title: str,
        rows: list[RankedRow],
        include_price: bool,
    ) -> list[str]:
        lines = [title]
        if not rows:
            lines.append("Нет данных \u2014 подождите следующего цикла.")
            return lines
        for position, row in enumerate(rows, start=1):
            if include_price:
                lines.append(
                    f"{position}. {row.secid}  {self._format_pct(row.growth_15m)}  "
                    f"({self._format_price(row.last_price)}\u20bd)"
                )
            else:
                lines.append(f"{position}. {row.secid} {self._format_pct(row.day_change_pct)}")
        return lines

    @staticmethod
    def _format_pct(value: float | None) -> str:
        if value is None:
            return "\u2014"
        return f"{value:+.1f}%"

    @staticmethod
    def _format_price(price: Decimal) -> str:
        return f"{float(price):,.2f}".replace(",", " ")

    def _format_turnover_threshold(self) -> str:
        min_turnover = self.min_turnover
        if min_turnover >= 1_000_000_000:
            return f"{min_turnover / 1_000_000_000:.1f} млрд \u20bd"
        if min_turnover >= 1_000_000:
            return f"{min_turnover / 1_000_000:.0f} млн \u20bd"
        return f"{min_turnover:,.0f} \u20bd"

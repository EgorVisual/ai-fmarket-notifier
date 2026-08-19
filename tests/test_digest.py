"""Tests for the Telegram digest message formatting."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fmarket.schemas import RankedRow
from fmarket.services.digest import DigestFormatter


def _row(secid: str, growth: float, day: float, price: str = "100.0000") -> RankedRow:
    return RankedRow(
        secid=secid,
        growth_15m=growth,
        day_change_pct=day,
        last_price=Decimal(price),
        val_today=Decimal("10000000"),
    )


def test_format_digest_full():
    formatter = DigestFormatter(min_turnover=5_000_000)
    moment = datetime(2026, 8, 5, 14, 15, tzinfo=ZoneInfo("Europe/Moscow"))
    tops_15m = [_row("POSI", 3.2, 3.2, "838.2000"), _row("SFIN", 2.8, 2.8, "481.0000")]
    tops_day = [_row("KZOS-P", None, 10.0, "50.0000")]

    text = formatter.format(tops_15m, tops_day, moment)

    assert text.startswith("📊 Топ движения MOEX | 14:15 MSK")
    assert "🚀 Рост за 15 мин:" in text
    assert "1. POSI  +3.2%  (838.20₽)" in text
    assert "2. SFIN  +2.8%  (481.00₽)" in text
    assert "📈 Рост за день:" in text
    assert "1. KZOS-P +10.0%" in text
    assert "Фильтр: оборот > 5 млн ₽" in text


def test_format_digest_empty_lists():
    formatter = DigestFormatter(min_turnover=5_000_000)
    moment = datetime(2026, 8, 5, 10, 0, tzinfo=ZoneInfo("Europe/Moscow"))

    text = formatter.format([], [], moment)

    assert "🚀 Рост за 15 мин:" in text
    assert "📈 Рост за день:" in text
    assert "Нет данных — подождите следующего цикла." in text


def test_format_negative_and_billions_threshold():
    formatter = DigestFormatter(min_turnover=1_500_000_000)
    moment = datetime(2026, 8, 5, 14, 15, tzinfo=ZoneInfo("Europe/Moscow"))
    tops_15m = [_row("SFIN", -1.5, 2.8)]

    text = formatter.format(tops_15m, [], moment)

    assert "1. SFIN  -1.5%  (100.00₽)" in text
    assert "Фильтр: оборот > 1.5 млрд ₽" in text

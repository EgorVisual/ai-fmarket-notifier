"""Unit tests for the 15-minute growth calculation and top-movers ranking."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fmarket.schemas import MarketDataRow, RankedRow
from fmarket.services.ranking import GrowthCalculator, RankingService


def _row(secid: str, price, turnover, day):
    return MarketDataRow(
        secid=secid,
        last_price=price,
        last_to_prev_price=day,
        val_today=turnover,
        update_time=None,
    )


def _rows():
    return [
        _row("POSI", Decimal("103.2000"), Decimal("60000000"), Decimal("3.2000")),
        _row("SFIN", Decimal("98.5000"), Decimal("40000000"), Decimal("2.8000")),
        _row("TATN", Decimal("50.0000"), Decimal("30000000"), Decimal("1.9000")),
        _row("DEAD", Decimal("100.0000"), Decimal("100000"), Decimal("99.0000")),  # illiquid
        _row("NOPRICE", None, Decimal("100000000"), None),  # no trade yet
    ]


class TestGrowthCalculator:
    @pytest.mark.parametrize(
        ("now_price", "prev_price", "expected"),
        [
            (Decimal("100"), Decimal("100"), 0.0),
            (Decimal("103.2"), Decimal("100"), 3.2),
            (Decimal("96.8"), Decimal("100"), -3.2),
            (Decimal("50"), Decimal("25"), 100.0),
        ],
    )
    def test_basic(self, now_price, prev_price, expected):
        assert GrowthCalculator.calculate(now_price, prev_price) == pytest.approx(expected)

    def test_missing_previous_returns_none(self):
        assert GrowthCalculator.calculate(Decimal("100"), None) is None

    def test_missing_current_returns_none(self):
        assert GrowthCalculator.calculate(None, Decimal("100")) is None

    def test_zero_baseline_returns_none(self):
        assert GrowthCalculator.calculate(Decimal("100"), Decimal("0")) is None


class TestRankingService:
    @pytest.fixture()
    def service(self):
        return RankingService(min_turnover=5_000_000, top_n=10)

    def test_ranks_by_15m_and_day(self, service):
        previous_prices = {
            "POSI": Decimal("100.0000"),
            "SFIN": Decimal("100.0000"),
            "TATN": Decimal("100.0000"),
        }
        by_15m, by_day = service.compute_top_movers(_rows(), previous_prices)

        assert [r.secid for r in by_15m] == ["POSI", "SFIN", "TATN"]
        assert [r.secid for r in by_day] == ["POSI", "SFIN", "TATN"]
        assert by_15m[0].growth_15m == pytest.approx(3.2)
        assert by_15m[1].growth_15m == pytest.approx(-1.5)
        assert by_day[0].day_change_pct == pytest.approx(3.2)

    def test_liquidity_filter_excludes_low_turnover(self, service):
        previous_prices = {"DEAD": Decimal("100.0000")}
        by_15m, by_day = service.compute_top_movers(_rows(), previous_prices)
        assert "DEAD" not in [r.secid for r in by_day]
        assert "DEAD" not in [r.secid for r in by_15m]

    def test_count_filtered_out_matches_ranking_filter(self, service):
        assert service.count_filtered_out(_rows()) == 2  # DEAD (illiquid) + NOPRICE (no price)

    def test_no_previous_price_drops_from_15m_but_stays_in_day(self, service):
        by_15m, by_day = service.compute_top_movers(_rows(), {})
        assert "POSI" in [r.secid for r in by_day]
        assert all(r.secid != "POSI" for r in by_15m)

    def test_top_n_limits_result(self):
        service = RankingService(min_turnover=5_000_000, top_n=2)
        previous_prices = {
            "POSI": Decimal("100.0000"),
            "SFIN": Decimal("100.0000"),
            "TATN": Decimal("100.0000"),
        }
        by_15m, by_day = service.compute_top_movers(_rows(), previous_prices)
        assert len(by_15m) == 2
        assert len(by_day) == 2

    def test_missing_day_change_excluded_from_day_ranking(self, service):
        rows = [
            _row("X", Decimal("10"), Decimal("999999999"), None),
            _row("Y", Decimal("10"), Decimal("999999999"), Decimal("5.0000")),
        ]
        _, by_day = service.compute_top_movers(rows, {})
        assert [r.secid for r in by_day] == ["Y"]

    def test_returns_ranked_row_instances(self, service):
        by_15m, by_day = service.compute_top_movers(
            _rows(), {"POSI": Decimal("100.0000")}
        )
        assert all(isinstance(r, RankedRow) for r in by_15m)
        assert all(isinstance(r, RankedRow) for r in by_day)

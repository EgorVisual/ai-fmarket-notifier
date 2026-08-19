"""Tests against a real MOEX ISS response captured from the live API."""

from __future__ import annotations

import json
from pathlib import Path

from fmarket.core.clients.moex import MoexClient
from fmarket.core.clients.schemas import MOEXResponse
from fmarket.schemas import MarketDataRow

FIXTURE = Path(__file__).parent / "fixtures" / "moex_marketdata_sample.json"


def test_fixture_is_a_real_iss_response() -> None:
    raw = json.loads(FIXTURE.read_text())
    response = MOEXResponse.model_validate(raw)
    assert response.marketdata is not None
    assert "SECID" in response.marketdata.columns
    assert "LAST" in response.marketdata.columns
    assert "LASTTOPREVPRICE" in response.marketdata.columns
    assert "VALTODAY" in response.marketdata.columns
    assert "UPDATETIME" in response.marketdata.columns


def test_parse_full_snapshot() -> None:
    raw = json.loads(FIXTURE.read_text())
    response = MOEXResponse.model_validate(raw)
    rows = MoexClient._parse(response)
    assert len(rows) == len(response.marketdata.data)
    assert all(isinstance(r, MarketDataRow) for r in rows)

    secids = {r.secid for r in rows}
    assert len(secids) == len(rows), "duplicate SECID in snapshot"

    abio = next(r for r in rows if r.secid == "ABIO")
    assert abio.last_price is not None
    assert abio.val_today is not None
    assert abio.last_to_prev_price is not None
    assert isinstance(abio.update_time, str) and ":" in abio.update_time


def test_parse_handles_missing_marketdata() -> None:
    response = MOEXResponse(marketdata=None)
    assert MoexClient._parse(response) == []


def test_no_parsed_row_has_unexpected_none_secid() -> None:
    raw = json.loads(FIXTURE.read_text())
    response = MOEXResponse.model_validate(raw)
    rows = MoexClient._parse(response)
    assert all(r.secid for r in rows)

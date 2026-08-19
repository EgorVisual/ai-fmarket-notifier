"""Async client for the MOEX ISS API (TQBR board marketdata).

Method hierarchy: public API (`fetch_marketdata`, `aclose`) comes first, then
the protected request/retry logic and finally the pure parsing helpers.
"""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from ...schemas import MarketDataRow
from ..ports import BaseClient
from .schemas import MOEXResponse

logger = logging.getLogger(__name__)


class MoexClientError(Exception):
    """Raised when the MOEX ISS API request ultimately fails."""


class MoexClient(BaseClient):
    """Fetches a full TQBR marketdata snapshot in a single request.

    As of the current ISS API version the `securities.json` endpoint returns
    every board security in one response (the `start`/`limit` pagination params
    are ignored), so one GET covers all ~500 tickers. The response is parsed
    with a Pydantic model and converted to normalized `MarketDataRow` objects.
    """

    MARKETDATA_COLUMNS = "SECID,LAST,LASTTOPREVPRICE,VALTODAY,UPDATETIME"

    def __init__(
        self,
        url: str,
        timeout_seconds: float = 20.0,
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.0,
    ) -> None:
        self.url = url
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._client = httpx.AsyncClient(timeout=timeout_seconds)

    async def fetch_marketdata(self) -> list[MarketDataRow]:
        response = await self._get()
        return self._parse(response)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self) -> MOEXResponse:
        params = {
            "iss.meta": "off",
            "iss.only": "marketdata",
            "marketdata.columns": self.MARKETDATA_COLUMNS,
        }
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = await self._client.get(self.url, params=params)
                resp.raise_for_status()
                return MOEXResponse.model_validate(resp.json())
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                logger.warning(
                    "MOEX ISS request failed (attempt %d/%d): %s",
                    attempt,
                    self.max_retries,
                    exc,
                )
                if attempt < self.max_retries:
                    await asyncio.sleep(self.retry_backoff_seconds * (2 ** (attempt - 1)))
        raise MoexClientError(
            f"MOEX ISS API request failed after {self.max_retries} attempts: {last_exc}"
        )

    @classmethod
    def _parse(cls, response: MOEXResponse) -> list[MarketDataRow]:
        table = response.marketdata
        if table is None:
            return []
        idx = {name: i for i, name in enumerate(table.columns)}
        rows: list[MarketDataRow] = []
        for row in table.data:
            if not row or idx.get("SECID") is None:
                continue
            rows.append(
                MarketDataRow(
                    secid=row[idx["SECID"]],
                    last_price=cls._to_decimal(row[idx["LAST"]]),
                    last_to_prev_price=cls._to_decimal(row[idx["LASTTOPREVPRICE"]]),
                    val_today=cls._to_decimal(row[idx["VALTODAY"]]),
                    update_time=row[idx["UPDATETIME"]]
                    if idx.get("UPDATETIME") is not None
                    else None,
                )
            )
        return rows

    @staticmethod
    def _to_decimal(value: Any) -> Decimal | None:
        if value is None or value == "":
            return None
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None

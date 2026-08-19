"""Pydantic DTOs for the MOEX ISS HTTP response."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class MOEXTable(BaseModel):
    """A generic ISS response block: column names + rows of raw values."""

    columns: list[str]
    data: list[list[Any]]


class MOEXResponse(BaseModel):
    """Validated ISS `securities.json` response (only blocks we request)."""

    marketdata: MOEXTable | None = None
    securities: MOEXTable | None = None

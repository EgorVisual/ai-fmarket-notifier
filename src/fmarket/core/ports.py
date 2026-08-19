"""Port interfaces (ABCs): the method hierarchy the services depend on.

Services depend on these abstractions instead of concrete clients/bots so
they stay testable and the concrete adapters can be swapped freely.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..schemas import MarketDataRow


class BaseClient(ABC):
    """Any external data source that can provide a marketdata snapshot."""

    @abstractmethod
    async def fetch_marketdata(self) -> list[MarketDataRow]:
        """Return the full TQBR snapshot for one cycle."""

    @abstractmethod
    async def aclose(self) -> None:
        """Release underlying resources (HTTP connections, etc.)."""


class BaseSender(ABC):
    """Any destination that can receive the digest message."""

    @abstractmethod
    async def send_message(self, chat_id: int, text: str, **kwargs: object) -> None:
        """Deliver `text` to the chat identified by `chat_id`."""

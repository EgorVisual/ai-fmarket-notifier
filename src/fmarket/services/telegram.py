"""aiogram-based Telegram bot: /start subscription, /stop unsubscription.

Implements `BaseSender` so the notifier can deliver digests through it.
"""

from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message

from ..core.database import Database, SubscriberRepository
from ..core.ports import BaseSender

logger = logging.getLogger(__name__)


class TelegramBot(BaseSender):
    """Wraps the aiogram bot + dispatcher and registers the subscriber commands."""

    def __init__(self, token: str, db: Database) -> None:
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN is empty; cannot start the bot")
        self._db = db
        self._subscribers = SubscriberRepository(db)
        self.bot = Bot(token=token)
        self.dispatcher = Dispatcher()
        self._register_handlers()

    async def send_message(self, chat_id: int, text: str, **kwargs: object) -> None:
        await self.bot.send_message(chat_id=chat_id, text=text, **kwargs)

    def _register_handlers(self) -> None:
        @self.dispatcher.message(Command("start"))
        async def on_start(message: Message) -> None:
            await self._subscribers.subscribe(message.chat.id)
            await message.answer(
                "✅ Вы подписаны на рассылку топ-движений MOEX TQBR.\n"
                "Сообщения приходят каждые 15 минут в торговую сессию.\n"
                "/stop \u2014 отписка."
            )
            logger.info("New subscriber: chat_id=%s", message.chat.id)

        @self.dispatcher.message(Command("stop"))
        async def on_stop(message: Message) -> None:
            unsubscribed = await self._subscribers.unsubscribe(message.chat.id)
            if unsubscribed:
                await message.answer("Вы отписаны от рассылки. /start \u2014 вернуться.")
            else:
                await message.answer("Вы и так не подписаны. /start \u2014 подписаться.")

    async def close(self) -> None:
        await self.bot.session.close()

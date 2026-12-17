import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import ErrorEvent, TelegramObject, Update

from raffle.db import Database
from raffle.handlers import admin, user

log = logging.getLogger(__name__)

ERROR_TEXT = "❌ Что-то пошло не так. Попробуйте ещё раз или откройте /start."


class RememberUser(BaseMiddleware):
    """Keeps every user who talks to the bot in the database, with a fresh name."""

    async def __call__(
        self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]], event: Update, data: dict[str, Any]
    ) -> Any:
        sender = data.get("event_from_user")
        if sender is not None and not sender.is_bot:
            db: Database = data["db"]
            await db.upsert_user(sender.id, sender.username, sender.full_name)
        return await handler(event, data)


def build_router() -> Router:
    router = Router(name="raffle")

    @router.errors()
    async def on_error(event: ErrorEvent) -> bool:
        log.exception("error while handling update %s", event.update.update_id, exc_info=event.exception)
        with contextlib.suppress(Exception):
            if query := event.update.callback_query:
                with contextlib.suppress(TelegramBadRequest):
                    await query.answer(ERROR_TEXT, show_alert=True)
            elif message := event.update.message:
                await message.answer(ERROR_TEXT)
        return True

    router.include_routers(admin.router, user.router, user.fallback_router)
    return router

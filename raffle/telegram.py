import asyncio
import contextlib
import html
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, TelegramObject

from raffle.config import get_settings

log = logging.getLogger(__name__)

CAPTION_LIMIT = 1024


class IsAdmin(Filter):
    async def __call__(self, event: TelegramObject) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and user.id in get_settings().admin_ids


def esc(text: object) -> str:
    return html.escape(str(text), quote=False)


async def send(
    bot: Bot, chat_id: int, text: str, photo: str | None = None, markup: InlineKeyboardMarkup | None = None
) -> Message:
    """Send text, or a photo with the text as caption (or right after it, if the text is too long)."""
    if not photo:
        return await bot.send_message(chat_id, text, reply_markup=markup)
    if len(text) <= CAPTION_LIMIT:
        return await bot.send_photo(chat_id, photo, caption=text, reply_markup=markup)
    await bot.send_photo(chat_id, photo)
    return await bot.send_message(chat_id, text, reply_markup=markup)


async def show(event: Message | CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    """Edit the message under a pressed button, or send a new one."""
    if isinstance(event, CallbackQuery):
        with contextlib.suppress(TelegramBadRequest):
            await event.answer()
        message = event.message
        if isinstance(message, Message) and message.text is not None:
            try:
                await message.edit_text(text, reply_markup=markup)
                return
            except TelegramBadRequest as error:
                if "message is not modified" in str(error):
                    return
        await event.bot.send_message(event.from_user.id, text, reply_markup=markup)
        return
    await event.answer(text, reply_markup=markup)


async def deliver(coro_factory, user_id: int) -> bool:
    """Run one send to a user; wait out flood limits, skip users who blocked the bot."""
    for _attempt in range(3):
        try:
            await coro_factory()
            return True
        except TelegramRetryAfter as error:
            await asyncio.sleep(error.retry_after)
        except (TelegramForbiddenError, TelegramBadRequest) as error:
            log.info("could not message %s: %s", user_id, error)
            return False
    return False

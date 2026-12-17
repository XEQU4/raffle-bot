"""Raffle bot: python -m raffle"""
import asyncio
import logging
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import BaseStorage
from aiogram.types import BotCommand, BotCommandScopeChat

from raffle.config import get_settings
from raffle.db import Database
from raffle.handlers import RememberUser, build_router

log = logging.getLogger("raffle")


def build_dispatcher(db: Database, storage: BaseStorage | None = None) -> Dispatcher:
    dp = Dispatcher(storage=storage, db=db) if storage else Dispatcher(db=db)
    dp.update.outer_middleware(RememberUser())
    dp.include_router(build_router())
    return dp


async def main() -> None:
    settings = get_settings()
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set. Copy .env.example to .env and fill it in.")
    if not settings.payment_token:
        log.warning("PAYMENT_TOKEN is not set: users will not be able to pay for tickets")

    Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
    db = await Database.open(settings.database_path)
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(db)

    await bot.set_my_commands([BotCommand(command="start", description="Главное меню")])
    for admin_id in settings.admin_ids:
        try:
            await bot.set_my_commands(
                [BotCommand(command="start", description="Главное меню"),
                 BotCommand(command="admin", description="Админ-панель")],
                scope=BotCommandScopeChat(chat_id=admin_id),
            )
        except Exception:
            log.warning("could not set commands for admin %s: they have not started the bot yet", admin_id)

    try:
        log.info("raffle bot started")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("raffle bot stopped")

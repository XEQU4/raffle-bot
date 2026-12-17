"""Picking the winners once every ticket is sold."""
import asyncio
import logging
import secrets
from collections import defaultdict

from aiogram import Bot

from raffle import keyboards as kb
from raffle.config import get_settings
from raffle.db import Database, Raffle
from raffle.telegram import deliver, esc, send
from raffle.texts import get_text

log = logging.getLogger(__name__)

_random = secrets.SystemRandom()


def pick_winners(tickets: int, winners: int) -> list[int]:
    return sorted(_random.sample(range(1, tickets + 1), min(winners, tickets)))


async def draw_if_sold_out(bot: Bot, db: Database, raffle: Raffle) -> list[int] | None:
    """Finish the raffle when the last ticket is sold. Returns the winning numbers, or None."""
    if await db.sold_count(raffle.id) < raffle.tickets:
        return None
    winners = pick_winners(raffle.tickets, raffle.winners)
    if not await db.finish_raffle(raffle.id, winners):
        return None  # someone else already drew it
    log.info("raffle %s finished, winning numbers %s", raffle.id, winners)
    await announce(bot, db, raffle, winners)
    return winners


async def announce(bot: Bot, db: Database, raffle: Raffle, winners: list[int]) -> None:
    by_user: dict[int, list[int]] = defaultdict(list)
    for ticket in await db.tickets(raffle.id):
        by_user[ticket.user_id].append(ticket.number)

    report = [f"🏁 <b>Розыгрыш №{raffle.id} завершён</b>\nВыигрышные номерки: {', '.join(map(str, winners))}\n"]
    for user_id, numbers in by_user.items():
        won = [n for n in numbers if n in winners]
        for number in won:
            text, photo = await get_text(db, "win", number=number)
            await deliver(lambda t=text, p=photo, n=number, u=user_id: send(  # noqa: B023
                bot, u, t, p, kb.send_address(raffle.id, n)), user_id)
        if not won:
            text, photo = await get_text(db, "lose", numbers=", ".join(map(str, numbers)))
            await deliver(lambda t=text, p=photo, u=user_id: send(bot, u, t, p), user_id)  # noqa: B023
        await asyncio.sleep(0.05)

        if won:
            user = await db.get_user(user_id)
            report.append(_describe_winner(user_id, user, won, numbers))

    report.append("Адреса доставки придут сюда, когда победители их отправят.")
    for admin_id in get_settings().admin_ids:
        await deliver(lambda a=admin_id: send(bot, a, "\n".join(report), raffle.photo), admin_id)  # noqa: B023


def _describe_winner(user_id: int, user, won: list[int], numbers: list[int]) -> str:
    name = esc(user.full_name) if user else "—"
    username = f" @{esc(user.username)}" if user and user.username else ""
    phone = f"\nТелефон: <code>{esc(user.phone)}</code>" if user and user.phone else ""
    return (
        f"🎉 Номерок <b>{', '.join(map(str, won))}</b> — {name}{username}, ID <code>{user_id}</code>"
        f"{phone}\nВсе номерки участника: {', '.join(map(str, numbers))}\n"
    )

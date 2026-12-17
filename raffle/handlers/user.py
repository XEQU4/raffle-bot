import contextlib
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from raffle import keyboards as kb
from raffle.callbacks import AddressCb, MenuCb, PageCb, ReleaseCb, TicketCb
from raffle.config import get_settings
from raffle.db import Database
from raffle.draw import draw_if_sold_out
from raffle.states import AddressForm
from raffle.telegram import deliver, esc, send
from raffle.texts import get_text

log = logging.getLogger(__name__)
router = Router()


async def send_menu(bot: Bot, db: Database, user_id: int) -> None:
    text, photo = await get_text(db, "start")
    user = await db.get_user(user_id)
    markup = kb.main_menu(user.notify if user else True, user_id in get_settings().admin_ids)
    await send(bot, user_id, text, photo, markup)


@router.message(CommandStart())
@router.message(Command("menu", "cancel"))
async def cmd_start(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    await send_menu(message.bot, db, message.from_user.id)


@router.callback_query(MenuCb.filter(F.action == "menu"))
async def menu(query: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    await query.answer()
    await send_menu(query.bot, db, query.from_user.id)


@router.callback_query(MenuCb.filter(F.action == "noop"))
async def noop(query: CallbackQuery) -> None:
    await query.answer()


@router.callback_query(MenuCb.filter(F.action.in_({"rules", "contacts"})))
async def info(query: CallbackQuery, callback_data: MenuCb, db: Database) -> None:
    await query.answer()
    text, photo = await get_text(db, callback_data.action)
    await send(query.bot, query.from_user.id, text, photo, kb.back_to_menu())


@router.callback_query(MenuCb.filter(F.action == "notify"))
async def toggle_notify(query: CallbackQuery, db: Database) -> None:
    user = await db.get_user(query.from_user.id)
    notify = not (user.notify if user else True)
    await db.set_notify(query.from_user.id, notify)
    await query.answer(
        "🔔 Уведомления о новых розыгрышах включены" if notify else "🔕 Уведомления выключены", show_alert=True
    )
    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(
            reply_markup=kb.main_menu(notify, query.from_user.id in get_settings().admin_ids)
        )


# --- the raffle and its tickets ---

@router.callback_query(MenuCb.filter(F.action == "raffle"))
async def open_raffle(query: CallbackQuery, db: Database) -> None:
    raffle = await db.active_raffle()
    if raffle is None:
        await query.answer()
        await send(
            query.bot, query.from_user.id,
            "Сейчас розыгрышей нет. Включите уведомления в меню — бот сообщит, когда начнётся новый.",
            markup=kb.back_to_menu(),
        )
        return
    await query.answer()
    tickets = await db.tickets(raffle.id)
    await query.bot.send_photo(
        query.from_user.id, raffle.photo, caption=raffle.text,
        reply_markup=kb.ticket_grid(raffle, tickets, query.from_user.id, 0, get_settings().currency),
    )


@router.callback_query(PageCb.filter())
async def turn_page(query: CallbackQuery, callback_data: PageCb, db: Database) -> None:
    raffle = await db.active_raffle()
    if raffle is None or raffle.id != callback_data.raffle_id:
        await query.answer("Этот розыгрыш уже завершён.", show_alert=True)
        return
    tickets = await db.tickets(raffle.id)
    markup = kb.ticket_grid(raffle, tickets, query.from_user.id, callback_data.page, get_settings().currency)
    with contextlib.suppress(TelegramBadRequest):  # "message is not modified"
        await query.message.edit_reply_markup(reply_markup=markup)
    await query.answer()


@router.callback_query(TicketCb.filter())
async def choose_ticket(query: CallbackQuery, callback_data: TicketCb, db: Database) -> None:
    settings = get_settings()
    user_id = query.from_user.id
    raffle = await db.active_raffle()
    number = callback_data.number
    if raffle is None or raffle.id != callback_data.raffle_id:
        await query.answer("Этот розыгрыш уже завершён.", show_alert=True)
        return
    if not 1 <= number <= raffle.tickets:
        await query.answer()
        return

    ticket = await db.get_ticket(raffle.id, number)
    if ticket and ticket.status == "sold":
        mine = ticket.user_id == user_id
        await query.answer("🟢 Это ваш номерок." if mine else f"Номерок {number} уже куплен.", show_alert=True)
        return
    if not await db.book(raffle.id, number, user_id):
        await query.answer(f"Номерок {number} сейчас покупает другой участник. Выберите другой.", show_alert=True)
        return
    await db.release_other_holds(raffle.id, user_id, keep=number)

    await query.answer(f"Номерок {number} закреплён за вами на 15 минут.")
    await query.bot.send_invoice(
        chat_id=user_id,
        title=f"Номерок {number}",
        description=f"Номерок {number} в розыгрыше №{raffle.id}. Он закреплён за вами на 15 минут — успейте оплатить.",
        payload=f"{raffle.id}:{number}",
        provider_token=settings.payment_token,
        currency=settings.currency,
        prices=[LabeledPrice(label=f"Номерок {number}", amount=raffle.price * 100)],
        need_phone_number=True,
        reply_markup=kb.invoice_buttons(raffle.id, number, raffle.price, settings.currency),
    )
    tickets = await db.tickets(raffle.id)
    page = (number - 1) // kb.PAGE_SIZE
    with contextlib.suppress(TelegramBadRequest):
        await query.message.edit_reply_markup(
            reply_markup=kb.ticket_grid(raffle, tickets, user_id, page, settings.currency)
        )


@router.callback_query(ReleaseCb.filter())
async def release_ticket(query: CallbackQuery, callback_data: ReleaseCb, db: Database) -> None:
    await db.release(callback_data.raffle_id, callback_data.number, query.from_user.id)
    await query.answer(f"Номерок {callback_data.number} снова свободен.")
    with contextlib.suppress(TelegramBadRequest):
        await query.message.delete()


def _parse_payload(payload: str) -> tuple[int, int] | None:
    try:
        raffle_id, number = map(int, payload.split(":"))
    except ValueError:
        return None
    return raffle_id, number


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery, db: Database) -> None:
    """Telegram asks right before charging the card: is this ticket still the user's?"""
    parsed = _parse_payload(query.invoice_payload)
    raffle = await db.active_raffle()
    ok = (
        parsed is not None
        and raffle is not None
        and raffle.id == parsed[0]
        and query.total_amount == raffle.price * 100
        and await db.holds_booking(parsed[0], parsed[1], query.from_user.id)
    )
    if ok:
        await query.answer(ok=True)
    else:
        await query.answer(
            ok=False,
            error_message="Время на оплату истекло или номерок уже недоступен. Выберите номерок заново: /start",
        )


@router.message(F.successful_payment)
async def paid(message: Message, db: Database) -> None:
    payment = message.successful_payment
    user_id = message.from_user.id
    parsed = _parse_payload(payment.invoice_payload)
    if payment.order_info and payment.order_info.phone_number:
        await db.set_phone(user_id, payment.order_info.phone_number)

    if parsed is None or not await db.sell(parsed[0], parsed[1], user_id, payment.telegram_payment_charge_id):
        # Should not happen thanks to the pre-checkout check, but money was taken: a human has to refund it
        log.error("payment %s for %s could not be applied", payment.telegram_payment_charge_id, payment.invoice_payload)
        await message.answer(
            "⚠️ Оплата прошла, но номерок оказался занят. Организаторы вернут деньги — мы им уже сообщили."
        )
        for admin_id in get_settings().admin_ids:
            await deliver(lambda a=admin_id: message.bot.send_message(  # noqa: B023
                a,
                f"⚠️ <b>Нужен возврат</b>: пользователь <code>{user_id}</code> оплатил номерок "
                f"({esc(payment.invoice_payload)}), но он уже занят.\n"
                f"Платёж: <code>{esc(payment.provider_payment_charge_id)}</code>",
            ), admin_id)
        return

    raffle_id, number = parsed
    log.info("user %s bought ticket %s in raffle %s", user_id, number, raffle_id)
    await message.answer(
        f"🎉 Номерок <b>{number}</b> ваш! Когда все номерки будут проданы, бот выберет победителей и пришлёт итоги.",
        reply_markup=kb.back_to_menu(),
    )
    raffle = await db.get_raffle(raffle_id)
    if raffle is not None and raffle.status == "active":
        await draw_if_sold_out(message.bot, db, raffle)


# --- the winner's delivery address ---

@router.callback_query(AddressCb.filter())
async def ask_address(query: CallbackQuery, callback_data: AddressCb, state: FSMContext, db: Database) -> None:
    ticket = await db.get_ticket(callback_data.raffle_id, callback_data.number)
    if ticket is None or ticket.user_id != query.from_user.id or not ticket.is_winner:
        await query.answer("Этот номерок не выигрывал.", show_alert=True)
        return
    await query.answer()
    await state.set_state(AddressForm.address)
    await state.update_data(raffle_id=ticket.raffle_id, number=ticket.number)
    text, photo = await get_text(db, "ask_address")
    if ticket.address:
        text += f"\n\nСейчас указан адрес: <i>{esc(ticket.address)}</i>. Новый адрес заменит его."
    await send(query.bot, query.from_user.id, text, photo, kb.back_to_menu())


@router.message(AddressForm.address, F.text)
async def save_address(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    address = message.text.strip()[:1000]
    if not await db.set_address(data["raffle_id"], data["number"], message.from_user.id, address):
        await state.clear()
        await message.answer("Этот номерок не выигрывал.", reply_markup=kb.back_to_menu())
        return
    await state.clear()

    user = await db.get_user(message.from_user.id)
    username = f" @{esc(message.from_user.username)}" if message.from_user.username else ""
    phone = f"\nТелефон: <code>{esc(user.phone)}</code>" if user and user.phone else ""
    report = (
        f"📬 <b>Адрес доставки приза</b>\n\n"
        f"Розыгрыш №{data['raffle_id']}, номерок <b>{data['number']}</b>\n"
        f"Победитель: {esc(message.from_user.full_name)}{username}, ID <code>{message.from_user.id}</code>{phone}\n\n"
        f"Адрес: <code>{esc(address)}</code>"
    )
    for admin_id in get_settings().admin_ids:
        await deliver(lambda a=admin_id: message.bot.send_message(a, report), admin_id)  # noqa: B023

    text, photo = await get_text(db, "address_received")
    await send(message.bot, message.from_user.id, text, photo, kb.back_to_menu())


@router.message(AddressForm.address)
async def address_not_text(message: Message) -> None:
    await message.answer("Напишите адрес текстом, одним сообщением.")


fallback_router = Router()


@fallback_router.message(StateFilter(None))
async def unknown(message: Message) -> None:
    await message.answer("Откройте меню: /start")


@fallback_router.callback_query()
async def stale(query: CallbackQuery) -> None:
    await query.answer("Эта кнопка устарела. Откройте меню: /start", show_alert=True)



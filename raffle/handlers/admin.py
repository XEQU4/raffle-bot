"""Admin panel. Every handler here is for ADMIN_IDS only."""
import asyncio
import logging
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from raffle import keyboards as kb
from raffle.callbacks import AdminCb, TextCb
from raffle.config import get_settings
from raffle.db import Database
from raffle.states import Broadcast, CreateRaffle, DirectMessage, EditText
from raffle.telegram import CAPTION_LIMIT, IsAdmin, deliver, esc, send, show
from raffle.texts import EDITABLE, get_text

log = logging.getLogger(__name__)
router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())

MAX_TICKETS = 1000
PANEL = "⚙️ <b>Админ-панель</b>"

# keeps running broadcasts referenced until they finish
_tasks: set[asyncio.Task] = set()


def _number(text: str | None, low: int, high: int) -> int | None:
    text = (text or "").strip().replace(" ", "")
    if not text.isdigit():
        return None
    value = int(text)
    return value if low <= value <= high else None


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(PANEL, reply_markup=kb.admin_panel())


@router.callback_query(AdminCb.filter(F.action == "panel"))
async def panel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await show(query, PANEL, kb.admin_panel())


# --- statistics ---

@router.callback_query(AdminCb.filter(F.action == "stats"))
async def stats(query: CallbackQuery, db: Database) -> None:
    text = f"🗃 <b>Статистика</b>\n\nПользователей: <b>{await db.count_users()}</b>\n"
    raffle = await db.active_raffle()
    if raffle is None:
        text += "\nАктивного розыгрыша нет."
    else:
        tickets = await db.tickets(raffle.id)
        sold = [t.number for t in tickets if t.status == "sold"]
        created = datetime.fromtimestamp(raffle.created_at).strftime("%d.%m.%Y %H:%M")
        text += (
            f"\n<b>Розыгрыш №{raffle.id}</b> от {created}\n"
            f"Продано номерков: <b>{len(sold)} из {raffle.tickets}</b>\n"
            f"Победителей будет: {raffle.winners}\n"
            f"Цена номерка: {raffle.price} {get_settings().currency}\n"
            f"Собрано: <b>{len(sold) * raffle.price} {get_settings().currency}</b>"
        )
    await show(query, text, kb.back_to_admin())


@router.callback_query(AdminCb.filter(F.action == "owners"))
async def owners(query: CallbackQuery, db: Database) -> None:
    raffle = await db.active_raffle()
    if raffle is None:
        await query.answer("Активного розыгрыша нет.", show_alert=True)
        return
    lines = ["Номерок | Telegram ID | Имя | Username | Телефон"]
    for ticket in await db.tickets(raffle.id):
        if ticket.status != "sold":
            continue
        user = await db.get_user(ticket.user_id)
        lines.append(
            f"{ticket.number} | {ticket.user_id} | {user.full_name if user else '-'} | "
            f"{(user.username if user else None) or '-'} | {(user.phone if user else None) or '-'}"
        )
    await query.answer()
    await query.message.answer_document(
        BufferedInputFile("\n".join(lines).encode(), filename=f"raffle-{raffle.id}-tickets.txt"),
        caption=f"📋 Проданные номерки розыгрыша №{raffle.id}",
        reply_markup=kb.back_to_admin(),
    )


# --- creating a raffle ---

@router.callback_query(AdminCb.filter(F.action == "create"))
async def create_start(query: CallbackQuery, state: FSMContext, db: Database) -> None:
    if await db.active_raffle():
        await query.answer("Уже идёт розыгрыш. Новый можно создать, когда он закончится.", show_alert=True)
        return
    await state.set_state(CreateRaffle.photo)
    await show(
        query,
        "🎉 <b>Новый розыгрыш</b>\n\nПришлите фото приза с подписью — описанием и условиями. "
        f"Форматирование сохранится. Подпись — до {CAPTION_LIMIT} символов.",
        kb.back_to_admin(),
    )


@router.message(CreateRaffle.photo)
async def create_photo(message: Message, state: FSMContext) -> None:
    if not message.photo or not message.caption:
        await message.answer("Нужно фото с подписью — описанием приза.", reply_markup=kb.back_to_admin())
        return
    await state.update_data(photo=message.photo[-1].file_id, text=message.html_text)
    await state.set_state(CreateRaffle.tickets)
    await message.answer(f"Сколько номерков в розыгрыше? Число от 1 до {MAX_TICKETS}.", reply_markup=kb.back_to_admin())


@router.message(CreateRaffle.tickets)
async def create_tickets(message: Message, state: FSMContext) -> None:
    tickets = _number(message.text, 1, MAX_TICKETS)
    if tickets is None:
        await message.answer(f"Нужно число от 1 до {MAX_TICKETS}.", reply_markup=kb.back_to_admin())
        return
    await state.update_data(tickets=tickets)
    await state.set_state(CreateRaffle.winners)
    await message.answer(f"Сколько номерков выиграют? От 1 до {tickets}.", reply_markup=kb.back_to_admin())


@router.message(CreateRaffle.winners)
async def create_winners(message: Message, state: FSMContext) -> None:
    tickets = (await state.get_data())["tickets"]
    winners = _number(message.text, 1, tickets)
    if winners is None:
        await message.answer(f"Нужно число от 1 до {tickets}.", reply_markup=kb.back_to_admin())
        return
    await state.update_data(winners=winners)
    await state.set_state(CreateRaffle.price)
    await message.answer(
        f"Цена одного номерка в {get_settings().currency}, целым числом:", reply_markup=kb.back_to_admin()
    )


@router.message(CreateRaffle.price)
async def create_price(message: Message, state: FSMContext) -> None:
    price = _number(message.text, 1, 1_000_000)
    if price is None:
        await message.answer("Нужно целое число больше нуля.", reply_markup=kb.back_to_admin())
        return
    await state.update_data(price=price)
    await state.set_state(CreateRaffle.confirm)
    data = await state.get_data()
    await message.answer_photo(data["photo"], caption=data["text"])
    await message.answer(
        f"☝️ Так участники увидят розыгрыш.\n\n"
        f"Номерков: <b>{data['tickets']}</b>\nПобедителей: <b>{data['winners']}</b>\n"
        f"Цена номерка: <b>{price} {get_settings().currency}</b>\n\n"
        "Запустить? Пользователи с включёнными уведомлениями получат сообщение о новом розыгрыше.",
        reply_markup=kb.confirm("create_ok"),
    )


@router.callback_query(CreateRaffle.confirm, AdminCb.filter(F.action == "create_ok"))
async def create_confirm(query: CallbackQuery, state: FSMContext, db: Database, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    raffle = await db.create_raffle(data["text"], data["photo"], data["tickets"], data["winners"], data["price"])
    if raffle is None:
        await show(query, "Уже идёт другой розыгрыш.", kb.back_to_admin())
        return
    log.info("admin %s started raffle %s", query.from_user.id, raffle.id)
    recipients = await db.user_ids(only_notified=True)
    await show(query, f"🎉 Розыгрыш №{raffle.id} запущен. Рассылаю объявление {len(recipients)} пользователям.",
               kb.back_to_admin())
    text, photo = await get_text(db, "new_raffle")
    _run(_send_all(bot, recipients, lambda uid: send(bot, uid, text, photo), query.from_user.id, "Объявление"))


# --- editable texts ---

@router.callback_query(AdminCb.filter(F.action == "texts"))
async def texts(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await show(query, "📝 Какой текст изменить?", kb.editable_texts())


@router.callback_query(TextCb.filter(F.name.in_(EDITABLE)))
async def text_action(query: CallbackQuery, callback_data: TextCb, state: FSMContext, db: Database) -> None:
    name = callback_data.name
    if callback_data.action == "reset":
        await db.reset_text(name)
        await state.clear()
        await query.answer("Вернул стандартный текст.", show_alert=True)
        await show(query, "📝 Какой текст изменить?", kb.editable_texts())
        return

    item = EDITABLE[name]
    await query.answer()
    text, photo = await get_text(db, name)
    await query.message.answer("Сейчас этот текст выглядит так:")
    await send(query.bot, query.from_user.id, text, photo)
    await state.set_state(EditText.message)
    await state.update_data(name=name)
    await query.message.answer(
        f"📝 <b>{item.title}</b> — показывается {esc(item.when)}.\n\n"
        "Пришлите новый текст. Можно с одним фото, тогда текст — подпись к нему.",
        reply_markup=kb.edit_text(name),
    )


@router.message(EditText.message)
async def text_save(message: Message, state: FSMContext, db: Database) -> None:
    text = message.html_text if (message.text or message.caption) else ""
    if not text:
        await message.answer("Нужен текст (или фото с подписью).")
        return
    name = (await state.get_data())["name"]
    photo = message.photo[-1].file_id if message.photo else None
    await db.set_text(name, text, photo)
    await state.clear()
    await message.answer(f"✅ Текст «{EDITABLE[name].title}» сохранён.", reply_markup=kb.editable_texts())


# --- broadcast ---

@router.callback_query(AdminCb.filter(F.action == "broadcast"))
async def broadcast_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Broadcast.message)
    await show(
        query,
        "✉️ Пришлите сообщение для рассылки — текст, фото, видео или файл. "
        "Его получат пользователи с включёнными уведомлениями.",
        kb.back_to_admin(),
    )


@router.message(Broadcast.message)
async def broadcast_preview(message: Message, state: FSMContext, db: Database) -> None:
    await state.update_data(chat_id=message.chat.id, message_id=message.message_id)
    await state.set_state(Broadcast.confirm)
    await message.copy_to(message.chat.id)
    count = len(await db.user_ids(only_notified=True))
    await message.answer(f"☝️ Так выглядит рассылка. Отправить {count} пользователям?",
                         reply_markup=kb.confirm("broadcast_ok"))


@router.callback_query(Broadcast.confirm, AdminCb.filter(F.action == "broadcast_ok"))
async def broadcast_send(query: CallbackQuery, state: FSMContext, db: Database, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    recipients = await db.user_ids(only_notified=True)
    await show(query, f"⏳ Рассылка запущена: {len(recipients)} получателей.", kb.back_to_admin())
    _run(_send_all(
        bot, recipients, lambda uid: bot.copy_message(uid, data["chat_id"], data["message_id"]),
        query.from_user.id, "Рассылка",
    ))


# --- message to one user ---

@router.callback_query(AdminCb.filter(F.action == "direct"))
async def direct_start(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(DirectMessage.user)
    await show(query, "🏷 Пришлите Telegram ID пользователя.", kb.back_to_admin())


@router.message(DirectMessage.user)
async def direct_user(message: Message, state: FSMContext, db: Database) -> None:
    user_id = _number(message.text, 1, 10**15)
    user = await db.get_user(user_id) if user_id else None
    if user is None:
        await message.answer("Такого пользователя нет в базе бота. Проверьте ID.", reply_markup=kb.back_to_admin())
        return
    await state.update_data(user_id=user.id)
    await state.set_state(DirectMessage.message)
    username = f" @{esc(user.username)}" if user.username else ""
    await message.answer(f"Пользователь: {esc(user.full_name)}{username}.\nПришлите сообщение для него.",
                         reply_markup=kb.back_to_admin())


@router.message(DirectMessage.message)
async def direct_preview(message: Message, state: FSMContext) -> None:
    await state.update_data(chat_id=message.chat.id, message_id=message.message_id)
    await state.set_state(DirectMessage.confirm)
    await message.answer("Отправить это сообщение?", reply_markup=kb.confirm("direct_ok"))


@router.callback_query(DirectMessage.confirm, AdminCb.filter(F.action == "direct_ok"))
async def direct_send(query: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()
    sent = await deliver(lambda: bot.copy_message(data["user_id"], data["chat_id"], data["message_id"]),
                         data["user_id"])
    await show(query, "✅ Отправлено." if sent else "⚠️ Не удалось: пользователь заблокировал бота.",
               kb.back_to_admin())


# --- sending to many users ---

def _run(coro) -> None:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _send_all(bot: Bot, user_ids: list[int], send_one, admin_id: int, what: str) -> int:
    sent = 0
    for user_id in user_ids:
        if await deliver(lambda u=user_id: send_one(u), user_id):  # noqa: B023
            sent += 1
        await asyncio.sleep(0.05)  # Telegram allows about 30 messages a second
    log.info("%s: delivered %s of %s", what, sent, len(user_ids))
    await deliver(lambda: bot.send_message(admin_id, f"✅ {what}: доставлено {sent} из {len(user_ids)}."), admin_id)
    return sent

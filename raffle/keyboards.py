import time

from aiogram.types import InlineKeyboardButton as Button
from aiogram.types import InlineKeyboardMarkup

from raffle.callbacks import AddressCb, AdminCb, MenuCb, PageCb, ReleaseCb, TextCb, TicketCb
from raffle.db import Raffle, Ticket
from raffle.texts import EDITABLE

COLUMNS = 5
PAGE_SIZE = 25


def _markup(rows: list[list[Button]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _menu(text: str, action: str) -> Button:
    return Button(text=text, callback_data=MenuCb(action=action).pack())


def main_menu(notify: bool, is_admin: bool) -> InlineKeyboardMarkup:
    rows = [
        [_menu("🎉 Текущий розыгрыш", "raffle")],
        [_menu("📑 Правила", "rules"), _menu("📞 Контакты", "contacts")],
        [_menu("🔕 Выключить уведомления" if notify else "🔔 Включить уведомления", "notify")],
    ]
    if is_admin:
        rows.append([Button(text="⚙️ Админ-панель", callback_data=AdminCb(action="panel").pack())])
    return _markup(rows)


def back_to_menu() -> InlineKeyboardMarkup:
    return _markup([[_menu("🏠 В меню", "menu")]])


def pages(raffle: Raffle) -> int:
    return (raffle.tickets + PAGE_SIZE - 1) // PAGE_SIZE


def ticket_label(number: int, ticket: Ticket | None, user_id: int, now: int) -> str:
    if ticket is None:
        return str(number)
    if ticket.user_id == user_id:
        return f"{number} 🟢" if ticket.status == "sold" else f"{number} 🟡"
    if ticket.status == "sold":
        return f"{number} 🔴"
    if ticket.booked_until and ticket.booked_until >= now:
        return f"{number} 🟡"
    return str(number)


def ticket_grid(
    raffle: Raffle, tickets: list[Ticket], user_id: int, page: int, currency: str, now: int | None = None
) -> InlineKeyboardMarkup:
    now = now or int(time.time())
    by_number = {t.number: t for t in tickets}
    page = max(0, min(page, pages(raffle) - 1))
    first = page * PAGE_SIZE + 1
    last = min(first + PAGE_SIZE - 1, raffle.tickets)

    rows: list[list[Button]] = []
    row: list[Button] = []
    for number in range(first, last + 1):
        row.append(Button(
            text=ticket_label(number, by_number.get(number), user_id, now),
            callback_data=TicketCb(raffle_id=raffle.id, number=number).pack(),
        ))
        if len(row) == COLUMNS:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    if pages(raffle) > 1:
        rows.append([
            Button(text="«", callback_data=PageCb(raffle_id=raffle.id, page=max(page - 1, 0)).pack()),
            _menu(f"{page + 1} / {pages(raffle)}", "noop"),
            Button(text="»", callback_data=PageCb(raffle_id=raffle.id, page=min(page + 1, pages(raffle) - 1)).pack()),
        ])
    rows.append([_menu(f"Цена номерка: {raffle.price} {currency}", "noop")])
    rows.append([
        Button(text="🔄 Обновить", callback_data=PageCb(raffle_id=raffle.id, page=page).pack()),
        _menu("🏠 В меню", "menu"),
    ])
    return _markup(rows)


def invoice_buttons(raffle_id: int, number: int, price: int, currency: str) -> InlineKeyboardMarkup:
    return _markup([
        [Button(text=f"💳 Оплатить {price} {currency}", pay=True)],
        [Button(text="✖️ Отказаться от номерка", callback_data=ReleaseCb(raffle_id=raffle_id, number=number).pack())],
    ])


def send_address(raffle_id: int, number: int) -> InlineKeyboardMarkup:
    return _markup([[
        Button(text="📬 Отправить адрес", callback_data=AddressCb(raffle_id=raffle_id, number=number).pack())
    ]])


# --- admin ---

def _admin(text: str, action: str) -> Button:
    return Button(text=text, callback_data=AdminCb(action=action).pack())


def admin_panel() -> InlineKeyboardMarkup:
    return _markup([
        [_admin("🎉 Создать розыгрыш", "create")],
        [_admin("🗃 Статистика", "stats"), _admin("📋 Владельцы номерков", "owners")],
        [_admin("📝 Тексты бота", "texts")],
        [_admin("✉️ Рассылка", "broadcast"), _admin("🏷 Написать пользователю", "direct")],
        [_menu("🏠 В меню", "menu")],
    ])


def back_to_admin() -> InlineKeyboardMarkup:
    return _markup([[_admin("⬅️ В админ-панель", "panel")]])


def confirm(action: str) -> InlineKeyboardMarkup:
    return _markup([[_admin("✅ Подтвердить", action), _admin("✖️ Отменить", "panel")]])


def editable_texts() -> InlineKeyboardMarkup:
    rows = [
        [Button(text=item.title, callback_data=TextCb(action="edit", name=name).pack())]
        for name, item in EDITABLE.items()
    ]
    rows.append([_admin("⬅️ В админ-панель", "panel")])
    return _markup(rows)


def edit_text(name: str) -> InlineKeyboardMarkup:
    return _markup([
        [Button(text="↩️ Вернуть стандартный текст", callback_data=TextCb(action="reset", name=name).pack())],
        [_admin("⬅️ К текстам", "texts")],
    ])

"""Messages admins can change from the bot. Each one is HTML text with an optional photo."""
from dataclasses import dataclass

from raffle.db import Database


@dataclass(frozen=True)
class Editable:
    title: str  # button label in the admin panel
    when: str  # when users see it
    default: str


EDITABLE = {
    "start": Editable(
        "Приветствие",
        "в главном меню (/start)",
        "👋 <b>Добро пожаловать!</b>\n\n"
        "Здесь проходят розыгрыши призов. Купите один или несколько номерков, и когда все номерки будут "
        "проданы, бот случайно выберет победителей.",
    ),
    "rules": Editable(
        "Правила",
        "по кнопке «Правила»",
        "📑 <b>Правила розыгрыша</b>\n\n"
        "• В каждом розыгрыше своё количество номерков и победителей.\n"
        "• Номерок можно купить, пока он свободен. Выбранный номерок держится за вами 15 минут — "
        "за это время его нужно оплатить.\n"
        "• Когда проданы все номерки, бот случайно выбирает выигрышные и сообщает итоги каждому участнику.\n"
        "• Победитель отправляет адрес доставки приза прямо в боте.\n\n"
        "Обозначения: 🟢 ваш номерок, 🔴 продан, 🟡 его сейчас покупают, без значка — свободен.",
    ),
    "contacts": Editable(
        "Контакты",
        "по кнопке «Контакты»",
        "📞 Организаторы пока не добавили свои контакты.",
    ),
    "new_raffle": Editable(
        "Новый розыгрыш",
        "всем, у кого включены уведомления, когда начинается розыгрыш",
        "🎉 <b>Начался новый розыгрыш!</b>\nУспейте выбрать номерки: /start",
    ),
    "win": Editable(
        "Победа",
        "победителю. {number} заменяется на номерок",
        "🎉 <b>Ваш номерок {number} выиграл!</b>\n\n"
        "Чтобы получить приз, отправьте адрес доставки — нажмите кнопку ниже.",
    ),
    "lose": Editable(
        "Проигрыш",
        "участникам без выигрыша. {numbers} заменяется на их номерки",
        "Розыгрыш завершён. В этот раз ваши номерки ({numbers}) не выиграли. Удачи в следующем! 🍀",
    ),
    "ask_address": Editable(
        "Запрос адреса",
        "победителю, когда он нажимает «Отправить адрес»",
        "📬 Напишите адрес доставки приза одним сообщением: город, улица, дом, квартира, индекс и имя получателя.",
    ),
    "address_received": Editable(
        "Адрес принят",
        "победителю после отправки адреса",
        "📬 Адрес передан организаторам. Скоро с вами свяжутся.",
    ),
}


async def get_text(db: Database, name: str, **values: object) -> tuple[str, str | None]:
    """(text, photo file_id or None), with {placeholders} filled in."""
    stored = await db.get_text(name)
    text, photo = stored if stored else (EDITABLE[name].default, None)
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text, photo

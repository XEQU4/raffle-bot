"""A fake Telegram: records Bot API calls and feeds updates through a dispatcher."""
from datetime import datetime, timezone
from itertools import count

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerPreCheckoutQuery,
    CopyMessage,
    EditMessageText,
    GetMe,
    SendDocument,
    SendInvoice,
    SendMessage,
    SendPhoto,
)
from aiogram.types import (
    CallbackQuery,
    Chat,
    Message,
    MessageId,
    OrderInfo,
    PhotoSize,
    PreCheckoutQuery,
    SuccessfulPayment,
    Update,
    User,
)

BOT_USER = User(id=42, is_bot=True, first_name="Raffle", username="raffle_test_bot")


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.requests: list = []
        self._ids = count(1000)

    async def make_request(self, bot, method, timeout=None):
        self.requests.append(method)
        if isinstance(method, GetMe):
            return BOT_USER
        if isinstance(method, (SendMessage, EditMessageText, SendPhoto, SendDocument, SendInvoice)):
            return Message(
                message_id=next(self._ids),
                date=datetime.now(timezone.utc),
                chat=Chat(id=int(method.chat_id or 0), type="private"),
                from_user=BOT_USER,
                text=getattr(method, "text", None),
            )
        if isinstance(method, CopyMessage):
            return MessageId(message_id=next(self._ids))
        return True

    async def stream_content(self, *args, **kwargs):
        raise NotImplementedError

    async def close(self):
        pass

    def of(self, method_type) -> list:
        return [r for r in self.requests if isinstance(r, method_type)]

    def texts(self) -> list[str]:
        out = []
        for r in self.requests:
            if isinstance(r, (SendMessage, EditMessageText)):
                out.append(r.text)
            elif isinstance(r, SendPhoto) and r.caption:
                out.append(r.caption)
        return out

    def texts_to(self, chat_id: int) -> list[str]:
        return [
            getattr(r, "text", None) or getattr(r, "caption", None) or ""
            for r in self.requests
            if isinstance(r, (SendMessage, SendPhoto)) and r.chat_id == chat_id
        ]

    def alerts(self) -> list[str]:
        return [r.text for r in self.of(AnswerCallbackQuery) if r.text]


class Telegram:
    """One fake Telegram shared by several users of one bot."""

    def __init__(self, dp: Dispatcher):
        self.dp = dp
        self.session = FakeSession()
        self.bot = Bot("123456:TEST", session=self.session, default=DefaultBotProperties(parse_mode="HTML"))
        self._ids = count(1)

    def user(self, user_id: int, name: str = "Тест") -> "Chatter":
        return Chatter(self, User(id=user_id, is_bot=False, first_name=name, username=f"user{user_id}"))

    async def feed(self, **update) -> None:
        payload = Update(update_id=next(self._ids), **update)
        await self.dp.feed_raw_update(self.bot, payload.model_dump(mode="json", exclude_none=True))


class Chatter:
    def __init__(self, tg: Telegram, user: User):
        self.tg = tg
        self.user = user
        self.chat = Chat(id=user.id, type="private")

    def _message(self, **fields) -> Message:
        return Message(message_id=next(self.tg._ids), date=datetime.now(timezone.utc), chat=self.chat,
                       from_user=self.user, **fields)

    async def send(self, text: str) -> None:
        await self.tg.feed(message=self._message(text=text))

    async def send_photo(self, caption: str) -> None:
        photo = [PhotoSize(file_id="photo-1", file_unique_id="u1", width=100, height=100)]
        await self.tg.feed(message=self._message(photo=photo, caption=caption))

    async def press(self, data: str) -> None:
        shown = Message(message_id=next(self.tg._ids), date=datetime.now(timezone.utc), chat=self.chat,
                        from_user=BOT_USER, text="…")
        query = CallbackQuery(id=str(next(self.tg._ids)), from_user=self.user, chat_instance="1", message=shown,
                              data=data)
        await self.tg.feed(callback_query=query)

    async def pay(self, payload: str, amount: int, currency: str = "RUB") -> bool:
        """Go through checkout like Telegram does; returns whether the payment went through."""
        query = PreCheckoutQuery(id=str(next(self.tg._ids)), from_user=self.user, currency=currency,
                                 total_amount=amount, invoice_payload=payload)
        await self.tg.feed(pre_checkout_query=query)
        answer = self.tg.session.of(AnswerPreCheckoutQuery)[-1]
        if not answer.ok:
            return False
        payment = SuccessfulPayment(
            currency=currency, total_amount=amount, invoice_payload=payload,
            telegram_payment_charge_id=f"tg-{payload}-{self.user.id}", provider_payment_charge_id="provider-1",
            order_info=OrderInfo(phone_number="+70000000000"),
        )
        await self.tg.feed(message=self._message(successful_payment=payment))
        return True

    def texts(self) -> list[str]:
        return self.tg.session.texts_to(self.user.id)

    def alert(self) -> str:
        return self.tg.session.alerts()[-1]

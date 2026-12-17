"""Whole conversations through the real dispatcher with a fake Telegram."""
import asyncio

from aiogram.methods import SendDocument, SendInvoice

from raffle.callbacks import AddressCb, AdminCb, MenuCb, ReleaseCb, TextCb, TicketCb

ADMIN = 1


async def start_raffle(tg, tickets=3, winners=1, price=100):
    admin = tg.user(ADMIN, "Админ")
    await admin.send("/admin")
    await admin.press(AdminCb(action="create").pack())
    await admin.send_photo("Велосипед <для> победителя")
    await admin.send(str(tickets))
    await admin.send(str(winners))
    await admin.send(str(price))
    await admin.press(AdminCb(action="create_ok").pack())
    return admin


async def test_admin_creates_raffle_and_subscribers_are_told(tg, db):
    fan = tg.user(10)
    await fan.send("/start")
    quiet = tg.user(11)
    await quiet.send("/start")
    await quiet.press(MenuCb(action="notify").pack())
    assert "выключены" in quiet.alert()

    await start_raffle(tg)
    raffle = await db.active_raffle()
    assert (raffle.tickets, raffle.winners, raffle.price) == (3, 1, 100)
    assert raffle.text == "Велосипед &lt;для&gt; победителя"  # admin text is kept as safe HTML

    await asyncio.sleep(0.2)  # the announcement goes out in the background
    assert any("Начался новый розыгрыш" in t for t in fan.texts())
    assert not any("Начался новый розыгрыш" in t for t in quiet.texts())


async def test_admin_input_is_validated(tg, db):
    admin = tg.user(ADMIN)
    await admin.press(AdminCb(action="create").pack())
    await admin.send("просто текст")
    assert "фото с подписью" in tg.session.texts()[-1]
    await admin.send_photo("Приз")
    await admin.send("0")
    assert "от 1 до" in tg.session.texts()[-1]
    await admin.send("5")
    await admin.send("6")  # more winners than tickets
    assert "от 1 до 5" in tg.session.texts()[-1]


async def test_strangers_cannot_open_the_admin_panel(tg, db):
    stranger = tg.user(50)
    await stranger.press(AdminCb(action="create").pack())
    assert "устарела" in stranger.alert()
    await stranger.press(AdminCb(action="owners").pack())
    assert not tg.session.of(SendDocument)


async def test_buy_every_ticket_then_draw(tg, db):
    await start_raffle(tg, tickets=3, winners=1, price=100)
    raffle = await db.active_raffle()
    alice, bob = tg.user(10, "Алиса"), tg.user(20, "Боб")

    await alice.press(MenuCb(action="raffle").pack())
    await alice.press(TicketCb(raffle_id=raffle.id, number=1).pack())
    invoice = tg.session.of(SendInvoice)[-1]
    assert invoice.payload == f"{raffle.id}:1" and invoice.prices[0].amount == 10000

    # Bob can't take Alice's held ticket
    await bob.press(TicketCb(raffle_id=raffle.id, number=1).pack())
    assert "покупает другой участник" in bob.alert()

    # Bob can't pay for a ticket he doesn't hold
    assert not await bob.pay(f"{raffle.id}:1", 10000)

    assert await alice.pay(f"{raffle.id}:1", 10000)
    assert any("Номерок <b>1</b> ваш" in t for t in alice.texts())
    assert (await db.get_user(10)).phone == "+70000000000"

    await alice.press(TicketCb(raffle_id=raffle.id, number=1).pack())
    assert "ваш номерок" in alice.alert()

    for user, number in ((bob, 2), (bob, 3)):
        await user.press(TicketCb(raffle_id=raffle.id, number=number).pack())
        assert await user.pay(f"{raffle.id}:{number}", 10000)

    finished = await db.get_raffle(raffle.id)
    assert finished.status == "finished"
    tickets = await db.tickets(raffle.id)
    winners = [t for t in tickets if t.is_winner]
    assert len(winners) == 1

    winner = alice if winners[0].user_id == 10 else bob
    loser = bob if winner is alice else alice
    assert any("выиграл" in t for t in winner.texts())
    assert any("не выиграли" in t for t in loser.texts())
    assert any("Розыгрыш №" in t and "завершён" in t for t in tg.session.texts_to(ADMIN))

    # the winner sends a delivery address, admins get it
    await winner.press(AddressCb(raffle_id=raffle.id, number=winners[0].number).pack())
    await winner.send("Москва, ул. Пушкина, д. 1")
    assert (await db.get_ticket(raffle.id, winners[0].number)).address == "Москва, ул. Пушкина, д. 1"
    assert any("Адрес доставки" in t and "Пушкина" in t for t in tg.session.texts_to(ADMIN))

    # the loser cannot pretend to be a winner
    await loser.press(AddressCb(raffle_id=raffle.id, number=winners[0].number).pack())
    assert "не выигрывал" in loser.alert()


async def test_release_and_one_hold_at_a_time(tg, db):
    await start_raffle(tg, tickets=5)
    raffle = await db.active_raffle()
    alice = tg.user(10)
    await alice.press(TicketCb(raffle_id=raffle.id, number=1).pack())
    await alice.press(TicketCb(raffle_id=raffle.id, number=2).pack())
    assert await db.get_ticket(raffle.id, 1) is None  # the first hold was dropped

    await alice.press(ReleaseCb(raffle_id=raffle.id, number=2).pack())
    assert await db.get_ticket(raffle.id, 2) is None
    assert not await alice.pay(f"{raffle.id}:2", 10000)


async def test_wrong_amount_is_refused(tg, db):
    await start_raffle(tg)
    raffle = await db.active_raffle()
    alice = tg.user(10)
    await alice.press(TicketCb(raffle_id=raffle.id, number=1).pack())
    assert not await alice.pay(f"{raffle.id}:1", 100)


async def test_edit_text(tg, db):
    admin = tg.user(ADMIN)
    await admin.press(TextCb(action="edit", name="contacts").pack())
    await admin.send("Пишите @organizer")
    user = tg.user(10)
    await user.press(MenuCb(action="contacts").pack())
    assert "Пишите @organizer" in user.texts()[-1]

    await admin.press(TextCb(action="reset", name="contacts").pack())
    await user.press(MenuCb(action="contacts").pack())
    assert "не добавили" in user.texts()[-1]


async def test_no_raffle_and_stale_buttons(tg, db):
    user = tg.user(10)
    await user.press(MenuCb(action="raffle").pack())
    assert "розыгрышей нет" in user.texts()[-1]
    await user.press(TicketCb(raffle_id=99, number=1).pack())
    assert "завершён" in user.alert()
    await user.send("привет")
    assert "/start" in user.texts()[-1]

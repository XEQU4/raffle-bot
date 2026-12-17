from raffle.db import BOOKING_SECONDS
from raffle.draw import pick_winners
from raffle.keyboards import ticket_grid
from raffle.texts import get_text

NOW = 1_800_000_000


async def make_raffle(db, tickets=10, winners=2, price=100):
    return await db.create_raffle("<b>Приз</b>", "photo", tickets, winners, price)


async def test_only_one_active_raffle(db):
    assert await make_raffle(db) is not None
    assert await make_raffle(db) is None


async def test_booking_is_exclusive_until_it_expires(db):
    raffle = await make_raffle(db)
    assert await db.book(raffle.id, 5, user_id=10, now=NOW)
    assert not await db.book(raffle.id, 5, user_id=20, now=NOW + 60)
    assert await db.book(raffle.id, 5, user_id=10, now=NOW + 60)  # own hold is extended
    assert await db.book(raffle.id, 5, user_id=20, now=NOW + 61 + BOOKING_SECONDS)  # expired → free
    assert not await db.holds_booking(raffle.id, 5, 10, now=NOW + 61 + BOOKING_SECONDS)


async def test_sold_ticket_cannot_be_booked_or_sold_again(db):
    raffle = await make_raffle(db)
    assert await db.book(raffle.id, 3, 10)
    assert await db.sell(raffle.id, 3, 10, "charge-1")
    assert not await db.book(raffle.id, 3, 20, now=NOW * 2)
    assert not await db.sell(raffle.id, 3, 20, "charge-2")
    assert (await db.get_ticket(raffle.id, 3)).user_id == 10
    assert await db.sold_count(raffle.id) == 1


async def test_someone_elses_live_hold_blocks_the_sale(db):
    raffle = await make_raffle(db)
    assert await db.book(raffle.id, 4, 10)
    assert not await db.sell(raffle.id, 4, 20, "charge")


async def test_one_unpaid_hold_per_user(db):
    raffle = await make_raffle(db)
    await db.book(raffle.id, 1, 10)
    await db.book(raffle.id, 2, 10)
    await db.release_other_holds(raffle.id, 10, keep=2)
    assert await db.get_ticket(raffle.id, 1) is None
    assert await db.holds_booking(raffle.id, 2, 10)


async def test_finish_happens_once(db):
    raffle = await make_raffle(db)
    for n in (1, 2):
        await db.book(raffle.id, n, 10)
        await db.sell(raffle.id, n, 10, f"c{n}")
    assert await db.finish_raffle(raffle.id, [2])
    assert not await db.finish_raffle(raffle.id, [1])
    assert (await db.get_ticket(raffle.id, 2)).is_winner
    assert not (await db.get_ticket(raffle.id, 1)).is_winner
    assert await db.active_raffle() is None


def test_pick_winners():
    for _ in range(50):
        winners = pick_winners(10, 3)
        assert len(set(winners)) == 3 and all(1 <= n <= 10 for n in winners)
    assert pick_winners(2, 5) == [1, 2]


async def test_texts_quotes_and_placeholders(db):
    await db.upsert_user(10, None, "O'Brien \"Bob\"")  # broke the old string-built SQL
    assert (await db.get_user(10)).full_name == "O'Brien \"Bob\""

    text, photo = await get_text(db, "win", number=7)
    assert "7" in text and photo is None
    await db.set_text("win", "Номер {number} — ваш!", "pic")
    assert await get_text(db, "win", number=7) == ("Номер 7 — ваш!", "pic")
    await db.reset_text("win")
    assert "{number}" not in (await get_text(db, "win", number=7))[0]


async def test_grid_marks_ticket_states(db):
    raffle = await make_raffle(db, tickets=30)
    await db.book(raffle.id, 1, 10, now=NOW)
    await db.sell(raffle.id, 2, 20, "c")
    await db.book(raffle.id, 3, 20, now=NOW)
    tickets = await db.tickets(raffle.id)

    labels = [b.text for row in ticket_grid(raffle, tickets, 10, 0, "RUB", now=NOW).inline_keyboard for b in row]
    assert labels[:4] == ["1 🟡", "2 🔴", "3 🟡", "4"]
    assert "1 / 2" in labels
    later = [b.text for row in ticket_grid(raffle, tickets, 10, 0, "RUB", now=NOW * 2).inline_keyboard for b in row]
    assert later[2] == "3"  # the other user's hold expired

    page2 = [b.text for row in ticket_grid(raffle, tickets, 10, 1, "RUB").inline_keyboard for b in row]
    assert page2[:5] == ["26", "27", "28", "29", "30"]

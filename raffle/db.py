"""SQLite storage. Every query takes parameters; nothing is pasted into SQL."""
import time
from dataclasses import dataclass

import aiosqlite

BOOKING_SECONDS = 15 * 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY,      -- Telegram ID
    username    TEXT,
    full_name   TEXT NOT NULL DEFAULT '',
    notify      INTEGER NOT NULL DEFAULT 1,
    phone       TEXT,
    created_at  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS texts (
    name   TEXT PRIMARY KEY,
    text   TEXT NOT NULL,
    photo  TEXT
);

CREATE TABLE IF NOT EXISTS raffles (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    text         TEXT NOT NULL,           -- HTML
    photo        TEXT NOT NULL,           -- Telegram file_id
    tickets      INTEGER NOT NULL,
    winners      INTEGER NOT NULL,
    price        INTEGER NOT NULL,        -- whole currency units
    status       TEXT NOT NULL DEFAULT 'active',
    created_at   INTEGER NOT NULL,
    finished_at  INTEGER
);
-- at most one active raffle
CREATE UNIQUE INDEX IF NOT EXISTS one_active_raffle ON raffles(status) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS tickets (
    raffle_id     INTEGER NOT NULL REFERENCES raffles(id),
    number        INTEGER NOT NULL,
    user_id       INTEGER NOT NULL,
    status        TEXT NOT NULL,          -- booked | sold
    booked_until  INTEGER,
    charge_id     TEXT,
    paid_at       INTEGER,
    is_winner     INTEGER NOT NULL DEFAULT 0,
    address       TEXT,
    PRIMARY KEY (raffle_id, number)
);
"""


@dataclass(frozen=True)
class Raffle:
    id: int
    text: str
    photo: str
    tickets: int
    winners: int
    price: int
    status: str
    created_at: int
    finished_at: int | None


@dataclass(frozen=True)
class Ticket:
    raffle_id: int
    number: int
    user_id: int
    status: str
    booked_until: int | None
    is_winner: bool
    address: str | None


@dataclass(frozen=True)
class User:
    id: int
    username: str | None
    full_name: str
    notify: bool
    phone: str | None


class Database:
    def __init__(self, conn: aiosqlite.Connection):
        self.conn = conn

    @classmethod
    async def open(cls, path: str) -> "Database":
        conn = await aiosqlite.connect(path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.executescript(SCHEMA)
        await conn.commit()
        return cls(conn)

    async def close(self) -> None:
        await self.conn.close()

    async def _one(self, query: str, *args) -> aiosqlite.Row | None:
        async with self.conn.execute(query, args) as cursor:
            return await cursor.fetchone()

    async def _all(self, query: str, *args) -> list[aiosqlite.Row]:
        async with self.conn.execute(query, args) as cursor:
            return list(await cursor.fetchall())

    async def _write(self, query: str, *args) -> int:
        """Run an INSERT/UPDATE/DELETE and return how many rows it changed."""
        cursor = await self.conn.execute(query, args)
        await self.conn.commit()
        return cursor.rowcount

    # --- users ---

    async def upsert_user(self, user_id: int, username: str | None, full_name: str) -> None:
        await self._write(
            "INSERT INTO users (id, username, full_name, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET username = excluded.username, full_name = excluded.full_name",
            user_id, username, full_name, int(time.time()),
        )

    async def get_user(self, user_id: int) -> User | None:
        row = await self._one("SELECT id, username, full_name, notify, phone FROM users WHERE id = ?", user_id)
        return User(row[0], row[1], row[2], bool(row[3]), row[4]) if row else None

    async def set_notify(self, user_id: int, notify: bool) -> None:
        await self._write("UPDATE users SET notify = ? WHERE id = ?", int(notify), user_id)

    async def set_phone(self, user_id: int, phone: str) -> None:
        await self._write("UPDATE users SET phone = ? WHERE id = ?", phone, user_id)

    async def user_ids(self, only_notified: bool = False) -> list[int]:
        query = "SELECT id FROM users" + (" WHERE notify = 1" if only_notified else "")
        return [row[0] for row in await self._all(query)]

    async def count_users(self) -> int:
        return (await self._one("SELECT COUNT(*) FROM users"))[0]

    # --- editable texts ---

    async def get_text(self, name: str) -> tuple[str, str | None] | None:
        row = await self._one("SELECT text, photo FROM texts WHERE name = ?", name)
        return (row[0], row[1]) if row else None

    async def set_text(self, name: str, text: str, photo: str | None) -> None:
        await self._write(
            "INSERT INTO texts (name, text, photo) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET text = excluded.text, photo = excluded.photo",
            name, text, photo,
        )

    async def reset_text(self, name: str) -> None:
        await self._write("DELETE FROM texts WHERE name = ?", name)

    # --- raffles ---

    @staticmethod
    def _raffle(row: aiosqlite.Row | None) -> Raffle | None:
        return Raffle(*row) if row else None

    async def active_raffle(self) -> Raffle | None:
        return self._raffle(await self._one("SELECT * FROM raffles WHERE status = 'active'"))

    async def get_raffle(self, raffle_id: int) -> Raffle | None:
        return self._raffle(await self._one("SELECT * FROM raffles WHERE id = ?", raffle_id))

    async def create_raffle(self, text: str, photo: str, tickets: int, winners: int, price: int) -> Raffle | None:
        """None if another raffle is still running."""
        try:
            cursor = await self.conn.execute(
                "INSERT INTO raffles (text, photo, tickets, winners, price, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (text, photo, tickets, winners, price, int(time.time())),
            )
            await self.conn.commit()
        except aiosqlite.IntegrityError:
            return None
        return await self.get_raffle(cursor.lastrowid)

    async def finish_raffle(self, raffle_id: int, winners: list[int]) -> bool:
        """Mark the raffle finished and its winning tickets. Only one caller wins."""
        cursor = await self.conn.execute(
            "UPDATE raffles SET status = 'finished', finished_at = ? WHERE id = ? AND status = 'active'",
            (int(time.time()), raffle_id),
        )
        if cursor.rowcount != 1:
            await self.conn.rollback()
            return False
        await self.conn.executemany(
            "UPDATE tickets SET is_winner = 1 WHERE raffle_id = ? AND number = ?",
            [(raffle_id, number) for number in winners],
        )
        await self.conn.commit()
        return True

    # --- tickets ---

    @staticmethod
    def _ticket(row: aiosqlite.Row) -> Ticket:
        return Ticket(row[0], row[1], row[2], row[3], row[4], bool(row[5]), row[6])

    async def tickets(self, raffle_id: int) -> list[Ticket]:
        rows = await self._all(
            "SELECT raffle_id, number, user_id, status, booked_until, is_winner, address "
            "FROM tickets WHERE raffle_id = ? ORDER BY number",
            raffle_id,
        )
        return [self._ticket(r) for r in rows]

    async def get_ticket(self, raffle_id: int, number: int) -> Ticket | None:
        row = await self._one(
            "SELECT raffle_id, number, user_id, status, booked_until, is_winner, address "
            "FROM tickets WHERE raffle_id = ? AND number = ?",
            raffle_id, number,
        )
        return self._ticket(row) if row else None

    async def book(self, raffle_id: int, number: int, user_id: int, now: int | None = None) -> bool:
        """Hold a free ticket for the user for BOOKING_SECONDS. True if the user holds it now."""
        now = now or int(time.time())
        until = now + BOOKING_SECONDS
        # a new row, or an expired hold (or the user's own hold, which gets extended)
        changed = await self._write(
            "INSERT INTO tickets (raffle_id, number, user_id, status, booked_until) VALUES (?, ?, ?, 'booked', ?) "
            "ON CONFLICT(raffle_id, number) DO UPDATE SET user_id = excluded.user_id, "
            "booked_until = excluded.booked_until "
            "WHERE tickets.status = 'booked' AND (tickets.booked_until < ? OR tickets.user_id = excluded.user_id)",
            raffle_id, number, user_id, until, now,
        )
        return changed == 1

    async def release(self, raffle_id: int, number: int, user_id: int) -> None:
        await self._write(
            "DELETE FROM tickets WHERE raffle_id = ? AND number = ? AND user_id = ? AND status = 'booked'",
            raffle_id, number, user_id,
        )

    async def release_other_holds(self, raffle_id: int, user_id: int, keep: int) -> None:
        """A user may hold one unpaid ticket at a time, so nobody can lock up the whole raffle."""
        await self._write(
            "DELETE FROM tickets WHERE raffle_id = ? AND user_id = ? AND status = 'booked' AND number != ?",
            raffle_id, user_id, keep,
        )

    async def holds_booking(self, raffle_id: int, number: int, user_id: int, now: int | None = None) -> bool:
        now = now or int(time.time())
        row = await self._one(
            "SELECT 1 FROM tickets WHERE raffle_id = ? AND number = ? AND user_id = ? "
            "AND status = 'booked' AND booked_until >= ?",
            raffle_id, number, user_id, now,
        )
        return row is not None

    async def sell(self, raffle_id: int, number: int, user_id: int, charge_id: str) -> bool:
        """Turn the user's hold into a sold ticket. False if someone else owns the ticket."""
        now = int(time.time())
        changed = await self._write(
            "INSERT INTO tickets (raffle_id, number, user_id, status, charge_id, paid_at) "
            "VALUES (?, ?, ?, 'sold', ?, ?) "
            "ON CONFLICT(raffle_id, number) DO UPDATE SET user_id = excluded.user_id, status = 'sold', "
            "charge_id = excluded.charge_id, paid_at = excluded.paid_at, booked_until = NULL "
            "WHERE tickets.status = 'booked' AND (tickets.user_id = excluded.user_id OR tickets.booked_until < ?)",
            raffle_id, number, user_id, charge_id, now, now,
        )
        return changed == 1

    async def sold_count(self, raffle_id: int) -> int:
        row = await self._one("SELECT COUNT(*) FROM tickets WHERE raffle_id = ? AND status = 'sold'", raffle_id)
        return row[0]

    async def set_address(self, raffle_id: int, number: int, user_id: int, address: str) -> bool:
        changed = await self._write(
            "UPDATE tickets SET address = ? WHERE raffle_id = ? AND number = ? AND user_id = ? AND is_winner = 1",
            address, raffle_id, number, user_id,
        )
        return changed == 1

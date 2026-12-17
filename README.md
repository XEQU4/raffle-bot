# raffle-bot

**English** | [Русский](README.ru.md)

A Telegram bot for prize raffles with paid tickets. An admin posts a prize and the number of tickets. Users pick and pay for numbers right in Telegram. When the last ticket is sold, the bot draws the winners, tells every participant the result, and collects the winners' delivery addresses.

Built with aiogram 3, SQLite (aiosqlite) and Telegram Payments.

## How it works

1. The admin creates a raffle: a prize photo with a description, the number of tickets, the number of winners and the ticket price.
2. Users who have notifications on get an announcement.
3. A user opens the raffle and sees a grid of numbers. Free numbers have no mark; 🟢 is theirs, 🔴 is sold, 🟡 is being paid for by someone.
4. Picking a number holds it for 15 minutes and sends a Telegram invoice. A user can hold one unpaid number at a time, so nobody can lock up the whole raffle.
5. Before Telegram charges the card, the bot checks that the number is still held by this user and that the amount is right. A ticket can't be sold twice.
6. When the last ticket is sold, the bot picks the winners with a cryptographically secure random generator. Winners get a button to send their delivery address; everyone else gets a "better luck next time" message. Admins get the list of winners with their contacts and phone numbers, and every address as it arrives.

## Admin panel (`/admin`)

- Create a raffle, with a preview before it starts.
- Statistics: users, tickets sold, money collected.
- A file listing ticket owners with their contacts.
- Edit the bot's messages (greeting, rules, contacts, announcement, win and lose messages, address request), each with an optional photo. Any of them can be reset to the default.
- A broadcast to users who have notifications on, and a message to a single user by ID.

## Screenshots

| Main menu | Picking a ticket | Payment and win |
|---|---|---|
| <img src="docs/screenshots/menu.png" width="260"> | <img src="docs/screenshots/tickets.png" width="260"> | <img src="docs/screenshots/win.png" width="260"> |
| New raffle (admin) | Results for admins | Delivery address |
| <img src="docs/screenshots/create.png" width="260"> | <img src="docs/screenshots/results.png" width="260"> | <img src="docs/screenshots/address.png" width="260"> |
| Admin panel |
| <img src="docs/screenshots/admin.png" width="260"> |

## Running

### Docker

```bash
cp .env.example .env   # fill in BOT_TOKEN, PAYMENT_TOKEN and ADMIN_IDS
docker compose up -d --build
```

The database is kept in `./data`.

### Locally

You need Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env
uv run python -m raffle
```

## Settings

| Variable | Purpose |
|---|---|
| `BOT_TOKEN` | Bot token from @BotFather |
| `PAYMENT_TOKEN` | Payment provider token: @BotFather → your bot → Payments. A test token is fine for trying it out |
| `CURRENCY` | Currency of ticket prices, `RUB` by default |
| `ADMIN_IDS` | Admin Telegram IDs, comma-separated |
| `DATABASE_PATH` | SQLite file, `data/raffle.db` by default |

## Tests

```bash
uv run pytest
uv run ruff check .
```

The tests run whole scenarios through the real dispatcher with a fake Telegram and an in-memory database: creating a raffle, holding and paying for tickets (including attempts to buy someone else's ticket), the draw, and the delivery address.

## License

[MIT](LICENSE)

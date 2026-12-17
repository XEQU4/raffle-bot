"""Settings, read from environment variables (and a .env file, if there is one)."""
import os
from dataclasses import dataclass, field
from functools import cache

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    bot_token: str = ""
    # Provider token from @BotFather → Payments (a test token works for trying the bot out)
    payment_token: str = ""
    currency: str = "RUB"
    admin_ids: frozenset[int] = field(default_factory=frozenset)
    database_path: str = "data/raffle.db"


@cache
def get_settings() -> Settings:
    load_dotenv()
    env = os.environ.get
    return Settings(
        bot_token=env("BOT_TOKEN", ""),
        payment_token=env("PAYMENT_TOKEN", ""),
        currency=env("CURRENCY", "RUB").upper(),
        admin_ids=frozenset(int(i) for i in env("ADMIN_IDS", "").replace(" ", "").split(",") if i),
        database_path=env("DATABASE_PATH", Settings.database_path),
    )

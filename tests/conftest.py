import os

import pytest
from aiogram.fsm.storage.memory import MemoryStorage

os.environ.update({
    "BOT_TOKEN": "123456:TEST",
    "PAYMENT_TOKEN": "provider-test",
    "ADMIN_IDS": "1",
    "CURRENCY": "RUB",
})

from raffle.__main__ import build_dispatcher  # noqa: E402
from raffle.db import Database  # noqa: E402
from tests.fakes import Telegram  # noqa: E402


@pytest.fixture
async def db():
    database = await Database.open(":memory:")
    yield database
    await database.close()


# aiogram routers can be attached to one dispatcher only, so build it once and swap its database
_DP = build_dispatcher(db=None)


@pytest.fixture
def tg(db) -> Telegram:
    _DP["db"] = db
    _DP.fsm.storage = MemoryStorage()
    return Telegram(_DP)


@pytest.fixture(autouse=True)
def no_swallowed_errors(caplog):
    """The error handler hides exceptions from users; make them fail the tests instead."""
    yield
    errors = [r for r in caplog.records if r.name == "raffle.handlers" and r.levelname == "ERROR"]
    assert not errors, errors[0].exc_info

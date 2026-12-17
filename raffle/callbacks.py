from aiogram.filters.callback_data import CallbackData


class MenuCb(CallbackData, prefix="m"):
    # menu | raffle | rules | contacts | notify | noop
    action: str


class PageCb(CallbackData, prefix="pg"):
    raffle_id: int
    page: int


class TicketCb(CallbackData, prefix="t"):
    raffle_id: int
    number: int


class ReleaseCb(CallbackData, prefix="rel"):
    raffle_id: int
    number: int


class AddressCb(CallbackData, prefix="addr"):
    raffle_id: int
    number: int


class AdminCb(CallbackData, prefix="a"):
    # panel | stats | owners | create | create_ok | texts | broadcast | broadcast_ok | direct | direct_ok
    action: str


class TextCb(CallbackData, prefix="tx"):
    # edit | reset
    action: str
    name: str

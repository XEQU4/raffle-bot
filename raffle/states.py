from aiogram.fsm.state import State, StatesGroup


class AddressForm(StatesGroup):
    """data: raffle_id, number"""

    address = State()


class CreateRaffle(StatesGroup):
    """data: photo, text, tickets, winners, price"""

    photo = State()
    tickets = State()
    winners = State()
    price = State()
    confirm = State()


class EditText(StatesGroup):
    """data: name"""

    message = State()


class Broadcast(StatesGroup):
    """data: chat_id, message_id"""

    message = State()
    confirm = State()


class DirectMessage(StatesGroup):
    """data: user_id, chat_id, message_id"""

    user = State()
    message = State()
    confirm = State()

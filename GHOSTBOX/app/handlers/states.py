"""FSM states for multi-step inputs in the DM with the bot."""

from aiogram.fsm.state import State, StatesGroup


class SettingsInput(StatesGroup):
    timezone = State()


class AiInput(StatesGroup):
    model = State()
    api_key = State()


class GhostInput(StatesGroup):
    reply = State()  # the next DM message goes into the business chat (data: chat_id, message_id, until)


class CodeInput(StatesGroup):
    use = State()  # a person types a promo code
    new = State()  # the admin makes one


class ArchiveInput(StatesGroup):
    custom_period = State()

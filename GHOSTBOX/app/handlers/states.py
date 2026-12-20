"""FSM states for multi-step inputs in the DM with the bot."""

from aiogram.fsm.state import State, StatesGroup


class SettingsInput(StatesGroup):
    timezone = State()


class AiInput(StatesGroup):
    model = State()
    api_key = State()


class ArchiveInput(StatesGroup):
    custom_period = State()

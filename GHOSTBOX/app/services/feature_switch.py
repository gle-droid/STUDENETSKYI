"""Switches that work for a whole account: features (Settings → Functions) and all chat modes at once.

A feature that is switched off is paused completely: its commands are refused, its modes do
nothing in the chats (`ChatModes.active`) and its running tasks stop. The modes themselves stay
saved, so switching the feature on again brings everything back, e.g. the list of banned words.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.services.audit import AuditLog
from app.services.chat_modes import ChatModes
from app.services.settings_service import SettingsService
from app.services.sokrat_service import SokratService
from app.services.task_manager import TaskManager

if TYPE_CHECKING:
    from app.commands.registry import CommandRegistry


class FeatureSwitch:
    def __init__(
        self,
        registry: CommandRegistry,
        settings: SettingsService,
        modes: ChatModes,
        tasks: TaskManager,
        auto_replies: tuple[SokratService, ...],
        audit: AuditLog,
    ) -> None:
        self.registry = registry
        self.settings = settings
        self.modes = modes
        self.tasks = tasks
        self.auto_replies = auto_replies  # Socrates, auto-roast, auto-memes
        self.audit = audit

    def switchable(self, key: str) -> bool:
        return self.registry.feature(key) is not None and any(spec.toggleable for spec in self.registry.commands_of(key))

    async def set(self, user_id: int, key: str, on: bool | None = None) -> bool | None:
        """Switch a feature on or off (`on=None` flips it). Returns the new state, None if there is no such switch."""
        if not self.switchable(key):
            return None

        def change(disabled: list[str] | None) -> list[str]:
            nonlocal on
            if on is None:
                on = key in (disabled or [])
            rest = [k for k in disabled or [] if k != key and self.registry.feature(k) is not None]
            return rest if on else [*rest, key]

        await self.settings.change(user_id, "commands.disabled", change)
        if not on:
            await self.tasks.cancel_where(user_id, task_type=key)  # .spam and .print: the task type is named like the feature
        await self.audit.log(user_id, "feature.toggle", feature=key, enabled=on)
        return on

    async def modes_off(self, user_id: int, chat_id: int | None = None) -> int:
        """Switch off every mode in one chat or everywhere, answers being written right now included. Returns how many were on."""
        count = await self.modes.disable_all(user_id, chat_id)
        for service in self.auto_replies:
            service.forget(user_id, chat_id)
        if chat_id is not None:
            return count
        prefs = await self.settings.prefs(user_id)
        if prefs.get("afk"):
            await self.settings.set(user_id, "afk", {})
            count += 1
        if prefs.get("auto")["on"]:
            await self.settings.change(user_id, "auto", lambda state: {**state, "on": False})  # the list stays
            count += 1
        return count

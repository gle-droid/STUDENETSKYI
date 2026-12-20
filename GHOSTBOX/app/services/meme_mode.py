"""Auto-memes: in a business chat every new partner message gets a random absurd picture.

Same machinery as `.sokrat` and auto-roast (batching, cooldown, daily limit, errors to the
owner's DM, "стоп" from the partner turns it off). Pictures come from the internet through
`MemeSource`; no AI request is made.
"""

from __future__ import annotations

from typing import Any

from aiogram import Bot

from app.config import Settings
from app.integrations.telegram import ChatSender
from app.services.ai_service import AIService
from app.services.audit import AuditLog
from app.services.chat_modes import MEME, ChatModes
from app.services.context_cache import CachedMessage, ContextCache
from app.services.meme_source import MemeSource
from app.services.sokrat_service import SokratService, SokratStyle

ANIMATION_PREFIX = "animation:"


class AutoMemeService(SokratService):
    mode = MEME
    name = "meme"
    chat_action = "upload_photo"

    def __init__(
        self,
        bot: Bot,
        ai: AIService,
        modes: ChatModes,
        cache: ContextCache,
        config: Settings,
        audit: AuditLog,
        source: MemeSource,
    ) -> None:
        super().__init__(bot, ai, modes, cache, config, audit)
        self.source = source

    def _pick_style(self, key: tuple[int, int], configured: Any) -> SokratStyle:
        return SokratStyle(id=0, key="meme", name_ru="мем", name_en="meme", prompt="")

    async def _generate(self, user_id: int, key: tuple[int, int], style: SokratStyle, batch: list[CachedMessage]) -> str:
        meme = await self.source.pick(key)
        return f"{ANIMATION_PREFIX}{meme.url}" if meme.is_animation else meme.url

    async def _deliver(self, sender: ChatSender, text: str) -> None:
        if text.startswith(ANIMATION_PREFIX):
            await sender.send_media("animation", text.removeprefix(ANIMATION_PREFIX))
        else:
            await sender.send_media("photo", text)

    async def shutdown(self) -> None:
        await super().shutdown()
        await self.source.close()

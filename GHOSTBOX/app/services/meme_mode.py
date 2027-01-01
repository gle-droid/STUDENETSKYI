"""Auto-memes: in a business chat every new partner message gets a random absurd picture.

Same machinery as `.sokrat` and auto-roast (batching, cooldown, daily limit, errors to the
owner's DM). Pictures come from the internet through
`MemeSource`; no AI request is made.
"""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

from app.config import Settings
from app.integrations.telegram import ChatSender
from app.services.ai_service import AIService
from app.services.audit import AuditLog
from app.services.auto_answers import AutoAnswers
from app.services.chat_modes import MEME, ChatModes
from app.services.context_cache import CachedMessage, ContextCache
from app.services.meme_source import MemeSource, MemeUnavailable
from app.services.sokrat_service import SokratService

logger = logging.getLogger(__name__)

ANIMATION_PREFIX = "animation:"
PICTURES_TO_TRY = 3
# What Telegram answers when it cannot download the picture or does not like it.
BAD_PICTURE = ("http url", "web page", "webpage_", "wrong file", "wrong type", "image_process_failed", "photo_", "too big")


class AutoMemeService(SokratService):
    mode = MEME
    name = "meme"
    chat_action = "upload_photo"
    needs_ai = False

    def __init__(
        self,
        bot: Bot,
        ai: AIService,
        modes: ChatModes,
        cache: ContextCache,
        config: Settings,
        audit: AuditLog,
        answers: AutoAnswers,
        source: MemeSource,
    ) -> None:
        super().__init__(bot, ai, modes, cache, config, audit, answers)
        self.source = source

    async def _generate(self, user_id: int, key: tuple[int, int], batch: list[CachedMessage]) -> str:
        meme = await self.source.pick(key)
        return f"{ANIMATION_PREFIX}{meme.url}" if meme.is_animation else meme.url

    async def _deliver(self, key: tuple[int, int], sender: ChatSender, text: str) -> None:
        for attempt in range(1, PICTURES_TO_TRY + 1):
            kind = "animation" if text.startswith(ANIMATION_PREFIX) else "photo"
            try:
                await sender.send_media(kind, text.removeprefix(ANIMATION_PREFIX))
                return
            except TelegramBadRequest as exc:
                if not any(part in str(exc).lower() for part in BAD_PICTURE):
                    raise
                logger.info("Telegram cannot take the picture %s: %s", text, exc)
            if attempt < PICTURES_TO_TRY:
                text = await self._generate(key[0], key, [])
        raise MemeUnavailable

    async def shutdown(self) -> None:
        await super().shutdown()
        await self.source.close()

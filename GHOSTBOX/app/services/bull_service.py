"""`.bull`: 2–4 random harsh one-liners from the phrase base plus the user's own phrases."""

from __future__ import annotations

import json
import random
from pathlib import Path

from app.services.settings_service import Prefs, SettingsService
from app.utils.recent import RecentDict

PHRASES_PATH = Path(__file__).resolve().parent.parent / "data" / "bull_phrases.json"
MAX_CUSTOM = 100
MAX_PHRASE_LENGTH = 300
MAX_BATCH = 6
REMEMBERED = 60  # phrases said last in a chat: they come back only when there is nothing else


def load_phrases(path: Path = PHRASES_PATH) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    phrases = [p.strip() for p in data["phrases"] if isinstance(p, str) and p.strip()]
    if len(set(phrases)) != len(phrases):
        raise ValueError("duplicate phrases in bull_phrases.json")
    return phrases


class BullLimitError(Exception):
    pass


class BullService:
    def __init__(self, settings: SettingsService, phrases: list[str] | None = None) -> None:
        self.settings = settings
        self.phrases = phrases if phrases is not None else load_phrases()
        self._said: RecentDict[tuple[int, int], list[str]] = RecentDict(10_000)

    def pool(self, prefs: Prefs) -> list[str]:
        custom = [p for p in prefs.get("bull.custom") or [] if p not in self.phrases]
        return self.phrases + custom

    def batch_size(self, prefs: Prefs, requested: int | None) -> int:
        if requested is not None:
            return max(1, min(requested, MAX_BATCH))
        low, high = int(prefs.get("bull.min")), int(prefs.get("bull.max"))
        if low > high:
            low, high = high, low
        return random.randint(low, high)

    def pick(self, user_id: int, chat_id: int, prefs: Prefs, requested: int | None = None) -> list[str]:
        """Random phrases without repeats inside the batch, avoiding those said lately in this chat."""
        pool = self.pool(prefs)
        size = min(self.batch_size(prefs, requested), len(pool))
        said = self._said.get((user_id, chat_id), [])
        fresh = [p for p in pool if p not in said]
        if len(fresh) >= size:
            chosen = random.sample(fresh, size)
        else:
            rest = [p for p in said if p in pool]  # the longest ago first
            chosen = fresh + rest[: size - len(fresh)]
            random.shuffle(chosen)
        self._said[(user_id, chat_id)] = [*(p for p in said if p not in chosen), *chosen][-REMEMBERED:]
        return chosen

    async def add(self, user_id: int, text: str) -> int:
        text = " ".join(text.split())
        if not text or len(text) > MAX_PHRASE_LENGTH:
            raise ValueError("invalid phrase")

        def with_new(custom: list[str]) -> list[str]:
            if text in custom:
                return custom
            if len(custom) >= MAX_CUSTOM:
                raise BullLimitError
            return [*custom, text]

        return (await self.settings.change(user_id, "bull.custom", with_new)).index(text) + 1

    async def custom(self, user_id: int) -> list[str]:
        prefs = await self.settings.prefs(user_id)
        return list(prefs.get("bull.custom") or [])

    async def delete(self, user_id: int, index: int) -> bool:
        removed: list[str] = []

        def without(custom: list[str]) -> list[str]:
            removed.extend(custom[index - 1 : index] if index > 0 else [])
            return [phrase for number, phrase in enumerate(custom, start=1) if number != index]

        await self.settings.change(user_id, "bull.custom", without)
        return bool(removed)

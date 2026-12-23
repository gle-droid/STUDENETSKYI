"""Random absurd / cursed pictures from the internet (Reddit, through the public meme-api.com).

Only safe-for-work, non-spoiler image posts are used, and pictures already sent to a chat
recently are skipped. Telegram downloads the picture from its URL itself.
"""

from __future__ import annotations

import logging
import random
from collections import deque
from dataclasses import dataclass

import httpx

from app.integrations.ai_provider import AIError
from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

API_URL = "https://meme-api.com/gimme/{subreddit}/{count}"
BATCH = 30
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif")
RECENT_PER_CHAT = 200


class MemeUnavailable(AIError):
    key = "meme.unavailable"


@dataclass(frozen=True)
class Meme:
    url: str
    is_animation: bool


class MemeSource:
    def __init__(self, subreddits: list[str], timeout: float = 15.0, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.subreddits = subreddits
        self._client = httpx.AsyncClient(timeout=timeout, transport=transport, headers={"User-Agent": "GHOSTBOX-bot"})
        self._recent: RecentDict[tuple[int, int], deque[str]] = RecentDict(2_000)

    async def pick(self, key: tuple[int, int]) -> Meme:
        recent = self._recent.setdefault(key, deque(maxlen=RECENT_PER_CHAT))
        for subreddit in random.sample(self.subreddits, k=len(self.subreddits)):
            for post in await self._fetch(subreddit):
                if post.url not in recent:
                    recent.append(post.url)
                    return post
        raise MemeUnavailable()

    async def _fetch(self, subreddit: str) -> list[Meme]:
        try:
            response = await self._client.get(API_URL.format(subreddit=subreddit, count=BATCH))
            response.raise_for_status()
            posts = list(response.json()["memes"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:  # the last three: not the answer we know
            logger.info("meme source %s failed: %s", subreddit, exc)
            return []
        memes = [
            Meme(url=p["url"], is_animation=p["url"].lower().endswith(".gif"))
            for p in posts
            if isinstance(p, dict)
            and not p.get("nsfw")
            and not p.get("spoiler")
            and isinstance(p.get("url"), str)
            and p["url"].startswith("https://")
            and p["url"].lower().endswith(IMAGE_EXTENSIONS)
        ]
        random.shuffle(memes)
        return memes

    async def close(self) -> None:
        await self._client.aclose()

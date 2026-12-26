"""An address -> a place on the map, through the free OpenStreetMap search (Nominatim).

Its rules: no more than one request a second, and answers are kept instead of asking again.
Only the address goes there, nothing about who asks.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass

import httpx

from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

SEARCH_URL = "https://nominatim.openstreetmap.org/search"
KEPT = 1_000
CHOICES = 8  # with fewer the search often gives a similar street first
_NUMBER_RE = re.compile(r"\d+")


class GeoUnavailable(Exception):
    """The map service gave no answer we can read."""


@dataclass(frozen=True)
class Place:
    latitude: float
    longitude: float
    address: str


def _best(typed: str, places: list[Place]) -> Place | None:
    """The first place with the typed numbers. None if no place has any: it is another house, or only the street."""
    numbers = set(_NUMBER_RE.findall(typed))
    if not places or not numbers:
        return places[0] if places else None
    score = {place: len(numbers & set(_NUMBER_RE.findall(place.address))) for place in places}
    best = max(places, key=score.__getitem__)
    return best if score[best] else None


class GeoService:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, pause: float = 1.1) -> None:
        self._client = httpx.AsyncClient(timeout=10.0, transport=transport, headers={"User-Agent": "telegram-geo-command/1.0"})
        self._pause = pause
        self._turn = asyncio.Lock()
        self._known: RecentDict[tuple[str, str], Place | None] = RecentDict(KEPT)

    async def find(self, address: str, lang: str) -> Place | None:
        """None = there is no such place."""
        key = (lang, " ".join(address.lower().split()))
        async with self._turn:
            if key not in self._known:
                self._known[key] = await self._ask(address, lang)
            return self._known[key]

    async def _ask(self, address: str, lang: str) -> Place | None:
        try:
            response = await self._client.get(
                SEARCH_URL, params={"q": address, "format": "jsonv2", "limit": CHOICES}, headers={"Accept-Language": lang}
            )
            response.raise_for_status()
            found = response.json()
            return _best(address, [Place(float(p["lat"]), float(p["lon"]), str(p["display_name"])) for p in found])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:  # the last three: not the answer we know
            logger.warning("map search failed: %s", type(exc).__name__)  # the error text holds the address
            raise GeoUnavailable from exc
        finally:
            await asyncio.sleep(self._pause)

    async def close(self) -> None:
        await self._client.aclose()

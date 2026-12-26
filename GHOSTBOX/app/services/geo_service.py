"""An address -> a place on the map, through the free OpenStreetMap search (Nominatim).

Its rules: no more than one request a second, and answers are kept instead of asking again.
Only the address goes there, nothing about who asks.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass, replace
from typing import Any

import httpx

from app.utils.recent import RecentDict

logger = logging.getLogger(__name__)

SEARCH_URL = "https://nominatim.openstreetmap.org/search"
KEPT = 1_000
CHOICES = 8  # with fewer the search often gives a similar street first
_NUMBER_RE = re.compile(r"\d+")
_WORD_RE = re.compile(r"[^\W\d_]+")
# The search knows houses, not flats, and one word it does not know leaves it with nothing.
_FLAT_RE = re.compile(r"\b(?:кв|квартира|оф|офис|этаж|эт|подъезд|под|стр|строение|apt|flat)\b\.?\s*№?\s*\d+\w?", re.IGNORECASE)
_HOUSE_WORD_RE = re.compile(r"\b(?:д|дом|буд|будинок)\b\.?\s*(?=\d)", re.IGNORECASE)
_STREET_WORD_RE = re.compile(r"\b(?:ул|улица|вул|вулиця|г|город|м|місто)\b\.?(?!-)", re.IGNORECASE)
_HOUSE_RE = re.compile(r"\b\d+(?:[/-]\d+)?\s?[а-яіїєґa-z]?\b", re.IGNORECASE)
_REGION_RE = re.compile(r"([^\W\d_]+)\s+(?:район|область|округ|громада)", re.IGNORECASE)
STEM = 5  # letters that "Одесса" and "Одесский район" share


class GeoUnavailable(Exception):
    """The map service gave no answer we can read."""


@dataclass(frozen=True)
class Place:
    latitude: float
    longitude: float
    address: str
    road: str = ""  # its street, in the language of the user
    local_name: str = ""  # its name as it is written there
    city: str = ""
    exact: bool = True  # False = not what was typed: only the street, or a street of the same name in another town


def clean(address: str) -> str:
    for pattern in (_FLAT_RE, _HOUSE_WORD_RE, _STREET_WORD_RE):
        address = pattern.sub(" ", address)
    return " ".join(address.replace(",", " ").split())


def _words(text: str) -> set[str]:
    return {word.lower() for word in _WORD_RE.findall(text)}


def _matches(typed: str, place: Place) -> int:
    """How many of the typed numbers the place has. 0 = another house or another town."""
    found = _words(place.address)
    regions = {word.lower()[:STEM] for word in _REGION_RE.findall(place.address)}
    if any(len(word) >= STEM and word not in found and word[:STEM] in regions for word in _words(typed)):
        return 0  # "Одесса" was typed, and this is a village in "Одесский район"
    numbers = set(_NUMBER_RE.findall(typed))
    return len(numbers & set(_NUMBER_RE.findall(place.address))) if numbers else 1


def _best(typed: str, places: list[Place]) -> Place | None:
    best = max(places, key=lambda place: _matches(typed, place), default=None)
    return best if best and _matches(typed, best) else None


def _read(found: dict[str, Any]) -> Place:
    parts, names = found.get("address") or {}, found.get("namedetails") or {}
    return Place(
        latitude=float(found["lat"]),
        longitude=float(found["lon"]),
        address=str(found["display_name"]),
        road=str(parts.get("road") or ""),
        local_name=str(names.get("name") or ""),
        city=str(parts.get("city") or parts.get("town") or parts.get("village") or ""),
    )


class GeoService:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, pause: float = 1.1) -> None:
        self._client = httpx.AsyncClient(timeout=10.0, transport=transport, headers={"User-Agent": "telegram-geo-command/1.0"})
        self._pause = pause
        self._asked_at = 0.0
        self._turn = asyncio.Lock()
        self._known: RecentDict[tuple[str, str], Place | None] = RecentDict(KEPT)

    async def find(self, address: str, lang: str) -> Place | None:
        """None = nothing like it. A place that is not `exact` is only good as a hint."""
        typed = clean(address) or address
        key = (lang, typed.lower())
        async with self._turn:
            if key not in self._known:
                self._known[key] = await self._look(typed, lang)
            return self._known[key]

    async def _look(self, typed: str, lang: str) -> Place | None:
        places = await self._ask(typed, lang)
        if best := _best(typed, places):
            return best
        if not places:
            return None
        # Houses are often known only by the local name of the street, and the street is found by any of its names.
        street, houses = places[0], _HOUSE_RE.findall(typed)
        if houses and (name := street.local_name or street.road):
            house = houses[-1].strip()
            known = _words(street.road) | {house.lower()}
            town = " ".join(word for word in typed.split() if word != house and word.lower() not in known)
            for where in dict.fromkeys(filter(None, (town, street.city))):
                if best := _best(typed, await self._ask(f"{name} {house}, {where}", lang)):
                    return best
        return replace(street, exact=False)

    async def _ask(self, query: str, lang: str) -> list[Place]:
        await asyncio.sleep(max(0.0, self._asked_at + self._pause - time.monotonic()))
        self._asked_at = time.monotonic()
        params = {"q": query, "format": "jsonv2", "limit": str(CHOICES), "addressdetails": "1", "namedetails": "1"}
        try:
            response = await self._client.get(SEARCH_URL, params=params, headers={"Accept-Language": lang})
            response.raise_for_status()
            return [_read(found) for found in response.json()]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:  # after the first: not the answer we know
            logger.warning("map search failed: %s", type(exc).__name__)  # the error text holds the address
            raise GeoUnavailable from exc

    async def close(self) -> None:
        await self._client.aclose()

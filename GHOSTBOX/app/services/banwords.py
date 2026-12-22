"""The owner's own list of forbidden words for `.ban`: whole words, phrases, or `начало*`."""

from __future__ import annotations

import re

MAX_WORDS = 50
MAX_LENGTH = 40


def normalize(text: str) -> str:
    return " ".join(text.lower().replace("ё", "е").split())


def is_valid(word: str) -> bool:
    """At least two letters or digits; `*` only at the end."""
    stem = word.removesuffix("*")
    return len(word) <= MAX_LENGTH and "*" not in stem and sum(c.isalnum() for c in stem) >= 2


def find_banned(text: str | None, words: list[str]) -> str | None:
    if not text or not words:
        return None
    normalized = normalize(text)
    for word in words:
        tail = "" if word.endswith("*") else r"(?!\w)"
        if re.search(r"(?<!\w)" + re.escape(word.removesuffix("*")) + tail, normalized):
            return word
    return None

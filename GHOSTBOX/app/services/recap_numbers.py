"""What a week of a chat adds up to, for `.recap`. Nothing of the bot is needed here: the film is made in a separate process."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

WEEK = 7


def empty() -> dict[str, Any]:
    """`w`: messages, `n`: at night, `s`: conversations begun, `a`: answers and their seconds; first of the owner, then of the other one."""
    return {"w": [0, 0], "n": 0, "s": [0, 0], "a": [[0, 0], [0, 0]], "v": [0, 0], "e": {}, "last": [0, 0]}


@dataclass
class Recap:
    days: int  # that were counted, up to a week
    start: date
    end: date
    written: tuple[int, int]
    by_day: list[tuple[date, int]]
    night: int
    starts: tuple[int, int]
    speed: tuple[float | None, float | None]  # seconds to an answer, on average
    voices: int
    voice_seconds: int
    emoji: Counter[str] = field(default_factory=Counter)
    streak: int = 0
    before: int | None = None  # messages in the week before, if all of it was counted

    @property
    def total(self) -> int:
        return sum(self.written)

    @property
    def change(self) -> int | None:
        """Per cent."""
        return round((self.total / self.before - 1) * 100) if self.before else None

    def title(self) -> tuple[str, dict[str, Any]]:
        """The name of the week and what it is for: the first that fits, from the rare to the ordinary."""
        total, (mine, theirs) = self.total, self.speed
        both = None not in self.speed
        slow, fast = (max(mine, theirs), min(mine, theirs)) if mine is not None and theirs is not None else (0.0, 0.0)
        best = max(number for _, number in self.by_day)
        active = sum(1 for _, number in self.by_day if number)
        change = self.change
        rules: tuple[tuple[str, bool, dict[str, Any]], ...] = (
            ("voice", self.voices >= 20 and self.voice_seconds >= 1200, {"n": self.voices}),
            ("night", self.night >= 20 and self.night >= total * 0.25, {"n": self.night}),
            ("tortoise", both and fast <= 180 and slow >= 1200 and slow >= fast * 10, {"n": round(slow / max(fast, 1))}),
            ("monologue", total >= 30 and max(self.written) >= total * 0.75, {"n": round(max(self.written) * 100 / total)}),
            ("glued", both and slow <= 120 and total >= 200, {}),
            ("ignore", both and fast >= 3600, {}),
            ("burst", active >= 3 and best >= total * 0.5, {"n": best}),
            ("faster", change is not None and change >= 100, {}),
            ("quieter", change is not None and change <= -50, {}),
            ("emoji", sum(self.emoji.values()) >= total * 0.6, {"n": sum(self.emoji.values())}),
            ("machine", total >= 1000, {"n": total}),
            ("friends", self.streak >= 30, {"n": self.streak}),
            ("wave", total >= 50 and abs(self.written[0] - self.written[1]) <= total * 0.06, {}),
            ("every_day", active == WEEK, {}),
            ("start", self.days < WEEK, {}),
            ("rare", active <= 2, {"n": active}),
        )
        return next(((key, params) for key, fits, params in rules if fits), ("quiet", {}))


def build(rows: dict[date, dict[str, Any]], today: date) -> Recap | None:
    """None: there is nothing in the last seven days."""
    begins = today - timedelta(days=WEEK - 1)
    first = min((day for day in rows), default=today)
    start = max(begins, first)
    span = [start + timedelta(days=n) for n in range((today - start).days + 1)]
    week = [rows[day] for day in span if day in rows]
    if not week:
        return None

    def pair(key: str) -> tuple[int, int]:
        return sum(row[key][0] for row in week), sum(row[key][1] for row in week)

    def speed(who: int) -> float | None:
        answers = sum(row["a"][who][0] for row in week)
        return sum(row["a"][who][1] for row in week) / answers if answers else None

    emoji: Counter[str] = Counter()
    for row in week:
        emoji.update(row["e"])
    streak, day = 0, today if today in rows and all(rows[today]["w"]) else today - timedelta(days=1)
    while day in rows and all(rows[day]["w"]):
        streak, day = streak + 1, day - timedelta(days=1)
    earlier = [begins - timedelta(days=n) for n in range(1, WEEK + 1)]
    voices, voice_seconds = pair("v")
    return Recap(
        days=len(span),
        start=start,
        end=today,
        written=pair("w"),
        by_day=[(day, sum(rows[day]["w"]) if day in rows else 0) for day in (begins + timedelta(days=n) for n in range(WEEK))],
        night=sum(row["n"] for row in week),
        starts=pair("s"),
        speed=(speed(0), speed(1)),
        voices=voices,
        voice_seconds=voice_seconds,
        emoji=emoji,
        streak=streak,
        before=sum(sum(rows[day]["w"]) for day in earlier if day in rows) if first <= earlier[-1] else None,
    )

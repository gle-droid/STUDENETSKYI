"""The picture of `.recap`: a week of a chat, 1080×1920, drawn with Pillow. Slow (about a second): run it in a thread, one at a time."""

from __future__ import annotations

import io
import json
import unicodedata
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

from app.i18n import count, number, t

if TYPE_CHECKING:
    from app.services.recap_service import Recap

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "recap"
EMOJI_FONT = Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf")  # the package fonts-noto-color-emoji (see the Dockerfile)
EMOJI_SIZE = 109  # the only size of its pictures

W, H, M, G = 1080, 1920, 48, 20
BLACK, WHITE, GREY, DARK = (0, 0, 0), (250, 250, 252), (158, 152, 176), (27, 24, 38)
VIOLET, LILAC, LIME, DIM = (123, 77, 238), (196, 176, 255), (214, 255, 77), (95, 90, 110)
Color = tuple[int, int, int]

GLYPHS = {name: frozenset(letters) for name, letters in json.loads((ASSETS / "glyphs.json").read_text("utf-8")).items()}


@dataclass(frozen=True)
class Card:
    lang: str
    recap: Recap
    names: tuple[str, str]  # of the owner and of the other person


@lru_cache(maxsize=256)
def _font(name: str, size: int, weight: int, width: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(ASSETS / f"{name}.ttf"), size)
    axes = []
    for axis in font.get_variation_axes():
        title = axis["name"]
        title = (title.decode() if isinstance(title, bytes) else str(title)).lower()
        axes.append(weight if title == "weight" else width if title == "width" else min(144, max(8, size)))
    font.set_variation_by_axes(axes)
    return font


@cache
def _file_of(letter: str) -> str | None:
    return next((name for name, letters in GLYPHS.items() if letter in letters), None)


def drawable(text: str) -> str:
    """Only what the letters of the card can show: names have emoji, Arabic and mathematical letters in them."""
    plain = unicodedata.normalize("NFKC", text)
    return " ".join("".join(letter for letter in plain if letter.isspace() or _file_of(letter)).split())


def _runs(text: str) -> list[tuple[str, str]]:
    runs: list[tuple[str, str]] = []
    for letter in text:
        name = _file_of(letter) or (runs[-1][0] if runs and letter.isspace() else "latin")
        if runs and runs[-1][0] == name:
            runs[-1] = (name, runs[-1][1] + letter)
        else:
            runs.append((name, letter))
    return runs


def _width(text: str, size: int, weight: int = 500, width: int = 100) -> float:
    return sum(_font(name, size, weight, width).getlength(part) for name, part in _runs(text))


def _fit(text: str, size: int, space: float, weight: int, width: int = 100, smallest: int = 24) -> tuple[str, int, int]:
    """Narrower letters first, then smaller ones, and only then a cut."""
    while width > 40 and _width(text, size, weight, width) > space:
        width -= 5
    while size > smallest and _width(text, size, weight, width) > space:
        size -= 2
    if _width(text, size, weight, width) > space:
        text = text[:200]
        while text and _width(text + "…", size, weight, width) > space:
            text = text[:-1].rstrip()
        text += "…"
    return text, size, width


class _Canvas:
    def __init__(self) -> None:
        self.image = Image.new("RGB", (W, H), BLACK)
        self.pen = ImageDraw.Draw(self.image)

    def text(
        self, x: float, y: float, text: str, size: int, color: Color = WHITE, weight: int = 500, width: int = 100, to: str = "l"
    ) -> None:
        """`y` is the line the letters stand on, `x` their left (l), right (r) end or middle (m)."""
        x -= {"l": 0.0, "r": 1.0, "m": 0.5}[to] * _width(text, size, weight, width)
        for name, part in _runs(text):
            font = _font(name, size, weight, width)
            self.pen.text((x, y), part, font=font, fill=color, anchor="ls")
            x += font.getlength(part)

    def fitted(self, x: float, y: float, text: str, size: int, space: float, color: Color, weight: int = 500, width: int = 100) -> None:
        text, size, width = _fit(text, size, space, weight, width)
        self.text(x, y, text, size, color, weight, width)

    def box(self, x: float, y: float, w: float, h: float, color: Color, radius: int = 44) -> None:
        x, y, w, h = round(x), round(y), round(w), round(h)
        if w < 2 or h < 2:
            return
        mask = Image.new("L", (w * 4, h * 4), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), min(radius, w // 2, h // 2) * 4, fill=255)
        self.image.paste(Image.new("RGB", (w, h), color), (x, y), mask.resize((w, h), Image.Resampling.LANCZOS))

    def emoji(self, emoji: str, x: int, y: int, size: int) -> bool:
        try:
            font = ImageFont.truetype(str(EMOJI_FONT), EMOJI_SIZE)
        except OSError:
            return False  # a computer without this font: the number stands alone
        picture = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        ImageDraw.Draw(picture).text((0, 0), emoji, font=font, embedded_color=True)
        place = picture.getbbox()
        if place is None:
            return False
        drawn = picture.crop(place).resize((size, size), Image.Resampling.LANCZOS)
        self.image.paste(drawn, (x, y), drawn)
        return True


def _dates(lang: str, recap: Recap) -> str:
    def written(day: int, month: int) -> str:
        return t(lang, "recap.date", day=day, month=t(lang, f"recap.month{month}"))

    first, last = recap.start, recap.end
    if first == last:
        return written(last.day, last.month)
    return f"{written(first.day, first.month)} – {written(last.day, last.month)}"


def _duration(lang: str, seconds: float | None) -> str:
    if seconds is None:
        return "—"
    if seconds < 60:
        return t(lang, "recap.seconds", n=max(round(seconds), 1))
    minutes = round(seconds / 60)
    if minutes < 60:
        return t(lang, "recap.minutes", n=minutes)
    hours, minutes = divmod(minutes, 60)
    if hours >= 10 or not minutes:
        return t(lang, "recap.hours", h=hours)
    return t(lang, "recap.hours_minutes", h=hours, m=minutes)


def _unit(lang: str, unit: str, n: int) -> str:
    return count(lang, unit, n).removeprefix(number(lang, n)).strip()


def draw(card: Card) -> bytes:
    lang, recap = card.lang, card.recap
    mine, theirs = (drawable(name) or t(lang, "recap.somebody") for name in card.names)
    c = _Canvas()
    full = W - 2 * M

    # the head, with the ghost of the banners looking out from behind the violet block
    ghost = Image.open(ASSETS / "ghost.png").convert("RGB")
    c.image.paste(ghost, (588, 161))
    c.fitted(M + 4, 92, t(lang, "recap.head", dates=_dates(lang, recap)), 38, full - 8, GREY)
    c.fitted(M, 200, t(lang, "recap.and", name=mine).upper(), 104, 610, WHITE, 900, 120)
    c.fitted(M, 346, theirs.upper(), 150, 560, WHITE, 900, 130)

    # how much
    y = 426
    c.box(M, y, full, 306, VIOLET)
    change = recap.change
    c.fitted(M + 36, y + 198, number(lang, recap.total), 218, full - 72 if change is None else 620, WHITE, 900, 136)
    period = t(lang, "recap.in_a_week") if recap.days == 7 else t(lang, "recap.in_days", days=count(lang, "day", recap.days))
    c.text(M + 40, y + 264, f"{_unit(lang, 'message', recap.total)} {period}", 42, WHITE, 600)
    if change is not None:
        label = f"{'+' if change > 0 else '−' if change < 0 else ''}{number(lang, min(abs(change), 9999))}%"
        w = _width(label, 54, 900, 110) + 48
        c.box(W - M - 36 - w, y + 40, w, 84, LIME, 42)
        c.text(W - M - 36 - w / 2, y + 101, label, 54, BLACK, 900, 110, "m")
        for line, text in enumerate(t(lang, "recap.than_before").split("|")):
            c.text(W - M - 40, y + 172 + 38 * line, text, 32, LILAC, to="r")

    # who writes more
    y += 306 + G
    c.box(M, y, full, 190, DARK)
    c.text(M + 36, y + 58, t(lang, "recap.talk"), 34, GREY)
    people = sorted(zip((mine, theirs), recap.written, strict=True), key=lambda person: -person[1])
    more = round(people[0][1] * 100 / recap.total)
    left, space = float(M + 36), full - 72
    for (name, _), share, back, ink in zip(people, (more, 100 - more), (WHITE, VIOLET), (BLACK, WHITE), strict=True):
        w = space * share / 100 - (2 if more < 100 else 0)
        c.box(left, y + 84, w, 74, back, 20)
        percent = _width(f" {share}%", 36, 800)
        if w > percent + 100:
            shown, size, width = _fit(name, 36, w - 48 - percent, 800)
            c.text(left + 24, y + 133, shown, size, ink, 800, width)
            c.text(left + 24 + _width(shown, size, 800, width), y + 133, f" {share}%", 36, ink, 800)
        elif w > percent + 8:
            c.text(left + w / 2, y + 133, f"{share}%", 36, ink, 800, to="m")
        left += w + 4

    # the days
    y += 190 + G
    half = (full - G) // 2
    c.box(M, y, half, 400, DARK)
    best, most = max(recap.by_day, key=lambda one: one[1])
    c.fitted(M + 36, y + 58, t(lang, f"recap.hot{best.weekday()}"), 34, half - 72, GREY)
    for i, (day, written) in enumerate(recap.by_day):
        x, hottest = M + 36 + i * (half - 72 - 48) / 6, day == best
        h = max(written / most * 210, 6)
        c.box(x, y + 328 - h, 48, h, LIME if hottest else VIOLET, 14)
        c.text(x + 24, y + 370, t(lang, f"recap.day{day.weekday()}"), 28, WHITE if hottest else GREY, 600, to="m")
        if hottest:
            label = number(lang, written)
            edge = _width(label, 32, 800) / 2
            c.text(min(max(x + 24, M + 24 + edge), M + half - 24 - edge), y + 314 - h, label, 32, LIME, 800, to="m")

    # the answers
    x = M + half + G
    c.box(x, y, half, 190, DARK)
    c.fitted(x + 36, y + 58, t(lang, "recap.speed"), 34, half - 72, GREY)
    known = [seconds for seconds in recap.speed if seconds is not None]
    for line, (name, seconds) in enumerate(sorted(zip((mine, theirs), recap.speed, strict=True), key=lambda one: one[1] or 10**9)):
        label = _duration(lang, seconds)
        fastest = len(known) == 2 and line == 0
        c.text(x + half - 36, y + 116 + 50 * line, label, 44, LIME if fastest else WHITE, 850, 110, "r")
        c.fitted(x + 36, y + 116 + 50 * line, name, 36, half - 92 - _width(label, 44, 850, 110), WHITE)

    # who begins
    c.box(x, y + 210, half, 190, WHITE)
    c.fitted(x + 36, y + 268, t(lang, "recap.starts"), 34, half - 72, DIM)
    begun = sum(recap.starts)
    if not begun:
        who, detail = t(lang, "recap.nonstop"), ""
    elif recap.starts[0] == recap.starts[1]:
        who, detail = t(lang, "recap.both"), ""
    else:
        who = mine if recap.starts[0] > recap.starts[1] else theirs
        detail = t(lang, "recap.times", n=number(lang, max(recap.starts)), of=number(lang, begun))
    c.text(x + half - 36, y + 350, detail, 30, DIM, 600, to="r")
    c.fitted(x + 36, y + 350, who.upper(), 54, half - 92 - _width(detail, 30, 600), BLACK, 900, 105)

    # three small ones
    y += 400 + G
    third = (full - 2 * G) // 3
    favourite = recap.emoji.most_common(1)
    voices = _unit(lang, "voice", recap.voices)
    if recap.voices:
        voices += t(lang, "recap.voice_time", n=number(lang, max(round(recap.voice_seconds / 60), 1)))
    tiles = (
        (favourite[0][1] if favourite else 0, t(lang, "recap.emoji" if favourite else "recap.no_emoji")),
        (recap.voices, voices),
        (recap.streak, t(lang, "recap.streak", days=_unit(lang, "day", recap.streak))),
    )
    for i, (value, label) in enumerate(tiles):
        x = M + i * (third + G)
        c.box(x, y, third, 190, DARK)
        shift = 94 if i == 0 and favourite and c.emoji(favourite[0][0], x + 32, y + 34, 76) else 0
        c.fitted(x + 32 + shift, y + 92, number(lang, value), 60, third - 64 - shift, WHITE, 900, 110)
        c.fitted(x + 32, y + 156, label, 32, third - 56, GREY)

    # the title
    y += 190 + G
    h = H - y - 104
    key, params = recap.title()
    c.box(M, y, full, h, LIME)
    why = t(lang, f"recap.why.{key}", **{name: number(lang, value) for name, value in params.items()})
    c.fitted(M + 36, y + 58, t(lang, "recap.your_title", why=why), 34, full - 72, BLACK, 600)
    c.fitted(M + 36, y + h - 40, t(lang, f"recap.title.{key}"), 110, full - 72, BLACK, 900, 130)
    c.text(W / 2, H - 42, "@GhostBoxAssistBot", 38, WHITE, 700, 110, "m")

    file = io.BytesIO()
    c.image.save(file, "PNG")
    return file.getvalue()

"""The card of `.recap`: a week of a chat, 1080×1920, drawn with Pillow, still or at any moment of its film (see recap_film)."""

from __future__ import annotations

import io
import json
import math
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageChops, ImageDraw, ImageFont

from app.i18n import count, number, t

if TYPE_CHECKING:
    from app.services.recap_numbers import Recap

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "recap"
EMOJI_FONT = Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf")  # the package fonts-noto-color-emoji (see the Dockerfile)
EMOJI_SIZE = 109  # the only size of its pictures

W, H, M, G = 1080, 1920, 48, 20
BLACK, WHITE, GREY, DARK = (0, 0, 0), (250, 250, 252), (158, 152, 176), (27, 24, 38)
VIOLET, LILAC, LIME, DIM = (123, 77, 238), (196, 176, 255), (214, 255, 77), (95, 90, 110)
Color = tuple[int, int, int]
Area = tuple[int, int, int, int]
GHOST_AREA = (588, 161, 1056, 426)
DONE = 3.8  # seconds: by this moment everything stands in its place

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


@lru_cache(maxsize=512)
def _stamp(text: str, name: str, size: int, weight: int, width: int) -> tuple[Image.Image, int, int]:
    """The letters as a mask, and where it lies from the beginning of the line they stand on. A film has the same ones in every frame."""
    font = _font(name, size, weight, width)
    left, top, right, bottom = (round(edge) for edge in font.getbbox(text, anchor="ls"))
    mask = Image.new("L", (max(right - left, 1) + 4, max(bottom - top, 1) + 4), 0)
    ImageDraw.Draw(mask).text((2 - left, 2 - top), text, font=font, fill=255, anchor="ls")
    return mask, left - 2, top - 2


def smooth(p: float) -> float:
    """Fast at first, slower to the end."""
    return 1 - (1 - min(max(p, 0.0), 1.0)) ** 3


def spring(p: float) -> float:
    """The same, with a small jump over the end."""
    p = min(max(p, 0.0), 1.0) - 1
    return 1 + 2.4 * p**3 + 1.4 * p**2


@cache
def _corners(radius: int) -> Image.Image:
    """A disc with smooth edges: its quarters are the corners of a box."""
    big = Image.new("L", (radius * 8, radius * 8), 0)
    ImageDraw.Draw(big).ellipse((0, 0, radius * 8 - 1, radius * 8 - 1), fill=255)
    return big.resize((radius * 2, radius * 2), Image.Resampling.LANCZOS)


@cache
def _ghost() -> Image.Image:
    return Image.open(ASSETS / "ghost.png").convert("RGB")


@cache
def _emoji(emoji: str, size: int) -> Image.Image | None:
    try:
        font = ImageFont.truetype(str(EMOJI_FONT), EMOJI_SIZE)
    except OSError:
        return None  # a computer without this font: the number stands alone
    picture = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(picture).text((0, 0), emoji, font=font, embedded_color=True)
    place = picture.getbbox()
    return picture.crop(place).resize((size, size), Image.Resampling.LANCZOS) if place else None


class _Canvas:
    def __init__(self) -> None:
        self.down = 0  # how far below its place is what is being drawn
        self.image = Image.new("RGB", (W, H), BLACK)

    @contextmanager
    def coming(self, area: Area, p: float, way: int = 70) -> Iterator[None]:
        """What is drawn inside comes from below and out of the dark: `p` from 0 (not here yet) to 1 (in its place)."""
        if p >= 1:
            yield
            return
        self.down = round(way * (1 - spring(p)))
        place = (area[0], area[1] - 20, area[2], min(area[3] + max(self.down, 0), H))
        before = self.image.crop(place)
        yield
        self.down = 0
        self.image.paste(Image.blend(before, self.image.crop(place), smooth(p * 1.6)), place[:2])

    def text(
        self, x: float, y: float, text: str, size: int, color: Color = WHITE, weight: int = 500, width: int = 100, to: str = "l"
    ) -> None:
        """`y` is the line the letters stand on, `x` their left (l), right (r) end or middle (m)."""
        x -= {"l": 0.0, "r": 1.0, "m": 0.5}[to] * _width(text, size, weight, width)
        for name, part in _runs(text):
            mask, left, top = _stamp(part, name, size, weight, width)
            x0, y0 = round(x) + left, round(y) + top + self.down
            self.image.paste(color, (x0, y0, x0 + mask.width, y0 + mask.height), mask)
            x += _font(name, size, weight, width).getlength(part)

    def fitted(
        self,
        x: float,
        y: float,
        text: str,
        size: int,
        space: float,
        color: Color,
        weight: int = 500,
        width: int = 100,
        now: str | None = None,
    ) -> None:
        """`now`: what to show at this moment instead, with the letters that fit `text`."""
        text, size, width = _fit(text, size, space, weight, width)
        self.text(x, y, now or text, size, color, weight, width)

    def box(self, x: float, y: float, w: float, h: float, color: Color, radius: int = 44) -> None:
        x, y, w, h = round(x), round(y) + self.down, round(w), round(h)
        r = min(radius, w // 2, h // 2)
        if r < 1:
            return
        mask, disc = Image.new("L", (w, h), 255), _corners(r)
        for left, top in ((0, 0), (1, 0), (0, 1), (1, 1)):
            quarter = disc.crop((left * r, top * r, left * r + r, top * r + r))
            mask.paste(quarter, (left * (w - r), top * (h - r)))
        self.image.paste(color, (x, y, x + w, y + h), mask)

    def emoji(self, emoji: str, x: int, y: int, size: int) -> bool:
        drawn = _emoji(emoji, size)
        if drawn is not None:
            self.image.paste(drawn, (x, y + self.down), drawn)
        return drawn is not None


def with_ghost(image: Image.Image, down: int) -> Image.Image:
    """It looks out from behind the violet block, `down` pixels lower than its place."""
    x, y, right, bottom = GHOST_AREA
    behind = Image.new("RGB", (right - x, bottom - y), BLACK)
    behind.paste(_ghost(), (0, down))
    image.paste(ImageChops.lighter(image.crop(GHOST_AREA), behind), (x, y))
    return image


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
    file = io.BytesIO()
    with_ghost(paint(card), 0).save(file, "PNG")
    return file.getvalue()


def ghost_at(moment: float) -> int:
    """How low the ghost is: it comes up and then sways."""
    if moment < 0.95:
        return max(round(265 * (1 - spring((moment - 0.25) / 0.7))), 0)
    return round(8 - 8 * math.cos((moment - 0.95) * math.pi))


def paint(card: Card, at: float = math.inf) -> Image.Image:
    """The card `at` a moment of its film (seconds), without the ghost: it goes on moving when everything else stands."""

    def p(start: float, length: float = 0.5) -> float:
        return min(max((at - start) / length, 0.0), 1.0)

    def counted(value: int, start: float, length: float = 0.9) -> str:
        return number(card.lang, round(value * smooth(p(start, length))))

    lang, recap = card.lang, card.recap
    mine, theirs = (drawable(name) or t(lang, "recap.somebody") for name in card.names)
    c = _Canvas()
    full = W - 2 * M

    # the head, with the ghost of the banners looking out from behind the violet block
    c.fitted(M + 4, 92, t(lang, "recap.head", dates=_dates(lang, recap)), 38, full - 8, GREY)
    c.fitted(M, 200, t(lang, "recap.and", name=mine).upper(), 104, 610, WHITE, 900, 120)
    c.fitted(M, 346, theirs.upper(), 150, 560, WHITE, 900, 130)

    # how much
    y = 426
    c.box(M, y, full, 306, VIOLET)
    change = recap.change
    c.fitted(
        M + 36,
        y + 198,
        number(lang, recap.total),
        218,
        full - 72 if change is None else 620,
        WHITE,
        900,
        136,
        counted(recap.total, 0.1, 1.3),
    )
    period = t(lang, "recap.in_a_week") if recap.days == 7 else t(lang, "recap.in_days", days=count(lang, "day", recap.days))
    c.text(M + 40, y + 264, f"{_unit(lang, 'message', recap.total)} {period}", 42, WHITE, 600)
    if change is not None:
        with c.coming((W - M - 330, y + 20, W - M - 10, y + 230), p(1.1)):
            label = f"{'+' if change > 0 else '−' if change < 0 else ''}{number(lang, min(abs(change), 9999))}%"
            w = _width(label, 54, 900, 110) + 48
            c.box(W - M - 36 - w, y + 40, w, 84, LIME, 42)
            c.text(W - M - 36 - w / 2, y + 101, label, 54, BLACK, 900, 110, "m")
            for line, text in enumerate(t(lang, "recap.than_before").split("|")):
                c.text(W - M - 40, y + 172 + 38 * line, text, 32, LILAC, to="r")

    # who writes more
    y += 306 + G
    with c.coming((M, y, W - M, y + 190), p(0.7)):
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
        shown_part = smooth(p(0.95, 0.9))
        c.box(M + 36 + space * shown_part, y + 84, space * (1 - shown_part), 74, DARK, 1)  # the bars open from left to right

    # the days
    y += 190 + G
    half = (full - G) // 2
    with c.coming((M, y, M + half, y + 400), p(1.1)):
        c.box(M, y, half, 400, DARK)
        best, most = max(recap.by_day, key=lambda one: one[1])
        c.fitted(M + 36, y + 58, t(lang, f"recap.hot{best.weekday()}"), 34, half - 72, GREY)
        for i, (day, written) in enumerate(recap.by_day):
            x, hottest = M + 36 + i * (half - 72 - 48) / 6, day == best
            h = max(written / most * 210 * spring(p(1.4 + 0.08 * i, 0.7)), 6)
            c.box(x, y + 328 - h, 48, h, LIME if hottest else VIOLET, 14)
            c.text(x + 24, y + 370, t(lang, f"recap.day{day.weekday()}"), 28, WHITE if hottest else GREY, 600, to="m")
            if hottest:
                label = counted(written, 1.4 + 0.08 * i, 0.7)
                edge = _width(label, 32, 800) / 2
                c.text(min(max(x + 24, M + 24 + edge), M + half - 24 - edge), y + 314 - h, label, 32, LIME, 800, to="m")

    # the answers
    x = M + half + G
    with c.coming((x, y, W - M, y + 190), p(1.3)):
        c.box(x, y, half, 190, DARK)
        c.fitted(x + 36, y + 58, t(lang, "recap.speed"), 34, half - 72, GREY)
        known = [seconds for seconds in recap.speed if seconds is not None]
        for line, (name, seconds) in enumerate(sorted(zip((mine, theirs), recap.speed, strict=True), key=lambda one: one[1] or 10**9)):
            label = _duration(lang, seconds)
            fastest = len(known) == 2 and line == 0
            c.text(x + half - 36, y + 116 + 50 * line, label, 44, LIME if fastest else WHITE, 850, 110, "r")
            c.fitted(x + 36, y + 116 + 50 * line, name, 36, half - 92 - _width(label, 44, 850, 110), WHITE)

    # who begins
    with c.coming((x, y + 210, W - M, y + 400), p(1.5)):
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
        begins = 2.1 + 0.15 * i
        with c.coming((x, y, x + third, y + 190), p(begins)):
            c.box(x, y, third, 190, DARK)
            shift = 94 if i == 0 and favourite and c.emoji(favourite[0][0], x + 32, y + 34, 76) else 0
            c.fitted(x + 32 + shift, y + 92, number(lang, value), 60, third - 64 - shift, WHITE, 900, 110, counted(value, begins + 0.1))
            c.fitted(x + 32, y + 156, label, 32, third - 56, GREY)

    # the title
    y += 190 + G
    h = H - y - 104
    key, params = recap.title()
    why = t(lang, f"recap.why.{key}", **{name: number(lang, value) for name, value in params.items()})
    with c.coming((M, y, W - M, y + h), p(3.1, 0.6), 60):
        c.box(M, y, full, h, LIME)
        c.fitted(M + 36, y + 58, t(lang, "recap.your_title", why=why), 34, full - 72, BLACK, 600)
        c.fitted(M + 36, y + h - 40, t(lang, f"recap.title.{key}"), 110, full - 72, BLACK, 900, 130)
    c.text(W / 2, H - 42, "@GhostBoxAssistBot", 38, WHITE, 700, 110, "m")
    return c.image

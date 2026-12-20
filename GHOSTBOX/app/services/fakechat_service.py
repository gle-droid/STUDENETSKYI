"""`.fakechat`: render a joke chat screenshot with Pillow.

Every image carries a burned-in "joke imitation" watermark and is sent with a caption
saying it is not a real conversation — the feature is for jokes, not for fake evidence.
"""

from __future__ import annotations

import io
import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

MAX_MESSAGES = 30
MAX_MESSAGE_LENGTH = 500
MAX_NAME_LENGTH = 40
MAX_AVATAR_BYTES = 5 * 1024 * 1024

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
]
BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
]
EMOJI_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    "/usr/share/fonts/noto/NotoColorEmoji.ttf",
]
EMOJI_BITMAP_SIZE = 109  # NotoColorEmoji only has bitmap strikes at this size

LINE_RE = re.compile(r"^\s*(?:\[(\d{1,2}):(\d{2})\]\s*)?([12])\s*[:：]\s?(.*)$")
EMOJI_RE = re.compile(
    "(?:[\U0001F1E6-\U0001F1FF]{2})|(?:[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF\U0001F1E6-\U0001F1FF]"
    "[\U0001F3FB-\U0001F3FF\uFE0F\u20E3]*"
    "(?:\u200D[\U0001F000-\U0001FAFF\U00002600-\U000027BF][\U0001F3FB-\U0001F3FF\uFE0F]*)*)"
)

THEMES = {
    "dark": {
        "bg": (17, 22, 28),
        "header": (27, 33, 40),
        "header_text": (235, 238, 240),
        "header_sub": (130, 142, 152),
        "in": (36, 44, 52),
        "out": (43, 82, 120),
        "text": (232, 236, 239),
        "time": (150, 162, 172),
        "time_out": (170, 196, 222),
        "watermark": (255, 255, 255, 70),
        "band": (10, 13, 17),
        "band_text": (200, 205, 210),
    },
    "light": {
        "bg": (226, 232, 238),
        "header": (255, 255, 255),
        "header_text": (25, 29, 33),
        "header_sub": (120, 130, 140),
        "in": (255, 255, 255),
        "out": (222, 244, 208),
        "text": (24, 28, 32),
        "time": (140, 150, 160),
        "time_out": (100, 150, 100),
        "watermark": (0, 0, 0, 55),
        "band": (40, 44, 48),
        "band_text": (235, 238, 240),
    },
}
AVATAR_COLORS = [(192, 80, 77), (79, 129, 189), (155, 187, 89), (128, 100, 162), (247, 150, 70), (75, 172, 198)]


class FakechatError(ValueError):
    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


@dataclass(frozen=True)
class FakeMessage:
    side: int  # 1 = left (partner), 2 = right ("me")
    text: str
    time: str | None = None


@dataclass
class FakechatSpec:
    name1: str
    name2: str
    theme: str = "dark"
    avatar1: bytes | None = None
    avatar2: bytes | None = None
    messages: list[FakeMessage] = field(default_factory=list)
    watermark: str = "JOKE IMITATION"


def validate_name(raw: str) -> str:
    name = " ".join(raw.split())
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        raise FakechatError("fakechat.name_invalid")
    return name


def parse_messages(raw: str) -> list[FakeMessage]:
    """Parse lines like `1: hi`, `[14:32] 2: hello`; other lines continue the previous message."""
    messages: list[FakeMessage] = []
    for line in raw.splitlines():
        match = LINE_RE.match(line)
        if match:
            hour, minute, side, text = match.groups()
            time = None
            if hour is not None and int(hour) < 24 and int(minute) < 60:
                time = f"{int(hour):02d}:{minute}"
            messages.append(FakeMessage(int(side), text.strip(), time))
        elif messages and line.strip():
            last = messages[-1]
            messages[-1] = FakeMessage(last.side, (last.text + "\n" + line.strip()).strip(), last.time)
    messages = [m for m in messages if m.text]
    if not messages:
        raise FakechatError("fakechat.messages_invalid")
    if len(messages) > MAX_MESSAGES:
        raise FakechatError("fakechat.too_many")
    for index, message in enumerate(messages, start=1):
        if len(message.text) > MAX_MESSAGE_LENGTH:
            raise FakechatError("fakechat.too_long", index=index)
    return messages


def fill_times(messages: list[FakeMessage], now: datetime) -> list[FakeMessage]:
    """Give messages without a time a plausible increasing time.

    Explicit times are kept; missing ones continue from the previous message (or, if the
    conversation starts without times, from a moment shortly before `now`).
    """
    if all(m.time for m in messages):
        return messages
    rng = random.Random(len(messages))
    current = now - timedelta(minutes=2 * len(messages))
    result = []
    for message in messages:
        if message.time:
            hour, minute = map(int, message.time.split(":"))
            current = current.replace(hour=hour, minute=minute)
            result.append(message)
            continue
        current += timedelta(minutes=rng.randint(0, 2))
        result.append(FakeMessage(message.side, message.text, current.strftime("%H:%M")))
    return result


def _first_existing(candidates: list[str], configured: Path | None) -> str | None:
    if configured and Path(configured).is_file():
        return str(configured)
    for candidate in candidates:
        if Path(candidate).is_file():
            return candidate
    return None


@lru_cache(maxsize=32)
def _font(path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if path is None:
        return ImageFont.load_default(size=size)
    return ImageFont.truetype(path, size)


class FakechatRenderer:
    SCALE = 2
    WIDTH = 540

    def __init__(
        self, font_path: Path | None = None, bold_path: Path | None = None, emoji_path: Path | None = None
    ) -> None:
        self.font_path = _first_existing(FONT_CANDIDATES, font_path)
        self.bold_path = _first_existing(BOLD_CANDIDATES, bold_path) or self.font_path
        self.emoji_path = _first_existing(EMOJI_CANDIDATES, emoji_path)
        self._emoji_cache: dict[tuple[str, int], Image.Image] = {}

    # ------------------------------------------------------------------ text runs
    def _px(self, value: float) -> int:
        return int(round(value * self.SCALE))

    def _runs(self, text: str) -> list[tuple[str, bool]]:
        runs: list[tuple[str, bool]] = []
        position = 0
        if self.emoji_path is None:
            return [(text, False)] if text else []
        for match in EMOJI_RE.finditer(text):
            if match.start() > position:
                runs.append((text[position : match.start()], False))
            runs.append((match.group(0), True))
            position = match.end()
        if position < len(text):
            runs.append((text[position:], False))
        return runs

    def _emoji_image(self, emoji: str, height: int) -> Image.Image | None:
        key = (emoji, height)
        cached = self._emoji_cache.get(key)
        if cached is not None:
            return cached
        font = _font(self.emoji_path, EMOJI_BITMAP_SIZE)
        try:
            box = font.getbbox(emoji)
        except (OSError, ValueError):
            return None
        width, full_height = max(1, box[2] - box[0]), max(1, box[3] - box[1])
        canvas = Image.new("RGBA", (width + 8, full_height + 8), (0, 0, 0, 0))
        ImageDraw.Draw(canvas).text((4 - box[0], 4 - box[1]), emoji, font=font, embedded_color=True)
        canvas = canvas.crop(canvas.getbbox() or (0, 0, canvas.width, canvas.height))
        ratio = height / max(1, canvas.height)
        image = canvas.resize((max(1, int(canvas.width * ratio)), height), Image.LANCZOS)
        if len(self._emoji_cache) > 512:
            self._emoji_cache.clear()
        self._emoji_cache[key] = image
        return image

    def _token_width(self, token: str, is_emoji: bool, font: ImageFont.FreeTypeFont, emoji_h: int) -> int:
        if is_emoji:
            image = self._emoji_image(token, emoji_h)
            return image.width + 2 if image else int(font.getlength("?"))
        return int(font.getlength(token))

    def _wrap(self, text: str, font: ImageFont.FreeTypeFont, max_width: int, emoji_h: int) -> list[list[tuple[str, bool]]]:
        """Greedy word wrap that keeps emoji runs intact and breaks very long words."""
        lines: list[list[tuple[str, bool]]] = []
        for paragraph in text.split("\n"):
            tokens: list[tuple[str, bool]] = []
            for chunk, is_emoji in self._runs(paragraph):
                if is_emoji:
                    tokens.append((chunk, True))
                else:
                    tokens.extend((part, False) for part in re.split(r"(\s+)", chunk) if part)
            line: list[tuple[str, bool]] = []
            width = 0
            for token, is_emoji in tokens:
                token_width = self._token_width(token, is_emoji, font, emoji_h)
                if not is_emoji and token_width > max_width:
                    for char in token:  # break an over-long word
                        char_width = int(font.getlength(char))
                        if width + char_width > max_width and line:
                            lines.append(line)
                            line, width = [], 0
                        line.append((char, False))
                        width += char_width
                    continue
                if width + token_width > max_width and line:
                    lines.append(line)
                    line, width = [], 0
                    if not is_emoji and token.isspace():
                        continue
                line.append((token, is_emoji))
                width += token_width
            lines.append(line)
        return lines

    def _line_width(self, line: list[tuple[str, bool]], font: ImageFont.FreeTypeFont, emoji_h: int) -> int:
        return sum(self._token_width(t, e, font, emoji_h) for t, e in line)

    def _draw_line(
        self,
        image: Image.Image,
        draw: ImageDraw.ImageDraw,
        xy: tuple[int, int],
        line: list[tuple[str, bool]],
        font: ImageFont.FreeTypeFont,
        fill: tuple[int, ...],
        emoji_h: int,
        line_h: int,
    ) -> None:
        x, y = xy
        for token, is_emoji in line:
            if is_emoji:
                emoji = self._emoji_image(token, emoji_h)
                if emoji is not None:
                    image.paste(emoji, (x, y + (line_h - emoji_h) // 2), emoji)
                    x += emoji.width + 2
                    continue
                token = "?"
            draw.text((x, y), token, font=font, fill=fill)
            x += int(font.getlength(token))

    # ------------------------------------------------------------------ avatars
    def _avatar(self, data: bytes | None, name: str, size: int) -> Image.Image:
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        if data:
            try:
                with Image.open(io.BytesIO(data)) as source:
                    source.draft("RGB", (size * 2, size * 2))
                    picture = ImageOps.fit(source.convert("RGB"), (size, size), Image.LANCZOS)
                avatar = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                avatar.paste(picture, (0, 0), mask)
                return avatar
            except (OSError, ValueError, Image.DecompressionBombError):
                pass
        color = AVATAR_COLORS[sum(map(ord, name)) % len(AVATAR_COLORS)]
        avatar = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        circle = Image.new("RGBA", (size, size), color + (255,))
        avatar.paste(circle, (0, 0), mask)
        letters = "".join(p[0] for p in name.split()[:2] if p).upper() or "?"
        font = _font(self.bold_path, int(size * 0.4))
        draw = ImageDraw.Draw(avatar)
        box = draw.textbbox((0, 0), letters, font=font)
        draw.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]), letters,
                  font=font, fill=(255, 255, 255))
        return avatar

    # ------------------------------------------------------------------ render
    def render(self, spec: FakechatSpec) -> bytes:
        theme = THEMES.get(spec.theme, THEMES["dark"])
        px = self._px
        width = px(self.WIDTH)
        font = _font(self.font_path, px(15))
        small = _font(self.font_path, px(11))
        bold = _font(self.bold_path, px(16))
        name_font = _font(self.bold_path, px(13))
        line_h = px(20)
        emoji_h = px(18)
        padding = px(10)
        bubble_max = int(width * 0.72)
        header_h = px(60)
        band_h = px(30)

        layouts = []
        y = header_h + px(12)
        previous_side = None
        for message in spec.messages:
            lines = self._wrap(message.text, font, bubble_max - 2 * padding, emoji_h)
            time_w = int(small.getlength(message.time or "")) + px(8)
            text_w = max((self._line_width(line, font, emoji_h) for line in lines), default=0)
            last_w = self._line_width(lines[-1], font, emoji_h) if lines else 0
            extra_line = last_w + time_w > bubble_max - 2 * padding
            bubble_w = min(bubble_max, max(text_w, last_w + time_w if not extra_line else time_w) + 2 * padding)
            bubble_w = max(bubble_w, time_w + 2 * padding)
            bubble_h = len(lines) * line_h + 2 * padding - px(2) + (px(14) if extra_line else 0)
            gap = px(4) if previous_side == message.side else px(10)
            y += gap
            layouts.append((message, lines, bubble_w, bubble_h, y, extra_line))
            y += bubble_h
            previous_side = message.side
        height = y + px(16) + band_h

        image = Image.new("RGB", (width, height), theme["bg"])
        draw = ImageDraw.Draw(image)

        # Header: partner name and avatar
        draw.rectangle((0, 0, width, header_h), fill=theme["header"])
        avatar_size = px(40)
        header_avatar = self._avatar(spec.avatar1, spec.name1, avatar_size)
        image.paste(header_avatar, (px(14), px(10)), header_avatar)
        draw.text((px(64), px(12)), spec.name1, font=bold, fill=theme["header_text"])
        draw.text((px(64), px(34)), "online", font=small, fill=theme["header_sub"])

        small_avatar = px(30)
        for message, lines, bubble_w, bubble_h, top, extra_line in layouts:
            outgoing = message.side == 2
            if outgoing:
                x0 = width - px(12) - small_avatar - px(8) - bubble_w
                avatar = self._avatar(spec.avatar2, spec.name2, small_avatar)
                image.paste(avatar, (width - px(12) - small_avatar, top + bubble_h - small_avatar), avatar)
            else:
                x0 = px(12) + small_avatar + px(8)
                avatar = self._avatar(spec.avatar1, spec.name1, small_avatar)
                image.paste(avatar, (px(12), top + bubble_h - small_avatar), avatar)
            fill = theme["out"] if outgoing else theme["in"]
            draw.rounded_rectangle((x0, top, x0 + bubble_w, top + bubble_h), radius=px(12), fill=fill)
            ty = top + padding - px(2)
            for line in lines:
                self._draw_line(image, draw, (x0 + padding, ty), line, font, theme["text"], emoji_h, line_h)
                ty += line_h
            if message.time:
                time_w = int(small.getlength(message.time))
                draw.text(
                    (x0 + bubble_w - padding - time_w, top + bubble_h - padding - px(10)),
                    message.time,
                    font=small,
                    fill=theme["time_out"] if outgoing else theme["time"],
                )

        # Burned-in "joke imitation" marks: a diagonal watermark and a footer band.
        band_text = spec.watermark
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        mark_font = _font(self.bold_path, px(22))
        mark_w = int(mark_font.getlength(band_text))
        tile = Image.new("RGBA", (mark_w + px(20), px(40)), (0, 0, 0, 0))
        ImageDraw.Draw(tile).text((px(10), px(6)), band_text, font=mark_font, fill=theme["watermark"])
        tile = tile.rotate(25, expand=True)
        step_y = max(px(160), tile.height)
        for row, ty in enumerate(range(header_h, height - band_h, step_y)):
            offset = (row % 2) * tile.width // 2
            for tx in range(-offset, width, tile.width + px(40)):
                src_x = max(-tx, 0)
                if src_x < tile.width:
                    overlay.alpha_composite(tile, (max(tx, 0), ty), (src_x, 0))
        image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, height - band_h, width, height), fill=theme["band"])
        text_w = int(name_font.getlength(band_text))
        draw.text(((width - text_w) / 2, height - band_h + px(8)), band_text, font=name_font, fill=theme["band_text"])

        out = io.BytesIO()
        image.save(out, format="PNG", optimize=True)
        return out.getvalue()

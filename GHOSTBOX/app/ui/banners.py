"""Banner pictures shown above every menu screen (like a header image in a bot menu).

Banners are drawn once with Pillow into `storage/banners/` and uploaded to Telegram on
first use; after that the Telegram `file_id` is reused, so switching screens is instant.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.ui.fonts import BOLD_CANDIDATES, EMOJI_BITMAP_SIZE, EMOJI_CANDIDATES, FONT_CANDIDATES, first_font

logger = logging.getLogger(__name__)

WIDTH, HEIGHT = 1280, 640


@dataclass(frozen=True)
class BannerSpec:
    key: str
    title_ru: str
    title_en: str
    emoji: str
    accent: tuple[int, int, int]


BANNERS: dict[str, BannerSpec] = {
    spec.key: spec
    for spec in (
        BannerSpec("main", "Главное\nменю", "Main\nmenu", "👻", (150, 92, 255)),
        BannerSpec("functions", "Функции", "Features", "🧩", (64, 196, 200)),
        BannerSpec("automation", "Автоматизация", "Automation", "⚙️", (64, 196, 200)),
        BannerSpec("ai", "ИИ и\nгенерация", "AI &\ngeneration", "🧠", (70, 140, 255)),
        BannerSpec("humor", "Юмор", "Humor", "😈", (255, 86, 86)),
        BannerSpec("messages", "Сообщения\nи архивы", "Messages\n& archives", "🗂", (255, 176, 46)),
        BannerSpec("tools", "Инструменты", "Tools", "🧰", (130, 150, 190)),
        BannerSpec("settings", "Настройки", "Settings", "⚙️", (120, 132, 160)),
        BannerSpec("business", "Как\nподключить", "How to\nconnect", "🔗", (40, 170, 255)),
        BannerSpec("ai_settings", "Настройки\nИИ", "AI\nsettings", "🤖", (70, 140, 255)),
        BannerSpec("help", "Помощь", "Help", "📖", (255, 205, 60)),
        BannerSpec("profile", "Мой\nпрофиль", "My\nprofile", "👤", (236, 90, 170)),
        BannerSpec("privacy", "Приватность", "Privacy", "🔒", (120, 132, 160)),
        BannerSpec("archive", "Архив\nчата", "Chat\narchive", "📦", (255, 176, 46)),
        BannerSpec("tasks", "Активные\nзадачи", "Active\ntasks", "⏱", (64, 196, 200)),
        BannerSpec("pro", "GHOSTBOX\nPro", "GHOSTBOX\nPro", "👑", (255, 196, 40)),
        BannerSpec("admin", "Админка", "Admin", "📊", (64, 196, 200)),
        BannerSpec("donate", "Поддержать\nпроект", "Support\nthe project", "💛", (255, 196, 40)),
        BannerSpec("subscribe", "Подпишись\nна канал", "Join\nthe channel", "📢", (40, 170, 255)),
    )
}


@lru_cache(maxsize=16)
def _font(path: str | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size=size)


def _ghost(size: int, accent: tuple[int, int, int]) -> Image.Image:
    """A friendly ghost drawn at 4x and scaled down for smooth edges."""
    scale = 4
    s = size * scale
    layer = Image.new("RGBA", (s, int(s * 1.15)), (0, 0, 0, 0))
    mask = Image.new("L", layer.size, 0)
    m = ImageDraw.Draw(mask)
    body_left, body_right = int(s * 0.1), int(s * 0.9)
    m.ellipse((body_left, 0, body_right, int(s * 0.8)), fill=255)
    m.rectangle((body_left, int(s * 0.4), body_right, int(s * 0.95)), fill=255)
    waves = 4
    wave_w = (body_right - body_left) / waves
    for i in range(waves):
        x0 = body_left + i * wave_w
        m.ellipse((x0, int(s * 0.95) - wave_w / 2, x0 + wave_w, int(s * 0.95) + wave_w / 2), fill=255 if i % 2 == 0 else 0)
    # body shading: light top, accent-tinted bottom
    shade = Image.new("RGBA", layer.size)
    sd = ImageDraw.Draw(shade)
    top, bottom = (246, 244, 255), tuple(int(255 * 0.55 + c * 0.45) for c in accent)
    for y in range(layer.size[1]):
        k = y / layer.size[1]
        color = tuple(int(top[i] * (1 - k) + bottom[i] * k) for i in range(3))
        sd.line((0, y, layer.size[0], y), fill=color + (255,))
    layer.paste(shade, (0, 0), mask)
    d = ImageDraw.Draw(layer)
    eye_w, eye_h = int(s * 0.12), int(s * 0.17)
    for cx in (int(s * 0.36), int(s * 0.64)):
        d.ellipse((cx - eye_w // 2, int(s * 0.3), cx + eye_w // 2, int(s * 0.3) + eye_h), fill=(24, 20, 40, 255))
        d.ellipse((cx - eye_w // 5, int(s * 0.33), cx + eye_w // 8, int(s * 0.33) + eye_h // 4), fill=(255, 255, 255, 230))
    for cx in (int(s * 0.27), int(s * 0.73)):
        d.ellipse((cx - s * 0.05, s * 0.5, cx + s * 0.05, s * 0.55), fill=accent + (110,))
    d.arc((int(s * 0.44), int(s * 0.47), int(s * 0.56), int(s * 0.57)), 20, 160, fill=(24, 20, 40, 255), width=int(s * 0.015))
    return layer.resize((size, int(size * 1.15)), Image.LANCZOS)


def _emoji(char: str, height: int, emoji_font: str | None) -> Image.Image | None:
    if emoji_font is None:
        return None
    font = _font(emoji_font, EMOJI_BITMAP_SIZE)
    canvas = Image.new("RGBA", (EMOJI_BITMAP_SIZE * 2, EMOJI_BITMAP_SIZE * 2), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).text((10, 10), char, font=font, embedded_color=True)
    box = canvas.getbbox()
    if box is None:
        return None
    canvas = canvas.crop(box)
    ratio = height / canvas.height
    return canvas.resize((max(1, int(canvas.width * ratio)), height), Image.LANCZOS)


def _background(accent: tuple[int, int, int]) -> Image.Image:
    """GHOSTBOX theme: violet night, a faint dot grid and fog drifting at the bottom."""
    base = Image.new("RGB", (WIDTH, HEIGHT))
    top, bottom = (14, 11, 26), (6, 6, 10)
    draw = ImageDraw.Draw(base)
    for y in range(HEIGHT):
        k = y / HEIGHT
        draw.line((0, y, WIDTH, y), fill=tuple(int(top[i] * (1 - k) + bottom[i] * k) for i in range(3)))
    image = base.convert("RGBA")

    dots = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    d = ImageDraw.Draw(dots)
    for x in range(24, WIDTH, 48):
        for y in range(24, HEIGHT, 48):
            d.ellipse((x - 1.5, y - 1.5, x + 1.5, y + 1.5), fill=(255, 255, 255, 14))
    image = Image.alpha_composite(image, dots)

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((740, 60, 1200, 580), fill=accent + (125,))
    g.ellipse((-260, -260, 420, 260), fill=(139, 92, 246, 55))  # the brand violet, top left on every banner
    image = Image.alpha_composite(image, glow.filter(ImageFilter.GaussianBlur(100)))

    fog = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    f = ImageDraw.Draw(fog)
    for x, y, w, h, a in ((-120, 560, 700, 160, 26), (420, 590, 760, 150, 22), (900, 570, 600, 170, 28)):
        f.ellipse((x, y, x + w, y + h), fill=(220, 214, 255, a))
    return Image.alpha_composite(image, fog.filter(ImageFilter.GaussianBlur(36)))


def render_banner(spec: BannerSpec, lang: str, bot_username: str | None) -> Image.Image:
    font_path, bold_path, emoji_path = first_font(FONT_CANDIDATES), first_font(BOLD_CANDIDATES), first_font(EMOJI_CANDIDATES)
    image = _background(spec.accent)

    # sparkles
    sparkle = ImageDraw.Draw(image)
    for x, y, r in ((800, 120, 7), (1150, 170, 5), (1110, 500, 6), (760, 470, 4), (1190, 330, 3)):
        sparkle.polygon([(x, y - r * 3), (x + r, y), (x, y + r * 3), (x - r, y)], fill=spec.accent + (230,))
        sparkle.polygon([(x - r * 3, y), (x, y - r), (x + r * 3, y), (x, y + r)], fill=spec.accent + (230,))

    ghost = _ghost(300, spec.accent)
    image.alpha_composite(ghost, (820, 140))
    badge = _emoji(spec.emoji, 120, emoji_path)
    if badge is not None and spec.emoji != "👻":
        image.alpha_composite(badge, (1060, 380))

    # wordmark: a small ghost + GHOSTBOX, the same on every screen
    image.alpha_composite(_ghost(40, (139, 92, 246)), (88, 62))
    draw = ImageDraw.Draw(image)
    draw.text((140, 66), "GHOSTBOX", font=_font(bold_path, 38), fill=(236, 233, 248))

    title = spec.title_en if lang == "en" else spec.title_ru
    lines = title.split("\n")
    size = 96 if max(len(line) for line in lines) <= 10 else 80
    title_font = _font(bold_path, size)
    y = 320 - (len(lines) * (size + 14)) // 2
    for line in lines:
        draw.text((88, y), line, font=title_font, fill=(255, 255, 255))
        y += size + 14
    draw.rounded_rectangle((90, y + 26, 210, y + 38), radius=6, fill=spec.accent)
    if bot_username:
        footer_font = _font(font_path, 32)
        draw.polygon([(90, 560), (122, 546), (104, 578)], fill=(200, 196, 220))
        draw.text((136, 540), f"t.me/{bot_username}", font=footer_font, fill=(200, 196, 220))
    return image.convert("RGB")


class BannerStore:
    """Rendered banner files on disk plus their Telegram file_ids once uploaded."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._file_ids: dict[tuple[str, str], str] = {}
        self._drawing = asyncio.Lock()
        self.bot_username: str | None = None

    async def path(self, key: str, lang: str) -> Path:
        """The picture's file. A missing one is drawn first: 0.1 s of work, so it is done in a thread."""
        spec = BANNERS.get(key) or BANNERS["main"]
        lang = "en" if lang == "en" else "ru"
        path = self.directory / f"v2_{spec.key}_{lang}_{self.bot_username or 'bot'}.jpg"
        if not path.is_file():
            async with self._drawing:
                if not path.is_file():
                    await asyncio.to_thread(self._draw, spec, lang, path)
        return path

    def _draw(self, spec: BannerSpec, lang: str, path: Path) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        try:
            render_banner(spec, lang, self.bot_username).save(tmp, format="JPEG", quality=90)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    def file_id(self, key: str, lang: str) -> str | None:
        return self._file_ids.get((key, "en" if lang == "en" else "ru"))

    def remember(self, key: str, lang: str, file_id: str) -> None:
        self._file_ids[(key, "en" if lang == "en" else "ru")] = file_id

    def forget(self, key: str, lang: str) -> None:
        self._file_ids.pop((key, "en" if lang == "en" else "ru"), None)

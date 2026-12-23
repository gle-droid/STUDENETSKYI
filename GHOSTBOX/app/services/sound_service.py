"""`.sound`: meme sounds sent as voice messages. Every user builds their own set.

A sound is added from a Myinstants link (the bot downloads the mp3 and converts it to a
voice message with ffmpeg) or by replying `.sound add name` to a voice/audio message.
GHOSTBOX ships no sounds of its own: most clips on such sites are cut from films and songs,
so each user adds what they want for themselves, and it stays in their set only.

Downloads are restricted to myinstants.com over https, with size, length and time limits.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
from urllib.parse import urljoin, urlparse

import httpx
from aiogram import Bot
from aiogram.exceptions import TelegramEntityTooLarge
from aiogram.types import BufferedInputFile, Message

from app.integrations.telegram import call_with_retry, download_file
from app.services.settings_service import Prefs, SettingsService

logger = logging.getLogger(__name__)

ALLOWED_HOSTS = {"myinstants.com", "www.myinstants.com"}
MAX_SOUNDS = 30
MAX_DOWNLOAD = 3 * 1024 * 1024  # bytes of mp3 / page
MAX_SECONDS = 20  # longer clips are cut
NAME_RE = re.compile(r"^[\w-]+( [\w-]+)*$", re.UNICODE)
MAX_NAME = 32
MP3_RE = re.compile(r"""['"](/media/sounds/[^'"\s<>]+?\.mp3)['"]""")
AUDIO_FORMATS = "mp3,ogg,mov,wav,flac,aac,matroska"  # ffmpeg opens nothing else: no playlists that point to other files
_ffmpeg_slots = asyncio.Semaphore(2)  # a flood of `.sound add` waits instead of eating the server's memory


class SoundError(Exception):
    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


def valid_name(name: str) -> str | None:
    """Normalise a sound name: lower case, ё → е, single spaces; None if it is not a valid name."""
    name = " ".join(name.lower().replace("ё", "е").split())
    return name if 0 < len(name) <= MAX_NAME and NAME_RE.match(name) else None


def check_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
        raise SoundError("sound.bad_link")
    return parsed.geturl()


async def _check_request(request: httpx.Request) -> None:
    """Runs before every request, redirects included: the bot never contacts another host."""
    check_url(str(request.url))


async def to_voice(data: bytes) -> bytes:
    """Convert any audio to an OGG/Opus voice message (mono, ≤ MAX_SECONDS)."""
    if shutil.which("ffmpeg") is None:
        raise SoundError("sound.no_ffmpeg")
    args = ["ffmpeg", "-v", "error", "-threads", "1", "-protocol_whitelist", "pipe", "-format_whitelist", AUDIO_FORMATS]
    args += ["-i", "pipe:0", "-t", str(MAX_SECONDS), "-vn", "-ac", "1", "-ar", "48000"]
    args += ["-c:a", "libopus", "-b:a", "48k", "-f", "ogg", "pipe:1"]
    async with _ffmpeg_slots:
        process = await asyncio.create_subprocess_exec(
            *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            out, err = await asyncio.wait_for(process.communicate(data), timeout=30)
        except TimeoutError:
            raise SoundError("sound.convert_failed") from None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    if process.returncode != 0 or len(out) < 100:
        logger.info("ffmpeg failed: %s", err[:200])
        raise SoundError("sound.convert_failed")
    return out


def _unpack(saved: list[str] | None) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in saved or []:
        name, _, file_id = item.partition("\t")
        if name and file_id:
            result[name] = file_id
    return result


def _pack(sounds: dict[str, str]) -> list[str]:
    return [f"{name}\t{file_id}" for name, file_id in sounds.items()]


def _check_room(sounds: dict[str, str], name: str) -> None:
    if name not in sounds and len(sounds) >= MAX_SOUNDS:
        raise SoundError("sound.full", max=MAX_SOUNDS)


class SoundService:
    def __init__(self, bot: Bot, settings: SettingsService, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.bot = bot
        self.settings = settings
        self._client = httpx.AsyncClient(
            timeout=15.0,
            transport=transport,
            follow_redirects=True,
            headers={"User-Agent": "GHOSTBOX-bot"},
            event_hooks={"request": [_check_request]},
        )

    async def close(self) -> None:
        await self._client.aclose()

    # --- the user's set: "name\tfile_id" strings in the sound.custom setting

    def sounds(self, prefs: Prefs) -> dict[str, str]:
        return _unpack(prefs.get("sound.custom"))

    async def _save(self, user_id: int, name: str, file_id: str) -> None:
        def with_new(saved: list[str]) -> list[str]:
            current = _unpack(saved)
            _check_room(current, name)
            current[name] = file_id
            return _pack(current)

        await self.settings.change(user_id, "sound.custom", with_new)

    async def delete(self, user_id: int, name: str) -> bool:
        removed: list[str] = []

        def without(saved: list[str]) -> list[str]:
            current = _unpack(saved)
            if name in current:
                removed.append(current.pop(name))
            return _pack(current)

        await self.settings.change(user_id, "sound.custom", without)
        return bool(removed)

    async def clear(self, user_id: int) -> int:
        cleared: dict[str, str] = {}

        def nothing(saved: list[str]) -> list[str]:
            cleared.update(_unpack(saved))
            return []

        await self.settings.change(user_id, "sound.custom", nothing)
        return len(cleared)

    # --- adding

    async def _get(self, url: str) -> bytes:
        try:
            async with self._client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise SoundError("sound.download_failed")
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_DOWNLOAD:
                        raise SoundError("sound.too_big")
                    chunks.append(chunk)
                return b"".join(chunks)
        except httpx.HTTPError as exc:
            logger.info("sound download failed: %s", type(exc).__name__)
            raise SoundError("sound.download_failed") from None

    async def download_from_link(self, url: str) -> bytes:
        url = check_url(url)
        if urlparse(url).path.lower().endswith(".mp3"):
            return await self._get(url)
        page = (await self._get(url)).decode("utf-8", errors="replace")
        match = MP3_RE.search(page)
        if match is None:
            raise SoundError("sound.no_sound_on_page")
        return await self._get(urljoin(url, match.group(1)))

    async def _upload(self, owner_telegram_id: int, name: str, voice: bytes, caption: str) -> str:
        sent = await call_with_retry(
            lambda: self.bot.send_voice(
                chat_id=owner_telegram_id, voice=BufferedInputFile(voice, filename=f"{name}.ogg"), caption=caption, parse_mode="HTML"
            )
        )
        if sent.voice is None:
            raise SoundError("sound.convert_failed")
        return sent.voice.file_id

    async def add_from_link(self, user_id: int, owner_telegram_id: int, name: str, url: str, caption: str) -> None:
        _check_room(self.sounds(await self.settings.prefs(user_id)), name)  # before the work, and once more when it is saved
        voice = await to_voice(await self.download_from_link(url))
        file_id = await self._upload(owner_telegram_id, name, voice, caption)
        await self._save(user_id, name, file_id)

    async def add_from_message(self, user_id: int, owner_telegram_id: int, name: str, message: Message, caption: str) -> None:
        if message.voice is not None:
            await self._save(user_id, name, message.voice.file_id)
            return
        media = next((getattr(message, kind) for kind in ("audio", "video_note", "video", "document") if getattr(message, kind)), None)
        if media is None:
            raise SoundError("sound.reply_not_audio")
        _check_room(self.sounds(await self.settings.prefs(user_id)), name)
        try:
            buffer = await download_file(self.bot, media.file_id, max_size=MAX_DOWNLOAD)
        except TelegramEntityTooLarge:
            raise SoundError("sound.too_big") from None
        if buffer is None:
            raise SoundError("sound.download_failed")
        voice = await to_voice(buffer.read())
        file_id = await self._upload(owner_telegram_id, name, voice, caption)
        await self._save(user_id, name, file_id)

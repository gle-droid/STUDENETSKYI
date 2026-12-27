"""What `.say` and `.mic` share: a voice or round video of the owner is downloaded, changed by ffmpeg and sent back in its place.

The files live in a temporary folder while the work goes on and are not kept.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from weakref import WeakValueDictionary

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramEntityTooLarge
from aiogram.types import FSInputFile, Message, MessageOriginUser, ReplyParameters

from app.integrations.telegram import UPLOAD_TIMEOUT, ChatSender, call_with_retry, download_file

logger = logging.getLogger(__name__)

MAX_SECONDS = 60  # Telegram: a video message is up to a minute long
SIZE = 480  # the side of a round video


class ClipError(Exception):
    """`reason` is the end of the text for the person: `say.<reason>` or `mic.<reason>`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def is_own(message: Message, telegram_id: int) -> bool:
    """Recorded by this person: not by the other one and not forwarded from somebody else."""
    origin = message.forward_origin
    if origin is not None and not (isinstance(origin, MessageOriginUser) and origin.sender_user.id == telegram_id):
        return False
    return message.from_user is not None and message.from_user.id == telegram_id


class ClipMaker:
    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self.slot = asyncio.Semaphore(1)  # a video takes the whole processor for some seconds: the others wait their turn
        self.turns: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()  # a person's clips come in the order of recording

    @asynccontextmanager
    async def turn(self, user_id: int, *, wait: bool) -> AsyncIterator[None]:
        """One clip of a person at a time. `wait`: after those that are being made already."""
        lock = self.turns.setdefault(user_id, asyncio.Lock())
        if lock.locked() and not wait:
            raise ClipError("busy")
        async with lock:
            try:
                yield
            except TelegramBadRequest as exc:
                if "VOICE_MESSAGES_FORBIDDEN" in str(exc):
                    raise ClipError("forbidden") from None
                raise

    async def download(self, file_id: str, max_size: int) -> bytes:
        if shutil.which("ffmpeg") is None:
            raise ClipError("no_ffmpeg")
        try:
            buffer = await download_file(self.bot, file_id, max_size=max_size)
        except TelegramEntityTooLarge:
            raise ClipError("too_long") from None
        if buffer is None:
            raise ClipError("failed")
        return buffer.read()

    async def run(self, program: str, *args: str, data: bytes | None = None, seconds: float = 90) -> bytes:
        """What ffmpeg or ffprobe wrote."""
        process = await asyncio.create_subprocess_exec(
            *(program, "-v", "error", *args),
            stdin=asyncio.subprocess.PIPE if data is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(process.communicate(data), timeout=seconds)
        except TimeoutError:
            raise ClipError("failed") from None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode != 0:
            logger.warning("%s failed: %s", program, err[-200:].decode(errors="replace"))
            raise ClipError("failed")
        return out

    async def probe(self, source: Path, formats: str) -> tuple[list[str], float]:
        """Which streams the file has ("audio", "video") and how many seconds it lasts."""
        safe = ("-protocol_whitelist", "file", "-format_whitelist", formats)
        shown = ("-show_entries", "format=duration:stream=codec_type", "-of", "json")
        found = json.loads(await self.run("ffprobe", *safe, *shown, str(source), seconds=20))
        kinds = [str(stream.get("codec_type")) for stream in found.get("streams", [])]
        return kinds, float(found.get("format", {}).get("duration") or 0)

    async def send(
        self, sender: ChatSender, instead_of: Message, file: Path, seconds: int, *, sound_only: bool = False, size: int = SIZE
    ) -> Message:
        """To the chat, as an answer to the same message that the recording answered."""
        replied = instead_of.reply_to_message
        answered = ReplyParameters(message_id=replied.message_id, allow_sending_without_reply=True) if replied else None

        async def once() -> Message:
            if sound_only:
                return await self.bot.send_voice(
                    chat_id=sender.chat_id,
                    voice=FSInputFile(file),
                    duration=seconds,
                    reply_parameters=answered,
                    business_connection_id=sender.business_connection_id,
                    request_timeout=UPLOAD_TIMEOUT,
                )
            return await self.bot.send_video_note(
                chat_id=sender.chat_id,
                video_note=FSInputFile(file),
                duration=seconds,
                length=size,
                reply_parameters=answered,
                business_connection_id=sender.business_connection_id,
                request_timeout=UPLOAD_TIMEOUT,
            )

        await sender.send_action("upload_voice" if sound_only else "upload_video_note")
        return await call_with_retry(once, max_flood_wait=sender.max_flood_wait)

"""`.say`: the ghost says the owner's voice message in a round video.

The ghost is drawn beforehand (design/banners/src/say.js): app/assets/say/<look>.mp4 holds five seconds of its movement as many times
as there are mouths. The bot listens to how loud and how high the voice is 25 times a second, takes the picture with the right mouth
for each moment, and joins the pictures with the voice. No AI: only ffmpeg.

The voice lives in a temporary folder until the video is ready and is not kept.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import sys
import tempfile
from array import array
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramEntityTooLarge
from aiogram.types import FSInputFile, Message, MessageOriginUser, ReplyParameters

from app.integrations.telegram import UPLOAD_TIMEOUT, ChatSender, call_with_retry, download_file
from app.services.sound_service import AUDIO_FORMATS

logger = logging.getLogger(__name__)

FILMS = Path(__file__).parent.parent / "assets" / "say"
MAX_SECONDS = 60  # Telegram: a video message is up to a minute long
MAX_VOICE = 5 * 1024 * 1024
SIZE = 480
FPS = 25
MOMENTS = 5 * FPS  # pictures of the movement; it goes in a circle
SHUT, SMALL, MIDDLE, WIDE, SMALL_ROUND, ROUND = range(6)  # the mouths, in the order of the film
MOUTHS = 6
RATE = 8000  # Hz: enough to follow the mouth
WINDOW = RATE // FPS


@dataclass(frozen=True)
class Voice:
    """How the ghost speaks. Every voice is changed: it must not sound like the person, and the words must stay clear."""

    look: str
    names: tuple[str, ...]
    change: str  # ffmpeg filters


def _pitch(k: float) -> str:
    """Higher or lower, but just as long."""
    return f"asetrate={round(48000 * k)},aresample=48000,atempo={1 / k:.4f}"


VOICES = (  # the treble brings back the consonants, without them the words are hard to make out
    Voice("plain", (), f"{_pitch(1.32)},vibrato=f=5:d=0.15,treble=g=3:f=3500,aecho=0.9:0.9:70:0.12"),
    Voice("squeak", ("писк", "бурундук", "squeak"), f"{_pitch(1.6)},treble=g=2:f=4000"),
    Voice("demon", ("демон", "demon"), f"{_pitch(0.72)},bass=g=4:f=110,treble=g=7:f=2500,aecho=0.9:0.9:45:0.12"),
    Voice(
        "robot",
        ("робот", "robot"),
        f"{_pitch(0.88)},afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75,"
        "treble=g=6:f=2500,volume=1.6",
    ),
)
BY_LOOK = {voice.look: voice for voice in VOICES}
BY_NAME = {name: voice for voice in VOICES for name in voice.names}


@dataclass(frozen=True)
class Order:
    """What must come instead of the voice message."""

    voice: Voice = VOICES[0]
    sound_only: bool = False  # a voice message again, not a round video

    @classmethod
    def saved(cls, config: dict[str, Any]) -> Order:
        return cls(BY_LOOK.get(str(config.get("voice")), VOICES[0]), config.get("sound_only") is True)

    def to_save(self) -> dict[str, Any]:
        return {"voice": self.voice.look, "sound_only": self.sound_only}


class SayError(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def is_own(message: Message, telegram_id: int) -> bool:
    """Said by this person: not by the other one and not forwarded from somebody else."""
    origin = message.forward_origin
    if origin is not None and not (isinstance(origin, MessageOriginUser) and origin.sender_user.id == telegram_id):
        return False
    return message.from_user is not None and message.from_user.id == telegram_id


def mouths(sound: array[int]) -> list[int]:
    """Which mouth the ghost has at each moment: the louder, the wider; a deep sound ("o", "u") makes it round."""
    windows = [sound[i : i + WINDOW] for i in range(0, len(sound), WINDOW)]
    loud = [(sum(x * x for x in part) / len(part)) ** 0.5 for part in windows]
    peak = max(sorted(loud)[int(len(loud) * 0.95)], 300.0) if loud else 300.0  # a quiet voice opens the mouth too, noise does not
    result: list[int] = []
    for part, level in zip(windows, loud, strict=True):
        share = level / peak
        if share < 0.12:
            result.append(SHUT)
            continue
        turns = sum((a < 0) != (b < 0) for a, b in pairwise(part)) * FPS / 2  # about its pitch, Hz
        if turns < 480 and share > 0.3:
            result.append(ROUND if share > 0.6 else SMALL_ROUND)
        else:
            result.append(SMALL if share < 0.35 else MIDDLE if share < 0.7 else WIDE)
    for i in range(1, len(result) - 1):  # one picture of silence between two sounds is a twitch, not a pause
        if result[i] == SHUT and SHUT not in (result[i - 1], result[i + 1]):
            result[i] = SMALL
    return result


def _split(pictures: bytes) -> list[bytes]:
    """JPEGs that ffmpeg wrote one after another."""
    return [b"\xff\xd8\xff" + part for part in pictures.split(b"\xff\xd8\xff")[1:]]


class SayService:
    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self._turns: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()  # a person's videos come in the order of the voices
        self._slots = asyncio.Semaphore(1)  # a video takes the whole processor for some seconds: the others wait their turn

    async def _ffmpeg(self, *args: str, data: bytes | None = None, seconds: float = 90) -> bytes:
        process = await asyncio.create_subprocess_exec(
            *("ffmpeg", "-v", "error", "-y", *args),
            stdin=asyncio.subprocess.PIPE if data is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(process.communicate(data), timeout=seconds)
        except TimeoutError:
            raise SayError("say.failed") from None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode != 0:
            logger.warning(".say: ffmpeg failed: %s", err[-200:].decode(errors="replace"))
            raise SayError("say.failed")
        return out

    async def make(self, voice: bytes, how: Voice, folder: Path, *, sound_only: bool = False) -> tuple[Path, int]:
        """The round video, or only the changed voice, and how many seconds it lasts."""
        if shutil.which("ffmpeg") is None:
            raise SayError("say.no_ffmpeg")
        spoken, film = folder / ("voice.ogg" if sound_only else "voice.m4a"), folder / "say.mp4"
        codec = ("-c:a", "libopus", "-b:a", "48k") if sound_only else ("-c:a", "aac", "-b:a", "128k")
        filters = f"aresample=48000,highpass=f=80,{how.change},dynaudnorm=f=250:g=15:p=0.9:m=6"
        safe = ("-threads", "1", "-protocol_whitelist", "pipe", "-format_whitelist", AUDIO_FORMATS)
        heard = await self._ffmpeg(
            *(*safe, "-i", "pipe:0", "-vn", "-filter_complex", f"[0:a]{filters},asplit[a][b]"),
            *("-map", "[a]", "-t", str(MAX_SECONDS), "-ac", "1", *codec, str(spoken)),
            *("-map", "[b]", "-t", str(MAX_SECONDS), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"),
            data=voice,
        )
        sound = array("h", heard[: len(heard) // 2 * 2])
        if sys.byteorder == "big":
            sound.byteswap()
        if len(sound) < WINDOW * 5:
            raise SayError("say.failed")
        seconds = max(1, min(MAX_SECONDS, round(len(sound) / RATE)))
        if sound_only:
            return spoken, seconds
        chosen = await asyncio.to_thread(mouths, sound)
        source = str(FILMS / f"{how.look}.mp4")
        pictures = _split(await self._ffmpeg("-threads", "1", "-i", source, "-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "pipe:1"))
        if len(pictures) != MOMENTS * MOUTHS:
            logger.error(".say: %s has %s pictures", source, len(pictures))
            raise SayError("say.failed")
        await self._ffmpeg(
            *("-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "pipe:0", "-i", str(spoken)),
            *("-map", "0:v", "-map", "1:a", "-c:a", "copy", "-shortest", "-vf", "scale=out_range=tv,format=yuv420p"),
            *("-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-threads", "2", "-movflags", "+faststart", str(film)),
            data=b"".join(pictures[mouth * MOMENTS + i % MOMENTS] for i, mouth in enumerate(chosen)),
        )
        return film, seconds

    async def say(self, user_id: int, sender: ChatSender, message: Message, order: Order, *, wait: bool = False) -> Message:
        """Send the ghost that says this voice message to the chat. `wait`: after the videos that are being made already."""
        turn = self._turns.setdefault(user_id, asyncio.Lock())
        if turn.locked() and not wait:
            raise SayError("say.busy")
        async with turn:
            try:
                return await self._say(sender, message, order)
            except TelegramBadRequest as exc:
                if "VOICE_MESSAGES_FORBIDDEN" in str(exc):
                    raise SayError("say.forbidden") from None
                raise

    async def _say(self, sender: ChatSender, message: Message, order: Order) -> Message:
        assert message.voice is not None
        try:
            buffer = await download_file(self.bot, message.voice.file_id, max_size=MAX_VOICE)
        except TelegramEntityTooLarge:
            raise SayError("say.too_long") from None
        if buffer is None:
            raise SayError("say.failed")
        replied = message.reply_to_message
        answered = ReplyParameters(message_id=replied.message_id, allow_sending_without_reply=True) if replied else None
        with tempfile.TemporaryDirectory(prefix="ghostbox-say-") as folder:
            async with self._slots:
                film, seconds = await self.make(buffer.read(), order.voice, Path(folder), sound_only=order.sound_only)
            if order.sound_only:
                return await call_with_retry(
                    lambda: self.bot.send_voice(
                        chat_id=sender.chat_id,
                        voice=FSInputFile(film),
                        duration=seconds,
                        reply_parameters=answered,
                        business_connection_id=sender.business_connection_id,
                        request_timeout=UPLOAD_TIMEOUT,
                    ),
                    max_flood_wait=sender.max_flood_wait,
                )
            await sender.send_action("upload_video_note")
            return await call_with_retry(
                lambda: self.bot.send_video_note(
                    chat_id=sender.chat_id,
                    video_note=FSInputFile(film),
                    duration=seconds,
                    length=SIZE,
                    reply_parameters=answered,
                    business_connection_id=sender.business_connection_id,
                    request_timeout=UPLOAD_TIMEOUT,
                ),
                max_flood_wait=sender.max_flood_wait,
            )

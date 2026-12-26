"""`.say`: the ghost says the owner's voice message in a round video.

The ghost is drawn beforehand (design/banners/src/say.js): app/assets/say/<look>.mp4 holds five seconds of its movement as many times
as there are mouths. The bot listens to how loud and how high the voice is 25 times a second, takes the picture with the right mouth
for each moment, and joins the pictures with the voice. No AI: only ffmpeg.

The voice lives in a temporary folder until the video is ready and is not kept.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import tempfile
from array import array
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from aiogram.types import Message

from app.integrations.telegram import ChatSender
from app.services.clips import MAX_SECONDS, ClipError, ClipMaker
from app.services.sound_service import AUDIO_FORMATS

logger = logging.getLogger(__name__)

FILMS = Path(__file__).parent.parent / "assets" / "say"
MAX_VOICE = 5 * 1024 * 1024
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


def _voice(pitch: float, throat: float) -> str:
    """Another height and another size of the throat, at the same speed.

    The height hides who speaks; the throat carries the vowels, so it moves less: moved as far as the height, words blur.
    """
    resized = f"asetrate={round(48000 * throat)},aresample=48000"
    return f"{resized},rubberband=tempo={1 / throat:.4f}:pitch={pitch / throat:.4f}:formant=preserved"


# Less boom, more consonants, and the quiet ends of words as loud as the rest.
CLEAR = "equalizer=f=350:t=q:w=1:g=-4,equalizer=f=3000:t=q:w=0.8:g=6,acompressor=threshold=0.08:ratio=4:attack=4:release=90:makeup=2"
LOUD = "dynaudnorm=f=250:g=15:p=0.9:m=6,volume=5dB,alimiter=limit=0.95:level=0"
VOICES = (
    Voice("plain", (), f"{_voice(1.35, 1.14)},{CLEAR}"),
    Voice("squeak", ("писк", "бурундук", "squeak"), f"{_voice(1.7, 1.3)},{CLEAR}"),
    Voice("demon", ("демон", "demon"), f"{_voice(0.68, 0.84)},{CLEAR},bass=g=3:f=110"),
    Voice(
        "robot",
        ("робот", "robot"),
        f"{_voice(0.88, 0.92)},afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75,{CLEAR}",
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
    def __init__(self, clips: ClipMaker) -> None:
        self.clips = clips

    async def make(self, voice: bytes, how: Voice, folder: Path, *, sound_only: bool = False) -> tuple[Path, int]:
        """The round video, or only the changed voice, and how many seconds it lasts."""
        spoken, film = folder / ("voice.ogg" if sound_only else "voice.m4a"), folder / "say.mp4"
        codec = ("-c:a", "libopus", "-b:a", "48k") if sound_only else ("-c:a", "aac", "-b:a", "128k")
        filters = f"aresample=48000,highpass=f=80,afftdn=nr=8,{how.change},{LOUD}"
        safe = ("-threads", "1", "-protocol_whitelist", "pipe", "-format_whitelist", AUDIO_FORMATS)
        heard = await self.clips.run(
            *("ffmpeg", "-y"),
            *(*safe, "-i", "pipe:0", "-vn", "-filter_complex", f"[0:a]{filters},asplit[a][b]"),
            *("-map", "[a]", "-t", str(MAX_SECONDS), "-ac", "1", *codec, str(spoken)),
            *("-map", "[b]", "-t", str(MAX_SECONDS), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"),
            data=voice,
        )
        sound = array("h", heard[: len(heard) // 2 * 2])
        if sys.byteorder == "big":
            sound.byteswap()
        if len(sound) < WINDOW * 5:
            raise ClipError("failed")
        seconds = max(1, min(MAX_SECONDS, round(len(sound) / RATE)))
        if sound_only:
            return spoken, seconds
        chosen = await asyncio.to_thread(mouths, sound)
        source = str(FILMS / f"{how.look}.mp4")
        pictures = _split(
            await self.clips.run(
                *("ffmpeg", "-threads", "1", "-i", source),
                *("-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "pipe:1"),
            )
        )
        if len(pictures) != MOMENTS * MOUTHS:
            logger.error(".say: %s has %s pictures", source, len(pictures))
            raise ClipError("failed")
        await self.clips.run(
            *("ffmpeg", "-y"),
            *("-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "pipe:0", "-i", str(spoken)),
            *("-map", "0:v", "-map", "1:a", "-c:a", "copy", "-shortest", "-vf", "scale=out_range=tv,format=yuv420p"),
            *("-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-threads", "2", "-movflags", "+faststart", str(film)),
            data=b"".join(pictures[mouth * MOMENTS + i % MOMENTS] for i, mouth in enumerate(chosen)),
        )
        return film, seconds

    async def say(self, user_id: int, sender: ChatSender, message: Message, order: Order, *, wait: bool = False) -> Message:
        """Send the ghost that says this voice message to the chat. `wait`: after the clips that are being made already."""
        assert message.voice is not None
        async with self.clips.turn(user_id, wait=wait):
            voice = await self.clips.download(message.voice.file_id, MAX_VOICE)
            with tempfile.TemporaryDirectory(prefix="ghostbox-say-") as folder:
                async with self.clips.slot:
                    film, seconds = await self.make(voice, order.voice, Path(folder), sound_only=order.sound_only)
                return await self.clips.send(sender, message, film, seconds, sound_only=order.sound_only)

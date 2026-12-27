"""`.mic`: the owner's own recording with another sound: a terrible microphone, a walkie-talkie, life support or a microwave.

The picture is copied as it is. The sounds next to the voice are made beforehand (design/mic) and lie in app/assets/mic.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from aiogram.types import Message

from app.integrations.telegram import ChatSender
from app.services.clips import MAX_SECONDS, SIZE, ClipError, ClipMaker
from app.services.sound_service import AUDIO_FORMATS

ASSETS = Path(__file__).parent.parent / "assets" / "mic"
MAX_FILE = 20 * 1024 * 1024  # what a bot may download


@dataclass(frozen=True)
class Effect:
    name: str
    words: tuple[str, ...]
    voice: str  # ffmpeg filters; never its height: it must stay the voice of the person
    first: str = ""  # a sound at the beginning
    last: tuple[str, float] | None = None  # a sound at the end and how many seconds it needs


EFFECTS = (
    Effect(
        "broken",
        ("микрофон", "мик", "broken"),
        # as loud as a file can be: twice over the edge, and the harsh middle is pushed up in between
        "highpass=f=110,equalizer=f=220:t=q:w=1:g=6,equalizer=f=1500:t=q:w=1:g=6,volume=24dB,asoftclip=type=hard,"
        "acrusher=bits=6:mix=0.45:samples=5,equalizer=f=2800:t=q:w=0.9:g=10,volume=10dB,asoftclip=type=hard,lowpass=f=9000,volume=0.95",
    ),
    Effect(
        "radio",
        ("рация", "рацию", "radio"),
        "highpass=f=320,highpass=f=320,lowpass=f=3500,lowpass=f=3500,volume=2.4,asoftclip=type=tanh,volume=1.25",
        first="radio_on",
        last=("radio_off", 0.42),
    ),
    Effect(
        "life",
        ("аппарат", "жизнь", "life"),
        "highpass=f=140,lowpass=f=3600,aecho=0.85:0.8:19:0.28,volume=1.9",
    ),
    Effect(
        "oven",
        ("микроволновка", "микроволновку", "микро", "microwave"),
        "highpass=f=160,lowpass=f=4500,aecho=0.85:0.8:11|23:0.35|0.2,tremolo=f=1:d=0.18,volume=1.9",
        last=("oven_ding", 1.0),
    ),
)
BY_NAME = {effect.name: effect for effect in EFFECTS}
BY_WORD = {word: effect for effect in EFFECTS for word in effect.words}


class MicService:
    def __init__(self, clips: ClipMaker) -> None:
        self.clips = clips

    async def make(self, recording: bytes, effect: Effect, folder: Path, *, sound_only: bool = False) -> tuple[Path, int]:
        """The round video or the voice message with the new sound and how many seconds it lasts."""
        source, result = folder / "source", folder / ("mic.ogg" if sound_only else "mic.mp4")
        source.write_bytes(recording)
        safe = ("-protocol_whitelist", "file", "-format_whitelist", AUDIO_FORMATS if sound_only else "mov")
        shown = ("-show_entries", "format=duration:stream=codec_type", "-of", "json")
        found = json.loads(await self.clips.run("ffprobe", *safe, *shown, str(source), seconds=20))
        kinds = [stream.get("codec_type") for stream in found.get("streams", [])]
        length = min(float(MAX_SECONDS), float(found.get("format", {}).get("duration") or 0))
        if ("video" not in kinds and not sound_only) or length < 0.3:
            raise ClipError("failed")
        if "audio" not in kinds:
            raise ClipError("silent")
        inputs, graph = self._sound(effect, length)
        picture = () if sound_only else ("-map", "0:v:0", "-c:v", "copy", "-movflags", "+faststart")
        codec = ("-c:a", "libopus", "-b:a", "64k") if sound_only else ("-c:a", "aac", "-b:a", "96k")
        await self.clips.run(
            *("ffmpeg", "-y", *safe, "-i", str(source), *inputs, "-filter_complex", graph, *picture, "-map", "[sound]"),
            *("-t", f"{length:.3f}", *codec, "-ac", "1", str(result)),
        )
        return result, max(1, round(length))

    @staticmethod
    def _sound(effect: Effect, length: float) -> tuple[list[str], str]:
        """The inputs after the video and the ffmpeg graph that makes [sound] of them."""
        inputs: list[str] = []

        def add(name: str, *options: str) -> str:
            inputs.extend([*options, "-i", str(ASSETS / f"{name}.flac")])
            return f"[{inputs.count('-i')}:a]"

        loop = ("-stream_loop", "-1")
        steps = [f"[0:a]aresample=48000,aformat=channel_layouts=mono,highpass=f=80,dynaudnorm=f=250:g=15:p=0.9:m=6,{effect.voice}[voice]"]
        together = ["[voice]", add(effect.name, *loop)]
        if effect.first:
            together.append(add(effect.first))
        if effect.last:
            name, needs = effect.last
            steps.append(f"{add(name)}adelay={round(max(0.0, length - needs) * 1000)}[closing]")
            together.append("[closing]")
        steps.append(f"{''.join(together)}amix=inputs={len(together)}:normalize=0:duration=longest,alimiter=limit=0.95:level=0[sound]")
        return inputs, ";".join(steps)

    async def change(self, user_id: int, sender: ChatSender, message: Message, effect: Effect, *, wait: bool = False) -> Message:
        """Send this round video or voice message with the new sound to the chat."""
        recorded = message.video_note or message.voice
        assert recorded is not None
        sound_only = message.video_note is None
        async with self.clips.turn(user_id, wait=wait):
            recording = await self.clips.download(recorded.file_id, MAX_FILE)
            with tempfile.TemporaryDirectory(prefix="ghostbox-mic-") as folder:
                async with self.clips.slot:
                    result, seconds = await self.make(recording, effect, Path(folder), sound_only=sound_only)
                size = message.video_note.length if message.video_note else SIZE
                return await self.clips.send(sender, message, result, seconds, sound_only=sound_only, size=size)

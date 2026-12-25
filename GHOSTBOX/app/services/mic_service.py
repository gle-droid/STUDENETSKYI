"""`.mic`: the owner's own round video with another sound: a broken microphone, a walkie-talkie, life support or a microwave.

The picture is copied as it is. The sounds next to the voice are made beforehand (design/mic) and lie in app/assets/mic.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from aiogram.types import Message

from app.integrations.telegram import ChatSender
from app.services.clips import MAX_SECONDS, ClipError, ClipMaker

ASSETS = Path(__file__).parent.parent / "assets" / "mic"
MAX_VIDEO = 20 * 1024 * 1024  # what a bot may download


@dataclass(frozen=True)
class Effect:
    name: str
    words: tuple[str, ...]
    voice: str  # ffmpeg filters
    first: str = ""  # a sound at the beginning
    last: tuple[str, float] | None = None  # a sound at the end and how many seconds it needs
    gate: str = ""  # where the voice breaks off


EFFECTS = (
    Effect(
        "broken",
        ("микрофон", "мик", "broken"),
        "highpass=f=180,lowpass=f=5200,acrusher=bits=7:mix=0.45:samples=3,volume=1.3",
        gate="broken_gate",
    ),
    Effect(
        "radio",
        ("рация", "рацию", "radio"),
        "highpass=f=420,highpass=f=420,lowpass=f=2900,lowpass=f=2900,volume=3,asoftclip=type=tanh,volume=0.75",
        first="radio_on",
        last=("radio_off", 0.42),
    ),
    Effect(
        "life",
        ("аппарат", "жизнь", "life"),
        "highpass=f=140,lowpass=f=2300,aecho=0.8:0.75:19:0.38,volume=1.25",
    ),
    Effect(
        "oven",
        ("микроволновка", "микроволновку", "микро", "microwave"),
        "highpass=f=160,lowpass=f=3000,aecho=0.8:0.8:11|23:0.45|0.3,tremolo=f=1:d=0.25,volume=1.2",
        last=("oven_ding", 1.0),
    ),
)
BY_NAME = {effect.name: effect for effect in EFFECTS}
BY_WORD = {word: effect for effect in EFFECTS for word in effect.words}


class MicService:
    def __init__(self, clips: ClipMaker) -> None:
        self.clips = clips

    async def make(self, video: bytes, effect: Effect, folder: Path) -> tuple[Path, int]:
        """The round video with the new sound and how many seconds it lasts."""
        source, film = folder / "source.mp4", folder / "mic.mp4"
        source.write_bytes(video)
        safe = ("-protocol_whitelist", "file", "-format_whitelist", "mov")
        shown = ("-show_entries", "format=duration:stream=codec_type", "-of", "json")
        found = json.loads(await self.clips.run("ffprobe", *safe, *shown, str(source), seconds=20))
        kinds = [stream.get("codec_type") for stream in found.get("streams", [])]
        length = min(float(MAX_SECONDS), float(found.get("format", {}).get("duration") or 0))
        if "video" not in kinds or length < 0.3:
            raise ClipError("failed")
        if "audio" not in kinds:
            raise ClipError("silent")
        inputs, graph = self._sound(effect, length)
        await self.clips.run(
            *("ffmpeg", "-y", *safe, "-i", str(source), *inputs, "-filter_complex", graph, "-map", "0:v:0", "-map", "[sound]"),
            *("-t", f"{length:.3f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", "-ac", "1", "-movflags", "+faststart", str(film)),
        )
        return film, max(1, round(length))

    @staticmethod
    def _sound(effect: Effect, length: float) -> tuple[list[str], str]:
        """The inputs after the video and the ffmpeg graph that makes [sound] of them."""
        inputs: list[str] = []

        def add(name: str, *options: str) -> str:
            inputs.extend([*options, "-i", str(ASSETS / f"{name}.flac")])
            return f"[{inputs.count('-i')}:a]"

        loop = ("-stream_loop", "-1")
        steps = [f"[0:a]aresample=48000,aformat=channel_layouts=mono,highpass=f=80,dynaudnorm=f=250:g=15:p=0.9:m=6,{effect.voice}[voice]"]
        together = ["[voice]"]
        if effect.gate:
            steps.append(f"[voice]{add(effect.gate, *loop)}amultiply[cut]")
            together = ["[cut]"]
        together.append(add(effect.name, *loop))
        if effect.first:
            together.append(add(effect.first))
        if effect.last:
            name, needs = effect.last
            steps.append(f"{add(name)}adelay={round(max(0.0, length - needs) * 1000)}[closing]")
            together.append("[closing]")
        steps.append(f"{''.join(together)}amix=inputs={len(together)}:normalize=0:duration=longest,alimiter=limit=0.95:level=0[sound]")
        return inputs, ";".join(steps)

    async def change(self, user_id: int, sender: ChatSender, message: Message, effect: Effect, *, wait: bool = False) -> Message:
        """Send this round video with the new sound to the chat."""
        assert message.video_note is not None
        async with self.clips.turn(user_id, wait=wait):
            video = await self.clips.download(message.video_note.file_id, MAX_VIDEO)
            with tempfile.TemporaryDirectory(prefix="ghostbox-mic-") as folder:
                async with self.clips.slot:
                    film, seconds = await self.make(video, effect, Path(folder))
                return await self.clips.send(sender, message, film, seconds, size=message.video_note.length)

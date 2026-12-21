"""Audio conversion with ffmpeg (installed in the Docker image)."""

from __future__ import annotations

import asyncio
import logging
import shutil

logger = logging.getLogger(__name__)


class AudioError(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key  # i18n key: audio.no_ffmpeg / audio.convert_failed


FFMPEG_TIMEOUT = 60.0  # seconds for one conversion


async def ffmpeg_convert(data: bytes, output_args: list[str], max_seconds: int) -> bytes:
    """Run `ffmpeg -i pipe:0 -t max_seconds <output_args> pipe:1` and return the output bytes."""
    if shutil.which("ffmpeg") is None:
        raise AudioError("audio.no_ffmpeg")
    args = ["ffmpeg", "-v", "error", "-i", "pipe:0", "-t", str(max_seconds), "-vn", *output_args, "pipe:1"]
    process = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(data), timeout=FFMPEG_TIMEOUT)
    except TimeoutError:
        process.kill()
        raise AudioError("audio.convert_failed") from None
    if process.returncode != 0 or len(out) < 100:
        logger.info("ffmpeg failed: %s", err[:200])
        raise AudioError("audio.convert_failed")
    return out


async def to_voice(data: bytes, max_seconds: int) -> bytes:
    """OGG/Opus mono — the format Telegram shows as a voice message."""
    return await ffmpeg_convert(data, ["-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "48k", "-f", "ogg"], max_seconds)


async def to_wav(data: bytes, max_seconds: int) -> bytes:
    """16 kHz mono WAV — enough for speech recognition."""
    return await ffmpeg_convert(data, ["-ac", "1", "-ar", "16000", "-f", "wav"], max_seconds)

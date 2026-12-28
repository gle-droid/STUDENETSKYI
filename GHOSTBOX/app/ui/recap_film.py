"""The film of `.recap`: the card builds itself up in four seconds and stays to be read.

It is made by a separate process with a low priority: a few seconds of drawing must not hold up the messages of other people.
"""

from __future__ import annotations

import asyncio
import io
import os
import pickle
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from app.ui.recap_card import DONE, Card, H, W, ghost_at, paint, with_ghost

FPS = 30
SECONDS = 9.0
SIZE = (720, 1280)
COVER = (180, 320)  # Telegram: up to 320 pixels
TIMEOUT = 90.0
ROOT = Path(__file__).resolve().parents[2]


class FilmError(Exception):
    pass


async def film(card: Card) -> tuple[bytes, bytes]:
    """The film (mp4 without sound) and its cover (jpg)."""
    if shutil.which("ffmpeg") is None:
        raise FilmError("there is no ffmpeg")
    process = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "app.ui.recap_film"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=ROOT,
        env={"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"},  # no secrets are needed there
        start_new_session=True,
    )
    try:
        out, errors = await asyncio.wait_for(process.communicate(pickle.dumps(card)), TIMEOUT)
    except TimeoutError:
        raise FilmError("it takes too long") from None
    finally:
        if process.returncode is None:
            os.killpg(process.pid, 9)  # with its ffmpeg
            await process.wait()
    if process.returncode != 0 or not out:
        raise FilmError(errors.decode(errors="replace").strip()[-300:] or f"code {process.returncode}")
    size = int.from_bytes(out[:8], "big")
    return out[8 : 8 + size], out[8 + size :]


def make(card: Card) -> tuple[bytes, bytes]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "recap.mp4"
        command = [
            "ffmpeg",
            "-v",
            "error",
            "-filter_threads",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "-",
        ]
        command += [
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-threads",
            "1",
            "-x264-params",
            "rc-lookahead=5:sync-lookahead=0",
        ]
        command += [
            "-vf",
            f"scale={SIZE[0]}:{SIZE[1]}:flags=bicubic:out_color_matrix=bt709:out_range=tv,format=yuv420p",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
        ]
        command += ["-color_trc", "bt709", "-movflags", "+faststart", str(path)]
        done = paint(card)
        encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
        assert encoder.stdin is not None
        for n in range(round(SECONDS * FPS)):
            moment = n / FPS
            frame = with_ghost(paint(card, moment) if moment < DONE else done.copy(), ghost_at(moment))
            encoder.stdin.write(frame.tobytes())
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise FilmError("ffmpeg has failed")
        cover = io.BytesIO()
        with_ghost(done, 0).resize(COVER, Image.Resampling.LANCZOS).save(cover, "JPEG", quality=85)
        return path.read_bytes(), cover.getvalue()


def main() -> None:
    os.nice(10)
    video, cover = make(pickle.loads(sys.stdin.buffer.read()))
    sys.stdout.buffer.write(len(video).to_bytes(8, "big") + video + cover)


if __name__ == "__main__":
    main()

""".mic: the owner's own round video with another sound."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from aiogram.methods import DeleteBusinessMessages, SendVideoNote, SendVoice
from aiogram.types import MessageOriginHiddenUser, VideoNote, Voice

from app.services import mic_service
from app.services.clips import ClipError
from app.services.mic_service import BY_WORD, EFFECTS, Effect
from tests.conftest import CONNECTION_ID, PARTNER_ID, App, until
from tests.test_business import connect, dm_texts
from tests.test_say import run, spoken, streams


def recorded(folder: Path, *, sound: bool = True, seconds: float = 1.5) -> bytes:
    """A round video as Telegram makes it: a square, H.264 and AAC."""
    voice = ["-f", "lavfi", "-i", f"sine=700:d={seconds}:r=48000", "-c:a", "aac"] if sound else []
    film = folder / "recorded.mp4"
    run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=d={seconds}:s=384x384:r=30", *voice, "-pix_fmt", "yuv420p", str(film))
    return film.read_bytes()


def pictures(film: Path) -> str:
    """The video stream, byte for byte."""
    return hashlib.sha256(run("ffmpeg", "-v", "error", "-i", str(film), "-map", "0:v", "-c", "copy", "-f", "h264", "pipe:1")).hexdigest()


@pytest.fixture
async def chat(app: App, tmp_path: Path) -> App:
    await connect(app)
    app.env.world.files["mine"] = recorded(tmp_path)
    return app


async def record(app: App, *, seconds: int = 1, **fields: object) -> int:
    owner = app.owner_in_business_chat()
    note = VideoNote(file_id="mine", file_unique_id="u", duration=seconds, length=384)
    await owner.send(None, fields={"video_note": note, **fields})
    return [message for message in owner.chat.messages if message.video_note][-1].message_id


async def reply(app: App, text: str) -> None:
    owner = app.owner_in_business_chat()
    await owner.reply(owner.chat.messages[-1], text)


def deleted(app: App) -> list[list[int]]:
    return [call.message_ids for call in app.env.calls.all(DeleteBusinessMessages)]


@pytest.mark.parametrize("effect", EFFECTS, ids=lambda effect: effect.name)
async def test_only_the_sound_changes(app: App, tmp_path: Path, effect: Effect) -> None:
    before = recorded(tmp_path)
    film, seconds = await app.services.mic.make(before, effect, tmp_path)
    codecs, length = streams(film.read_bytes())
    assert codecs == ["h264", "aac"] and seconds == 2 and 1.3 < length < 1.7
    assert pictures(film) == pictures(tmp_path / "recorded.mp4"), "the face is as it was recorded"
    sounds = [run("ffmpeg", "-v", "error", "-i", str(tmp_path / name), "-f", "s16le", "pipe:1") for name in ("recorded.mp4", film.name)]
    assert sounds[0] != sounds[1] and any(sounds[1])


async def test_a_video_without_sound(app: App, tmp_path: Path) -> None:
    with pytest.raises(ClipError, match="silent"):
        await app.services.mic.make(recorded(tmp_path, sound=False), EFFECTS[0], tmp_path)


async def test_one_video_by_an_answer(chat: App) -> None:
    old = await record(chat)
    await reply(chat, ".mic рация")
    sent = chat.env.calls.last(SendVideoNote)
    assert (sent.chat_id, sent.business_connection_id, sent.length) == (PARTNER_ID, CONNECTION_ID, 384)
    assert [old] in deleted(chat)


async def test_switched_on_it_changes_every_own_video(chat: App, monkeypatch: pytest.MonkeyPatch) -> None:
    used: list[str] = []
    make = mic_service.MicService.make

    async def seen(self: mic_service.MicService, video: bytes, effect: Effect, folder: Path, **how: bool) -> tuple[Path, int]:
        used.append(effect.name)
        return await make(self, video, effect, folder, **how)

    monkeypatch.setattr(mic_service.MicService, "make", seen)
    owner = chat.owner_in_business_chat()
    await owner.send(".mic микроволновка")
    assert "звук «микроволновка»" in dm_texts(chat)[-1]
    old = [await record(chat), await record(chat)]
    await until(lambda: deleted(chat)[-2:] == [[one] for one in old], seconds=20)
    assert used == ["oven", "oven"] and len(chat.env.calls.all(SendVideoNote)) == 2, "and never its own videos"

    note = VideoNote(file_id="mine", file_unique_id="u", duration=1, length=384)
    await chat.partner_in_business_chat().send(None, fields={"video_note": note})
    await record(chat, forward_origin=MessageOriginHiddenUser(sender_user_name="Кто-то", date=1_700_000_000))
    await owner.send(".unmic")
    await record(chat)
    assert len(used) == 2 and not chat.services.mic.clips.turns


async def test_what_it_refuses(chat: App) -> None:
    await record(chat, forward_origin=MessageOriginHiddenUser(sender_user_name="Кто-то", date=1_700_000_000))
    await reply(chat, ".mic")
    assert "Только твои записи" in dm_texts(chat)[-1]
    chat.env.world.files["mine"] = b"not a video" * 50
    old = await record(chat)
    await reply(chat, ".mic")
    assert "Запись на месте" in dm_texts(chat)[-1] and [old] not in deleted(chat)
    assert not chat.env.calls.all(SendVideoNote)


def test_words() -> None:
    assert {BY_WORD[word].name for word in ("микрофон", "рация", "аппарат", "микроволновка")} == {effect.name for effect in EFFECTS}


async def test_in_the_chat_with_the_bot_it_starts_with_the_command(chat: App) -> None:
    async def record_here(**fields: object) -> None:
        note = VideoNote(file_id="mine", file_unique_id="u", duration=1, length=384)
        await chat.owner.send(None, fields={"video_note": note, **fields})

    def sent() -> list[SendVideoNote]:
        return chat.env.calls.all(SendVideoNote)

    await chat.owner.send(".mic рация")
    assert "рация" in dm_texts(chat)[-1] and "ответь" not in dm_texts(chat)[-1].lower()
    await record_here()
    await until(lambda: len(sent()) == 1, seconds=20)
    assert sent()[0].business_connection_id is None and not deleted(chat)
    await record_here(forward_origin=MessageOriginHiddenUser(sender_user_name="Кто-то", date=1_700_000_000))
    chat.env.world.files["mine"] = b"not a video" * 50
    await record_here()
    await until(lambda: "Запись на месте" in dm_texts(chat)[-1], seconds=20)
    await chat.owner.send(".unmic")
    await record_here()
    assert len(sent()) == 1


async def speak(app: App) -> int:
    owner = app.owner_in_business_chat()
    await owner.send(None, fields={"voice": Voice(file_id="voice", file_unique_id="v", duration=1)})
    return [message for message in owner.chat.messages if message.voice][-1].message_id


async def test_a_voice_message_stays_a_voice_message(chat: App) -> None:
    chat.env.world.files["voice"] = spoken()
    owner = chat.owner_in_business_chat()
    await owner.send(".say")
    await owner.send(".mic рация")
    old = await speak(chat)
    await until(lambda: len(chat.env.calls.all(SendVoice)) == 1, seconds=20)
    sent = chat.env.calls.last(SendVoice)
    assert sent.business_connection_id == CONNECTION_ID and not chat.env.calls.all(SendVideoNote), "the last command wins over .say"
    await until(lambda: [old] in deleted(chat))
    await owner.send(".say")
    await speak(chat)
    await until(lambda: len(chat.env.calls.all(SendVideoNote)) == 1, seconds=20)
    assert len(chat.env.calls.all(SendVoice)) == 1


async def test_one_voice_message_by_an_answer(chat: App) -> None:
    chat.env.world.files["voice"] = spoken()
    await speak(chat)
    await reply(chat, ".mic")
    assert len(chat.env.calls.all(SendVoice)) == 1


@pytest.mark.parametrize("effect", EFFECTS, ids=lambda effect: effect.name)
async def test_the_sound_of_a_voice_message(app: App, tmp_path: Path, effect: Effect) -> None:
    before = spoken()
    file, _seconds = await app.services.mic.make(before, effect, tmp_path, sound_only=True)
    shown = ("-show_entries", "stream=codec_name:format=duration", "-of", "csv=p=0")
    codec, length = run("ffprobe", "-v", "error", *shown, str(file)).decode().split()
    assert codec == "opus" and 1 < float(length) < 1.5 and file.read_bytes() != before

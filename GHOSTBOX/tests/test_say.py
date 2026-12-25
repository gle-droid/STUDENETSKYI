""".say: the ghost says the owner's voice message in a round video."""

from __future__ import annotations

import asyncio
import json
import math
import os
import subprocess
from array import array
from pathlib import Path

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteBusinessMessages, SendVideoNote, SendVoice
from aiogram.types import FSInputFile, MessageOriginHiddenUser, Voice

from app.services import say_service
from app.services.say_service import BY_NAME, FILMS, MOMENTS, MOUTHS, RATE, ROUND, SHUT, SMALL, VOICES, WIDE, mouths
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App, until
from tests.test_business import connect, dm_texts, owner_user_id


def run(*args: str) -> bytes:
    return subprocess.run(args, capture_output=True, check=True).stdout


def spoken(seconds: float = 1.2) -> bytes:
    """A sound that comes and goes like syllables."""
    sound = f"aevalsrc='0.5*sin(2*PI*700*t)*max(0,sin(2*PI*2*t))':d={seconds}:s=48000"
    return run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", sound, "-c:a", "libopus", "-f", "ogg", "pipe:1")


def streams(film: bytes) -> tuple[list[str], float]:
    args = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name:format=duration", "-of", "json", "-f", "mov", "-i", "pipe:0"]
    found = json.loads(subprocess.run(args, input=film, capture_output=True, check=True).stdout)
    return [stream["codec_name"] for stream in found["streams"]], float(found["format"]["duration"])


def tone(hertz: float, loud: float, seconds: float) -> list[int]:
    return [round(loud * math.sin(2 * math.pi * hertz * i / RATE)) for i in range(round(RATE * seconds))]


@pytest.fixture
async def chat(app: App) -> App:
    await connect(app)
    app.env.world.files["mine"] = spoken()
    return app


@pytest.fixture
def films(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    """The videos that were sent: the files are gone afterwards."""
    sent: list[bytes] = []
    make = say_service.SayService.make

    async def remember(self: say_service.SayService, voice: bytes, how: say_service.Voice, folder: Path, **kind: bool) -> tuple[Path, int]:
        film, seconds = await make(self, voice, how, folder, **kind)
        sent.append(film.read_bytes())
        return film, seconds

    monkeypatch.setattr(say_service.SayService, "make", remember)
    return sent


async def record(app: App, *, seconds: int = 1, **fields: object) -> None:
    voice = Voice(file_id="mine", file_unique_id="u", duration=seconds)
    await app.owner_in_business_chat().send(None, fields={"voice": voice, **fields})


async def reply(app: App, text: str) -> None:
    actor = app.owner_in_business_chat()
    await actor.reply(actor.chat.messages[-1], text)


def test_every_ghost_is_drawn_as_the_bot_expects() -> None:
    for voice in VOICES:
        film = FILMS / f"{voice.look}.mp4"
        args = ("-count_packets", "-show_entries", "stream=nb_read_packets,width,height,codec_type", "-of", "json")
        (stream,) = json.loads(run("ffprobe", "-v", "error", *args, str(film)))["streams"]
        assert (int(stream["nb_read_packets"]), stream["width"], stream["height"]) == (MOMENTS * MOUTHS, 480, 480), film
        assert film.stat().st_size < 4_000_000


def test_the_mouth_follows_the_voice() -> None:
    silence = [0] * RATE
    shut = mouths(array("h", silence))
    assert set(shut) == {SHUT} and mouths(array("h")) == []
    assert set(mouths(array("h", tone(700, 40, 1)))) == {SHUT}, "noise in a quiet room is not a word"
    said = mouths(array("h", silence + tone(900, 9000, 1) + silence + tone(250, 9000, 1)))
    assert said[2:23] == [SHUT] * 21 and set(said[27:48]) == {WIDE} and set(said[77:98]) == {ROUND}
    assert set(mouths(array("h", tone(900, 900, 1)))) == {WIDE}, "a quiet person opens the mouth too"
    gap = mouths(array("h", tone(900, 9000, 0.4) + [0] * (RATE // 25) + tone(900, 9000, 0.4)))
    assert gap[10] == SMALL, "one silent picture between two sounds"


@pytest.mark.parametrize("command", [".say", ".say писк", ".say ДЕМОН", ".say robot"])
async def test_the_voice_message_becomes_a_round_video(chat: App, films: list[bytes], command: str) -> None:
    await record(chat)
    voice_id = chat.owner_in_business_chat().chat.messages[-1].message_id
    await reply(chat, command)
    sent = chat.env.calls.last(SendVideoNote)
    assert (sent.chat_id, sent.business_connection_id, sent.duration, sent.length) == (PARTNER_ID, CONNECTION_ID, 1, 480)
    assert [voice_id] in [call.message_ids for call in chat.env.calls.all(DeleteBusinessMessages)]
    assert isinstance(sent.video_note, FSInputFile) and not os.path.exists(sent.video_note.path), "nothing stays on the disk"  # noqa: ASYNC240
    codecs, seconds = streams(films[0])
    assert codecs == ["h264", "aac"] and 1.0 < seconds < 1.5


@pytest.mark.parametrize("always", [False, True])
async def test_it_can_stay_a_voice_message(chat: App, films: list[bytes], always: bool) -> None:
    owner = chat.owner_in_business_chat()
    if always:
        await owner.send(".say гс демон")
        assert "станет голосовым с другим голосом, голос «демон»" in dm_texts(chat)[-1]
    await record(chat)
    voice_id = [message for message in owner.chat.messages if message.voice][-1].message_id
    if not always:
        await reply(chat, ".say демон гс")
    await until(lambda: [voice_id] in [call.message_ids for call in chat.env.calls.all(DeleteBusinessMessages)], seconds=20)
    (sent,) = chat.env.calls.all(SendVoice)  # and the bot does not change its own voice message again
    assert (sent.chat_id, sent.business_connection_id, sent.duration) == (PARTNER_ID, CONNECTION_ID, 1)
    assert films[0].startswith(b"OggS") and not chat.env.calls.all(SendVideoNote)


async def test_only_ones_own_voice(chat: App) -> None:
    partner = chat.partner_in_business_chat()
    voice = Voice(file_id="mine", file_unique_id="u", duration=1)
    await partner.send(None, fields={"voice": voice})
    await chat.owner_in_business_chat().reply(partner.chat.messages[-1], ".say")
    assert "только твои голосовые" in dm_texts(chat)[-1]
    await record(chat, forward_origin=MessageOriginHiddenUser(sender_user_name="Кто-то", date=1_700_000_000))
    before = len(dm_texts(chat))
    await reply(chat, ".say")
    assert "только твои голосовые" in dm_texts(chat)[-1] and len(dm_texts(chat)) == before + 1
    assert not chat.env.calls.all(SendVideoNote)


async def test_longer_than_a_minute(chat: App) -> None:
    await record(chat, seconds=61)
    await reply(chat, ".say")
    assert "Не длиннее минуты" in dm_texts(chat)[-1] and not chat.env.calls.all(SendVideoNote)


@pytest.mark.parametrize("reason", ["forbidden", "not sound"])
async def test_the_voice_message_stays_when_it_did_not_work(chat: App, reason: str) -> None:
    if reason == "forbidden":
        chat.env.on(SendVideoNote).raises(TelegramBadRequest, "Bad Request: VOICE_MESSAGES_FORBIDDEN")
    else:
        chat.env.world.files["mine"] = b"not a voice at all" * 50
    await record(chat)
    voice_id = chat.owner_in_business_chat().chat.messages[-1].message_id
    await reply(chat, ".say")
    assert ("запретил" if reason == "forbidden" else "Не получилось") in dm_texts(chat)[-1]
    assert [voice_id] not in [call.message_ids for call in chat.env.calls.all(DeleteBusinessMessages)]
    assert not any(turn.locked() for turn in chat.services.say.clips.turns.values()), "the next one is not refused"


async def test_one_video_at_a_time(chat: App) -> None:
    turn = asyncio.Lock()
    chat.services.say.clips.turns[await owner_user_id(chat)] = turn
    async with turn:
        await record(chat)
        await reply(chat, ".say")
    assert "ещё готовится" in dm_texts(chat)[-1] and not chat.env.calls.all(SendVideoNote)


async def test_switched_on_it_turns_every_own_voice_message(chat: App, monkeypatch: pytest.MonkeyPatch) -> None:
    looks: list[str] = []
    make = say_service.SayService.make

    async def seen(self: say_service.SayService, voice: bytes, how: say_service.Voice, folder: Path, **kind: bool) -> tuple[Path, int]:
        looks.append(how.look)
        return await make(self, voice, how, folder, **kind)

    monkeypatch.setattr(say_service.SayService, "make", seen)
    owner = chat.owner_in_business_chat()
    await owner.send(".say демон")
    assert "каждое твоё голосовое станет кружком" in dm_texts(chat)[-1]
    voices = []
    for _ in range(2):  # one right after the other: none is refused
        await record(chat)
        voices.append([message for message in owner.chat.messages if message.voice][-1].message_id)
    await until(lambda: len(chat.env.calls.all(SendVideoNote)) == 2, seconds=30)
    await until(lambda: [call.message_ids for call in chat.env.calls.all(DeleteBusinessMessages)][-2:] == [[one] for one in voices])
    assert looks == ["demon", "demon"]

    partner = chat.partner_in_business_chat()
    await partner.send(None, fields={"voice": Voice(file_id="mine", file_unique_id="u", duration=1)})
    await record(chat, seconds=61)
    await record(chat, forward_origin=MessageOriginHiddenUser(sender_user_name="Кто-то", date=1_700_000_000))
    await owner.send(".unsay")
    await record(chat)
    await asyncio.sleep(0.2)
    assert len(chat.env.calls.all(SendVideoNote)) == 2, "not the other person's, not long, not forwarded, not after .unsay"


async def test_switched_on_a_failure_keeps_the_voice_message(chat: App) -> None:
    await chat.owner_in_business_chat().send(".say")
    chat.env.world.files["mine"] = b"not a voice at all" * 50
    deleted = len(chat.env.calls.all(DeleteBusinessMessages))
    await record(chat)
    await until(lambda: "Не получилось" in dm_texts(chat)[-1])
    assert len(chat.env.calls.all(DeleteBusinessMessages)) == deleted


async def test_in_the_chat_with_the_bot_the_voice_message_stays(chat: App) -> None:
    await chat.owner.send(None, fields={"voice": Voice(file_id="mine", file_unique_id="u", duration=1)})
    mine = [message for message in chat.owner_dm().messages if message.voice][-1]
    await chat.owner.reply(mine, ".say писк")
    assert chat.env.calls.last(SendVideoNote).chat_id == OWNER_ID


@pytest.mark.parametrize("voice", VOICES, ids=lambda voice: voice.look)
async def test_no_ghost_speaks_with_the_real_voice(app: App, tmp_path: Path, voice: say_service.Voice) -> None:
    """A steady tone comes out at another height."""
    tone = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=440:d=2:r=48000", "-c:a", "libopus", "-f", "ogg", "pipe:1"]
    film, _ = await app.services.say.make(run(*tone), voice, tmp_path)
    sound = array("h", run("ffmpeg", "-v", "error", "-i", str(film), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"))
    middle = sound[RATE // 2 : RATE + RATE // 2]

    def strength(hertz: float) -> float:
        wave = [2 * math.pi * hertz * i / RATE for i in range(len(middle))]
        real = sum(x * math.cos(w) for x, w in zip(middle, wave, strict=True))
        return math.hypot(real, sum(x * math.sin(w) for x, w in zip(middle, wave, strict=True)))

    whole = math.sqrt(sum(x * x for x in middle) * len(middle) / 2)
    assert strength(440) < whole * 0.25


def test_names() -> None:
    assert set(BY_NAME) == {"писк", "бурундук", "squeak", "демон", "demon", "робот", "robot"}


async def test_in_the_chat_with_the_bot_it_starts_with_the_command(chat: App) -> None:
    await chat.owner.send(".say демон")
    voice = Voice(file_id="mine", file_unique_id="u", duration=1)
    await chat.owner.send(None, fields={"voice": voice})
    await until(lambda: len(chat.env.calls.all(SendVideoNote)) == 1, seconds=20)
    assert chat.env.calls.last(SendVideoNote).business_connection_id is None

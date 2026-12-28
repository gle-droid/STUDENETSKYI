""".sound: meme sounds as voice messages, added from voice replies or Myinstants links."""

from __future__ import annotations

import asyncio
import shutil
import subprocess

import httpx
import pytest
from aiogram.methods import SendVoice
from aiogram.types import Audio, Message, Voice

from app.commands.implementations import sound as sound_command
from app.services.sound_service import MAX_DOWNLOAD, MAX_SOUNDS, SoundError, SoundService
from tests.conftest import CONNECTION_ID, OWNER_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts


@pytest.fixture
def trial_from_start() -> bool:
    return True


@pytest.fixture(autouse=True)
def _no_play_cooldown_between_tests() -> None:
    sound_command._last_play.clear()


async def test_add_from_a_voice_reply_then_play_list_delete(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    owner = app.owner_in_business_chat()
    await partner.send(None, fields={"voice": Voice(file_id="voice-1", file_unique_id="vu1", duration=2)})
    await owner.reply(partner.chat.messages[-1], ".sound add бу")
    assert "добавлен" in dm_texts(app)[-1]

    await owner.send(".sound бу")
    sent = app.env.calls.last(SendVoice)
    assert sent.chat_id == PARTNER_ID and sent.voice == "voice-1" and sent.business_connection_id == CONNECTION_ID

    await app.owner.send(".sound list")
    assert "бу" in dm_texts(app)[-1]
    await app.owner.send(".sound del бу")
    assert "удалён" in dm_texts(app)[-1]
    await app.owner.send(".sound бу")
    assert "нет звуков" in dm_texts(app)[-1]


async def test_only_myinstants_links_are_downloaded(app: App) -> None:
    await connect(app)
    await app.owner.send(".sound add x https://example.com/a.mp3")
    assert "myinstants.com" in dm_texts(app)[-1]


def _tone_mp3() -> bytes:
    assert shutil.which("ffmpeg"), "ffmpeg is needed to convert sounds"
    command = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=200:duration=1", "-f", "mp3", "pipe:1"]
    return subprocess.run(command, capture_output=True, check=True).stdout


async def test_add_from_a_myinstants_link_converts_to_voice(app: App) -> None:
    mp3 = _tone_mp3()
    page = b"<html><button onclick=\"play('/media/sounds/fart.mp3', 'loader', 'fart')\"></button></html>"
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path.endswith(".mp3"):
            return httpx.Response(200, content=mp3)
        return httpx.Response(200, content=page)

    await app.services.sound.close()
    app.services.sound = SoundService(app.services.bot, app.services.settings, transport=httpx.MockTransport(handler))
    await app.owner.send(".sound add пук https://www.myinstants.com/ru/instant/fart-12345/")
    assert requested == ["https://www.myinstants.com/ru/instant/fart-12345/", "https://www.myinstants.com/media/sounds/fart.mp3"]
    upload = app.env.calls.last(SendVoice)
    assert upload.chat_id == OWNER_ID and "добавлен" in (upload.caption or "")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    prefs = await app.services.settings.prefs(owner.id)
    assert "пук" in app.services.sound.sounds(prefs)


async def test_names_can_have_several_words_and_bare_sound_is_random(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    owner = app.owner_in_business_chat()
    await partner.send(None, fields={"voice": Voice(file_id="voice-2", file_unique_id="vu2", duration=1)})
    await owner.reply(partner.chat.messages[-1], ".sound add Громкий Пердёж")
    assert "громкий пердеж" in dm_texts(app)[-1]

    await owner.send(".sound громкий пердеж")
    assert app.env.calls.last(SendVoice).voice == "voice-2"

    sound_command._last_play.clear()
    calls = len(app.env.calls.all(SendVoice))
    await owner.send(".sound")
    assert len(app.env.calls.all(SendVoice)) == calls + 1, "bare .sound plays a random sound"
    assert app.env.calls.last(SendVoice).chat_id == PARTNER_ID


async def test_clear_deletes_every_sound_after_confirmation(app: App) -> None:
    await connect(app)
    partner = app.partner_in_business_chat()
    owner = app.owner_in_business_chat()
    for i in range(2):
        await partner.send(None, fields={"voice": Voice(file_id=f"v{i}", file_unique_id=f"u{i}", duration=1)})
        await owner.reply(partner.chat.messages[-1], f".sound add звук{i}")

    await app.owner.send(".sound clear")
    confirm = app.owner_dm().messages[-1]
    assert "Удалить все" in (confirm.text or "")
    cancel = confirm.reply_markup.inline_keyboard[0][1]
    await app.owner.click(cancel, message=confirm)
    assert "отменено" in (app.owner_dm().require_message(confirm.message_id).text or "")

    await app.owner.send(".sound clear")
    confirm = app.owner_dm().messages[-1]
    await app.owner.click(confirm.reply_markup.inline_keyboard[0][0], message=confirm)
    assert "удалены (2)" in (app.owner_dm().require_message(confirm.message_id).text or "")
    await app.owner.send(".sound list")
    assert "нет звуков" in dm_texts(app)[-1]


def voice_message(app: App, number: int) -> Message:
    message = app.owner_dm().messages[-1]
    return message.model_copy(update={"voice": Voice(file_id=f"v{number}", file_unique_id=f"u{number}", duration=1)})


async def test_sounds_added_at_the_same_moment_are_all_kept_up_to_the_limit(app: App) -> None:
    await app.owner.send("/start")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    sound = app.services.sound

    async def add(number: int) -> str:
        try:
            await sound.add_from_message(owner.id, OWNER_ID, f"звук {number}", voice_message(app, number), "")
        except SoundError as exc:
            return exc.key
        return "ok"

    results = await asyncio.gather(*(add(number) for number in range(MAX_SOUNDS + 5)))
    saved = sound.sounds(await app.services.settings.prefs(owner.id))
    assert sorted(results) == ["ok"] * MAX_SOUNDS + ["sound.full"] * 5
    assert len(saved) == MAX_SOUNDS and all(file_id == f"v{name.split()[1]}" for name, file_id in saved.items())

    known = next(iter(saved))
    await sound.add_from_message(owner.id, OWNER_ID, known, voice_message(app, 999), "")
    assert sound.sounds(await app.services.settings.prefs(owner.id))[known] == "v999", "a sound can be replaced in a full set"

    removed = await asyncio.gather(*(sound.delete(owner.id, name) for name in saved))
    assert all(removed) and not sound.sounds(await app.services.settings.prefs(owner.id))


async def test_a_file_that_is_too_big_or_broken_is_explained(app: App) -> None:
    await connect(app)
    partner, owner = app.partner_in_business_chat(), app.owner_in_business_chat()
    app.env.world.files["big"] = b"x" * (MAX_DOWNLOAD + 1)
    app.env.world.files["text"] = b"this is not a sound"
    for file_id, expected in (("big", "слишком большой"), ("text", "не получилось превратить")):
        await partner.send(None, fields={"audio": Audio(file_id=file_id, file_unique_id=file_id, duration=2)})
        await owner.reply(partner.chat.messages[-1], ".sound add бу")
        assert expected in dm_texts(app)[-1].lower(), dm_texts(app)[-1]
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert not app.services.sound.sounds(await app.services.settings.prefs(user.id))

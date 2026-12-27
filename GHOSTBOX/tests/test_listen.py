""".text: what is said in a voice message or a round video, in words. The AI is played by a fake one."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from aiogram.methods import SendMessage
from aiogram.types import VideoNote, Voice
from cryptography.fernet import Fernet

from app.integrations.ai_provider import AIAuthError, AIBadRequest, AIResponse
from app.services.listen_service import MAX_SECONDS, NO_SPEECH
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.test_ai import FakeFactory, fake_ai  # noqa: F401  (fixture)
from tests.test_business import connect, dm_texts, owner_user_id
from tests.test_mic import recorded
from tests.test_say import run, spoken

WORDS = "Привет! Буду в <пять>, купи молоко & хлеб."


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {
        "ai_provider": "gemini",
        "ai_api_key": "shared-test-key-0123456789",
        "ai_model": "gemini-3.5-flash-lite",
        "encryption_key": Fernet.generate_key().decode(),
    }


@pytest.fixture
async def chat(app: App, fake_ai: FakeFactory, tmp_path: Path) -> App:  # noqa: F811
    await connect(app)
    fake_ai.provider.answer = AIResponse(text=WORDS, model="m", input_tokens=300, output_tokens=20)
    app.env.world.files.update(voice=spoken(), note=recorded(tmp_path), mute=recorded(tmp_path, sound=False))
    return app


async def heard(app: App, command: str = ".text", *, file: str = "voice", seconds: int = 34, **fields: object) -> None:
    """The partner records something and the owner answers it with the command."""
    if file == "voice":
        recording = {"voice": Voice(file_id=file, file_unique_id="u", duration=seconds)}
    else:
        recording = {"video_note": VideoNote(file_id=file, file_unique_id="u", duration=seconds, length=384)}
    partner, owner = app.partner_in_business_chat(), app.owner_in_business_chat()
    await partner.send(None, fields={**recording, **fields})
    await owner.reply(owner.chat.messages[-1], command)


def in_chat(app: App) -> list[str]:
    return [call.text for call in app.env.calls.all(SendMessage) if call.chat_id == PARTNER_ID]


@pytest.mark.parametrize("file", ["voice", "note"])
async def test_the_words_come_only_to_the_owner(chat: App, fake_ai: FakeFactory, file: str) -> None:  # noqa: F811
    await heard(chat, file=file)
    answer = dm_texts(chat)[-1]
    assert WORDS in answer and "0:34" in answer and ("Голосовое" if file == "voice" else "Кружок") in answer
    assert in_chat(chat) == [], "the other person sees nothing"
    (request,) = fake_ai.provider.requests
    (part,) = request.messages[0]["content"]
    assert part["type"] == "input_audio" and part["input_audio"]["format"] == "mp3"
    sound = base64.b64decode(part["input_audio"]["data"])
    assert sound[:3] == b"ID3" or sound[0] == 0xFF
    assert request.temperature == 0
    assert (await chat.services.ai.usage_today(await owner_user_id(chat)))[0] == 1


async def test_the_words_go_to_the_chat_when_asked(chat: App) -> None:
    await heard(chat, ".text чат")
    (text,) = in_chat(chat)
    assert text == f"📝 {WORDS}"
    call = next(call for call in chat.env.calls.all(SendMessage) if call.chat_id == PARTNER_ID)
    assert call.reply_parameters and call.parse_mode is None


async def test_with_the_bot_itself(chat: App) -> None:
    owner = chat.env.user(OWNER_ID)
    await owner.send(None, fields={"voice": Voice(file_id="voice", file_unique_id="u", duration=5)})
    recording = [message for message in chat.env.chat(OWNER_ID).messages if message.voice][-1]
    await owner.reply(recording, ".text")
    assert WORDS in dm_texts(chat)[-1]


async def test_a_long_story_comes_whole(chat: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    story = " ".join(f"Предложение номер {n} закончилось." for n in range(400))
    fake_ai.provider.answer = AIResponse(text=story, model="m")
    before = len(dm_texts(chat))
    await heard(chat, seconds=MAX_SECONDS)
    parts = dm_texts(chat)[before:]
    assert len(parts) > 2 and all(len(part) <= 4096 for part in parts)
    assert all(f"номер {n} " in " ".join(parts) for n in range(400)), "nothing is cut off"


async def test_an_answer_that_was_cut_says_so(chat: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    fake_ai.provider.answer = AIResponse(text=WORDS, model="m", truncated=True)
    await heard(chat)
    assert WORDS in dm_texts(chat)[-1] and "не всё" in dm_texts(chat)[-1]


async def test_nothing_is_made_up_when_nobody_speaks(chat: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    fake_ai.provider.answer = AIResponse(text=NO_SPEECH, model="m")
    await heard(chat, ".text чат")
    assert "не слышно слов" in dm_texts(chat)[-1] and in_chat(chat) == []
    asked = len(fake_ai.provider.requests)
    await heard(chat, file="mute")
    assert "нет звука" in dm_texts(chat)[-1] and len(fake_ai.provider.requests) == asked, "the limit is not spent on it"


async def test_what_cannot_be_written_down_is_explained(chat: App, fake_ai: FakeFactory) -> None:  # noqa: F811
    await chat.owner_in_business_chat().send(".text")
    assert "Ответь" in dm_texts(chat)[-1]
    await heard(chat, seconds=MAX_SECONDS + 1)
    assert "3 минут" in dm_texts(chat)[-1]
    await heard(chat, has_protected_content=True)
    assert "запретил" in dm_texts(chat)[-1]
    await heard(chat, ".text кот")
    assert "Синтаксис" in dm_texts(chat)[-1]
    assert fake_ai.provider.requests == []


@pytest.mark.parametrize("error", [AIAuthError("x"), AIBadRequest("x")])
async def test_a_failure_of_the_ai_does_not_spend_the_limit(chat: App, fake_ai: FakeFactory, error: Exception) -> None:  # noqa: F811
    fake_ai.provider.answer = error  # type: ignore[assignment]
    await heard(chat)
    assert "⚠️" in dm_texts(chat)[-1]
    assert (await chat.services.ai.usage_today(await owner_user_id(chat)))[0] == 0


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
async def test_a_model_that_does_not_hear_is_named_as_the_reason(chat: App, fake_ai: FakeFactory, provider: str) -> None:  # noqa: F811
    ai, user_id = chat.services.ai, await owner_user_id(chat)
    await ai.set_provider(user_id, provider)
    await ai.set_model(user_id, "some-model")
    await ai.set_api_key(user_id, "sk-personal-test-key-0123456789abcdef")
    fake_ai.provider.answer = AIBadRequest("status 400")
    await heard(chat)
    assert "не слышит" in dm_texts(chat)[-1] and "Gemini" in dm_texts(chat)[-1]
    assert len(fake_ai.provider.requests) == (0 if provider == "anthropic" else 1)


async def test_the_sound_is_made_small(chat: App, tmp_path: Path) -> None:
    source = tmp_path / "long.ogg"
    run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=300:d=60", "-c:a", "libopus", str(source))
    sound = await chat.services.listen.sound(source.read_bytes())
    assert len(sound) < 300_000, "three minutes are 720 KB"

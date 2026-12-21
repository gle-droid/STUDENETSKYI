"""AI features with a fake provider: .roast, .sokrat in a business chat, AI settings screen."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from aiogram.methods import DeleteMessage, SendMessage
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.database.models import AISettings
from app.integrations.ai_provider import AIRequest, AIResponse
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.test_business import connect

PERSONAL_KEY = "sk-personal-test-key-0123456789abcdef"


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {
        "ai_provider": "anthropic",
        "ai_api_key": "sk-shared-test-key-0123456789",
        "ai_model": "claude-opus-5-5",
        "encryption_key": Fernet.generate_key().decode(),
    }


class FakeProvider:
    name = "fake"

    def __init__(self) -> None:
        self.requests: list[AIRequest] = []

    async def complete(self, request: AIRequest, *, model: str) -> AIResponse:
        self.requests.append(request)
        return AIResponse(text="Ответ от ИИ. Всё работает.", model=model, input_tokens=10, output_tokens=5)

    async def close(self) -> None:
        return None


class FakeFactory:
    def __init__(self) -> None:
        self.provider = FakeProvider()
        self.keys: list[str | None] = []

    def get(self, spec):  # type: ignore[no-untyped-def]
        self.keys.append(spec.api_key)
        return self.provider

    async def close(self) -> None:
        return None


@pytest.fixture
def fake_ai(app: App) -> FakeFactory:
    factory = FakeFactory()
    app.services.ai.factory = factory  # type: ignore[assignment]
    return factory


async def test_roast_with_explicit_text(app: App, fake_ai: FakeFactory) -> None:
    await app.owner.send('.roast "опаздывает на каждую встречу и винит пробки"')
    assert app.env.chat(OWNER_ID).messages[-1].text == "Ответ от ИИ. Всё работает."
    request = fake_ai.provider.requests[-1]
    assert "опаздывает" in request.messages[-1]["content"]


async def test_sokrat_answers_partner_in_business_chat(app: App, fake_ai: FakeFactory) -> None:
    app.services.sokrat.debounce = 0.01
    app.services.sokrat.cooldown = 0
    await connect(app)
    await app.owner_in_business_chat().send(".sokrat")
    await app.partner_in_business_chat().send("мне обидно, что ты не пришёл")
    for _ in range(100):
        replies = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]
        if replies:
            break
        await asyncio.sleep(0.02)
    assert replies and replies[0].text == "Ответ от ИИ. Всё работает."
    assert replies[0].business_connection_id is not None
    assert "признай его чувство" in fake_ai.provider.requests[-1].system  # the tone is picked by the model


async def test_auto_roast_answers_every_partner_message_until_unroast(app: App, fake_ai: FakeFactory) -> None:
    app.services.roast_mode.debounce = 0.01
    app.services.roast_mode.cooldown = 0
    await connect(app)
    await app.owner_in_business_chat().send(".roast")
    assert await app.services.roast_mode.is_enabled(1, PARTNER_ID)

    async def partner_replies(count: int) -> list[SendMessage]:
        for _ in range(100):
            replies = [c for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID and c.text == "Ответ от ИИ. Всё работает."]
            if len(replies) >= count:
                break
            await asyncio.sleep(0.02)
        return replies

    await app.partner_in_business_chat().send("я опять проспал")
    assert len(await partner_replies(1)) == 1
    assert "автопрожарка" in fake_ai.provider.requests[-1].system
    await app.partner_in_business_chat().send("и что?")
    assert len(await partner_replies(2)) == 2

    await app.partner_in_business_chat().send("стоп")
    assert await app.services.roast_mode.is_enabled(1, PARTNER_ID), "only the owner turns auto-roast off"
    assert len(await partner_replies(3)) == 3
    await app.owner_in_business_chat().send(".unroast")
    await app.partner_in_business_chat().send("ещё сообщение")
    await asyncio.sleep(0.1)
    assert len(await partner_replies(4)) == 3


async def test_personal_key_is_deleted_from_chat_and_stored_encrypted(app: App, fake_ai: FakeFactory) -> None:
    await app.owner.send("/menu")
    menu = app.env.chat(OWNER_ID).messages[-1]
    ai_button = next(b for row in menu.reply_markup.inline_keyboard for b in row if b.text == "🤖 ИИ")
    await app.owner.click(ai_button, message=menu)
    screen = app.env.chat(OWNER_ID).require_message(menu.message_id)
    key_button = next(b for row in screen.reply_markup.inline_keyboard for b in row if "ключ" in b.text)
    await app.owner.click(key_button, message=screen)
    await app.owner.send(PERSONAL_KEY)
    key_message_id = (
        max(m.message_id for m in app.env.chat(OWNER_ID).stored_messages() if m.text == PERSONAL_KEY)
        if any(m.text == PERSONAL_KEY for m in app.env.chat(OWNER_ID).stored_messages())
        else None
    )
    assert key_message_id is None, "the message with the key is deleted"
    assert any(isinstance(c, DeleteMessage) for c in app.env.calls)
    async with app.services.db.session() as s:
        row = (await s.execute(select(AISettings))).scalar_one()
    assert row.api_key_encrypted and PERSONAL_KEY not in row.api_key_encrypted
    assert "свой" in (app.env.chat(OWNER_ID).messages[-1].caption or "")
    await app.owner.send('.roast "проверка ключа"')
    assert fake_ai.keys[-1] == PERSONAL_KEY


async def test_disallowed_personal_provider_falls_back_to_default(app: App, fake_ai: FakeFactory) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)
    await app.services.ai.set_provider(user.id, "openai_compatible")
    app.config.ai_allowed_providers = ["anthropic"]
    resolved = await app.services.ai.resolve(user.id)
    assert resolved is not None and resolved.provider == "anthropic" and resolved.model == "claude-opus-5-5"


async def test_auto_meme_sends_an_internet_picture_until_unmeme(app: App) -> None:
    from aiogram.methods import SendPhoto

    from app.services.meme_source import MemeSource

    def reddit(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "memes": [
                    {"url": "https://i.redd.it/nsfw.jpg", "nsfw": True, "spoiler": False},
                    {"url": "https://v.redd.it/video", "nsfw": False, "spoiler": False},
                    {"url": "https://i.redd.it/blob.jpg", "nsfw": False, "spoiler": False},
                ]
            },
        )

    app.services.meme_mode.source = MemeSource(["cursedimages"], transport=httpx.MockTransport(reddit))
    app.services.meme_mode.debounce = 0.01
    app.services.meme_mode.cooldown = 0
    await connect(app)
    await app.owner_in_business_chat().send(".meme")
    await app.partner_in_business_chat().send("я опять проспал")
    for _ in range(100):
        photos = [c for c in app.env.calls.all(SendPhoto) if c.chat_id == PARTNER_ID]
        if photos:
            break
        await asyncio.sleep(0.02)
    assert photos and photos[0].photo == "https://i.redd.it/blob.jpg"  # the only safe image post
    assert photos[0].business_connection_id is not None

    await app.partner_in_business_chat().send("стоп")
    assert await app.services.meme_mode.is_enabled(1, PARTNER_ID), "only the owner turns auto-memes off"
    await app.owner_in_business_chat().send(".unmeme")
    assert not await app.services.meme_mode.is_enabled(1, PARTNER_ID)


async def test_transcribe_is_refused_for_a_provider_without_audio(app: App) -> None:
    from app.integrations.ai_provider import AIAudioUnsupported

    await app.owner.send("/start")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    with pytest.raises(AIAudioUnsupported):
        await app.services.ai.transcribe(owner.id, b"RIFF....", "ru")

""".duel (mini-games) and .ban (the owner's forbidden words)."""

from __future__ import annotations

import asyncio

import pytest
from aiogram.methods import DeleteBusinessMessages, SendDice, SendMessage
from aiogram.types import Dice, MessageOriginHiddenUser

from app.services.banwords import find_banned, normalize
from app.services.duel_service import DuelService
from tests.conftest import PARTNER_ID, App
from tests.test_business import connect, dm_texts


def chat_texts(app: App) -> list[str]:
    return [c.text for c in app.env.calls.all(SendMessage) if c.chat_id == PARTNER_ID]


def deleted(app: App) -> int:
    return app.env.calls.count(DeleteBusinessMessages)


async def play(app: App, monkeypatch, mine: int, partner: int, **fields) -> None:  # type: ignore[no-untyped-def]
    """The partner throws `partner`; the bot's own throw for the owner shows `mine`."""
    from app.integrations.telegram import ChatSender

    original = ChatSender.send_dice

    async def rigged(self, emoji):  # type: ignore[no-untyped-def]
        message = await original(self, emoji)
        return message.model_copy(update={"dice": Dice(emoji=emoji, value=mine)})

    monkeypatch.setattr(ChatSender, "send_dice", rigged)
    app.services.duel.suspense = 0
    await app.partner_in_business_chat().send(None, fields={"dice": Dice(emoji="🎲", value=partner), **fields})
    await asyncio.gather(*app.services.duel._tasks)
    monkeypatch.setattr(ChatSender, "send_dice", original)


async def test_duel_silences_the_losing_partner_until_pardoned(app: App, monkeypatch) -> None:
    await connect(app)
    owner, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await owner.send(".duel")
    assert "Отправь 🎲" in chat_texts(app)[-1]
    await play(app, monkeypatch, mine=6, partner=2)
    assert app.env.calls.last(SendDice).business_connection_id
    assert "Я выиграл" in chat_texts(app)[-1]
    before = deleted(app)
    await partner.send("нечестно!")
    assert deleted(app) == before + 1
    await owner.send("ха-ха")
    assert deleted(app) == before + 1, "the winner keeps talking"
    await owner.send(".unmute")
    before = deleted(app)
    await partner.send("спасибо")
    assert deleted(app) == before


async def test_duel_owner_can_lose_and_penalty_expires(app: App, monkeypatch) -> None:
    await connect(app)
    owner, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await owner.send(".duel")
    await play(app, monkeypatch, mine=1, partner=5)
    assert "победа за тобой" in chat_texts(app)[-1]
    before = deleted(app)
    await partner.send("ура")
    assert deleted(app) == before
    await owner.send("эй")
    assert deleted(app) == before + 1
    for key, (owner_lost, until) in app.services.duel._penalty.items():
        app.services.duel._penalty[key] = (owner_lost, until - 61)
    await owner.send("я вернулся")
    assert deleted(app) == before + 1


async def test_duel_draw_reopens_and_unwanted_dice_are_ignored(app: App, monkeypatch) -> None:
    await connect(app)
    await play(app, monkeypatch, mine=6, partner=1)
    assert app.env.calls.count(SendDice) == 0, "no challenge, no game"
    await app.owner_in_business_chat().send(".duel")
    forwarded = MessageOriginHiddenUser(date=0, sender_user_name="x")
    await play(app, monkeypatch, mine=1, partner=6, forward_origin=forwarded)
    assert app.env.calls.count(SendDice) == 0, "a forwarded lucky dice does not count"
    await play(app, monkeypatch, mine=3, partner=3)
    assert "Ничья" in chat_texts(app)[-1]
    await play(app, monkeypatch, mine=4, partner=3)
    assert "Я выиграл" in chat_texts(app)[-1]


def test_duel_invitation_expires() -> None:
    duel = DuelService()
    duel.open(1, 2)
    assert duel.is_busy(1, 2) and not duel.is_busy(1, 3) and not duel.is_busy(2, 2)
    duel._open[(1, 2)] -= 301
    assert not duel.is_busy(1, 2)


async def test_games_category_is_in_the_menu(app: App) -> None:
    from app.commands.registry import CATEGORY_ORDER, Category
    from app.ui.banners import BANNERS

    assert Category.GAMES in CATEGORY_ORDER
    assert all(category.value in BANNERS for category in CATEGORY_ORDER)


@pytest.mark.parametrize(
    ("text", "word", "hit"),
    [
        ("Займи до завтра", "займи", True),
        ("займите", "займи", False),
        ("ЗАЙМИТЕ!", "займ*", True),
        ("ну дай   денег", "дай денег", True),
        ("ещё", "еще", True),
        ("незаймись", "займ*", False),
        ("скидка a+b", "a+b", True),
    ],
)
def test_word_matching(text: str, word: str, hit: bool) -> None:
    assert (find_banned(text, [normalize(word)]) is not None) is hit


async def test_ban_list_add_delete_and_clear(app: App) -> None:
    await connect(app)
    owner, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await owner.send(".ban займ*")
    await owner.send(".ban дай денег")
    assert "Всего в списке: 2" in dm_texts(app)[-1]
    before = deleted(app)
    await partner.send("привет")
    await owner.send("займи сам")
    assert deleted(app) == before
    await partner.send("займите сотку")
    await partner.send("Дай денег")
    assert deleted(app) == before + 2
    await owner.send(".ban")
    assert "займ*" in dm_texts(app)[-1] and "Удалено сообщений: 2" in dm_texts(app)[-1]
    await owner.send(".unban займ*")
    before = deleted(app)
    await partner.send("займи")
    assert deleted(app) == before
    await owner.send(".unban все")
    before = deleted(app)
    await partner.send("дай денег")
    assert deleted(app) == before
    await owner.send(".ban")
    assert "нет запрещённых слов" in dm_texts(app)[-1]

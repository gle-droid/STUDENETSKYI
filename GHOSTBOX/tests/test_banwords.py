""".ban: the owner's forbidden words."""

from __future__ import annotations

import pytest
from aiogram.methods import DeleteBusinessMessages

from app.services.banwords import find_banned, normalize
from tests.conftest import App
from tests.test_business import connect, dm_texts


def deleted(app: App) -> int:
    return app.env.calls.count(DeleteBusinessMessages)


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

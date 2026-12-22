""".antimat deletes swearing; mute and antimat delete before any other work."""

from __future__ import annotations

from aiogram.methods import DeleteBusinessMessages

from app.services.profanity import has_profanity
from tests.conftest import App
from tests.test_business import connect, dm_texts

SWEARING = ["ну ты и хуй", "нахуя", "пиздец", "заебал", "отъебись", "блять", "мудак", "сука", "долбоеб", "xyй", "хууууй", "3аебал", "fuck"]
CLEAN = ["себе", "хлебать", "небо", "страховка", "страхуется", "сабля", "мудрый", "убедить", "тебе", "хулиган", "мандарин", "сук", "мебель"]


def test_profanity_detection() -> None:
    assert [w for w in SWEARING if not has_profanity(w)] == []
    assert [w for w in CLEAN if has_profanity(w)] == []


async def test_antimat_deletes_partner_swearing_and_counts(app: App) -> None:
    await connect(app)
    owner, partner = app.owner_in_business_chat(), app.partner_in_business_chat()
    await owner.send(".antimat")
    assert "Антимат" in dm_texts(app)[-1]
    before = app.env.calls.count(DeleteBusinessMessages)
    await partner.send("привет, как дела?")
    assert app.env.calls.count(DeleteBusinessMessages) == before
    await partner.send("да пошёл ты нахуй")
    await partner.send("ну заебал")
    assert app.env.calls.count(DeleteBusinessMessages) == before + 2
    await owner.send("сам ты блять")  # the owner's own swearing stays without "все"
    assert app.env.calls.count(DeleteBusinessMessages) == before + 2
    await owner.send(".unantimat")
    assert "Удалено сообщений: 2" in dm_texts(app)[-1]
    count = app.env.calls.count(DeleteBusinessMessages)
    await partner.send("пиздец")
    assert app.env.calls.count(DeleteBusinessMessages) == count, "after .unantimat swearing stays"


async def test_antimat_all_deletes_own_swearing_but_not_commands(app: App) -> None:
    await connect(app)
    owner = app.owner_in_business_chat()
    await owner.send(".antimat все")
    assert "и твои" in dm_texts(app)[-1]
    before = app.env.calls.count(DeleteBusinessMessages)
    await owner.send("ну и хуйня")
    assert app.env.calls.count(DeleteBusinessMessages) == before + 1


async def test_muted_messages_skip_the_owner_checks_after_the_first(app: App, monkeypatch) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".mute 1h")
    calls: list[int] = []
    original = app.services.pro.has_access

    async def counting(user_id, telegram_id=None):  # type: ignore[no-untyped-def]
        calls.append(user_id)
        return await original(user_id, telegram_id)

    monkeypatch.setattr(app.services.pro, "has_access", counting)
    app.services.business.owner_ok_until.clear()
    before = app.env.calls.count(DeleteBusinessMessages)
    for text in ("раз", "два", "три"):
        await app.partner_in_business_chat().send(text)
    assert app.env.calls.count(DeleteBusinessMessages) == before + 3
    assert len(calls) == 1, "the access check runs once, then comes from memory"

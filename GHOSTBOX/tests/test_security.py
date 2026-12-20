"""Isolation between users, HTML escaping in archives, path safety, translations parity."""

from __future__ import annotations

import zipfile

from app.i18n.en import STRINGS as EN
from app.i18n.ru import STRINGS as RU
from app.services.archive_service import ArchiveRequest
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.test_business import connect


def test_translations_have_the_same_keys() -> None:
    assert set(RU) == set(EN)


async def test_archive_escapes_html_and_is_per_user(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("<script>alert('x')</script>")
    owner = await app.services.users.get_by_telegram_id(OWNER_ID)
    assert owner is not None
    result = await app.services.archive.build(ArchiveRequest(owner.id, OWNER_ID, PARTNER_ID, None, None, True, "ru", "Europe/Kyiv"))
    try:
        with zipfile.ZipFile(result.path) as archive:
            html = archive.read("index.html").decode()
        assert "<script>alert(" not in html
        assert "&lt;script&gt;" in html
    finally:
        await app.services.archive.cleanup(result)

    # Марина registers too: she sees nothing of the owner's chats or messages.
    await app.partner.send("/start")
    stranger = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert stranger is not None and stranger.id != owner.id
    chat, count, _ = await app.services.business.chat_overview(stranger.id, PARTNER_ID)
    assert chat is None and count == 0
    assert await app.services.business.get_chat(stranger.id, PARTNER_ID) is None


async def test_stored_media_paths_cannot_escape_media_dir(app: App) -> None:
    store = app.services.store
    assert store.absolute("../../etc/passwd") is None
    assert store.absolute("media/../../outside.txt") is None
    assert store.absolute("media/1/2/file.jpg") is not None

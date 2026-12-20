"""Humor: .fakechat wizard renders a watermarked picture; .bull sends phrases."""

from __future__ import annotations

from aiogram.methods import SendPhoto

from tests.conftest import OWNER_ID, App


async def test_fakechat_wizard_renders_picture(app: App) -> None:
    chat = app.env.chat(OWNER_ID)
    await app.owner.send(".fakechat")
    await app.owner.send("Вася")
    await app.owner.send("Я")
    for _ in range(2):  # skip both avatars
        prompt = chat.messages[-1]
        skip = next(b for row in prompt.reply_markup.inline_keyboard for b in row if b.callback_data.startswith("fc:skip"))
        await app.owner.click(skip, message=prompt)
    prompt = chat.messages[-1]
    dark = next(b for row in prompt.reply_markup.inline_keyboard for b in row if "dark" in (b.callback_data or ""))
    await app.owner.click(dark, message=prompt)
    await app.owner.send("[14:30] 1: ты где?\n2: уже еду 🚗")
    photo = app.env.calls.last(SendPhoto)
    assert "Шуточная имитация" in (photo.caption or "")


async def test_bull_sends_phrases(app: App) -> None:
    before = len(app.env.chat(OWNER_ID).messages)
    await app.owner.send(".bull 1")
    assert len(app.env.chat(OWNER_ID).messages) == before + 2  # the command + one phrase

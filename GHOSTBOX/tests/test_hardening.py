"""Abuse and crash resistance: replayed payments, endless trials, bursts, hostile messages and files."""

from __future__ import annotations

import asyncio
import time
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import DeleteBusinessMessages, SendMessage
from aiogram.types import SuccessfulPayment
from sqlalchemy import func, select

from app.database.models import ActionLog, AIUsage, StoredMessage
from app.database.repositories import AIUsageRepo
from app.integrations.ai_provider import AIQuotaExceeded, AIResponse
from app.integrations.telegram import notify_user
from app.middlewares.context import ThrottleMiddleware
from app.services.chat_modes import ECHO, VANISH
from app.services.sound_service import SoundError, SoundService, to_voice
from app.services.task_manager import TaskManager
from tests.conftest import OWNER_ID, PARTNER_ID, App
from tests.test_business import connect

DAY = 86400


@pytest.fixture
def trial_from_start() -> bool:
    return True


@pytest.fixture
def config_overrides() -> dict[str, object]:
    return {
        "ai_provider": "anthropic",
        "ai_api_key": "sk-shared-test-key-0123456789",
        "ai_model": "claude-opus-5-5",
        "ai_daily_requests_per_user": 3,
        "free_ai_daily_requests": 3,
    }


async def _owner(app: App):  # type: ignore[no-untyped-def]
    return await app.services.users.get_by_telegram_id(OWNER_ID)


async def test_a_payment_delivered_twice_counts_once(app: App) -> None:
    await app.owner.send("/start")
    user = await _owner(app)
    before = await app.services.pro.until(user.id)
    price = app.config.pro_price_stars
    payment = SuccessfulPayment(
        currency="XTR",
        total_amount=price,
        invoice_payload="ghostbox_pro",
        telegram_payment_charge_id="same-charge",
        provider_payment_charge_id="",
    )
    for _ in range(2):
        await app.owner.send(None, fields={"successful_payment": payment})
    assert await app.services.pro.until(user.id) == before + 30 * DAY
    async with app.services.db.session() as s:
        assert await s.scalar(select(func.count(ActionLog.id)).where(ActionLog.action == "pro.paid")) == 1


async def test_two_payments_at_once_both_add_days(app: App) -> None:
    await app.owner.send("/start")
    user = await _owner(app)
    before = await app.services.pro.until(user.id)
    await asyncio.gather(*(app.services.pro.paid(user.id, days=30) for _ in range(5)))
    assert await app.services.pro.until(user.id) == before + 150 * DAY


async def test_deleting_my_data_does_not_give_a_new_trial_or_lose_paid_days(app: App) -> None:
    await connect(app)
    await app.owner.send("/start")
    user = await _owner(app)
    until = await app.services.pro.paid(user.id, days=30)
    await app.services.settings.set(user.id, "timezone", "Europe/Paris")
    await app.services.privacy.wipe_user(user.id)

    fresh = await _owner(app)
    assert fresh.first_name is None and fresh.username is None
    assert await app.services.business.latest_for_user(fresh.id) is None
    prefs = await app.services.settings.prefs(fresh.id)
    assert prefs.is_default("timezone")
    assert await app.services.pro.start_trial(fresh.id) is False
    assert await app.services.pro.until(fresh.id) == until


async def test_a_payment_that_comes_while_the_data_is_being_deleted_is_not_lost(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await app.owner.send("/start")
    await app.partner.send("/start")
    user = await _owner(app)
    before = await app.services.pro.until(user.id)
    settings, read, clear = app.services.settings, app.services.settings.prefs, app.services.store.clear_user
    payments, cleared = [], []

    async def clear_user(user_id: int):  # type: ignore[no-untyped-def]
        cleared.append(user_id)
        return await clear(user_id)

    async def prefs(user_id: int):  # type: ignore[no-untyped-def]
        found = await read(user_id)
        if cleared and not payments:  # the wipe has just read what it keeps
            payments.append(asyncio.create_task(app.services.pro.paid(user.id, days=30)))
            await asyncio.sleep(0.1)
        return found

    monkeypatch.setattr(app.services.store, "clear_user", clear_user)
    monkeypatch.setattr(settings, "prefs", prefs)
    await app.services.privacy.wipe_user(user.id)
    assert payments and await asyncio.gather(*payments)
    assert await app.services.pro.until((await _owner(app)).id) == before + 30 * DAY


async def test_ai_burst_of_one_user_neither_blocks_others_nor_beats_the_limit(app: App) -> None:
    await app.owner.send("/start")
    await app.partner.send("/start")
    owner = await _owner(app)
    partner = await app.services.users.get_by_telegram_id(PARTNER_ID)
    release = asyncio.Event()
    done = 0

    class Provider:
        async def complete(self, request, *, model):  # type: ignore[no-untyped-def]
            nonlocal done
            if request.system == "burst":
                await release.wait()
            done += 1
            return AIResponse(text="ок", model=model)

    async def close() -> None: ...

    ai = app.services.ai
    ai.factory = SimpleNamespace(get=lambda spec: Provider(), close=close)
    message = [{"role": "user", "content": "x"}]
    burst = [asyncio.create_task(ai.generate(owner.id, system="burst", messages=message)) for _ in range(20)]
    await asyncio.sleep(0.2)
    assert await asyncio.wait_for(ai.generate(partner.id, system="other", messages=message), 3) == "ок"
    release.set()
    results = await asyncio.gather(*burst, return_exceptions=True)
    assert sum(isinstance(r, AIQuotaExceeded) for r in results) == 17
    assert (await ai.usage_today(owner.id))[0] == 3, "exactly the daily limit went out, however many came at once"


async def test_ai_usage_counts_simultaneous_requests(app: App) -> None:
    await app.owner.send("/start")
    user = await _owner(app)
    day = date(2030, 1, 1)

    async def request() -> bool:
        async with app.services.db.session() as s:
            allowed = await AIUsageRepo(s).reserve(user.id, day, max_requests=6, max_tokens=1000)
        if allowed:
            async with app.services.db.session() as s:
                await AIUsageRepo(s).add(user.id, day, input_tokens=1, output_tokens=2)
        return allowed

    assert sorted(await asyncio.gather(*(request() for _ in range(9)))) == [False] * 3 + [True] * 6
    async with app.services.db.session() as s:
        row = await s.scalar(select(AIUsage).where(AIUsage.day == day))
        assert (row.requests, row.input_tokens, row.output_tokens) == (6, 6, 12)
        assert not await AIUsageRepo(s).reserve(user.id, day, max_tokens=18), "the token limit works on its own"
        assert await AIUsageRepo(s).reserve(user.id, day), "no limits"


async def test_ghost_copies_a_long_message_full_of_html(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".ghost")
    await app.partner_in_business_chat().send("&" * 4096)
    copy = [c.text for c in app.env.calls.all(SendMessage) if c.chat_id == OWNER_ID][-1]
    body = copy.split("\n", 1)[1]
    assert body.replace("&amp;", "") == "…" and body.count("&amp;") > 3900


async def test_vanish_is_retried_after_a_flood_wait(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    await connect(app)
    user = await _owner(app)
    modes = app.services.modes
    await modes.set(user.id, PARTNER_ID, VANISH, True, {"delay": 60, "pending": [[5, 1, "bc-ghost"]]})
    original = Bot.delete_business_messages

    async def flooded(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        method = DeleteBusinessMessages(business_connection_id="bc-ghost", message_ids=[5])
        raise TelegramRetryAfter(method=method, message="Too Many Requests", retry_after=5)

    monkeypatch.setattr(Bot, "delete_business_messages", flooded)
    assert await app.services.ghost.process_vanish() == 0
    assert (await modes.get(user.id, PARTNER_ID, VANISH))[1]["pending"], "kept for the next run"
    monkeypatch.setattr(Bot, "delete_business_messages", original)
    await app.services.ghost.process_vanish()
    assert not (await modes.get(user.id, PARTNER_ID, VANISH))[1]["pending"]


async def test_a_counter_update_does_not_turn_a_mode_back_on(app: App) -> None:
    await app.owner.send("/start")
    user = await _owner(app)
    modes = app.services.modes
    for _ in range(10):
        await modes.set(user.id, 1, ECHO, True, {"count": 0})
        await asyncio.gather(modes.update_config(user.id, 1, ECHO, count=1), modes.set(user.id, 1, ECHO, False))
        assert not await modes.is_enabled(user.id, 1, ECHO)


async def test_auto_reply_cooldown_survives_the_end_of_a_batch(app: App) -> None:
    service = app.services.sokrat
    service.debounce, service.cooldown = 0.0, 0.4
    answered: list[float] = []

    async def answer(*_) -> None:  # type: ignore[no-untyped-def]
        answered.append(time.monotonic())

    service._answer = answer  # type: ignore[method-assign]
    target = SimpleNamespace(user_id=1, chat_id=2)
    for _ in range(2):
        service.on_incoming(target, SimpleNamespace())  # type: ignore[arg-type]
        await asyncio.sleep(0.1)
    await asyncio.sleep(0.5)
    assert len(answered) == 2 and answered[1] - answered[0] >= 0.4


async def test_sound_never_follows_a_redirect_to_another_host(app: App) -> None:
    contacted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        contacted.append(request.url.host)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"})

    service = SoundService(app.services.bot, app.services.settings, transport=httpx.MockTransport(handler))
    with pytest.raises(SoundError) as error:
        await service.download_from_link("https://www.myinstants.com/x.mp3")
    await service.close()
    assert error.value.key == "sound.bad_link" and contacted == ["www.myinstants.com"]


async def test_ffmpeg_refuses_playlists() -> None:
    for playlist in (b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n", b"ffconcat version 1.0\nfile '/etc/passwd'\n"):
        with pytest.raises(SoundError):
            await to_voice(playlist)


async def test_messages_are_not_stored_on_a_full_disk(app: App) -> None:
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    app.services.store.disk.percent = lambda: 96.0
    await app.partner_in_business_chat().send("не влезет")
    async with app.services.db.session() as s:
        assert await s.scalar(select(func.count(StoredMessage.id)).where(StoredMessage.text == "не влезет")) == 0


async def test_cancelling_a_task_before_its_first_step_does_not_hang(app: App) -> None:
    await app.owner.send("/start")
    user = await _owner(app)
    manager = TaskManager(app.services.db, 5)

    async def runner(_) -> None:  # type: ignore[no-untyped-def]
        await asyncio.sleep(60)

    handle = await manager.start(user_id=user.id, chat_id=1, task_type="spam", config={}, runner=runner)
    await asyncio.wait_for(manager.cancel(handle.task_id), 3)
    assert manager.count() == 0


async def test_group_commands_are_throttled_and_ordinary_messages_are_not() -> None:
    from aiogram.types import Chat, Message, User

    passed: list[str] = []

    async def handler(event, data) -> None:  # type: ignore[no-untyped-def]
        passed.append(event.text)

    throttle = ThrottleMiddleware(limit=2, window=60)
    for text in [".help"] * 5 + ["привет"] * 5:
        message = Message(
            message_id=1, date=0, chat=Chat(id=-1, type="supergroup"), from_user=User(id=1, is_bot=False, first_name="x"), text=text
        )
        await throttle(handler, message, {"services": SimpleNamespace(config=SimpleNamespace(default_language="ru"))})
    assert passed == [".help"] * 2 + ["привет"] * 5


async def test_sql_errors_do_not_show_personal_data(app: App) -> None:
    from sqlalchemy import text

    with pytest.raises(Exception) as error:
        async with app.services.db.session() as s:
            await s.execute(text("INSERT INTO nowhere VALUES (:name)"), {"name": "Марина"})
    assert "Марина" not in str(error.value)


async def test_coming_back_gives_no_second_trial_and_no_second_referral_bonus(app: App) -> None:
    """Blocks the bot, deletes the data, starts again by an invite link, again and again: nothing is given twice."""
    await app.partner.send("/start")
    friend = await app.services.users.get_by_telegram_id(PARTNER_ID)
    assert friend is not None
    await app.owner.send(f"/start ref_{friend.id}")
    mine, theirs = await app.services.pro.until((await _owner(app)).id), await app.services.pro.until(friend.id)
    for wipe in (False, True, True):
        user = await _owner(app)
        if wipe:
            await app.services.privacy.wipe_user(user.id)
        else:
            with app.env.blocked(chat_id=OWNER_ID):
                await notify_user(app.env.bot, OWNER_ID, "ты тут?")
        for start in ("/start", f"/start ref_{friend.id}"):
            await app.owner.send(start)
        assert await app.services.pro.until((await _owner(app)).id) == mine
        assert await app.services.pro.until(friend.id) == theirs
    assert (await app.services.settings.prefs(friend.id)).get("ref.count") == 1

    # When the days are over, starting again does not bring them back either.
    user = await _owner(app)
    await app.services.settings.set(user.id, "pro.until", 1)
    await app.services.privacy.wipe_user(user.id)
    await app.owner.send(f"/start ref_{friend.id}")
    assert not await app.services.pro.has_access((await _owner(app)).id, OWNER_ID)


async def test_a_new_inviter_record_does_not_open_five_more_bonuses(app: App) -> None:
    await app.owner.send("/start")
    await app.services.settings.set((await _owner(app)).id, "ref.count", app.config.ref_max_rewards)
    await app.services.privacy.wipe_user((await _owner(app)).id)
    owner = await _owner(app)
    before = await app.services.pro.until(owner.id)
    await app.partner.send(f"/start ref_{owner.id}")
    assert await app.services.pro.until(owner.id) == before

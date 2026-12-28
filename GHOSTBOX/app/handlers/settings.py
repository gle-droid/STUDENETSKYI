"""Settings, privacy & storage, feature switches and active tasks."""

from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message

from app.commands.registry import CATEGORY_ORDER
from app.container import Services
from app.database.models import User
from app.database.repositories import MediaRepo, MessageRepo
from app.handlers.business_menu import chats_screen
from app.handlers.common import answer, menu_message
from app.handlers.states import SettingsInput
from app.i18n import LANGUAGE_NAMES, count, t
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import NavCb, SetCb, TaskCb
from app.keyboards.common import DANGER, PRIMARY, back_button, btn, confirm_row, rows, toggle
from app.services.settings_service import Prefs
from app.ui.screen import Row, Screen
from app.ui.texts import feature_enabled
from app.utils.formatting import fmt_datetime, h, human_size, one_line, to_local, truncate
from app.utils.validators import find_timezone, parse_int

router = Router(name="settings")

TOGGLES = {
    "notif": "notifications",
    "storage": "storage.enabled",
    "media": "storage.media",
    "antidelete": "antidelete.enabled",
    "edits": "antidelete.edits",
    "own": "antidelete.own",
    "delcmd": "business.delete_commands",
    "profanity": "ai.profanity",
}
PRIVACY_TOGGLES = {"storage", "media", "antidelete", "edits", "own"}
PARAM_TOGGLES = {"delcmd", "profanity"}
RETENTION_CHOICES = (7, 14, 30, 90, 180, 365)
TIMEZONES = (
    "Europe/Kyiv",
    "Europe/Warsaw",
    "Europe/Berlin",
    "Europe/London",
    "Europe/Minsk",
    "Europe/Moscow",
    "Asia/Tbilisi",
    "Asia/Almaty",
    "Asia/Tashkent",
    "America/New_York",
)
PRINT_CHOICES = (5, 10, 15, 30, 60)
BULL_CHOICES = ((2, 4), (1, 2), (3, 5), (1, 6))


def _switch(lang: str, label: str, on: object, key: str) -> InlineKeyboardButton:
    return toggle(t(lang, label), on, SetCb(key=key).pack())


# ---------------------------------------------------------------------- screens
async def settings_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    zone = str(prefs.get("timezone"))
    city = t(lang, f"tz.{zone}") if zone in TIMEZONES else zone.split("/")[-1].replace("_", " ")
    buttons = [
        t(lang, "settings.group_common"),
        [
            btn(t(lang, "settings.btn_lang_value", value=LANGUAGE_NAMES.get(lang, lang)), SetCb(key="lang").pack()),
            btn(t(lang, "settings.btn_tz", value=city), SetCb(key="tz").pack()),
        ],
        [_switch(lang, "settings.btn_notif", prefs.get("notifications"), "notif")],
        t(lang, "settings.group_bot"),
        [btn(t(lang, "settings.btn_features"), NavCb(to="features").pack(), PRIMARY)],
        [btn(t(lang, "settings.btn_params"), NavCb(to="params").pack()), btn(t(lang, "settings.btn_ai"), NavCb(to="ai_settings").pack())],
        [
            btn(t(lang, "settings.btn_chats"), NavCb(to="chats").pack()),
            btn(t(lang, "settings.btn_tasks", count=len(services.tasks.find(user.id))), NavCb(to="tasks").pack()),
        ],
        [btn(t(lang, "settings.btn_privacy"), NavCb(to="privacy").pack())],
        [btn(t(lang, "settings.btn_reset"), SetCb(key="reset").pack())],
        [back_button(lang, "main")],
    ]
    return Screen("settings", t(lang, "settings.now", time=f"{to_local(datetime.now(UTC), zone):%H:%M}"), buttons)


async def privacy_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    async with services.db.session() as s:
        messages = await MessageRepo(s).count(user.id)
        files, size = await MediaRepo(s).stats(user.id)
    text = t(
        lang,
        "privacy.title",
        messages=count(lang, "message", messages),
        files=count(lang, "file", files),
        size=human_size(size, lang),
    )
    days = count(lang, "day", int(prefs.get("storage.retention_days")))
    buttons = [
        t(lang, "privacy.group_archive"),
        [_switch(lang, "privacy.btn_storage", prefs.get("storage.enabled"), "storage")],
        [_switch(lang, "privacy.btn_media", prefs.get("storage.media"), "media")],
        [btn(t(lang, "privacy.btn_retention", days=days), SetCb(key="retention").pack(), PRIMARY)],
        t(lang, "privacy.group_deleted"),
        [_switch(lang, "privacy.btn_antidelete", prefs.antidelete_any, "antidelete")],
        [_switch(lang, "privacy.btn_edits", prefs.get("antidelete.edits"), "edits")],
        [_switch(lang, "privacy.btn_own", prefs.get("antidelete.own"), "own")],
        t(lang, "privacy.group_data"),
        [btn(t(lang, "privacy.btn_clear"), SetCb(key="clear").pack())],
        [btn(t(lang, "privacy.btn_wipe"), SetCb(key="wipe").pack())],
        [back_button(lang, "settings")],
    ]
    return Screen("privacy", text, buttons)


def _choice(label: str, chosen: bool, data: SetCb) -> InlineKeyboardButton:
    return btn(f"✅ {label}" if chosen else label, data.pack())


def retention_screen(lang: str, prefs: Prefs) -> Screen:
    now = int(prefs.get("storage.retention_days"))
    choices = [_choice(count(lang, "day", d), d == now, SetCb(key="retention", value=str(d))) for d in RETENTION_CHOICES]
    return Screen("privacy", t(lang, "privacy.retention_prompt"), [*rows(choices, 2), [back_button(lang, "privacy")]])


def timezone_screen(lang: str, prefs: Prefs) -> Screen:
    """Cities with their current time: the right one is the button that shows the time on your clock."""
    now, zone = datetime.now(UTC), prefs.get("timezone")
    choices = [
        _choice(f"{t(lang, f'tz.{name}')} · {to_local(now, name):%H:%M}", name == zone, SetCb(key="tz", value=name)) for name in TIMEZONES
    ]
    return Screen("settings", t(lang, "settings.tz_prompt"), [*rows(choices, 2), [back_button(lang, "settings")]])


async def features_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    buttons: list[Row] = []
    on = total = 0
    for category in CATEGORY_ORDER:
        features = [feature for feature in services.registry.features(category) if services.switch.switchable(feature.key)]
        if not features:
            continue
        switches = []
        for feature in features:
            enabled = feature_enabled(prefs, feature)
            on, total = on + enabled, total + 1
            switches.append(toggle(t(lang, f"feat.{feature.key}.title"), enabled, SetCb(key="feat", value=feature.key).pack()))
        buttons += [t(lang, f"cat.{category.value}"), *rows(switches, 2)]
    return Screen("settings", t(lang, "features.title", on=on, total=total), [*buttons, [back_button(lang, "settings")]])


async def params_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    """How the functions behave: a button is a switch or shows the next value when it is pressed."""
    buttons = [
        [_switch(lang, "features.btn_delete_cmds", prefs.get("business.delete_commands"), "delcmd")],
        [_switch(lang, "features.btn_profanity", prefs.get("ai.profanity"), "profanity")],
        [btn(t(lang, "features.btn_spam_interval", value=prefs.get("spam.interval")), SetCb(key="spam_int").pack())],
        [btn(t(lang, "features.btn_print_minutes", value=prefs.get("print.minutes")), SetCb(key="print_min").pack())],
        [btn(t(lang, "features.btn_bull_range", min=prefs.get("bull.min"), max=prefs.get("bull.max")), SetCb(key="bull").pack())],
        [back_button(lang, "settings")],
    ]
    return Screen("settings", t(lang, "params.title"), buttons)


async def tasks_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    handles = sorted(services.tasks.find(user.id), key=lambda handle: handle.task_id)
    tz = str(prefs.get("timezone"))
    lines = []
    buttons = []
    for handle in handles:
        kind = t(lang, f"task.{handle.task_type}")
        chat = str(handle.config.get("chat_title") or handle.chat_id)
        started = handle.config.get("started_at")
        since = fmt_datetime(datetime.fromisoformat(started), tz) if started else "—"
        lines.append(t(lang, "tasks.item", type=kind, chat=one_line(chat), since=since))
        stop = TaskCb(action="stop", task_id=handle.task_id).pack()
        buttons.append([btn(t(lang, "tasks.btn_stop", type=kind, chat=truncate(chat, 30)), stop, DANGER)])
    if len(handles) > 1:
        buttons.append([btn(t(lang, "tasks.btn_stop_all"), TaskCb(action="stopall").pack(), DANGER)])
    buttons.append([back_button(lang, "settings")])
    text = t(lang, "tasks.title", count=len(handles)) + "\n\n" + "\n".join(lines) if handles else t(lang, "tasks.empty")
    return Screen("tasks", text, buttons)


SCREENS = {
    "settings": settings_screen,
    "privacy": privacy_screen,
    "features": features_screen,
    "params": params_screen,
    "tasks": tasks_screen,
    "chats": chats_screen,
}


async def show(callback: CallbackQuery, services: Services, user: User, lang: str, name: str) -> None:
    prefs = await services.settings.prefs(user.id)
    lang = services.settings.resolve_language(prefs, callback.from_user.language_code)
    screen = await SCREENS[name](services, user, lang, prefs)
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))


# ---------------------------------------------------------------------- callbacks
@router.callback_query(NavCb.filter(F.to.in_(set(SCREENS) - {"chats"})))
async def on_nav(callback: CallbackQuery, callback_data: NavCb, services: Services, user: User, lang: str) -> None:
    await show(callback, services, user, lang, callback_data.to)
    await answer(callback)


@router.callback_query(SetCb.filter())
async def on_setting(
    callback: CallbackQuery, callback_data: SetCb, services: Services, user: User, lang: str, prefs: Prefs, state: FSMContext
) -> None:
    key, value = callback_data.key, callback_data.value
    settings = services.settings
    edit = menu_message(callback)

    if key in TOGGLES:
        if key == "antidelete":
            new_value = not prefs.antidelete_any
            if new_value and not prefs.feature_on("antidelete") and prefs.get("antidelete.chats"):
                await services.switch.set(user.id, "antidelete", True)  # it was paused: the chosen chats are caught again
            elif not await services.catch_deleted(user, new_value):
                await answer(callback, t(lang, "pro.required", price=services.config.pro_price_stars), show_alert=True)
                return
        else:
            new_value = await settings.toggle(user.id, TOGGLES[key])
        await services.audit.log(user.id, "setting", key=TOGGLES[key], value=new_value)
        target = "privacy" if key in PRIVACY_TOGGLES else "params" if key in PARAM_TOGGLES else "settings"
        await show(callback, services, user, lang, target)
        await answer(callback, t(lang, "settings.saved"))
        return
    if key == "catch":  # the button after connecting and in the main menu
        from app.handlers.menu import main_screen

        if not await services.catch_deleted(user, True):
            await answer(callback, t(lang, "pro.required", price=services.config.pro_price_stars), show_alert=True)
            return
        await services.ui.show(callback.from_user.id, lang, await main_screen(services, user, lang), edit=edit)
        await answer(callback, t(lang, "antidelete.caught_on"), show_alert=True)
        return
    if key == "lang":
        await settings.set(user.id, "lang", "en" if lang == "ru" else "ru")
        await show(callback, services, user, lang, "settings")
        await answer(callback)
        return
    if key == "tz":
        if value in TIMEZONES:
            await settings.set(user.id, "timezone", value)
            await show(callback, services, user, lang, "settings")
            await answer(callback, t(lang, "settings.saved"))
        elif value:
            await answer(callback, t(lang, "err.callback_expired"))
        else:
            await services.ui.show(callback.from_user.id, lang, timezone_screen(lang, prefs), edit=edit)
            await state.set_state(SettingsInput.timezone)  # or the user types another city
            await answer(callback)
        return
    if key == "retention":
        days = parse_int(value, 1, 365)
        if days is not None:
            await settings.set(user.id, "storage.retention_days", days)
            await show(callback, services, user, lang, "privacy")
            await answer(callback, t(lang, "settings.saved"))
        elif value:
            await answer(callback, t(lang, "err.callback_expired"))
        else:
            await services.ui.show(callback.from_user.id, lang, retention_screen(lang, prefs), edit=edit)
            await answer(callback)
        return
    if key == "feat":
        enabled = await services.switch.set(user.id, value)
        if enabled is None:
            await answer(callback, t(lang, "err.callback_expired"))
            return
        await show(callback, services, user, lang, "features")
        await answer(callback, t(lang, "card.toggled_on" if enabled else "card.toggled_off"))
        return
    if key == "spam_int":
        options = sorted({max(services.config.spam_min_interval, v) for v in (0.1, 0.3, 0.5, 1.0, 2.0, 5.0)})
        current = float(prefs.get("spam.interval"))
        nxt = next((v for v in options if v > current), options[0])
        await settings.set(user.id, "spam.interval", nxt)
        await show(callback, services, user, lang, "params")
        await answer(callback)
        return
    if key == "print_min":
        options = [m for m in PRINT_CHOICES if m <= services.config.print_max_minutes] or [services.config.print_max_minutes]
        current = int(prefs.get("print.minutes"))
        await settings.set(user.id, "print.minutes", next((m for m in options if m > current), options[0]))
        await show(callback, services, user, lang, "params")
        await answer(callback)
        return
    if key == "bull":
        current = (int(prefs.get("bull.min")), int(prefs.get("bull.max")))
        index = BULL_CHOICES.index(current) + 1 if current in BULL_CHOICES else 0
        low, high = BULL_CHOICES[index % len(BULL_CHOICES)]
        await settings.set_many(user.id, {"bull.min": low, "bull.max": high})
        await show(callback, services, user, lang, "params")
        await answer(callback)
        return
    if key == "modes_off":
        stopped = await services.switch.modes_off(user.id)
        await show(callback, services, user, lang, "chats")
        await answer(callback, t(lang, "features.modes_off_done", count=stopped), show_alert=True)
        return
    if key in {"reset", "clear", "wipe"}:
        if value != "yes":
            section, verb = ("settings", "btn.reset") if key == "reset" else ("privacy", "btn.delete")
            yes, no = SetCb(key=key, value="yes").pack(), NavCb(to=section).pack()
            screen = Screen(section, t(lang, f"{section}.{key}_confirm"), [confirm_row(t(lang, verb), yes, t(lang, "btn.cancel"), no)])
            await services.ui.show(callback.from_user.id, lang, screen, edit=edit)
            await answer(callback)
            return
        if key == "reset":
            await services.switch.modes_off(user.id)
            await settings.reset(user.id)
            await services.ai.reset(user.id)
            await services.audit.log(user.id, "settings.reset")
            await show(callback, services, user, lang, "settings")
            await answer(callback, t(lang, "settings.reset_done"), show_alert=True)
            return
        if key == "clear":
            deleted = await services.privacy.clear_archive(user.id)
            await show(callback, services, user, lang, "privacy")
            await answer(callback, t(lang, "privacy.cleared", messages=count(lang, "message", deleted)), show_alert=True)
            return
        await services.privacy.wipe_user(user.id)
        await answer(callback)
        if edit is not None:
            try:
                await edit.delete()
            except Exception:
                pass
        await notify_user(services.bot, callback.from_user.id, t(lang, "privacy.wiped"))
        return
    await answer(callback, t(lang, "err.callback_expired"))


@router.callback_query(TaskCb.filter())
async def on_task(callback: CallbackQuery, callback_data: TaskCb, services: Services, user: User, lang: str) -> None:
    if callback_data.action == "stopall":
        stopped = len(await services.tasks.cancel_where(user.id))
    else:
        stopped = 1 if await services.tasks.cancel(callback_data.task_id, user_id=user.id) else 0
    await services.audit.log(user.id, "tasks.stop", count=stopped)
    await answer(callback, t(lang, "tasks.stopped", count=stopped))
    message = menu_message(callback)
    if message is not None and services.ui.is_menu(message):
        await show(callback, services, user, lang, "tasks")
    elif message is not None and stopped:
        # A stop button under a notification: remove the button so it is not pressed twice.
        try:
            await message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass


@router.message(SettingsInput.timezone, F.chat.type == "private", F.text)
async def on_timezone(message: Message, services: Services, user: User, lang: str, state: FSMContext) -> None:
    value = find_timezone(message.text or "")
    if value is None:
        await message.answer(t(lang, "settings.tz_invalid"))
        return
    await services.settings.set(user.id, "timezone", value)
    await state.clear()
    await message.answer(t(lang, "settings.tz_done", value=h(value)))
    prefs = await services.settings.prefs(user.id)
    await services.ui.show(message.chat.id, lang, await settings_screen(services, user, lang, prefs))

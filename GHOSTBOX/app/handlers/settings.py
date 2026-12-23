"""Settings, privacy & storage, feature switches and active tasks."""

from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app.container import Services
from app.database.models import User
from app.database.repositories import MediaRepo, MessageRepo
from app.handlers.common import answer, menu_message
from app.handlers.states import SettingsInput
from app.i18n import LANGUAGE_NAMES, t
from app.integrations.telegram import notify_user
from app.keyboards.callbacks import NavCb, SetCb, TaskCb
from app.keyboards.common import DANGER, PRIMARY, SUCCESS, back_button, btn, confirm_kb, rows
from app.services.settings_service import Prefs
from app.ui.screen import Screen
from app.ui.texts import feature_enabled, feature_title
from app.utils.formatting import fmt_datetime, h, human_size, to_local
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
FEATURE_TOGGLES = {"delcmd", "profanity"}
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


def onoff(lang: str, value: object) -> str:
    return t(lang, "on" if value else "off")


# ---------------------------------------------------------------------- screens
async def settings_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    text = (
        t(lang, "settings.title")
        + "\n\n"
        + t(
            lang,
            "settings.summary",
            lang=LANGUAGE_NAMES.get(lang, lang),
            tz=h(prefs.get("timezone")),
            notif=onoff(lang, prefs.get("notifications")),
        )
    )
    buttons = [
        [
            btn(t(lang, "settings.btn_lang_value", value=LANGUAGE_NAMES.get(lang, lang)), SetCb(key="lang").pack()),
            btn(t(lang, "settings.btn_tz", value=h(prefs.get("timezone"))), SetCb(key="tz").pack()),
        ],
        [btn(t(lang, "settings.btn_notif", value=onoff(lang, prefs.get("notifications"))), SetCb(key="notif").pack())],
        [btn(t(lang, "settings.btn_privacy"), NavCb(to="privacy").pack(), PRIMARY)],
        [btn(t(lang, "settings.btn_features"), NavCb(to="features").pack(), PRIMARY)],
        [
            btn(t(lang, "settings.btn_chats"), NavCb(to="chats").pack()),
            btn(t(lang, "settings.btn_accounts"), NavCb(to="business").pack()),
        ],
        [btn(t(lang, "settings.btn_ai"), NavCb(to="ai").pack())],
        [btn(t(lang, "settings.btn_reset"), SetCb(key="reset").pack(), DANGER)],
        [back_button(lang, "main")],
    ]
    return Screen("settings", text, InlineKeyboardMarkup(inline_keyboard=buttons))


async def privacy_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    async with services.db.session() as s:
        messages = await MessageRepo(s).count(user.id)
        media, size = await MediaRepo(s).stats(user.id)
    text = t(lang, "privacy.title", messages=messages, media=media, size=human_size(size))
    buttons = [
        [btn(t(lang, "privacy.btn_storage", value=onoff(lang, prefs.get("storage.enabled"))), SetCb(key="storage").pack())],
        [btn(t(lang, "privacy.btn_media", value=onoff(lang, prefs.get("storage.media"))), SetCb(key="media").pack())],
        [btn(t(lang, "privacy.btn_antidelete", value=onoff(lang, prefs.antidelete_on)), SetCb(key="antidelete").pack())],
        [btn(t(lang, "privacy.btn_edits", value=onoff(lang, prefs.get("antidelete.edits"))), SetCb(key="edits").pack())],
        [btn(t(lang, "privacy.btn_own", value=onoff(lang, prefs.get("antidelete.own"))), SetCb(key="own").pack())],
        [btn(t(lang, "privacy.btn_retention", days=prefs.get("storage.retention_days")), SetCb(key="retention").pack(), PRIMARY)],
        [btn(t(lang, "privacy.btn_clear"), SetCb(key="clear").pack(), DANGER)],
        [btn(t(lang, "privacy.btn_wipe"), SetCb(key="wipe").pack(), DANGER)],
        [back_button(lang, "settings")],
    ]
    return Screen("privacy", text, InlineKeyboardMarkup(inline_keyboard=buttons))


def retention_screen(lang: str) -> Screen:
    choices = [btn(t(lang, "privacy.retention_value", days=d), SetCb(key="retention", value=str(d)).pack()) for d in RETENTION_CHOICES]
    buttons = rows(choices, 3) + [[back_button(lang, "privacy")]]
    return Screen("privacy", t(lang, "privacy.retention_prompt"), InlineKeyboardMarkup(inline_keyboard=buttons))


def timezone_screen(lang: str) -> Screen:
    """Cities with their current time: the right one is the button that shows the time on your clock."""
    now = datetime.now(UTC)
    choices = [btn(f"{t(lang, f'tz.{name}')} · {to_local(now, name):%H:%M}", SetCb(key="tz", value=name).pack()) for name in TIMEZONES]
    buttons = rows(choices, 2) + [[back_button(lang, "settings")]]
    return Screen("settings", t(lang, "settings.tz_prompt"), InlineKeyboardMarkup(inline_keyboard=buttons))


async def features_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    text = t(lang, "features.title") + "\n\n" + t(lang, "features.toggle_hint") + "\n" + t(lang, "features.cycle_hint")
    toggles = []
    for feature in services.registry.features():
        if not services.switch.switchable(feature.key):
            continue
        enabled = feature_enabled(prefs, feature)
        toggles.append(
            btn(
                t(lang, "features.btn_feature", state="✅" if enabled else "❌", title=feature_title(lang, feature)),
                SetCb(key="feat", value=feature.key).pack(),
                SUCCESS if enabled else None,
            )
        )
    buttons = rows(toggles, 2)
    buttons += [
        [btn(t(lang, "features.btn_delete_cmds", value=onoff(lang, prefs.get("business.delete_commands"))), SetCb(key="delcmd").pack())],
        [btn(t(lang, "features.btn_profanity", value=onoff(lang, prefs.get("ai.profanity"))), SetCb(key="profanity").pack())],
        [
            btn(t(lang, "features.btn_spam_interval", value=prefs.get("spam.interval")), SetCb(key="spam_int").pack()),
            btn(t(lang, "features.btn_print_minutes", value=prefs.get("print.minutes")), SetCb(key="print_min").pack()),
        ],
        [btn(t(lang, "features.btn_bull_range", min=prefs.get("bull.min"), max=prefs.get("bull.max")), SetCb(key="bull").pack())],
        [btn(t(lang, "features.btn_tasks", count=len(services.tasks.find(user.id))), NavCb(to="tasks").pack(), PRIMARY)],
        [btn(t(lang, "features.btn_modes_off"), SetCb(key="modes_off").pack(), DANGER)],
        [back_button(lang, "settings")],
    ]
    return Screen("settings", text, InlineKeyboardMarkup(inline_keyboard=buttons))


async def tasks_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    handles = sorted(services.tasks.find(user.id), key=lambda handle: handle.task_id)
    tz = str(prefs.get("timezone"))
    lines = [t(lang, "tasks.title"), ""]
    buttons = []
    if not handles:
        lines.append(t(lang, "tasks.empty"))
    for handle in handles:
        kind = t(lang, f"task.{handle.task_type}")
        chat = handle.config.get("chat_title") or str(handle.chat_id)
        started = handle.config.get("started_at")
        since = fmt_datetime(datetime.fromisoformat(started), tz) if started else "—"
        lines.append(t(lang, "tasks.item", type=kind, chat=h(chat), since=since))
        buttons.append(
            [btn(t(lang, "tasks.btn_stop", type=kind, id=handle.task_id), TaskCb(action="stop", task_id=handle.task_id).pack(), DANGER)]
        )
    if len(handles) > 1:
        buttons.append([btn(t(lang, "tasks.btn_stop_all"), TaskCb(action="stopall").pack(), DANGER)])
    buttons.append([back_button(lang, "features")])
    return Screen("tasks", "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons))


SCREENS = {"settings": settings_screen, "privacy": privacy_screen, "features": features_screen, "tasks": tasks_screen}


async def show(callback: CallbackQuery, services: Services, user: User, lang: str, name: str) -> None:
    prefs = await services.settings.prefs(user.id)
    lang = services.settings.resolve_language(prefs, callback.from_user.language_code)
    screen = await SCREENS[name](services, user, lang, prefs)
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))


# ---------------------------------------------------------------------- callbacks
@router.callback_query(NavCb.filter(F.to.in_(set(SCREENS))))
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
        if key == "antidelete" and not prefs.feature_on("antidelete"):
            # Shown as "off" because the whole feature is off: turning it on here means both switches.
            await services.switch.set(user.id, "antidelete", True)
            new_value = await settings.set(user.id, TOGGLES[key], True)
        else:
            new_value = await settings.toggle(user.id, TOGGLES[key])
        await services.audit.log(user.id, "setting", key=TOGGLES[key], value=new_value)
        target = "privacy" if key in PRIVACY_TOGGLES else "features" if key in FEATURE_TOGGLES else "settings"
        await show(callback, services, user, lang, target)
        await answer(callback, t(lang, "settings.saved"))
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
            await services.ui.show(callback.from_user.id, lang, timezone_screen(lang), edit=edit)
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
            await services.ui.show(callback.from_user.id, lang, retention_screen(lang), edit=edit)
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
        await show(callback, services, user, lang, "features")
        await answer(callback)
        return
    if key == "print_min":
        options = [m for m in PRINT_CHOICES if m <= services.config.print_max_minutes] or [services.config.print_max_minutes]
        current = int(prefs.get("print.minutes"))
        await settings.set(user.id, "print.minutes", next((m for m in options if m > current), options[0]))
        await show(callback, services, user, lang, "features")
        await answer(callback)
        return
    if key == "bull":
        current = (int(prefs.get("bull.min")), int(prefs.get("bull.max")))
        index = BULL_CHOICES.index(current) + 1 if current in BULL_CHOICES else 0
        low, high = BULL_CHOICES[index % len(BULL_CHOICES)]
        await settings.set_many(user.id, {"bull.min": low, "bull.max": high})
        await show(callback, services, user, lang, "features")
        await answer(callback)
        return
    if key == "modes_off":
        count = await services.switch.modes_off(user.id)
        await show(callback, services, user, lang, "features")
        await answer(callback, t(lang, "features.modes_off_done", count=count), show_alert=True)
        return
    if key in {"reset", "clear", "wipe"}:
        if value != "yes":
            prompts = {"reset": "settings.reset_confirm", "clear": "privacy.clear_confirm", "wipe": "privacy.wipe_confirm"}
            back = {"reset": "settings", "clear": "privacy", "wipe": "privacy"}[key]
            screen = Screen(
                "privacy" if key != "reset" else "settings",
                t(lang, prompts[key]),
                confirm_kb(lang, SetCb(key=key, value="yes").pack(), NavCb(to=back).pack()),
            )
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
            count = await services.privacy.clear_archive(user.id)
            await show(callback, services, user, lang, "privacy")
            await answer(callback, t(lang, "privacy.cleared", count=count), show_alert=True)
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
        handles = await services.tasks.cancel_where(user.id)
        count = len(handles)
    else:
        handle = await services.tasks.cancel(callback_data.task_id, user_id=user.id)
        count = 1 if handle else 0
    await services.audit.log(user.id, "tasks.stop", count=count)
    await answer(callback, t(lang, "tasks.stopped", count=count))
    message = menu_message(callback)
    if message is not None and message.photo:
        await show(callback, services, user, lang, "tasks")
    elif message is not None and count:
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

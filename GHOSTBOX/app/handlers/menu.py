"""Main menu, feature catalogue, help and profile screens."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from app.commands.registry import CATEGORY_ORDER, Category
from app.container import Services
from app.database.models import User
from app.database.repositories import ChatRepo, MediaRepo, MessageRepo
from app.handlers.common import answer, menu_message
from app.i18n import LANGUAGE_NAMES, t
from app.keyboards.callbacks import CatCb, FeatCb, NavCb
from app.keyboards.common import DANGER, PRIMARY, SUCCESS, back_button, btn
from app.services.settings_service import Prefs
from app.ui.screen import Screen
from app.ui.texts import command_list, feature_card, feature_enabled, feature_title
from app.utils.formatting import fmt_datetime, h, human_size, split_text

router = Router(name="menu")


# ---------------------------------------------------------------------- screens
async def main_screen(services: Services, user: User, lang: str) -> Screen:
    connection = await services.business.active_for_user(user.id)
    text = t(lang, "start.welcome")
    if connection is not None:
        text += "\n\n" + t(lang, "start.connected_hint")
    else:
        text += "\n\n" + t(lang, "start.hint")
    business = (
        btn(t(lang, "menu.business_on"), NavCb(to="business").pack(), PRIMARY)
        if connection
        else btn(t(lang, "menu.business"), NavCb(to="business").pack(), SUCCESS)
    )
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [btn(t(lang, "menu.functions"), NavCb(to="functions").pack(), PRIMARY)],
            [btn(t(lang, "menu.pro"), NavCb(to="pro").pack(), SUCCESS)],
            [business],
            [btn(t(lang, "menu.ai"), NavCb(to="ai").pack()), btn(t(lang, "menu.settings"), NavCb(to="settings").pack())],
            [btn(t(lang, "menu.help"), NavCb(to="help").pack()), btn(t(lang, "menu.profile"), NavCb(to="profile").pack())],
            [btn(t(lang, "menu.donate"), NavCb(to="donate").pack())],
        ]
    )
    if user.telegram_id in services.config.admin_ids:
        markup.inline_keyboard.append([btn(t(lang, "menu.admin"), NavCb(to="admin").pack(), PRIMARY)])
    return Screen("main", text, markup)


def functions_screen(lang: str) -> Screen:
    lines = [t(lang, "functions.title"), ""]
    lines += [f"{t(lang, f'cat.{c.value}')} — <i>{t(lang, f'cat.{c.value}.desc')}</i>" for c in CATEGORY_ORDER]
    buttons = [[btn(t(lang, f"cat.{c.value}"), CatCb(cat=c.value).pack(), PRIMARY)] for c in CATEGORY_ORDER]
    buttons.append([back_button(lang, "main")])
    return Screen("functions", "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons))


def category_screen(services: Services, lang: str, category: Category, prefs: Prefs) -> Screen:
    title = t(lang, f"cat.{category.value}")
    text = t(lang, "category.header", title=f"<b>{h(title)}</b>", desc=t(lang, f"cat.{category.value}.desc"))
    buttons = []
    for feature in services.registry.features(category):
        mark = "" if feature_enabled(prefs, feature) else " ❌"
        style = SUCCESS if feature_enabled(prefs, feature) else None
        buttons.append([btn(feature_title(lang, feature) + mark, FeatCb(key=feature.key).pack(), style)])
    buttons.append([back_button(lang, "functions")])
    return Screen(category.value, text, InlineKeyboardMarkup(inline_keyboard=buttons))


def feature_screen(services: Services, lang: str, key: str, prefs: Prefs, details: bool) -> Screen | None:
    registry = services.registry
    feature = registry.feature(key)
    if feature is None:
        return None
    text = feature_card(lang, registry, feature, services.config, prefs, details)
    buttons = [
        [
            btn(t(lang, "card.btn_short"), FeatCb(key=key).pack(), PRIMARY)
            if details
            else btn(t(lang, "card.btn_details"), FeatCb(key=key, action="details").pack(), PRIMARY)
        ]
    ]
    if any(spec.toggleable for spec in registry.commands_of(key)):
        if feature_enabled(prefs, feature):
            buttons.append([btn(t(lang, "card.btn_disable"), FeatCb(key=key, action="off").pack(), DANGER)])
        else:
            buttons.append([btn(t(lang, "card.btn_enable"), FeatCb(key=key, action="on").pack(), SUCCESS)])
    buttons.append([btn(t(lang, "btn.back"), CatCb(cat=feature.category.value).pack(), DANGER)])
    return Screen(feature.category.value, text, InlineKeyboardMarkup(inline_keyboard=buttons))


def help_screen(lang: str) -> Screen:
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [btn(t(lang, "help.btn_commands"), NavCb(to="commands").pack(), PRIMARY)],
            [btn(t(lang, "menu.functions"), NavCb(to="functions").pack())],
            [btn(t(lang, "help.btn_business"), NavCb(to="biz_howto").pack(), SUCCESS)],
            [back_button(lang, "main")],
        ]
    )
    return Screen("help", t(lang, "help.menu"), markup)


async def profile_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    tz = str(prefs.get("timezone"))
    async with services.db.session() as s:
        chats = await ChatRepo(s).count(user.id)
        messages = await MessageRepo(s).count(user.id)
        media, size = await MediaRepo(s).stats(user.id)
    connection = await services.business.active_for_user(user.id)
    requests, _ = await services.ai.usage_today(user.id)
    name = " ".join(p for p in (user.first_name, user.last_name) if p) or (user.username or str(user.telegram_id))
    text = (
        t(lang, "profile.title")
        + "\n\n"
        + t(
            lang,
            "profile.body",
            name=h(name),
            tg_id=user.telegram_id,
            since=fmt_datetime(user.created_at, tz),
            language=LANGUAGE_NAMES.get(lang, lang),
            tz=h(tz),
            business=t(lang, "profile.business_on" if connection else "profile.business_off"),
            chats=chats,
            messages=messages,
            media=media,
            size=human_size(size),
            tasks=len(services.tasks.find(user.id)),
            ai_requests=requests,
        )
    )
    until = await services.pro.until(user.id)
    if until > time.time():
        text += "\n\n" + t(lang, "profile.pro_on", until=datetime.fromtimestamp(until, UTC).strftime("%d.%m.%Y"))
    else:
        text += "\n\n" + t(lang, "profile.pro_off")
    markup = InlineKeyboardMarkup(
        inline_keyboard=[[btn(t(lang, "menu.pro"), NavCb(to="pro").pack(), SUCCESS)], [back_button(lang, "main")]]
    )
    return Screen("profile", text, markup)


# ---------------------------------------------------------------------- callbacks
@router.callback_query(NavCb.filter(F.to.in_({"main", "functions", "help", "profile", "commands", "close"})))
async def on_nav(callback: CallbackQuery, callback_data: NavCb, services: Services, user: User, lang: str, prefs: Prefs) -> None:
    chat_id = callback.from_user.id
    edit = menu_message(callback)
    to = callback_data.to
    if to == "commands":
        await answer(callback)
        for part in split_text(command_list(lang, services.registry)):
            await services.bot.send_message(chat_id=chat_id, text=part)
        return
    if to == "close":
        await answer(callback, t(lang, "menu.closed"))
        if edit is not None:
            try:
                await edit.delete()
            except Exception:
                pass
        return
    screen = {
        "main": lambda: main_screen(services, user, lang),
        "functions": lambda: _ready(functions_screen(lang)),
        "help": lambda: _ready(help_screen(lang)),
        "profile": lambda: profile_screen(services, user, lang, prefs),
    }[to]
    await services.ui.show(chat_id, lang, await screen(), edit=edit)
    await answer(callback)


async def _ready(screen: Screen) -> Screen:
    return screen


@router.callback_query(CatCb.filter())
async def on_category(callback: CallbackQuery, callback_data: CatCb, services: Services, lang: str, prefs: Prefs) -> None:
    try:
        category = Category(callback_data.cat)
    except ValueError:
        await answer(callback, t(lang, "err.callback_expired"))
        return
    await services.ui.show(callback.from_user.id, lang, category_screen(services, lang, category, prefs), edit=menu_message(callback))
    await answer(callback)


@router.callback_query(FeatCb.filter())
async def on_feature(callback: CallbackQuery, callback_data: FeatCb, services: Services, user: User, lang: str, prefs: Prefs) -> None:
    key, action = callback_data.key, callback_data.action
    if services.registry.feature(key) is None:
        await answer(callback, t(lang, "err.callback_expired"))
        return
    notice = None
    if action in {"on", "off"}:
        disabled = [k for k in (prefs.get("commands.disabled") or []) if k != key]
        if action == "off":
            disabled.append(key)
        await services.settings.set(user.id, "commands.disabled", disabled)
        await services.audit.log(user.id, "feature.toggle", feature=key, enabled=action == "on")
        prefs = await services.settings.prefs(user.id)
        notice = t(lang, "card.toggled_on" if action == "on" else "card.toggled_off")
    screen = feature_screen(services, lang, key, prefs, details=action == "details")
    assert screen is not None
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback, notice)

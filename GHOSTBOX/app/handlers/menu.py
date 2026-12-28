"""Main menu, feature catalogue, help and profile screens."""

from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.types import CallbackQuery

from app.commands.registry import CATEGORY_ORDER, Category
from app.container import Services
from app.database.models import User
from app.database.repositories import ChatRepo, MediaRepo, MessageRepo
from app.handlers.common import answer, menu_message
from app.i18n import count, number, t
from app.keyboards.callbacks import AiCb, CatCb, FeatCb, NavCb
from app.keyboards.common import DANGER, PRIMARY, SUCCESS, back_button, btn, catch_button, rows, toggle
from app.services.ai_service import AIView
from app.services.recap_service import RECAP
from app.services.settings_service import Prefs
from app.ui.screen import Fold, Row, Screen
from app.ui.texts import (
    category_text,
    command_list,
    feature_card,
    feature_details,
    feature_enabled,
    feature_title,
    feature_working,
    functions_text,
)
from app.utils.formatting import display_name, fmt_datetime, human_size, one_line

router = Router(name="menu")


# ---------------------------------------------------------------------- pieces of several screens
async def pro_until(services: Services, user: User, lang: str) -> str | None:
    """ "until 14.01.2027", or None without Pro."""
    if not await services.pro.is_pro(user.id):
        return None
    until = datetime.fromtimestamp(await services.pro.until(user.id), UTC)
    return t(lang, "pro.until", until=f"{until:%d.%m.%Y}")


def requests_today(lang: str, view: AIView) -> str:
    """ "12 of 30": AI requests today and how many a day this person has. Without a limit only the first number."""
    used = number(lang, view.requests_today)
    return used if view.requests_a_day is None else t(lang, "ai.of_limit", used=used, limit=number(lang, view.requests_a_day))


# ---------------------------------------------------------------------- screens
async def main_screen(services: Services, user: User, lang: str) -> Screen:
    connected = await services.business.active_for_user(user.id) is not None
    until = await pro_until(services, user, lang)
    pro = btn(t(lang, "menu.pro"), NavCb(to="pro").pack(), None if until else SUCCESS)
    ai = btn(t(lang, "menu.ai"), NavCb(to="ai").pack())
    functions = [btn(t(lang, "menu.functions"), NavCb(to="functions").pack(), PRIMARY)]
    settings = btn(t(lang, "menu.settings"), NavCb(to="settings").pack())
    profile = btn(t(lang, "menu.profile"), NavCb(to="profile").pack())
    invite = btn(t(lang, "ref.btn"), NavCb(to="ref").pack())
    help_ = btn(t(lang, "menu.help"), NavCb(to="help").pack())
    donate = btn(t(lang, "menu.donate"), NavCb(to="donate").pack())
    if connected:
        offer = [[catch_button(lang)]] if await services.antidelete_offered(user) else []
        table = [
            t(lang, "row.pro", value=until or t(lang, "pro.none")),
            t(lang, "row.ai", value=requests_today(lang, await services.ai.view(user.id))),
        ]
        text = t(lang, "start.connected") + "\n\n" + "\n".join(table)
        business = btn(t(lang, "menu.business_on"), NavCb(to="business").pack())
        buttons = [*offer, functions, [pro, ai], [settings, profile], [invite, donate], [help_, business]]
    else:
        text = t(lang, "start.connect")
        if until is None and await services.pro.trial_waits(user.id):
            text += "\n\n" + await services.pro_needed(user.id, lang)
        business = btn(t(lang, "menu.business"), NavCb(to="business").pack(), SUCCESS)
        buttons = [[business], functions, [pro, ai], [settings, profile], [invite, donate], [help_]]
    if user.telegram_id in services.config.admin_ids:
        buttons.append([btn(t(lang, "menu.admin"), NavCb(to="admin").pack())])
    return Screen("main", text, buttons)


def functions_screen(services: Services, lang: str) -> Screen:
    sections = [btn(t(lang, f"cat.{c.value}"), CatCb(cat=c.value).pack()) for c in CATEGORY_ORDER]
    sections[0].style = PRIMARY
    layout = [sections[:1], *rows(sections[1:], 2)]
    return Screen("functions", functions_text(lang, services.registry), [*layout, [back_button(lang, "main")]])


def section_pager(lang: str, category: Category) -> Row:
    """ "‹ Back · 3 / 9 · Next ›": the sections stand in a circle, so there is always one to go on to."""
    here, total = CATEGORY_ORDER.index(category), len(CATEGORY_ORDER)
    before, after = CATEGORY_ORDER[here - 1], CATEGORY_ORDER[(here + 1) % total]
    return [
        btn(t(lang, "btn.leaf_back"), CatCb(cat=before.value).pack()),
        btn(f"{here + 1} / {total}", CatCb(cat=category.value).pack()),
        btn(t(lang, "btn.leaf_on"), CatCb(cat=after.value).pack()),
    ]


async def category_screen(services: Services, user: User, lang: str, category: Category, prefs: Prefs, from_main: bool = False) -> Screen:
    text = category_text(lang, services.registry, category)
    buttons = []
    for feature in services.registry.features(category):
        enabled = feature_working(prefs, feature)
        label = feature_title(lang, feature) + ("" if enabled else " ❌")
        buttons.append(btn(label, FeatCb(key=feature.key).pack(), SUCCESS if enabled else None))
    layout = rows(buttons, 2)
    if category is Category.AI:
        view = await services.ai.view(user.id)
        text += "\n\n" + (t(lang, "ai.note", used=requests_today(lang, view)) if view.available else t(lang, "ai.not_configured"))
        if services.secrets.available and view.key_state != "own":
            layout.append([btn(t(lang, "ai.btn_key_set"), AiCb(action="key").pack(), PRIMARY)])
        layout.append([btn(t(lang, "ai.btn_settings"), NavCb(to="ai_settings").pack())])
    if from_main:
        layout.append([back_button(lang, "main")])
    else:
        layout += [section_pager(lang, category), [btn(t(lang, "btn.sections"), NavCb(to="functions").pack(), DANGER)]]
    return Screen(category.value, text, layout)


def feature_screen(services: Services, lang: str, key: str, prefs: Prefs, details: bool) -> Screen | None:
    feature = services.registry.feature(key)
    if feature is None:
        return None
    fold = Fold(
        feature_details(lang, feature, services.config),
        more=FeatCb(key=key, action="details").pack(),
        less=FeatCb(key=key).pack(),
        is_open=details,
    )
    buttons = []
    if key == "antidelete":
        if not prefs.antidelete_on:
            buttons.append([btn(t(lang, "antidelete.btn_on"), FeatCb(key=key, action="on").pack(), SUCCESS)])
        if prefs.antidelete_any:
            buttons.append([btn(t(lang, "antidelete.btn_off"), FeatCb(key=key, action="off").pack())])
    elif services.switch.switchable(key):
        if feature_enabled(prefs, feature):
            buttons.append([btn(t(lang, "card.btn_disable"), FeatCb(key=key, action="off").pack())])
        else:
            buttons.append([btn(t(lang, "card.btn_enable"), FeatCb(key=key, action="on").pack(), SUCCESS)])
    if key == RECAP and prefs.feature_on(RECAP):
        buttons.append([toggle(t(lang, "recap.btn_weekly"), prefs.get("recap.weekly"), FeatCb(key=key, action="weekly").pack())])
    buttons.append([back_button(lang, CatCb(cat=feature.category.value))])
    return Screen(feature.category.value, feature_card(lang, services.registry, feature, prefs), buttons, fold)


def help_screen(lang: str) -> Screen:
    buttons = [
        [btn(t(lang, "help.btn_commands"), NavCb(to="commands").pack(), PRIMARY)],
        [btn(t(lang, "menu.functions"), NavCb(to="functions").pack())],
        [btn(t(lang, "biz.btn_howto"), NavCb(to="biz_howto").pack())],
        [back_button(lang, "main")],
    ]
    return Screen("help", t(lang, "help.menu"), buttons)


def commands_screen(services: Services, lang: str) -> Screen:
    return Screen("help", command_list(lang, services.registry), [[back_button(lang, "help")]])


async def profile_screen(services: Services, user: User, lang: str, prefs: Prefs) -> Screen:
    async with services.db.session() as s:
        chats = await ChatRepo(s).count(user.id)
        messages = await MessageRepo(s).count(user.id)
        media, size = await MediaRepo(s).stats(user.id)
    connection = await services.business.active_for_user(user.id)
    until = await pro_until(services, user, lang)
    text = t(
        lang,
        "profile.body",
        name=one_line(display_name(user.first_name, user.last_name, user.username)),
        pro=until or t(lang, "pro.none"),
        ai=requests_today(lang, await services.ai.view(user.id)),
        business=t(lang, "profile.business_on" if connection else "profile.business_off"),
        chats=number(lang, chats),
        messages=number(lang, messages),
        media=f"{count(lang, 'file', media)}, {human_size(size, lang)}",
        tasks=len(services.tasks.find(user.id)),
        since=fmt_datetime(user.created_at, str(prefs.get("timezone"))),
        tg_id=user.telegram_id,
    )
    pro = btn(t(lang, "pro.btn_renew" if until else "menu.pro"), NavCb(to="pro").pack(), SUCCESS)
    invite = btn(t(lang, "ref.btn"), NavCb(to="ref").pack())
    return Screen("profile", text, [[pro], [invite], [back_button(lang, "main")]])


# ---------------------------------------------------------------------- callbacks
@router.callback_query(NavCb.filter(F.to.in_({"main", "functions", "ai", "help", "commands", "profile"})))
async def on_nav(callback: CallbackQuery, callback_data: NavCb, services: Services, user: User, lang: str, prefs: Prefs) -> None:
    match callback_data.to:
        case "main":
            screen = await main_screen(services, user, lang)
        case "functions":
            screen = functions_screen(services, lang)
        case "ai":
            screen = await category_screen(services, user, lang, Category.AI, prefs, from_main=True)
        case "help":
            screen = help_screen(lang)
        case "commands":
            screen = commands_screen(services, lang)
        case _:
            screen = await profile_screen(services, user, lang, prefs)
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback)


@router.callback_query(CatCb.filter())
async def on_category(callback: CallbackQuery, callback_data: CatCb, services: Services, user: User, lang: str, prefs: Prefs) -> None:
    try:
        category = Category(callback_data.cat)
    except ValueError:
        await answer(callback, t(lang, "err.callback_expired"))
        return
    screen = await category_screen(services, user, lang, category, prefs)
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback)


@router.callback_query(FeatCb.filter())
async def on_feature(callback: CallbackQuery, callback_data: FeatCb, services: Services, user: User, lang: str, prefs: Prefs) -> None:
    key, action = callback_data.key, callback_data.action
    if services.registry.feature(key) is None:
        await answer(callback, t(lang, "err.callback_expired"))
        return
    notice = None
    if key == "antidelete" and action in {"on", "off"}:
        if not await services.catch_deleted(user, action == "on"):
            await answer(callback, await services.pro_needed(user.id, lang), show_alert=True)
            return
        prefs = await services.settings.prefs(user.id)
        notice = t(lang, "antidelete.caught_on" if action == "on" else "antidelete.caught_off")
    elif key == RECAP and action == "weekly":
        on = await services.settings.toggle(user.id, "recap.weekly")
        prefs = await services.settings.prefs(user.id)
        notice = t(lang, "recap.weekly_on" if on else "recap.weekly_off")
    elif action in {"on", "off"}:
        enabled = await services.switch.set(user.id, key, action == "on")
        if enabled is None:
            await answer(callback, t(lang, "err.callback_expired"))
            return
        prefs = await services.settings.prefs(user.id)
        notice = t(lang, "card.toggled_on" if enabled else "card.toggled_off")
    screen = feature_screen(services, lang, key, prefs, details=action == "details")
    assert screen is not None
    await services.ui.show(callback.from_user.id, lang, screen, edit=menu_message(callback))
    await answer(callback, notice, show_alert=key == "antidelete" and action == "on")

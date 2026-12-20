"""Command dispatcher: parse → context check → state check → permissions → args → handler.

Handlers only contain business logic; every cross-cutting rule (where a command works,
whether the user disabled it, rights, cooldowns, error messages) lives here.
"""

from __future__ import annotations

import logging
import time
from enum import Enum
from typing import TYPE_CHECKING, Any

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import Message

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.parser import ParsedCommand, parse_command
from app.commands.registry import ChatKind, CommandRegistry, CommandSpec, Requirement
from app.database.models import User
from app.i18n import t
from app.integrations.ai_provider import AIError
from app.integrations.telegram import ChatSender, FloodWaitTooLong
from app.utils.formatting import h
from app.utils.permissions import caller_is_admin, get_member_rights

if TYPE_CHECKING:
    from app.container import Services
    from app.services.business_service import ConnectionInfo
    from app.services.settings_service import Prefs

logger = logging.getLogger(__name__)


class DispatchResult(Enum):
    NOT_COMMAND = "not_command"
    UNKNOWN = "unknown"
    HANDLED = "handled"  # command recognised (whether it succeeded or explained an error)


class CommandDispatcher:
    def __init__(self, registry: CommandRegistry, services: Services) -> None:
        self.registry = registry
        self.services = services
        self._last_use: dict[tuple[int, int, str], float] = {}

    async def dispatch(
        self,
        *,
        bot: Bot,
        message: Message,
        kind: ChatKind,
        user: User,
        lang: str,
        prefs: Prefs,
        connection: ConnectionInfo | None = None,
        text: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> tuple[DispatchResult, CommandContext | None]:
        parsed = parse_command(text if text is not None else message.text)
        if parsed is None:
            return DispatchResult.NOT_COMMAND, None
        spec = self.registry.get(parsed.name)
        if spec is None:
            if kind is ChatKind.PRIVATE:
                await message.answer(t(lang, "dispatch.unknown", name=h(parsed.name)))
            return DispatchResult.UNKNOWN, None

        sender = ChatSender(
            bot,
            message.chat.id,
            business_connection_id=connection.connection_id if (kind is ChatKind.BUSINESS and connection) else None,
            max_flood_wait=self.services.config.spam_max_flood_wait,
        )
        ctx = CommandContext(
            services=self.services,
            bot=bot,
            kind=kind,
            message=message,
            user=user,
            lang=lang,
            tz=str(prefs.get("timezone")),
            prefs=prefs,
            sender=sender,
            command=parsed,
            spec=spec,
            connection=connection,
            extra=dict(extra or {}),
        )
        await self._run(ctx, spec, parsed)
        return DispatchResult.HANDLED, ctx

    async def _run(self, ctx: CommandContext, spec: CommandSpec, parsed: ParsedCommand) -> None:
        name = h(spec.name)
        if ctx.kind not in spec.contexts:
            where = ", ".join(ctx.t(f"ctx.{k.value}") for k in ChatKind if k in spec.contexts)
            await ctx.reply(ctx.t("dispatch.wrong_context", name=name, where=where))
            return
        if spec.name != "help" and not await self.services.channel.allows(ctx.user.telegram_id):
            await ctx.reply(ctx.t("sub.required", url=self.services.channel.url))
            return
        if spec.name != "help" and not await self.services.pro.has_access(ctx.user.id, ctx.user.telegram_id):
            await ctx.reply(ctx.t("pro.required", price=self.services.config.pro_price_stars))
            return
        disabled = set(ctx.prefs.get("commands.disabled") or [])
        if spec.toggleable and spec.feature in disabled:
            if ctx.kind is not ChatKind.GROUP:
                await ctx.reply(ctx.t("dispatch.disabled", name=name))
            return
        problem = await self._check_requirements(ctx, spec)
        if problem is not None:
            await ctx.reply(problem)
            return
        if parsed.error:
            await self._usage(ctx, spec, UsageError(f"usage.{parsed.error}"))
            return
        try:
            args = spec.parse(parsed) if spec.parse else None
        except UsageError as exc:
            await self._usage(ctx, spec, exc)
            return

        key = (ctx.user.id, ctx.chat_id, spec.name)
        if spec.cooldown:
            last = self._last_use.get(key)
            remaining = spec.cooldown - (time.monotonic() - last) if last is not None else 0
            if remaining > 0:
                await ctx.reply(ctx.t("dispatch.cooldown", name=name, seconds=int(remaining) + 1))
                return
            self._last_use[key] = time.monotonic()
            if len(self._last_use) > 20000:
                self._prune_cooldowns()

        await self.services.audit.log(ctx.user.id, f"command.{spec.name}", "started", kind=ctx.kind.value, chat_id=ctx.chat_id)
        try:
            await spec.handler(ctx, args)
        except UsageError as exc:
            await self._usage(ctx, spec, exc)
        except CommandError as exc:
            await ctx.reply(ctx.t(exc.key, **exc.params))
        except AIError as exc:
            logger.warning("AI error in .%s: %s", spec.name, exc)
            await ctx.reply("⚠️ " + ctx.t(exc.key))
            await self.services.audit.log(ctx.user.id, f"command.{spec.name}", "ai_error", error=exc.key)
        except (FloodWaitTooLong, TelegramRetryAfter) as exc:
            seconds = getattr(exc, "retry_after", 0)
            await ctx.reply(ctx.t("err.flood", seconds=seconds))
            await self.services.audit.log(ctx.user.id, f"command.{spec.name}", "flood", seconds=seconds)
        except TelegramForbiddenError:
            await ctx.reply(ctx.t("err.forbidden"))
            await self.services.audit.log(ctx.user.id, f"command.{spec.name}", "forbidden")
        except TelegramBadRequest as exc:
            logger.warning("Telegram rejected .%s: %s", spec.name, exc)
            await ctx.reply(ctx.t("err.generic"))
            await self.services.audit.log(ctx.user.id, f"command.{spec.name}", "telegram_error", error=str(exc)[:200])
        except Exception:
            logger.exception("command .%s failed", spec.name)
            await ctx.reply(ctx.t("err.generic"))
            await self.services.audit.log(ctx.user.id, f"command.{spec.name}", "error")

    async def _check_requirements(self, ctx: CommandContext, spec: CommandSpec) -> str | None:
        if ctx.kind is ChatKind.BUSINESS and spec.sends_to_chat:
            if ctx.connection is None or not ctx.connection.can("can_reply"):
                return ctx.t("dispatch.need_reply_right")
        for requirement in sorted(spec.requirements_for(ctx.kind)):
            if requirement is Requirement.BUSINESS_CONNECTION:
                connection = ctx.connection or await self.services.business.active_for_user(ctx.user.id)
                if connection is None:
                    return ctx.t("dispatch.need_business")
                ctx.connection = connection
            elif requirement is Requirement.AI:
                if not await self.services.ai.is_available(ctx.user.id):
                    return ctx.t("dispatch.need_ai")
            elif requirement is Requirement.GROUP_ADMIN:
                if not await caller_is_admin(ctx.bot, ctx.message):
                    return ctx.t("dispatch.need_group_admin")
            elif requirement is Requirement.GROUP_RESTRICT:
                if not await caller_is_admin(ctx.bot, ctx.message, need_restrict=True):
                    return ctx.t("dispatch.need_restrict")
                me = await ctx.bot.me()
                bot_rights = await get_member_rights(ctx.bot, ctx.chat_id, me.id)
                if not bot_rights.can_restrict:
                    return ctx.t("dispatch.bot_need_restrict")
        return None

    async def _usage(self, ctx: CommandContext, spec: CommandSpec, exc: UsageError) -> None:
        reason = ctx.t(exc.key, **exc.params)
        await ctx.reply(
            ctx.t(
                "dispatch.usage",
                reason=reason,
                syntax=h(ctx.t(f"cmd.{spec.name}.syntax")),
                example=h(ctx.t(f"cmd.{spec.name}.example")),
            )
        )

    def _prune_cooldowns(self) -> None:
        now = time.monotonic()
        for key in [k for k, v in self._last_use.items() if now - v > 3600]:
            del self._last_use[key]

    def usage_text(self, lang: str, name: str, reason_key: str = "usage.invalid", **params: Any) -> str:
        return t(
            lang,
            "dispatch.usage",
            reason=t(lang, reason_key, **params),
            syntax=h(t(lang, f"cmd.{name}.syntax")),
            example=h(t(lang, f"cmd.{name}.example")),
        )

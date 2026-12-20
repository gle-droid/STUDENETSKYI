"""`.mute` / `.unmute` in groups with automatic expiry that survives restarts.

Telegram itself lifts a restriction at `until_date`; GHOSTBOX additionally keeps every mute
in the `moderation` table and a scheduler job checks expired records, restores the chat's
default permissions if the member is still restricted and posts a notice. Success is
reported only after Telegram accepted the request.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.enums import ChatMemberStatus, MessageEntityType
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.types import ChatMemberRestricted, ChatPermissions, Message, User as TgUser

from app.commands.errors import CommandError
from app.database.database import Database
from app.database.repositories import GroupMemberRepo, ModerationRepo
from app.i18n import t
from app.integrations.telegram import call_with_retry
from app.services.audit import AuditLog
from app.utils.formatting import display_name, h
from app.utils.permissions import get_member_rights
from app.utils.validators import Duration, format_duration, parse_user_id, parse_username

logger = logging.getLogger(__name__)

MUTED = ChatPermissions(
    can_send_messages=False,
    can_send_audios=False,
    can_send_documents=False,
    can_send_photos=False,
    can_send_videos=False,
    can_send_video_notes=False,
    can_send_voice_notes=False,
    can_send_polls=False,
    can_send_other_messages=False,
    can_add_web_page_previews=False,
    can_change_info=False,
    can_invite_users=False,
    can_pin_messages=False,
    can_manage_topics=False,
)
FALLBACK_UNMUTED = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
)
MAX_EXPIRY_ATTEMPTS = 5
MEMBER_CACHE_SECONDS = 600


@dataclass(frozen=True)
class Target:
    user_id: int
    name: str


def mention(target: Target) -> str:
    return f'<a href="tg://user?id={int(target.user_id)}">{h(target.name)}</a>'


class ModerationService:
    def __init__(self, bot: Bot, db: Database, audit: AuditLog) -> None:
        self.bot = bot
        self.db = db
        self.audit = audit
        self._seen: dict[tuple[int, int], float] = {}

    # ------------------------------------------------------------------ member cache
    async def remember_member(self, chat_id: int, user: TgUser) -> None:
        """Remember who wrote in a group, so `.mute @username` can be resolved later."""
        if user.is_bot:
            return
        now = datetime.now(UTC).timestamp()
        key = (chat_id, user.id)
        if now - self._seen.get(key, 0) < MEMBER_CACHE_SECONDS:
            return
        self._seen[key] = now
        if len(self._seen) > 100_000:
            self._seen.clear()
        try:
            async with self.db.session() as s:
                await GroupMemberRepo(s).upsert(chat_id, user.id, user.username, user.first_name)
        except Exception:  # noqa: BLE001 - cache only
            logger.exception("failed to remember group member")

    # ------------------------------------------------------------------ target
    async def resolve_target(self, message: Message, raw: str | None) -> Target:
        reply = message.reply_to_message
        if raw is None:
            if reply is not None and reply.from_user is not None and reply.sender_chat is None:
                user = reply.from_user
                return Target(user.id, display_name(user.first_name, user.last_name, user.username))
            raise CommandError("usage.target")
        for entity in message.entities or []:
            if entity.type == MessageEntityType.TEXT_MENTION and entity.user is not None:
                user = entity.user
                return Target(user.id, display_name(user.first_name, user.last_name, user.username))
        user_id = parse_user_id(raw)
        if user_id is not None:
            return Target(user_id, str(user_id))
        username = parse_username(raw)
        if username is None:
            raise CommandError("usage.target")
        async with self.db.session() as s:
            member = await GroupMemberRepo(s).find_by_username(message.chat.id, username)
        if member is None:
            raise CommandError("mute.not_found", target=h("@" + username))
        return Target(member.user_id, member.first_name or "@" + username)

    async def _check_target(self, chat_id: int, actor_id: int | None, target: Target) -> None:
        me = await self.bot.me()
        if target.user_id == me.id:
            raise CommandError("mute.cannot_bot")
        if actor_id is not None and target.user_id == actor_id:
            raise CommandError("mute.cannot_self")
        try:
            rights = await get_member_rights(self.bot, chat_id, target.user_id)
        except TelegramBadRequest as exc:
            raise CommandError("mute.not_member") from exc
        if rights.is_admin:
            raise CommandError("mute.cannot_admin")
        if not rights.is_member:
            raise CommandError("mute.not_member")

    # ------------------------------------------------------------------ actions
    async def mute(
        self, *, chat_id: int, actor_id: int | None, target: Target, duration: Duration, reason: str | None
    ) -> datetime | None:
        await self._check_target(chat_id, actor_id, target)
        expires_at = datetime.now(UTC) + timedelta(seconds=duration.seconds) if duration.seconds else None
        try:
            await call_with_retry(
                lambda: self.bot.restrict_chat_member(
                    chat_id=chat_id,
                    user_id=target.user_id,
                    permissions=MUTED,
                    use_independent_chat_permissions=True,
                    until_date=expires_at,
                ),
                max_flood_wait=30,
            )
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            await self.audit.log(None, "mute", "failed", chat_id=chat_id, target=target.user_id, error=str(exc)[:200])
            raise CommandError("mute.api_error", error=h(_api_message(exc))) from exc
        async with self.db.session() as s:
            await ModerationRepo(s).create(chat_id, actor_id, target.user_id, target.name, reason, expires_at)
        await self.audit.log(None, "mute", chat_id=chat_id, target=target.user_id, seconds=duration.seconds or 0)
        return expires_at

    async def unmute(self, *, chat_id: int, target: Target) -> bool:
        """Lift the restriction; returns whether GHOSTBOX had an active record for it."""
        try:
            permissions = await self._default_permissions(chat_id)
            await call_with_retry(
                lambda: self.bot.restrict_chat_member(
                    chat_id=chat_id,
                    user_id=target.user_id,
                    permissions=permissions,
                    use_independent_chat_permissions=True,
                ),
                max_flood_wait=30,
            )
        except (TelegramBadRequest, TelegramForbiddenError) as exc:
            raise CommandError("mute.api_error", error=h(_api_message(exc))) from exc
        async with self.db.session() as s:
            lifted = await ModerationRepo(s).lift_active(chat_id, target.user_id)
        await self.audit.log(None, "unmute", chat_id=chat_id, target=target.user_id)
        return lifted > 0

    async def _default_permissions(self, chat_id: int) -> ChatPermissions:
        try:
            chat = await self.bot.get_chat(chat_id)
        except TelegramAPIError:
            return FALLBACK_UNMUTED
        return chat.permissions or FALLBACK_UNMUTED

    # ------------------------------------------------------------------ expiry job
    async def process_expired(self, lang: str = "ru") -> int:
        now = datetime.now(UTC)
        async with self.db.session() as s:
            due = list(await ModerationRepo(s).due(now))
        processed = 0
        for record in due:
            target = Target(record.target_user_id, record.target_name or str(record.target_user_id))
            try:
                member = await self.bot.get_chat_member(chat_id=record.chat_id, user_id=record.target_user_id)
                still_muted = isinstance(member, ChatMemberRestricted) and not member.can_send_messages
                if still_muted and member.status == ChatMemberStatus.RESTRICTED:
                    permissions = await self._default_permissions(record.chat_id)
                    await self.bot.restrict_chat_member(
                        chat_id=record.chat_id,
                        user_id=record.target_user_id,
                        permissions=permissions,
                        use_independent_chat_permissions=True,
                    )
            except (TelegramBadRequest, TelegramForbiddenError) as exc:
                attempts = record.attempts + 1
                status = "failed" if attempts >= MAX_EXPIRY_ATTEMPTS else "active"
                logger.info("auto-unmute %s failed (%s/%s): %s", record.id, attempts, MAX_EXPIRY_ATTEMPTS, exc)
                async with self.db.session() as s:
                    await ModerationRepo(s).set_status(record.id, status, attempts=attempts)
                continue
            except TelegramAPIError as exc:
                logger.warning("auto-unmute %s postponed: %s", record.id, exc)
                continue
            async with self.db.session() as s:
                await ModerationRepo(s).set_status(record.id, "expired")
            processed += 1
            try:
                await self.bot.send_message(
                    chat_id=record.chat_id, text=t(lang, "mute.auto_unmuted", user=mention(target))
                )
            except TelegramAPIError:
                pass
        return processed

    @staticmethod
    def describe(duration: Duration, lang: str) -> str:
        if duration.forever:
            return t(lang, "mute.duration_forever")
        return t(lang, "mute.duration_for", value=format_duration(duration, lang))


def _api_message(exc: TelegramAPIError) -> str:
    text = getattr(exc, "message", None) or str(exc)
    return text.removeprefix("Telegram server says - ")[:200]

"""Repositories: the only place that builds SQL queries.

Every query that touches user-owned data filters by `user_id`, so one user can never
read or change another user's rows through these methods. All parameters are bound
by SQLAlchemy (no string-built SQL).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    ActionLog,
    ActiveTask,
    AISettings,
    AIUsage,
    Base,
    BusinessConnection,
    Chat,
    ChatSetting,
    GroupMember,
    MediaFile,
    Moderation,
    StoredMessage,
    User,
    UserSetting,
    utcnow,
)


async def insert_new(session: AsyncSession, model: type[Base], unique: list[str], **values: Any) -> bool:
    """Insert unless the row exists. Updates handled at once may both see "no row", so the database decides."""
    if session.bind.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    result = await session.execute(insert(model).values(**values).on_conflict_do_nothing(index_elements=unique))
    return result.rowcount == 1


class UserRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, user_id: int) -> User | None:
        return await self.s.get(User, user_id)

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        return await self.s.scalar(select(User).where(User.telegram_id == telegram_id))

    async def upsert(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
    ) -> tuple[User, bool]:
        user = await self.get_by_telegram_id(telegram_id)
        created = False
        if user is None:
            created = await insert_new(
                self.s,
                User,
                ["telegram_id"],
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                language_code=language_code,
            )
            user = await self.get_by_telegram_id(telegram_id)
            assert user is not None
        if not created:
            changed = (user.username, user.first_name, user.last_name, user.language_code) != (
                username,
                first_name,
                last_name,
                language_code,
            )
            if changed:
                user.username, user.first_name, user.last_name = username, first_name, last_name
                user.language_code = language_code
        await self.s.flush()
        return user, created

    async def delete(self, user_id: int) -> None:
        await self.s.execute(delete(User).where(User.id == user_id))

    async def count(self) -> int:
        return int(await self.s.scalar(select(func.count(User.id))) or 0)


class ConnectionRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, connection_id: str) -> BusinessConnection | None:
        return await self.s.scalar(select(BusinessConnection).where(BusinessConnection.connection_id == connection_id))

    async def upsert(
        self,
        connection_id: str,
        user_id: int,
        user_chat_id: int,
        is_enabled: bool,
        permissions: dict[str, Any],
        connected_at: datetime,
    ) -> tuple[BusinessConnection, BusinessConnection | None]:
        """Insert or update; returns (current, snapshot_of_previous_or_None)."""
        conn = await self.get(connection_id)
        previous: BusinessConnection | None = None
        created = False
        if conn is None:
            created = await insert_new(
                self.s,
                BusinessConnection,
                ["connection_id"],
                connection_id=connection_id,
                user_id=user_id,
                user_chat_id=user_chat_id,
                is_enabled=is_enabled,
                permissions=permissions,
                connected_at=connected_at,
            )
            conn = await self.get(connection_id)
            assert conn is not None
        if not created:
            previous = BusinessConnection(
                connection_id=conn.connection_id,
                user_id=conn.user_id,
                user_chat_id=conn.user_chat_id,
                is_enabled=conn.is_enabled,
                permissions=dict(conn.permissions or {}),
                connected_at=conn.connected_at,
            )
            conn.user_id = user_id
            conn.user_chat_id = user_chat_id
            conn.permissions = permissions
            if is_enabled and not conn.is_enabled:
                conn.connected_at = connected_at
                conn.disconnected_at = None
            if not is_enabled and conn.is_enabled:
                conn.disconnected_at = utcnow()
            conn.is_enabled = is_enabled
        await self.s.flush()
        return conn, previous

    async def active_for_user(self, user_id: int) -> BusinessConnection | None:
        return await self.s.scalar(
            select(BusinessConnection)
            .where(BusinessConnection.user_id == user_id, BusinessConnection.is_enabled.is_(True))
            .order_by(BusinessConnection.connected_at.desc())
            .limit(1)
        )

    async def latest_for_user(self, user_id: int) -> BusinessConnection | None:
        return await self.s.scalar(
            select(BusinessConnection).where(BusinessConnection.user_id == user_id).order_by(BusinessConnection.updated_at.desc()).limit(1)
        )


class ChatRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, user_id: int, chat_id: int) -> Chat | None:
        return await self.s.scalar(select(Chat).where(Chat.user_id == user_id, Chat.chat_id == chat_id))

    async def touch(
        self,
        user_id: int,
        chat_id: int,
        title: str | None,
        username: str | None,
        chat_type: str,
        business_connection_id: str | None,
        default_allowed: bool,
        seen_at: datetime,
    ) -> tuple[Chat, bool]:
        chat = await self.get(user_id, chat_id)
        created = False
        if chat is None:
            created = await insert_new(
                self.s,
                Chat,
                ["user_id", "chat_id"],
                user_id=user_id,
                chat_id=chat_id,
                chat_title=title,
                chat_username=username,
                chat_type=chat_type,
                business_connection_id=business_connection_id,
                is_allowed=default_allowed,
                last_message_at=seen_at,
            )
            chat = await self.get(user_id, chat_id)
            assert chat is not None
        if not created:
            if title:
                chat.chat_title = title
            if username:
                chat.chat_username = username
            if business_connection_id:
                chat.business_connection_id = business_connection_id
            chat.last_message_at = seen_at
        await self.s.flush()
        return chat, created

    async def list(self, user_id: int, offset: int = 0, limit: int = 8) -> Sequence[Chat]:
        result = await self.s.scalars(
            select(Chat)
            .where(Chat.user_id == user_id, Chat.chat_type == "private", Chat.business_connection_id.is_not(None))
            .order_by(Chat.last_message_at.desc().nulls_last(), Chat.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return result.all()

    async def count(self, user_id: int) -> int:
        return int(
            await self.s.scalar(
                select(func.count(Chat.id)).where(
                    Chat.user_id == user_id, Chat.chat_type == "private", Chat.business_connection_id.is_not(None)
                )
            )
            or 0
        )

    async def set_allowed(self, user_id: int, chat_id: int, allowed: bool) -> bool:
        result = await self.s.execute(update(Chat).where(Chat.user_id == user_id, Chat.chat_id == chat_id).values(is_allowed=allowed))
        return bool(result.rowcount)

    async def set_all_allowed(self, user_id: int, allowed: bool) -> None:
        await self.s.execute(update(Chat).where(Chat.user_id == user_id).values(is_allowed=allowed))


class SettingsRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def all(self, user_id: int) -> dict[str, Any]:
        rows = await self.s.scalars(select(UserSetting).where(UserSetting.user_id == user_id))
        return {row.setting_key: row.setting_value for row in rows}

    async def set(self, user_id: int, key: str, value: Any) -> None:
        """Insert or update in one statement: updates of a new user handled at once must not collide."""
        if self.s.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        stmt = insert(UserSetting).values(user_id=user_id, setting_key=key, setting_value=value)
        stmt = stmt.on_conflict_do_update(index_elements=["user_id", "setting_key"], set_={"setting_value": value})
        await self.s.execute(stmt)
        # Rows of this user already loaded in the session would be stale now.
        for obj in list(self.s.identity_map.values()):
            if isinstance(obj, UserSetting) and obj.user_id == user_id and obj.setting_key == key:
                self.s.expire(obj)

    async def delete_all(self, user_id: int) -> None:
        await self.s.execute(delete(UserSetting).where(UserSetting.user_id == user_id))


class ChatSettingsRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, user_id: int, chat_id: int, feature: str) -> ChatSetting | None:
        return await self.s.scalar(
            select(ChatSetting).where(ChatSetting.user_id == user_id, ChatSetting.chat_id == chat_id, ChatSetting.feature == feature)
        )

    async def set(
        self, user_id: int, chat_id: int, feature: str, enabled: bool, configuration: dict[str, Any] | None = None
    ) -> ChatSetting:
        row = await self.get(user_id, chat_id, feature)
        created = False
        if row is None:
            created = await insert_new(
                self.s,
                ChatSetting,
                ["user_id", "chat_id", "feature"],
                user_id=user_id,
                chat_id=chat_id,
                feature=feature,
                is_enabled=enabled,
                configuration=configuration or {},
            )
            row = await self.get(user_id, chat_id, feature)
            assert row is not None
        if not created:
            row.is_enabled = enabled
            if configuration is not None:
                row.configuration = configuration
        await self.s.flush()
        return row

    async def enabled_for_user(self, user_id: int, feature: str | None = None) -> Sequence[ChatSetting]:
        query = select(ChatSetting).where(ChatSetting.user_id == user_id, ChatSetting.is_enabled.is_(True))
        if feature:
            query = query.where(ChatSetting.feature == feature)
        return (await self.s.scalars(query)).all()

    async def enabled_with_feature(self, feature: str) -> Sequence[ChatSetting]:
        query = select(ChatSetting).where(ChatSetting.feature == feature, ChatSetting.is_enabled.is_(True))
        return (await self.s.scalars(query)).all()

    async def for_chat(self, user_id: int, chat_id: int) -> Sequence[ChatSetting]:
        return (await self.s.scalars(select(ChatSetting).where(ChatSetting.user_id == user_id, ChatSetting.chat_id == chat_id))).all()

    async def disable_all(self, user_id: int) -> int:
        result = await self.s.execute(update(ChatSetting).where(ChatSetting.user_id == user_id).values(is_enabled=False))
        return int(result.rowcount or 0)

    async def delete_all(self, user_id: int) -> None:
        await self.s.execute(delete(ChatSetting).where(ChatSetting.user_id == user_id))


class MessageRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, user_id: int, chat_id: int, message_id: int) -> StoredMessage | None:
        return await self.s.scalar(
            select(StoredMessage).where(
                StoredMessage.user_id == user_id,
                StoredMessage.chat_id == chat_id,
                StoredMessage.message_id == message_id,
            )
        )

    async def add(self, message: StoredMessage) -> StoredMessage | None:
        """Insert unless the same message was already stored (duplicate update)."""
        existing = await self.get(message.user_id, message.chat_id, message.message_id)
        if existing is not None:
            return None
        self.s.add(message)
        await self.s.flush()
        return message

    async def list_for_chat(
        self,
        user_id: int,
        chat_id: int,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int | None = None,
        newest_first: bool = False,
    ) -> Sequence[StoredMessage]:
        query = select(StoredMessage).where(StoredMessage.user_id == user_id, StoredMessage.chat_id == chat_id)
        if since is not None:
            query = query.where(StoredMessage.timestamp >= since)
        if until is not None:
            query = query.where(StoredMessage.timestamp <= until)
        order = StoredMessage.timestamp.desc() if newest_first else StoredMessage.timestamp.asc()
        query = query.order_by(order, StoredMessage.message_id)
        if limit is not None:
            query = query.limit(limit)
        return (await self.s.scalars(query)).all()

    async def count(self, user_id: int, chat_id: int | None = None) -> int:
        query = select(func.count(StoredMessage.id)).where(StoredMessage.user_id == user_id)
        if chat_id is not None:
            query = query.where(StoredMessage.chat_id == chat_id)
        return int(await self.s.scalar(query) or 0)

    async def chat_bounds(self, user_id: int, chat_id: int) -> tuple[datetime | None, datetime | None, int]:
        row = (
            await self.s.execute(
                select(func.min(StoredMessage.timestamp), func.max(StoredMessage.timestamp), func.count(StoredMessage.id)).where(
                    StoredMessage.user_id == user_id, StoredMessage.chat_id == chat_id
                )
            )
        ).one()
        return row[0], row[1], int(row[2] or 0)

    async def chats_with_messages(self, user_id: int) -> list[tuple[int, int]]:
        rows = await self.s.execute(
            select(StoredMessage.chat_id, func.count(StoredMessage.id))
            .where(StoredMessage.user_id == user_id)
            .group_by(StoredMessage.chat_id)
        )
        return [(int(r[0]), int(r[1])) for r in rows]

    async def media_paths_for_user(self, user_id: int, before: datetime | None = None) -> list[str]:
        query = (
            select(MediaFile.file_path)
            .join(StoredMessage, MediaFile.message_id == StoredMessage.id)
            .where(StoredMessage.user_id == user_id, MediaFile.file_path.is_not(None))
        )
        if before is not None:
            query = query.where(StoredMessage.timestamp < before)
        return [p for p in (await self.s.scalars(query)).all() if p]

    async def delete_older_than(self, user_id: int, before: datetime) -> int:
        ids = select(StoredMessage.id).where(StoredMessage.user_id == user_id, StoredMessage.timestamp < before)
        await self.s.execute(delete(MediaFile).where(MediaFile.message_id.in_(ids)))
        result = await self.s.execute(delete(StoredMessage).where(StoredMessage.user_id == user_id, StoredMessage.timestamp < before))
        return int(result.rowcount or 0)

    async def delete_all(self, user_id: int, chat_id: int | None = None) -> int:
        ids = select(StoredMessage.id).where(StoredMessage.user_id == user_id)
        cond = [StoredMessage.user_id == user_id]
        if chat_id is not None:
            ids = ids.where(StoredMessage.chat_id == chat_id)
            cond.append(StoredMessage.chat_id == chat_id)
        await self.s.execute(delete(MediaFile).where(MediaFile.message_id.in_(ids)))
        result = await self.s.execute(delete(StoredMessage).where(*cond))
        return int(result.rowcount or 0)

    async def user_ids_with_messages(self) -> list[int]:
        return [int(v) for v in (await self.s.scalars(select(StoredMessage.user_id).distinct())).all()]


class MediaRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, media_id: int) -> MediaFile | None:
        return await self.s.get(MediaFile, media_id)

    async def owner_user_id(self, media_id: int) -> int | None:
        return await self.s.scalar(
            select(StoredMessage.user_id).join(MediaFile, MediaFile.message_id == StoredMessage.id).where(MediaFile.id == media_id)
        )

    async def set_status(self, media_id: int, status: str, file_path: str | None = None) -> None:
        values: dict[str, Any] = {"status": status}
        if file_path is not None:
            values["file_path"] = file_path
        await self.s.execute(update(MediaFile).where(MediaFile.id == media_id).values(**values))

    async def pending(self, limit: int = 100) -> Sequence[MediaFile]:
        return (await self.s.scalars(select(MediaFile).where(MediaFile.status == "pending").order_by(MediaFile.id).limit(limit))).all()

    async def stats(self, user_id: int) -> tuple[int, int]:
        row = (
            await self.s.execute(
                select(func.count(MediaFile.id), func.coalesce(func.sum(MediaFile.file_size), 0))
                .join(StoredMessage, MediaFile.message_id == StoredMessage.id)
                .where(StoredMessage.user_id == user_id, MediaFile.status == "saved")
            )
        ).one()
        return int(row[0] or 0), int(row[1] or 0)


class TaskRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def create(
        self,
        user_id: int,
        chat_id: int,
        task_type: str,
        configuration: dict[str, Any],
        business_connection_id: str | None,
    ) -> ActiveTask:
        task = ActiveTask(
            user_id=user_id,
            chat_id=chat_id,
            task_type=task_type,
            configuration=configuration,
            business_connection_id=business_connection_id,
            status="running",
        )
        self.s.add(task)
        await self.s.flush()
        return task

    async def get(self, task_id: int) -> ActiveTask | None:
        return await self.s.get(ActiveTask, task_id)

    async def finish(self, task_id: int, status: str, error: str | None = None) -> None:
        await self.s.execute(
            update(ActiveTask)
            .where(ActiveTask.id == task_id)
            .values(status=status, finished_at=utcnow(), error=(error[:500] if error else None))
        )

    async def update_configuration(self, task_id: int, configuration: dict[str, Any]) -> None:
        await self.s.execute(update(ActiveTask).where(ActiveTask.id == task_id).values(configuration=configuration))

    async def running(self) -> Sequence[ActiveTask]:
        return (await self.s.scalars(select(ActiveTask).where(ActiveTask.status == "running"))).all()

    async def running_for_user(self, user_id: int) -> Sequence[ActiveTask]:
        return (
            await self.s.scalars(
                select(ActiveTask).where(ActiveTask.user_id == user_id, ActiveTask.status == "running").order_by(ActiveTask.started_at)
            )
        ).all()

    async def purge_finished(self, before: datetime) -> int:
        result = await self.s.execute(delete(ActiveTask).where(ActiveTask.status != "running", ActiveTask.finished_at < before))
        return int(result.rowcount or 0)


class ModerationRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def create(
        self,
        chat_id: int,
        actor_id: int | None,
        target_user_id: int,
        target_name: str | None,
        reason: str | None,
        expires_at: datetime | None,
    ) -> Moderation:
        await self.s.execute(
            update(Moderation)
            .where(
                Moderation.chat_id == chat_id,
                Moderation.target_user_id == target_user_id,
                Moderation.status == "active",
            )
            .values(status="replaced", lifted_at=utcnow())
        )
        record = Moderation(
            chat_id=chat_id,
            user_id=actor_id,
            target_user_id=target_user_id,
            target_name=target_name,
            reason=reason,
            expires_at=expires_at,
            status="active",
        )
        self.s.add(record)
        await self.s.flush()
        return record

    async def due(self, now: datetime, limit: int = 50) -> Sequence[Moderation]:
        return (
            await self.s.scalars(
                select(Moderation)
                .where(Moderation.status == "active", Moderation.expires_at.is_not(None), Moderation.expires_at <= now)
                .order_by(Moderation.expires_at)
                .limit(limit)
            )
        ).all()

    async def active_for(self, chat_id: int, target_user_id: int) -> Moderation | None:
        return await self.s.scalar(
            select(Moderation).where(
                Moderation.chat_id == chat_id,
                Moderation.target_user_id == target_user_id,
                Moderation.status == "active",
            )
        )

    async def set_status(self, record_id: int, status: str, attempts: int | None = None) -> None:
        values: dict[str, Any] = {"status": status}
        if status in {"expired", "lifted", "failed"}:
            values["lifted_at"] = utcnow()
        if attempts is not None:
            values["attempts"] = attempts
        await self.s.execute(update(Moderation).where(Moderation.id == record_id).values(**values))

    async def lift_active(self, chat_id: int, target_user_id: int) -> int:
        result = await self.s.execute(
            update(Moderation)
            .where(
                Moderation.chat_id == chat_id,
                Moderation.target_user_id == target_user_id,
                Moderation.status == "active",
            )
            .values(status="lifted", lifted_at=utcnow())
        )
        return int(result.rowcount or 0)


class GroupMemberRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def upsert(self, chat_id: int, user_id: int, username: str | None, first_name: str | None) -> None:
        row = await self.s.scalar(select(GroupMember).where(GroupMember.chat_id == chat_id, GroupMember.user_id == user_id))
        uname = username.lower() if username else None
        if row is None:
            self.s.add(GroupMember(chat_id=chat_id, user_id=user_id, username=uname, first_name=first_name))
        else:
            row.username = uname
            row.first_name = first_name
            row.updated_at = utcnow()
        await self.s.flush()

    async def find_by_username(self, chat_id: int, username: str) -> GroupMember | None:
        return await self.s.scalar(
            select(GroupMember)
            .where(GroupMember.chat_id == chat_id, GroupMember.username == username.lower())
            .order_by(GroupMember.updated_at.desc())
            .limit(1)
        )


class AISettingsRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, user_id: int) -> AISettings | None:
        return await self.s.scalar(select(AISettings).where(AISettings.user_id == user_id))

    async def get_or_create(self, user_id: int) -> AISettings:
        row = await self.get(user_id)
        if row is None:
            row = AISettings(user_id=user_id)
            self.s.add(row)
            await self.s.flush()
        return row

    async def reset(self, user_id: int) -> None:
        await self.s.execute(delete(AISettings).where(AISettings.user_id == user_id))


class AIUsageRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def get(self, user_id: int, day: date) -> AIUsage | None:
        return await self.s.scalar(select(AIUsage).where(AIUsage.user_id == user_id, AIUsage.day == day))

    async def add(self, user_id: int, day: date, input_tokens: int, output_tokens: int) -> None:
        """Counted by the database itself, so requests finished at the same moment are all counted."""
        await insert_new(self.s, AIUsage, ["user_id", "day"], user_id=user_id, day=day, requests=0, input_tokens=0, output_tokens=0)
        await self.s.execute(
            update(AIUsage)
            .where(AIUsage.user_id == user_id, AIUsage.day == day)
            .values(
                requests=AIUsage.requests + 1,
                input_tokens=AIUsage.input_tokens + input_tokens,
                output_tokens=AIUsage.output_tokens + output_tokens,
            )
        )


PAYMENT_ACTIONS = ("pro.paid", "gift.created", "gift.redeemed", "donate.paid")  # the income history: never purged


class LogRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.s = session

    async def add(self, user_id: int | None, action: str, status: str, details: dict[str, Any] | None = None) -> None:
        self.s.add(ActionLog(user_id=user_id, action=action, status=status, details=details or {}))
        await self.s.flush()

    async def payment_known(self, tx: str) -> bool:
        query = select(ActionLog.id).where(ActionLog.action.in_(PAYMENT_ACTIONS), ActionLog.details["tx"].as_string() == tx)
        return await self.s.scalar(query.limit(1)) is not None

    async def recent(self, user_id: int, limit: int = 10) -> Sequence[ActionLog]:
        return (
            await self.s.scalars(select(ActionLog).where(ActionLog.user_id == user_id).order_by(ActionLog.created_at.desc()).limit(limit))
        ).all()

    async def purge_older_than(self, before: datetime) -> int:
        result = await self.s.execute(delete(ActionLog).where(ActionLog.created_at < before, ActionLog.action.not_in(PAYMENT_ACTIONS)))
        return int(result.rowcount or 0)


__all__ = [
    "AISettingsRepo",
    "AIUsageRepo",
    "ChatRepo",
    "ChatSettingsRepo",
    "ConnectionRepo",
    "GroupMemberRepo",
    "LogRepo",
    "MediaRepo",
    "MessageRepo",
    "ModerationRepo",
    "SettingsRepo",
    "TaskRepo",
    "UserRepo",
]

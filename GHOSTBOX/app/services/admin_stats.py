"""Numbers for the owner's `/admin` screen. Counts only: no message texts and no chat names."""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.database.database import Database
from app.database.models import ActionLog, AIUsage, BusinessConnection, MediaFile, StoredMessage, User, UserSetting
from app.database.repositories import PAYMENT_ACTIONS


@dataclass
class Stars:
    today: int = 0
    month: int = 0
    total: int = 0


@dataclass
class Stats:
    users: int = 0
    new_today: int = 0
    new_week: int = 0
    connected: int = 0
    active_day: int = 0
    active_week: int = 0
    paid: int = 0  # active Pro bought with Stars or received as a gift
    trial: int = 0  # active trial or bonus days
    subscriptions: Stars = field(default_factory=Stars)  # Pro and gifts
    donations: Stars = field(default_factory=Stars)
    ai_requests: int = 0  # since 00:00 UTC, like the per-user limit
    ai_users: int = 0
    messages: int = 0
    media_bytes: int = 0
    top: list[tuple[str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class UserLine:
    name: str | None
    last_name: str | None
    username: str | None
    joined: datetime
    connected: bool
    status: str  # paid / trial / none


class AdminStats:
    def __init__(self, db: Database, tz: str) -> None:
        self.db = db
        self.tz = tz

    async def collect(self) -> Stats:
        now = datetime.now(UTC)
        today = datetime.now(ZoneInfo(self.tz)).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
        day, week, month = now - timedelta(days=1), now - timedelta(days=7), now - timedelta(days=30)
        stats = Stats()
        # Worked out once, by the date: on its own, SQLite counts different people by walking through the whole log.
        used = (
            select(ActionLog.user_id, ActionLog.action, ActionLog.status, ActionLog.created_at)
            .where(ActionLog.created_at >= week, ActionLog.action.like("command.%"))
            .cte("used")
            .prefix_with("MATERIALIZED")
        )
        async with self.db.session() as s:

            async def count(query) -> int:  # type: ignore[no-untyped-def]
                return int(await s.scalar(query) or 0)

            stats.users = await count(select(func.count(User.id)))
            stats.new_today = await count(select(func.count(User.id)).where(User.created_at >= today))
            stats.new_week = await count(select(func.count(User.id)).where(User.created_at >= week))
            stats.connected = await count(
                select(func.count(func.distinct(BusinessConnection.user_id))).where(BusinessConnection.is_enabled.is_(True))
            )
            active = select(func.count(func.distinct(used.c.user_id)))
            stats.active_day = await count(active.where(used.c.created_at >= day))
            stats.active_week = await count(active)
            stats.messages = await count(select(func.count(StoredMessage.id)))
            stats.media_bytes = await count(select(func.sum(MediaFile.file_size)).where(MediaFile.status == "saved"))

            stats.ai_requests = await count(select(func.sum(AIUsage.requests)).where(AIUsage.day == now.date()))
            stats.ai_users = await count(select(func.count(AIUsage.id)).where(AIUsage.day == now.date()))

            pro, paid = await self._pro(s)
            stats.paid = len(pro & paid)
            stats.trial = len(pro - paid)

            rows = await s.execute(
                select(ActionLog.action, ActionLog.details, ActionLog.created_at).where(ActionLog.action.in_(PAYMENT_ACTIONS))
            )
            for action, details, created_at in rows:
                stars = int(details.get("stars") or 0)
                bucket = stats.donations if action == "donate.paid" else stats.subscriptions
                bucket.total += stars
                bucket.month += stars if created_at >= month else 0
                bucket.today += stars if created_at >= today else 0

            commands = await s.execute(
                select(used.c.action, func.count()).select_from(used).where(used.c.status == "started").group_by(used.c.action)
            )
            totals = Counter({action.removeprefix("command."): int(number) for action, number in commands})
            stats.top = totals.most_common(5)
        return stats

    @staticmethod
    async def _pro(s) -> tuple[set[int], set[int]]:  # type: ignore[no-untyped-def]
        """(users whose Pro or trial is active, users who ever paid or redeemed a gift)."""
        now = time.time()
        rows = await s.execute(select(UserSetting.user_id, UserSetting.setting_value).where(UserSetting.setting_key == "pro.until"))
        active = {user_id for user_id, until in rows if isinstance(until, int | float) and until > now}
        paid = await s.scalars(select(ActionLog.user_id).where(ActionLog.action.in_(("pro.paid", "gift.redeemed"))))
        return active, {user_id for user_id in paid if user_id is not None}

    async def latest_users(self, limit: int = 10) -> list[UserLine]:
        async with self.db.session() as s:
            users = (await s.scalars(select(User).order_by(User.id.desc()).limit(limit))).all()
            pro, paid = await self._pro(s)
            connected = set(await s.scalars(select(BusinessConnection.user_id).where(BusinessConnection.is_enabled.is_(True))))
        return [
            UserLine(
                name=user.first_name,
                last_name=user.last_name,
                username=user.username,
                joined=user.created_at.astimezone(ZoneInfo(self.tz)),
                connected=user.id in connected,
                status=("paid" if user.id in paid else "trial") if user.id in pro else "none",
            )
            for user in users
        ]

"""Audit log: important actions are written to the `logs` table and the application log.

Details must never contain secrets or message contents.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.database import Database
from app.database.repositories import LogRepo

logger = logging.getLogger("ghostbox.audit")


class AuditLog:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def payment_known(self, tx: str) -> bool:
        """Was this Telegram payment (its charge id) already recorded?"""
        async with self.db.session() as s:
            return await LogRepo(s).payment_known(tx)

    @staticmethod
    def note(user_id: int | None, action: str, status: str = "ok", **details: Any) -> None:
        """Only a line of the application log, for finding out why something did not happen: nothing is stored or counted."""
        logger.info("user=%s action=%s status=%s %s", user_id, action, status, details)

    async def log(self, user_id: int | None, action: str, status: str = "ok", **details: Any) -> None:
        try:
            async with self.db.session() as s:
                await self.log_in(s, user_id, action, status, **details)
        except Exception:
            logger.exception("failed to write audit log")

    async def log_in(self, s: AsyncSession, user_id: int | None, action: str, status: str = "ok", **details: Any) -> None:
        """As a part of a transaction: the entry is saved together with what it tells about, or neither of them is."""
        safe = {k: v for k, v in details.items() if isinstance(v, (str, int, float, bool)) or v is None}
        self.note(user_id, action, status, **safe)
        await LogRepo(s).add(user_id, action, status, safe)

"""Audit log: important actions are written to the `logs` table and the application log.

Details must never contain secrets or message contents.
"""

from __future__ import annotations

import logging
from typing import Any

from app.database.database import Database
from app.database.repositories import LogRepo

logger = logging.getLogger("ghostbox.audit")


class AuditLog:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def log(self, user_id: int | None, action: str, status: str = "ok", **details: Any) -> None:
        safe = {k: v for k, v in details.items() if isinstance(v, (str, int, float, bool)) or v is None}
        logger.info("user=%s action=%s status=%s %s", user_id, action, status, safe)
        try:
            async with self.db.session() as s:
                await LogRepo(s).add(user_id, action, status, safe)
        except Exception:  # noqa: BLE001 - audit must never break the feature
            logger.exception("failed to write audit log")

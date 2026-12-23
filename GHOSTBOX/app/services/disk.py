"""How full the server's disk is and what may still be saved."""

from __future__ import annotations

import shutil
from pathlib import Path

from app.database.database import Database

WARN_PERCENT = 80
STOP_MEDIA_PERCENT = 90  # the last 10% is kept for the database: a full disk would stop the whole bot
STOP_MESSAGES_PERCENT = 95  # the very last megabytes are for accounts and payments
REARM_PERCENT = 75


class Disk:
    """The space that deleted rows have left inside the database file counts as free.

    The file itself never gets smaller, new rows fill it again. Without this the bot would stop saving
    messages on a full disk and would not start again after the old ones are gone.
    """

    def __init__(self, folder: Path, db: Database) -> None:
        self.folder = folder
        self.db = db
        self._reusable = 0

    async def refresh(self) -> None:
        """Every few minutes: the database is not asked with every message."""
        file = self.db.file
        same_disk = file is not None and file.exists() and file.stat().st_dev == self._existing().stat().st_dev
        self._reusable = await self.db.reusable_bytes() if same_disk else 0

    def percent(self) -> float:
        usage = shutil.disk_usage(self._existing())
        available = usage.used + usage.free
        return max(usage.used - self._reusable, 0) * 100 / available if available else 0.0

    def _existing(self) -> Path:
        return self.folder if self.folder.exists() else self.folder.parent

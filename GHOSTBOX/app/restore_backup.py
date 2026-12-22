"""`python -m app.restore_backup <ghostbox_backup_….json.gz>`: fill an empty database from a backup."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from app.config import load_settings
from app.database.database import Database
from app.main import run_migrations
from app.services.maintenance import import_data


async def restore(url: str, data: bytes) -> None:
    db = Database(url)
    try:
        print(await import_data(db, data))
    finally:
        await db.dispose()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    settings = load_settings()
    run_migrations(settings)
    asyncio.run(restore(settings.database_url, Path(sys.argv[1]).read_bytes()))

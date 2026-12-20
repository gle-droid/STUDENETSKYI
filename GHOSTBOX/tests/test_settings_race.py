import asyncio

from app.database.repositories import SettingsRepo
from tests.conftest import OWNER_ID, App


async def test_setting_writes_insert_then_update(app: App) -> None:
    await app.owner.send("/start")
    user = await app.services.users.get_by_telegram_id(OWNER_ID)

    async def write(value: int) -> None:
        async with app.services.db.session() as s:
            await SettingsRepo(s).set(user.id, "race.key", value)

    await asyncio.gather(*(write(i) for i in range(5)))
    async with app.services.db.session() as s:
        stored = await SettingsRepo(s).all(user.id)
    assert stored["race.key"] in range(5)
    await write(42)
    async with app.services.db.session() as s:
        assert (await SettingsRepo(s).all(user.id))["race.key"] == 42

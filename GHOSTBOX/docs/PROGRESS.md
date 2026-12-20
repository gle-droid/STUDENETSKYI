# Progress (handoff between sessions)

Done: whole bot (menus, all dot-commands, Business pipeline, archives, AI, groups),
Alembic migration 0001, Docker, README, 23 integration tests (aiogram.test fake Telegram).

Not covered by tests yet: `.print` chat picker, `.ghost`, settings toggles screens,
webhook mode, restore of tasks after restart, PostgreSQL run (only SQLite tested).

Next ideas: tests for the items above; run once against a real bot token.

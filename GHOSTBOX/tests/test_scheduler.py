"""Jobs that run by themselves: a late one runs late, never twice at once, and all of them work with real data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.main import build_scheduler
from tests.conftest import OWNER_ID, App
from tests.test_business import connect


async def test_every_job_waits_for_its_turn_and_is_not_skipped_when_late(app: App) -> None:
    scheduler = build_scheduler(app.services)
    scheduler.start(paused=True)
    try:
        jobs = {job.id: job for job in scheduler.get_jobs()}
        assert set(jobs) == {
            "unmute",
            "retention",
            "vanish",
            "afk",
            "unpaid",
            "disk",
            "backup",
            "pro_remind",
            "promo_news",
            "promo_last_call",
            "promo_invite",
            "recap_save",
            "recap_weekly",
        }
        for name, job in jobs.items():
            assert (job.coalesce, job.max_instances, job.misfire_grace_time) == (True, 1, 3600), name
            if isinstance(job.trigger, IntervalTrigger):
                assert timedelta(seconds=15) <= job.trigger.interval <= timedelta(hours=1), name
            else:
                assert isinstance(job.trigger, CronTrigger)
                now = datetime.now(UTC)
                first = job.trigger.get_next_fire_time(None, now)
                assert first is not None and first - now <= timedelta(days=1)
    finally:
        scheduler.shutdown(wait=False)


async def test_every_job_runs_on_a_bot_with_users(app: App) -> None:
    app.config.admin_ids = [OWNER_ID]
    await connect(app)
    await app.owner_in_business_chat().send(".antidelete on")
    await app.partner_in_business_chat().send("привет")
    scheduler = build_scheduler(app.services)
    scheduler.start(paused=True)
    try:
        for job in scheduler.get_jobs():
            await job.func(*job.args, **job.kwargs)
    finally:
        scheduler.shutdown(wait=False)

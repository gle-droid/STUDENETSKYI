"""Rebuild Pro and the income history from Telegram's own list of Star payments (after a lost database).

Safe to run again: known payments are skipped and Pro is only ever extended up to the paid date.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import timedelta
from functools import partial

from aiogram import Bot
from aiogram.types import StarTransaction, TransactionPartnerUser
from sqlalchemy import select

from app.config import Settings
from app.database.database import Database
from app.database.models import ActionLog
from app.database.repositories import PAYMENT_ACTIONS, UserRepo
from app.integrations.telegram import call_with_retry
from app.services.growth_service import new_gift
from app.services.pro_service import ProService, plan_for

logger = logging.getLogger(__name__)
PAGE = 100
SAME_PAYMENT = timedelta(hours=1)  # our own log entry is written moments after Telegram's


@dataclass
class RestoreResult:
    people: int = 0  # people whose Pro was brought back or extended
    payments: int = 0  # payments added to the income history
    gifts: int = 0  # bought gifts that got a new link


class PaymentRestore:
    def __init__(self, bot: Bot, db: Database, pro: ProService, config: Settings) -> None:
        self.bot = bot
        self.db = db
        self.pro = pro
        self.config = config
        self._lock = asyncio.Lock()  # a double press must not add the same payments twice

    async def _transactions(self) -> list[StarTransaction]:
        rows: list[StarTransaction] = []
        while True:
            page = (await call_with_retry(partial(self.bot.get_star_transactions, offset=len(rows), limit=PAGE))).transactions
            rows += page
            if len(page) < PAGE:
                return sorted(rows, key=lambda row: row.date)

    async def run(self) -> RestoreResult:
        async with self._lock, self.pro.payments:
            return await self._run()

    async def _run(self) -> RestoreResult:
        rows = await self._transactions()
        refunded = {row.id for row in rows if row.receiver is not None}  # a refund repeats the id of the payment
        result = RestoreResult()
        expiry: dict[int, int] = {}
        async with self.db.session() as s:
            logs = (await s.scalars(select(ActionLog).where(ActionLog.action.in_(PAYMENT_ACTIONS)))).all()
            known = {str(log.details.get("tx")) for log in logs}
            # Older entries carry no transaction id: match each to one payment by person, stars and time.
            own = [(log.user_id, int(log.details.get("stars") or 0), log.created_at) for log in logs if not log.details.get("tx")]
            for row in rows:
                source = row.source
                if row.id in refunded or not isinstance(source, TransactionPartnerUser) or not source.invoice_payload:
                    continue
                plan = plan_for(self.config, source.invoice_payload)
                donation = source.invoice_payload.startswith("donate_")
                if plan is None and not donation:
                    continue
                tg = source.user
                user, _ = await UserRepo(s).upsert(tg.id, tg.username, tg.first_name, tg.last_name, tg.language_code)
                if plan is not None and not plan.gift:
                    start = max(expiry.get(user.id, 0), int(row.date.timestamp()))
                    expiry[user.id] = start + plan.days * 86400
                if row.id in known:
                    continue
                match = next((o for o in own if o[:2] == (user.id, row.amount) and abs(o[2] - row.date) < SAME_PAYMENT), None)
                if match is not None:
                    own.remove(match)
                    continue
                action = "donate.paid" if plan is None else "gift.created" if plan.gift else "pro.paid"
                details: dict[str, str | int] = {"stars": row.amount, "tx": row.id, "restored": True}
                if plan is not None:
                    details["months"] = plan.total_months
                    if plan.gift:  # the old link is lost with the database: the buyer finds a new one on the gift screen
                        s.add(new_gift(user.id, plan.total_months, plan.days, row.amount))
                        result.gifts += 1
                s.add(ActionLog(user_id=user.id, action=action, status="ok", details=details, created_at=row.date))
                result.payments += 1
        for user_id, until in expiry.items():
            if until > max(time.time(), await self.pro.until(user_id)):
                await self.pro.extend_to(user_id, until)
                result.people += 1
        logger.info("payments restored: %s", result)
        return result

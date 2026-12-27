"""Supervisor for long-running background tasks (.spam, .print).

* Every task has a row in `active_tasks`, so tasks are visible in the UI and survive
  restarts (`restore()` decides per task type whether to resume or report interruption).
* Conflicting tasks (same user, chat and type) are rejected; the number of active tasks
  per user is capped.
* Cancellation is immediate and always recorded.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.database.database import Database
from app.database.models import ActiveTask
from app.database.repositories import TaskRepo

logger = logging.getLogger(__name__)

SAVING_TIMEOUT = 10.0  # seconds to write down the results when the bot stops


class TaskConflict(Exception):
    def __init__(self, existing: TaskHandle) -> None:
        super().__init__(f"task already running: {existing.task_type} #{existing.task_id}")
        self.existing = existing


class TooManyTasks(Exception):
    pass


class TaskStopped(Exception):
    """Raised by a runner to finish with a specific status (e.g. 'failed') and reason."""

    def __init__(self, status: str, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


@dataclass
class TaskHandle:
    task_id: int
    user_id: int
    chat_id: int
    task_type: str
    business_connection_id: str | None
    config: dict[str, Any]
    task: asyncio.Task[None] | None = None
    cancel_status: str = "cancelled"
    persist_on_cancel: bool = False  # shutdown: keep the row 'running' so restore() sees it
    done: asyncio.Event = field(default_factory=asyncio.Event)


Runner = Callable[[TaskHandle], Awaitable[None]]


class TaskManager:
    def __init__(self, db: Database, max_per_user: int) -> None:
        self.db = db
        self.max_per_user = max_per_user
        self._handles: dict[int, TaskHandle] = {}
        self._saving: set[asyncio.Task[None]] = set()
        self._lock = asyncio.Lock()
        self._closing = False

    # ------------------------------------------------------------------ queries
    def find(self, user_id: int, chat_id: int | None = None, task_type: str | None = None) -> list[TaskHandle]:
        return [
            h
            for h in self._handles.values()
            if h.user_id == user_id and (chat_id is None or h.chat_id == chat_id) and (task_type is None or h.task_type == task_type)
        ]

    def owners(self) -> set[int]:
        return {handle.user_id for handle in self._handles.values()}

    def get(self, task_id: int) -> TaskHandle | None:
        return self._handles.get(task_id)

    def count(self) -> int:
        return len(self._handles)

    # ------------------------------------------------------------------ lifecycle
    async def start(
        self,
        *,
        user_id: int,
        chat_id: int,
        task_type: str,
        config: dict[str, Any],
        runner: Runner,
        business_connection_id: str | None = None,
    ) -> TaskHandle:
        async with self._lock:
            if self._closing:
                raise RuntimeError("task manager is shutting down")
            same = self.find(user_id, chat_id, task_type)
            if same:
                raise TaskConflict(same[0])
            if len(self.find(user_id)) >= self.max_per_user:
                raise TooManyTasks()
            config = {**config, "started_at": datetime.now(UTC).isoformat()}
            async with self.db.session() as s:
                row = await TaskRepo(s).create(user_id, chat_id, task_type, dict(config), business_connection_id)
            handle = TaskHandle(row.id, user_id, chat_id, task_type, business_connection_id, dict(config))
            self._launch(handle, runner)
            return handle

    async def adopt(self, row: ActiveTask, runner: Runner) -> TaskHandle:
        """Resume a task restored from the database (keeps the same id)."""
        async with self._lock:
            handle = TaskHandle(row.id, row.user_id, row.chat_id, row.task_type, row.business_connection_id, dict(row.configuration))
            self._launch(handle, runner)
            return handle

    def _launch(self, handle: TaskHandle, runner: Runner) -> None:
        self._handles[handle.task_id] = handle
        handle.task = asyncio.create_task(self._run(handle, runner), name=f"{handle.task_type}#{handle.task_id}")
        handle.task.add_done_callback(lambda _: self._settle(handle))

    def _settle(self, handle: TaskHandle) -> None:
        """A task cancelled before its first step never reaches `finally` in `_run`: whoever cancelled it must not wait forever."""
        self._handles.pop(handle.task_id, None)
        handle.done.set()

    async def _run(self, handle: TaskHandle, runner: Runner) -> None:
        status, error, persist = "finished", None, False
        try:
            await runner(handle)
        except asyncio.CancelledError:
            status, persist = handle.cancel_status, handle.persist_on_cancel
            raise
        except TaskStopped as exc:
            status, error = exc.status, exc.reason
        except Exception as exc:
            logger.exception("task %s#%s crashed", handle.task_type, handle.task_id)
            status, error = "failed", str(exc)
        finally:
            self._handles.pop(handle.task_id, None)
            # When the bot stops, the row stays 'running' and only remembers how far the task got.
            saving = asyncio.create_task(self.save_progress(handle) if persist else self._finish(handle, status, error))
            self._saving.add(saving)
            saving.add_done_callback(self._saving.discard)
            try:
                await asyncio.shield(saving)
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("failed to record task %s status", handle.task_id)
            finally:
                handle.done.set()

    async def _finish(self, handle: TaskHandle, status: str, error: str | None) -> None:
        async with self.db.session() as s:
            repo = TaskRepo(s)
            await repo.update_configuration(handle.task_id, handle.config)
            await repo.finish(handle.task_id, status, error)

    async def save_progress(self, handle: TaskHandle) -> None:
        try:
            async with self.db.session() as s:
                await TaskRepo(s).update_configuration(handle.task_id, dict(handle.config))
        except Exception:
            logger.warning("failed to save progress of task %s", handle.task_id, exc_info=True)

    async def cancel(self, task_id: int, status: str = "cancelled", user_id: int | None = None) -> TaskHandle | None:
        handle = self._handles.get(task_id)
        if handle is None or (user_id is not None and handle.user_id != user_id):
            return None
        handle.cancel_status = status
        assert handle.task is not None
        handle.task.cancel()
        await handle.done.wait()
        return handle

    async def cancel_where(
        self, user_id: int, chat_id: int | None = None, task_type: str | None = None, status: str = "cancelled"
    ) -> list[TaskHandle]:
        cancelled = []
        for handle in self.find(user_id, chat_id, task_type):
            if await self.cancel(handle.task_id, status):
                cancelled.append(handle)
        return cancelled

    async def restore(self, resumers: dict[str, Callable[[ActiveTask], Awaitable[bool]]]) -> int:
        """Handle rows left 'running' by a previous process. Returns the number resumed."""
        async with self.db.session() as s:
            rows = list(await TaskRepo(s).running())
        resumed = 0
        for row in rows:
            if row.id in self._handles:
                continue
            resumer = resumers.get(row.task_type)
            ok = False
            if resumer is not None:
                try:
                    ok = await resumer(row)
                except Exception:
                    logger.exception("failed to resume task %s", row.id)
            if ok:
                resumed += 1
            else:
                async with self.db.session() as s:
                    await TaskRepo(s).finish(row.id, "interrupted", "bot restarted")
        return resumed

    async def shutdown(self) -> None:
        """Stop all tasks; rows stay 'running' so the next start can resume or report them."""
        async with self._lock:
            self._closing = True
        handles = list(self._handles.values())
        for handle in handles:
            handle.persist_on_cancel = True
            handle.cancel_status = "interrupted"
            if handle.task is not None:
                handle.task.cancel()
        for handle in handles:
            await handle.done.wait()
        if self._saving:  # the results of tasks that ended a moment before the stop
            await asyncio.wait(self._saving, timeout=SAVING_TIMEOUT)

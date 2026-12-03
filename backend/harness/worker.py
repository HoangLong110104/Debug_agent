import asyncio
import logging
import subprocess
from typing import Awaitable, Callable

from database.repository import HarnessRepository
from database.session import get_db
from observability.events import EventBus, EventType

from .state_manager import ACTIVE_NON_TERMINAL_STATES, StateManager, TaskState
from .task_manager import TaskManager

logger = logging.getLogger(__name__)


def cleanup_orphaned_containers() -> int:
    """Best-effort cleanup of Docker containers labeled app=debug-agent."""
    try:
        ps = subprocess.run(
            ["docker", "ps", "-aq", "--filter", "label=app=debug-agent"],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
        if ps.returncode != 0 or not ps.stdout.strip():
            return 0
        ids = [line.strip() for line in ps.stdout.splitlines() if line.strip()]
        if not ids:
            return 0
        subprocess.run(
            ["docker", "rm", "-f", *ids],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
        )
        return len(ids)
    except (FileNotFoundError, subprocess.SubprocessError):
        return 0


def recover_zombie_tasks(
    session_factory,
    event_bus: EventBus,
    mode: str = "fail",
) -> list[str]:
    """Recover tasks left in active non-terminal states after a backend restart."""
    recovered_ids: list[str] = []
    with get_db(session_factory) as db:
        repo = HarnessRepository(db)
        sm = StateManager(repo, event_bus)
        zombies = repo.list_tasks_by_statuses(ACTIVE_NON_TERMINAL_STATES)
        for task in zombies:
            recovered_ids.append(task.id)
            if mode == "requeue":
                repo.update_task_status(task.id, TaskState.QUEUED.value)
                repo.add_event(
                    task_id=task.id,
                    event_type=EventType.STATE_CHANGED.value,
                    step_name="RECOVERY",
                    payload={
                        "from_state": task.status,
                        "to_state": TaskState.QUEUED.value,
                        "reason": "WORKER_RESTARTED_REQUEUE",
                    },
                )
            else:
                sm.transition(
                    task.id,
                    TaskState.FAILED,
                    step_name="RECOVERY",
                    reason="Backend worker restarted while task was running",
                    error_code="WORKER_RESTARTED",
                    error_message="Task interrupted by worker restart",
                )
    return recovered_ids


class HarnessWorker:
    """Async background worker consuming queued debug tasks."""

    def __init__(
        self,
        task_manager: TaskManager,
        runner_fn: Callable[[str], Awaitable[None]],
    ):
        self.task_manager = task_manager
        self.runner_fn = runner_fn
        self._worker_task: asyncio.Task | None = None
        self._running = False
        self._active_tasks: dict[str, asyncio.Task] = {}

    async def start(self, recovery_mode: str = "fail") -> None:
        cleanup_orphaned_containers()
        recovered = recover_zombie_tasks(
            self.task_manager.session_factory,
            self.task_manager.event_bus,
            mode=recovery_mode,
        )
        if recovery_mode == "requeue":
            for tid in recovered:
                await self.task_manager.queue.put(tid)

        self._running = True
        self._worker_task = asyncio.create_task(self._loop(), name="harness-worker")

    async def stop(self) -> None:
        self._running = False
        if self._worker_task is not None:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        for t in list(self._active_tasks.values()):
            t.cancel()

    async def _loop(self) -> None:
        while self._running:
            try:
                task_id = await self.task_manager.queue.get()
            except asyncio.CancelledError:
                break

            try:
                if self.task_manager.is_cancelled(task_id):
                    continue
                coro_task = asyncio.create_task(self.runner_fn(task_id), name=f"debug-task-{task_id}")
                self._active_tasks[task_id] = coro_task
                try:
                    await coro_task
                finally:
                    self._active_tasks.pop(task_id, None)
            except Exception as exc:
                logger.exception("Unhandled error in worker for task %s: %s", task_id, exc)
            finally:
                self.task_manager.queue.task_done()

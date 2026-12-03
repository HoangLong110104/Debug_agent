import asyncio
from typing import Any

from database.repository import HarnessRepository
from database.session import get_db
from observability.events import EventBus, EventType

from .config import HarnessConfig
from .state_manager import TERMINAL_STATES, StateManager, TaskState


class TaskManager:
    """Creates, queues, cancels, and queries Debug Tasks."""

    def __init__(self, session_factory, event_bus: EventBus):
        self.session_factory = session_factory
        self.event_bus = event_bus
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self._cancel_flags: set[str] = set()

    def create_and_queue_task(
        self,
        *,
        issue: str,
        repository_id: str,
        commit_sha: str | None = None,
        stack_trace: str | None = None,
        test_profile: str | None = None,
        config: HarnessConfig | None = None,
    ) -> dict[str, Any]:
        cfg = config or HarnessConfig()
        with get_db(self.session_factory) as db:
            repo = HarnessRepository(db)
            sm = StateManager(repo, self.event_bus)
            task = repo.create_task(
                issue=issue,
                repository_id=repository_id,
                commit_sha=commit_sha,
                stack_trace=stack_trace,
                test_profile=test_profile,
                config=cfg.model_dump(),
                status=TaskState.CREATED.value,
            )
            task_id = task.id
            sm.transition(task_id, TaskState.QUEUED, reason="Task accepted and queued")
            task_dict = self._serialize_task(repo.get_task(task_id))

        self.queue.put_nowait(task_id)
        return task_dict

    def request_cancel(self, task_id: str) -> dict[str, Any]:
        self._cancel_flags.add(task_id)
        with get_db(self.session_factory) as db:
            repo = HarnessRepository(db)
            task = repo.get_task(task_id)
            if task is None:
                raise ValueError(f"Task not found: {task_id}")
            current = TaskState(task.status)
            if current not in TERMINAL_STATES:
                sm = StateManager(repo, self.event_bus)
                sm.transition(
                    task_id,
                    TaskState.CANCELLED,
                    reason="Cancelled by user",
                    error_code="USER_CANCELLED",
                    error_message="Task cancelled by user request",
                )
                repo.add_event(
                    task_id=task_id,
                    event_type=EventType.TASK_CANCELLED.value,
                    step_name="CANCEL",
                    payload={"reason": "user_request"},
                )
                self.event_bus.publish(
                    task_id=task_id,
                    event_type=EventType.TASK_CANCELLED.value,
                    step_name="CANCEL",
                    payload={"reason": "user_request"},
                )
            return self._serialize_task(repo.get_task(task_id))

    def is_cancelled(self, task_id: str) -> bool:
        if task_id in self._cancel_flags:
            return True
        with get_db(self.session_factory) as db:
            repo = HarnessRepository(db)
            task = repo.get_task(task_id)
            return bool(task and task.status == TaskState.CANCELLED.value)

    def get_task_info(self, task_id: str) -> dict[str, Any] | None:
        with get_db(self.session_factory) as db:
            repo = HarnessRepository(db)
            task = repo.get_task(task_id)
            if task is None:
                return None
            return self._serialize_task(task)

    @staticmethod
    def _serialize_task(task) -> dict[str, Any]:
        return {
            "id": task.id,
            "issue": task.issue,
            "status": task.status,
            "repository_id": task.repository_id,
            "commit_sha": task.commit_sha,
            "test_profile": task.test_profile,
            "config": task.config,
            "result": task.result,
            "error_code": task.error_code,
            "error_message": task.error_message,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "started_at": task.started_at.isoformat() if task.started_at else None,
            "finished_at": task.finished_at.isoformat() if task.finished_at else None,
        }

from enum import Enum
from typing import Any

from database.repository import HarnessRepository
from observability.events import EventBus, EventType


class TaskState(str, Enum):
    CREATED = "CREATED"
    QUEUED = "QUEUED"
    INITIALIZING = "INITIALIZING"
    PLANNING = "PLANNING"
    RETRIEVING = "RETRIEVING"
    ANALYZING = "ANALYZING"
    VALIDATING_HYPOTHESES = "VALIDATING_HYPOTHESES"
    PREPARING_SANDBOX = "PREPARING_SANDBOX"
    RUNNING_DIAGNOSTICS = "RUNNING_DIAGNOSTICS"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"


TERMINAL_STATES: frozenset[TaskState] = frozenset(
    {
        TaskState.COMPLETED,
        TaskState.NEEDS_REVIEW,
        TaskState.FAILED,
        TaskState.CANCELLED,
        TaskState.TIMED_OUT,
    }
)

ACTIVE_NON_TERMINAL_STATES: list[str] = [
    TaskState.INITIALIZING.value,
    TaskState.PLANNING.value,
    TaskState.RETRIEVING.value,
    TaskState.ANALYZING.value,
    TaskState.VALIDATING_HYPOTHESES.value,
    TaskState.PREPARING_SANDBOX.value,
    TaskState.RUNNING_DIAGNOSTICS.value,
    TaskState.VERIFYING.value,
]

ALLOWED_TRANSITIONS: dict[TaskState, set[TaskState]] = {
    TaskState.CREATED: {TaskState.QUEUED, TaskState.CANCELLED, TaskState.FAILED},
    TaskState.QUEUED: {TaskState.INITIALIZING, TaskState.CANCELLED, TaskState.FAILED, TaskState.TIMED_OUT},
    TaskState.INITIALIZING: {TaskState.PLANNING, TaskState.CANCELLED, TaskState.FAILED, TaskState.TIMED_OUT},
    TaskState.PLANNING: {TaskState.RETRIEVING, TaskState.CANCELLED, TaskState.FAILED, TaskState.TIMED_OUT},
    TaskState.RETRIEVING: {TaskState.ANALYZING, TaskState.NEEDS_REVIEW, TaskState.CANCELLED, TaskState.FAILED, TaskState.TIMED_OUT},
    TaskState.ANALYZING: {TaskState.VALIDATING_HYPOTHESES, TaskState.NEEDS_REVIEW, TaskState.CANCELLED, TaskState.FAILED, TaskState.TIMED_OUT},
    TaskState.VALIDATING_HYPOTHESES: {
        TaskState.RETRIEVING,
        TaskState.PREPARING_SANDBOX,
        TaskState.VERIFYING,
        TaskState.NEEDS_REVIEW,
        TaskState.CANCELLED,
        TaskState.FAILED,
        TaskState.TIMED_OUT,
    },
    TaskState.PREPARING_SANDBOX: {
        TaskState.RUNNING_DIAGNOSTICS,
        TaskState.VERIFYING,
        TaskState.NEEDS_REVIEW,
        TaskState.CANCELLED,
        TaskState.FAILED,
        TaskState.TIMED_OUT,
    },
    TaskState.RUNNING_DIAGNOSTICS: {
        TaskState.VERIFYING,
        TaskState.CANCELLED,
        TaskState.FAILED,
        TaskState.TIMED_OUT,
    },
    TaskState.VERIFYING: {
        TaskState.ANALYZING,
        TaskState.RETRIEVING,
        TaskState.COMPLETED,
        TaskState.NEEDS_REVIEW,
        TaskState.CANCELLED,
        TaskState.FAILED,
        TaskState.TIMED_OUT,
    },
    TaskState.COMPLETED: set(),
    TaskState.NEEDS_REVIEW: set(),
    TaskState.FAILED: set(),
    TaskState.CANCELLED: set(),
    TaskState.TIMED_OUT: set(),
}


class InvalidStateTransitionError(ValueError):
    """Raised when attempting an illegal task state transition."""


class StateManager:
    """Enforces the strict Debug Task state machine and emits state events."""

    def __init__(self, repo: HarnessRepository, event_bus: EventBus | None = None):
        self.repo = repo
        self.event_bus = event_bus

    def transition(
        self,
        task_id: str,
        target_state: TaskState,
        *,
        step_name: str | None = None,
        reason: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> TaskState:
        task = self.repo.get_task(task_id)
        if task is None:
            raise ValueError(f"Task not found: {task_id}")

        current = TaskState(task.status)
        if current in TERMINAL_STATES:
            raise InvalidStateTransitionError(
                f"Task {task_id} is locked in terminal state {current.value}; cannot transition to {target_state.value}"
            )
        if target_state not in ALLOWED_TRANSITIONS[current]:
            raise InvalidStateTransitionError(
                f"Illegal transition from {current.value} to {target_state.value}"
            )

        started = target_state == TaskState.INITIALIZING
        finished = target_state in TERMINAL_STATES

        self.repo.update_task_status(
            task_id,
            target_state.value,
            error_code=error_code,
            error_message=error_message,
            result=result,
            started=started,
            finished=finished,
        )

        payload: dict[str, Any] = {
            "from_state": current.value,
            "to_state": target_state.value,
        }
        if reason:
            payload["reason"] = reason
        if error_code:
            payload["error_code"] = error_code

        self.repo.add_event(
            task_id=task_id,
            event_type=EventType.STATE_CHANGED.value,
            step_name=step_name or target_state.value,
            payload=payload,
        )

        if self.event_bus is not None:
            self.event_bus.publish(
                task_id=task_id,
                event_type=EventType.STATE_CHANGED.value,
                step_name=step_name or target_state.value,
                payload=payload,
            )

        return target_state

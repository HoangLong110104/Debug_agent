import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class EventType(str, Enum):
    STATE_CHANGED = "STATE_CHANGED"
    PLAN_CREATED = "PLAN_CREATED"
    RETRIEVAL_COMPLETED = "RETRIEVAL_COMPLETED"
    HYPOTHESIS_CREATED = "HYPOTHESIS_CREATED"
    CITATION_VERIFIED = "CITATION_VERIFIED"
    CITATION_REJECTED = "CITATION_REJECTED"
    TOOL_CALLED = "TOOL_CALLED"
    TEST_EXECUTED = "TEST_EXECUTED"
    CONTEXT_COMPACTED = "CONTEXT_COMPACTED"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"
    TASK_CANCELLED = "TASK_CANCELLED"


class EventBus:
    """In-memory pub/sub for SSE streaming of task events."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, task_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=256)
        self._subscribers[task_id].add(queue)
        return queue

    def unsubscribe(self, task_id: str, queue: asyncio.Queue) -> None:
        subs = self._subscribers.get(task_id)
        if subs and queue in subs:
            subs.discard(queue)
            if not subs:
                self._subscribers.pop(task_id, None)

    def publish(self, task_id: str, event_type: str, step_name: str | None, payload: dict[str, Any]) -> None:
        message = {
            "task_id": task_id,
            "event_type": event_type,
            "step_name": step_name,
            "payload": payload,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        for queue in list(self._subscribers.get(task_id, set())):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass

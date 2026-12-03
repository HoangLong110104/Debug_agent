import asyncio
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from database.repository import HarnessRepository
from database.session import get_db
from harness.state_manager import TERMINAL_STATES, TaskState

router = APIRouter(prefix="/api/debug/tasks", tags=["task-events"])


@router.get("/{task_id}/events")
async def get_task_events(task_id: str, request: Request):
    session_factory = request.app.state.session_factory
    with get_db(session_factory) as db:
        repo = HarnessRepository(db)
        if repo.get_task(task_id) is None:
            raise HTTPException(status_code=404, detail="Task not found")
        events = repo.list_events(task_id)
        return {
            "task_id": task_id,
            "events": [
                {
                    "id": ev.id,
                    "task_id": ev.task_id,
                    "event_type": ev.event_type,
                    "step_name": ev.step_name,
                    "payload": ev.payload,
                    "created_at": ev.created_at.isoformat() if ev.created_at else None,
                }
                for ev in events
            ],
        }


@router.get("/{task_id}/stream")
async def stream_task_events(task_id: str, request: Request):
    session_factory = request.app.state.session_factory
    event_bus = request.app.state.event_bus

    with get_db(session_factory) as db:
        repo = HarnessRepository(db)
        task = repo.get_task(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        initial_events = [
            {
                "id": ev.id,
                "task_id": ev.task_id,
                "event_type": ev.event_type,
                "step_name": ev.step_name,
                "payload": ev.payload,
                "created_at": ev.created_at.isoformat() if ev.created_at else None,
            }
            for ev in repo.list_events(task_id)
        ]
        is_terminal = TaskState(task.status) in TERMINAL_STATES

    async def event_generator():
        for ev in initial_events:
            yield f"event: {ev['event_type']}\ndata: {json.dumps(ev)}\n\n"
        if is_terminal:
            return

        queue = event_bus.subscribe(task_id)
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: {msg['event_type']}\ndata: {json.dumps(msg)}\n\n"
                    if msg.get("event_type") == "STATE_CHANGED":
                        to_state = (msg.get("payload") or {}).get("to_state")
                        if to_state and TaskState(to_state) in TERMINAL_STATES:
                            break
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            event_bus.unsubscribe(task_id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")

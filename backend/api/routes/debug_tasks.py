from fastapi import APIRouter, HTTPException, Request

from api.schemas import CreateDebugTaskRequest, DebugTaskResponse
from database.repository import HarnessRepository
from database.session import get_db
from observability.token_tracker import TokenTracker

router = APIRouter(prefix="/api/debug/tasks", tags=["debug-tasks"])


@router.get("")
async def list_debug_tasks(request: Request, limit: int = 20):
    session_factory = request.app.state.session_factory
    tm = request.app.state.task_manager
    with get_db(session_factory) as db:
        rows = HarnessRepository(db).list_recent_tasks(limit=min(max(limit, 1), 100))
        return {"tasks": [tm._serialize_task(r) for r in rows]}


@router.post("", response_model=DebugTaskResponse, status_code=201)
async def create_debug_task(payload: CreateDebugTaskRequest, request: Request):
    tm = request.app.state.task_manager
    task_dict = tm.create_and_queue_task(
        issue=payload.issue,
        repository_id=payload.repository_id,
        commit_sha=payload.commit_sha,
        stack_trace=payload.stack_trace,
        test_profile=payload.test_profile,
        config=payload.config,
    )
    return task_dict


@router.get("/{task_id}", response_model=DebugTaskResponse)
async def get_debug_task(task_id: str, request: Request):
    tm = request.app.state.task_manager
    task = tm.get_task_info(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("/{task_id}/cancel", response_model=DebugTaskResponse)
async def cancel_debug_task(task_id: str, request: Request):
    tm = request.app.state.task_manager
    try:
        return tm.request_cancel(task_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Task not found")


@router.get("/{task_id}/report")
async def get_debug_report(task_id: str, request: Request):
    tm = request.app.state.task_manager
    task = tm.get_task_info(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": task_id,
        "status": task["status"],
        "commit_sha": task["commit_sha"],
        "result": task["result"],
        "error_code": task["error_code"],
        "error_message": task["error_message"],
    }


@router.get("/{task_id}/usage")
async def get_debug_usage(task_id: str, request: Request):
    session_factory = request.app.state.session_factory
    with get_db(session_factory) as db:
        repo = HarnessRepository(db)
        if repo.get_task(task_id) is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return TokenTracker(repo).summarize(task_id)


@router.get("/{task_id}/evidence")
async def get_debug_evidence(task_id: str, request: Request):
    session_factory = request.app.state.session_factory
    with get_db(session_factory) as db:
        repo = HarnessRepository(db)
        if repo.get_task(task_id) is None:
            raise HTTPException(status_code=404, detail="Task not found")
        rows = repo.list_evidence(task_id)
        return {
            "task_id": task_id,
            "evidence": [
                {
                    "id": e.id,
                    "hypothesis_id": e.hypothesis_id,
                    "evidence_type": e.evidence_type,
                    "file_path": e.file_path,
                    "line_start": e.line_start,
                    "line_end": e.line_end,
                    "content": e.content,
                    "commit_sha": e.commit_sha,
                    "rerank_score": e.rerank_score,
                    "is_verified": e.is_verified,
                }
                for e in rows
            ],
        }


@router.get("/{task_id}/executions")
async def get_tool_executions(task_id: str, request: Request):
    session_factory = request.app.state.session_factory
    with get_db(session_factory) as db:
        repo = HarnessRepository(db)
        if repo.get_task(task_id) is None:
            raise HTTPException(status_code=404, detail="Task not found")
        rows = repo.list_tool_executions(task_id)
        return {
            "task_id": task_id,
            "executions": [
                {
                    "id": x.id,
                    "tool_name": x.tool_name,
                    "command_id": x.command_id,
                    "arguments": x.arguments,
                    "status": x.status,
                    "exit_code": x.exit_code,
                    "duration_ms": x.duration_ms,
                    "output_summary": x.output_summary,
                    "is_truncated": x.is_truncated,
                    "sandbox_container_id": x.sandbox_container_id,
                    "created_at": x.created_at.isoformat() if x.created_at else None,
                }
                for x in rows
            ],
        }

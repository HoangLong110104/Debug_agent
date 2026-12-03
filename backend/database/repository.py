from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import DebugEvent, DebugEvidence, DebugTask, LLMUsage, ToolExecution


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HarnessRepository:
    """Persistence helpers for all Debug Harness tables."""

    def __init__(self, db: Session):
        self.db = db

    # --- Tasks ---
    def create_task(
        self,
        issue: str,
        repository_id: str,
        commit_sha: str | None = None,
        stack_trace: str | None = None,
        test_profile: str | None = None,
        config: dict[str, Any] | None = None,
        status: str = "CREATED",
    ) -> DebugTask:
        task = DebugTask(
            issue=issue,
            repository_id=repository_id,
            commit_sha=commit_sha,
            stack_trace=stack_trace,
            test_profile=test_profile,
            config=config or {},
            status=status,
        )
        self.db.add(task)
        self.db.flush()
        return task

    def get_task(self, task_id: str) -> DebugTask | None:
        return self.db.get(DebugTask, task_id)

    def list_tasks_by_statuses(self, statuses: list[str]) -> list[DebugTask]:
        stmt = select(DebugTask).where(DebugTask.status.in_(statuses)).order_by(DebugTask.created_at.asc())
        return list(self.db.scalars(stmt).all())

    def list_recent_tasks(self, limit: int = 20) -> list[DebugTask]:
        stmt = select(DebugTask).order_by(DebugTask.created_at.desc()).limit(limit)
        return list(self.db.scalars(stmt).all())

    def update_task_status(
        self,
        task_id: str,
        new_status: str,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
        result: dict[str, Any] | None = None,
        started: bool = False,
        finished: bool = False,
    ) -> DebugTask:
        task = self.get_task(task_id)
        if task is None:
            raise ValueError(f"Task not found: {task_id}")
        task.status = new_status
        if error_code is not None:
            task.error_code = error_code
        if error_message is not None:
            task.error_message = error_message
        if result is not None:
            task.result = result
        if started and task.started_at is None:
            task.started_at = _utcnow()
        if finished and task.finished_at is None:
            task.finished_at = _utcnow()
        self.db.flush()
        return task

    # --- Events ---
    def add_event(
        self,
        task_id: str,
        event_type: str,
        step_name: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> DebugEvent:
        event = DebugEvent(
            task_id=task_id,
            event_type=event_type,
            step_name=step_name,
            payload=payload or {},
        )
        self.db.add(event)
        self.db.flush()
        return event

    def list_events(self, task_id: str) -> list[DebugEvent]:
        stmt = select(DebugEvent).where(DebugEvent.task_id == task_id).order_by(DebugEvent.created_at.asc())
        return list(self.db.scalars(stmt).all())

    # --- Evidence ---
    def add_evidence(
        self,
        task_id: str,
        evidence_type: str,
        content: str,
        *,
        hypothesis_id: str | None = None,
        file_path: str | None = None,
        line_start: int | None = None,
        line_end: int | None = None,
        commit_sha: str | None = None,
        rerank_score: float | None = None,
        is_verified: bool = False,
    ) -> DebugEvidence:
        ev = DebugEvidence(
            task_id=task_id,
            hypothesis_id=hypothesis_id,
            evidence_type=evidence_type,
            file_path=file_path,
            line_start=line_start,
            line_end=line_end,
            content=content,
            commit_sha=commit_sha,
            rerank_score=rerank_score,
            is_verified=is_verified,
        )
        self.db.add(ev)
        self.db.flush()
        return ev

    def list_evidence(self, task_id: str) -> list[DebugEvidence]:
        stmt = select(DebugEvidence).where(DebugEvidence.task_id == task_id).order_by(DebugEvidence.created_at.asc())
        return list(self.db.scalars(stmt).all())

    # --- Tool Executions ---
    def add_tool_execution(
        self,
        task_id: str,
        tool_name: str,
        status: str,
        *,
        command_id: str | None = None,
        arguments: dict[str, Any] | None = None,
        exit_code: int | None = None,
        duration_ms: int | None = None,
        output_summary: str | None = None,
        is_truncated: bool = False,
        sandbox_container_id: str | None = None,
    ) -> ToolExecution:
        rec = ToolExecution(
            task_id=task_id,
            tool_name=tool_name,
            command_id=command_id,
            arguments=arguments or {},
            status=status,
            exit_code=exit_code,
            duration_ms=duration_ms,
            output_summary=output_summary,
            is_truncated=is_truncated,
            sandbox_container_id=sandbox_container_id,
        )
        self.db.add(rec)
        self.db.flush()
        return rec

    def list_tool_executions(self, task_id: str) -> list[ToolExecution]:
        stmt = select(ToolExecution).where(ToolExecution.task_id == task_id).order_by(ToolExecution.created_at.asc())
        return list(self.db.scalars(stmt).all())

    # --- LLM Usage ---
    def add_llm_usage(
        self,
        task_id: str,
        step_name: str,
        model_name: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        duration_ms: int = 0,
        repair_attempts: int = 0,
    ) -> LLMUsage:
        rec = LLMUsage(
            task_id=task_id,
            step_name=step_name,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens or (prompt_tokens + completion_tokens),
            duration_ms=duration_ms,
            repair_attempts=repair_attempts,
        )
        self.db.add(rec)
        self.db.flush()
        return rec

    def list_llm_usage(self, task_id: str) -> list[LLMUsage]:
        stmt = select(LLMUsage).where(LLMUsage.task_id == task_id).order_by(LLMUsage.created_at.asc())
        return list(self.db.scalars(stmt).all())

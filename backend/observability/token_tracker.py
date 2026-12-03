from typing import Any

from database.repository import HarnessRepository


class TokenTracker:
    """Records per-step LLM token usage & latency and aggregates task usage."""

    def __init__(self, repo: HarnessRepository):
        self.repo = repo

    def record(
        self,
        task_id: str,
        step_name: str,
        model_name: str,
        *,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        duration_ms: int = 0,
        repair_attempts: int = 0,
    ) -> None:
        self.repo.add_llm_usage(
            task_id=task_id,
            step_name=step_name,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            duration_ms=duration_ms,
            repair_attempts=repair_attempts,
        )

    def summarize(self, task_id: str) -> dict[str, Any]:
        rows = self.repo.list_llm_usage(task_id)
        total_prompt = sum(r.prompt_tokens for r in rows)
        total_completion = sum(r.completion_tokens for r in rows)
        total_tokens = sum(r.total_tokens for r in rows)
        total_duration_ms = sum(r.duration_ms for r in rows)
        total_repairs = sum(r.repair_attempts for r in rows)
        steps = [
            {
                "step_name": r.step_name,
                "model_name": r.model_name,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "total_tokens": r.total_tokens,
                "duration_ms": r.duration_ms,
                "repair_attempts": r.repair_attempts,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
        return {
            "task_id": task_id,
            "total_prompt_tokens": total_prompt,
            "total_completion_tokens": total_completion,
            "total_tokens": total_tokens,
            "total_duration_ms": total_duration_ms,
            "total_repair_attempts": total_repairs,
            "steps": steps,
        }

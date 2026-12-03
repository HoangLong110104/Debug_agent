from pydantic import BaseModel, Field


class HarnessConfig(BaseModel):
    """Default execution budgets and limits for a Debug Task."""

    max_agent_loops: int = Field(default=8, ge=1, le=50)
    max_retrieval_rounds: int = Field(default=3, ge=1, le=20)
    max_tool_calls: int = Field(default=12, ge=1, le=100)
    max_sandbox_runs: int = Field(default=3, ge=0, le=20)
    max_schema_repairs: int = Field(default=2, ge=0, le=10)
    max_task_duration_seconds: int = Field(default=600, ge=10, le=3600)
    max_output_chars: int = Field(default=4000, ge=200, le=50000)
    max_context_tokens: int = Field(default=6000, ge=500, le=128000)
    recent_steps_verbatim: int = Field(default=2, ge=1, le=10)
    zombie_recovery_mode: str = Field(default="fail")  # "fail" or "requeue"

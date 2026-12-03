from typing import Any
from pydantic import BaseModel, Field

from harness.config import HarnessConfig


class CreateDebugTaskRequest(BaseModel):
    issue: str = Field(..., min_length=1, max_length=20000)
    repository_id: str = Field(..., min_length=1, max_length=500)
    commit_sha: str | None = Field(default=None, max_length=64)
    stack_trace: str | None = Field(default=None, max_length=20000)
    test_profile: str | None = Field(default="python_pytest", max_length=64)
    config: HarnessConfig | None = None


class DebugTaskResponse(BaseModel):
    id: str
    issue: str
    status: str
    repository_id: str
    commit_sha: str | None = None
    test_profile: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None

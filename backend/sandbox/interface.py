from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class SandboxResult:
    command_id: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    container_id: str | None = None
    timed_out: bool = False


class SandboxInterface(ABC):
    """Abstract interface for isolated diagnostic command execution."""

    @abstractmethod
    async def run_command(
        self,
        *,
        task_id: str,
        workspace_path: str,
        command_id: str,
        args: list[str] | None = None,
        timeout_seconds: int = 60,
    ) -> SandboxResult:
        ...

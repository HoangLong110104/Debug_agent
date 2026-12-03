import time
from dataclasses import dataclass, field

from .config import HarnessConfig


class BudgetExceededError(RuntimeError):
    """Raised when a task exceeds its configured execution budget."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class BudgetTracker:
    config: HarnessConfig
    start_time: float = field(default_factory=time.monotonic)
    agent_loops: int = 0
    retrieval_rounds: int = 0
    tool_calls: int = 0
    sandbox_runs: int = 0

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.start_time

    def check_timeout(self) -> None:
        if self.elapsed_seconds() > self.config.max_task_duration_seconds:
            raise BudgetExceededError(
                "TIMED_OUT",
                f"Task exceeded max duration of {self.config.max_task_duration_seconds}s",
            )

    def consume_loop(self) -> None:
        self.check_timeout()
        if self.agent_loops >= self.config.max_agent_loops:
            raise BudgetExceededError(
                "BUDGET_LOOPS_EXCEEDED",
                f"Exceeded max agent loops ({self.config.max_agent_loops})",
            )
        self.agent_loops += 1

    def can_retrieve(self) -> bool:
        return self.retrieval_rounds < self.config.max_retrieval_rounds

    def consume_retrieval(self) -> None:
        self.check_timeout()
        if not self.can_retrieve():
            raise BudgetExceededError(
                "BUDGET_RETRIEVAL_EXCEEDED",
                f"Exceeded max retrieval rounds ({self.config.max_retrieval_rounds})",
            )
        self.retrieval_rounds += 1

    def can_call_tool(self) -> bool:
        return self.tool_calls < self.config.max_tool_calls

    def consume_tool_call(self) -> None:
        self.check_timeout()
        if not self.can_call_tool():
            raise BudgetExceededError(
                "BUDGET_TOOL_CALLS_EXCEEDED",
                f"Exceeded max tool calls ({self.config.max_tool_calls})",
            )
        self.tool_calls += 1

    def can_run_sandbox(self) -> bool:
        return self.sandbox_runs < self.config.max_sandbox_runs

    def consume_sandbox_run(self) -> None:
        self.check_timeout()
        if not self.can_run_sandbox():
            raise BudgetExceededError(
                "BUDGET_SANDBOX_EXCEEDED",
                f"Exceeded max sandbox runs ({self.config.max_sandbox_runs})",
            )
        self.sandbox_runs += 1

    def snapshot(self) -> dict[str, int | float]:
        return {
            "agent_loops": self.agent_loops,
            "retrieval_rounds": self.retrieval_rounds,
            "tool_calls": self.tool_calls,
            "sandbox_runs": self.sandbox_runs,
            "elapsed_seconds": round(self.elapsed_seconds(), 2),
        }

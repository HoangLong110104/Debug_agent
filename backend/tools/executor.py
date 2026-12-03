import inspect
import time
from typing import Any

from database.repository import HarnessRepository
from harness.policy import BudgetTracker
from observability.events import EventBus, EventType
from observability.redactor import SecretRedactor

from .registry import ToolRegistry


class ToolExecutor:
    """Executes registered tools under BudgetTracker, SecretRedactor, and DB audit logging."""

    def __init__(
        self,
        registry: ToolRegistry,
        repo: HarnessRepository,
        budget: BudgetTracker,
        event_bus: EventBus | None = None,
    ):
        self.registry = registry
        self.repo = repo
        self.budget = budget
        self.event_bus = event_bus

    async def execute(
        self,
        *,
        task_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        command_id: str | None = None,
    ) -> dict[str, Any]:
        tool = self.registry.get(tool_name)
        self.budget.consume_tool_call()
        if tool_name == "run_test":
            self.budget.consume_sandbox_run()

        safe_args = SecretRedactor.redact_data(arguments)
        t0 = time.monotonic()
        try:
            res = tool.handler(**arguments)
            if inspect.isawaitable(res):
                res = await res
            duration_ms = int((time.monotonic() - t0) * 1000)
            exit_code = res.get("exit_code") if isinstance(res, dict) else 0
            output_summary = (
                res.get("output_summary")
                if isinstance(res, dict) and "output_summary" in res
                else SecretRedactor.redact(str(res)[:1000])
            )
            is_truncated = bool(res.get("is_truncated", False)) if isinstance(res, dict) else False
            container_id = res.get("container_id") if isinstance(res, dict) else None

            self.repo.add_tool_execution(
                task_id=task_id,
                tool_name=tool_name,
                command_id=command_id,
                arguments=safe_args,
                status="SUCCESS",
                exit_code=exit_code,
                duration_ms=duration_ms,
                output_summary=output_summary,
                is_truncated=is_truncated,
                sandbox_container_id=container_id,
            )

            ev_type = EventType.TEST_EXECUTED.value if tool_name == "run_test" else EventType.TOOL_CALLED.value
            ev_payload = {
                "tool_name": tool_name,
                "command_id": command_id,
                "status": "SUCCESS",
                "exit_code": exit_code,
                "duration_ms": duration_ms,
            }
            self.repo.add_event(task_id=task_id, event_type=ev_type, step_name="TOOL", payload=ev_payload)
            if self.event_bus:
                self.event_bus.publish(task_id, ev_type, "TOOL", ev_payload)

            return res if isinstance(res, dict) else {"result": res}
        except Exception as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            err_msg = SecretRedactor.redact(str(exc))
            self.repo.add_tool_execution(
                task_id=task_id,
                tool_name=tool_name,
                command_id=command_id,
                arguments=safe_args,
                status="ERROR",
                exit_code=1,
                duration_ms=duration_ms,
                output_summary=err_msg,
            )
            raise

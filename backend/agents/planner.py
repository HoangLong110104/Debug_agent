from typing import Protocol

from .llm_client import LLMCallMetrics, StructuredLLMClient
from .schemas import DebugPlan


class PlannerProtocol(Protocol):
    def create_plan(self, issue: str, stack_trace: str | None = None) -> tuple[DebugPlan, LLMCallMetrics]:
        ...


class PlannerAdapter:
    """Adapter for structured debug planning using Qwen2.5 + JSON Schema."""

    def __init__(self, llm_client: StructuredLLMClient, max_repairs: int = 2):
        self.llm_client = llm_client
        self.max_repairs = max_repairs

    def create_plan(self, issue: str, stack_trace: str | None = None) -> tuple[DebugPlan, LLMCallMetrics]:
        trace_block = f"\nStack Trace:\n{stack_trace[:2000]}" if stack_trace else ""
        prompt = (
            "You are a senior debugging planner.\n"
            "Analyze the issue and produce a structured investigation plan.\n"
            f"Issue:\n{issue}\n"
            f"{trace_block}\n\n"
            "Return JSON with fields: goal, suspected_areas, retrieval_queries, diagnostic_actions."
        )
        return self.llm_client.generate_structured(
            prompt,
            DebugPlan,
            max_repairs=self.max_repairs,
        )

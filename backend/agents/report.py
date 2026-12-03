from typing import Any

from .llm_client import LLMCallMetrics, StructuredLLMClient
from .schemas import FinalDebugReport


class ReportAdapter:
    """Synthesizes the final structured debug report."""

    def __init__(self, llm_client: StructuredLLMClient, max_repairs: int = 2):
        self.llm_client = llm_client
        self.max_repairs = max_repairs

    def build_report(
        self,
        *,
        issue: str,
        hypotheses: list[dict[str, Any]],
        verification_status: str,
        test_summary: str,
    ) -> tuple[FinalDebugReport, LLMCallMetrics]:
        prompt = (
            "You are a debugging report writer.\n"
            f"Issue: {issue}\n"
            f"Enforced Verification Status (do not overclaim): {verification_status}\n"
            f"Hypotheses: {hypotheses[:5]}\n"
            f"Test Summary: {test_summary[:2000]}\n\n"
            "Return a concise structured FinalDebugReport JSON."
        )
        report, metrics = self.llm_client.generate_structured(
            prompt,
            FinalDebugReport,
            max_repairs=self.max_repairs,
        )
        # Policy guard: never allow LLM to upgrade verification_status beyond verified/policy result
        if verification_status != "verified" and report.verification_status == "verified":
            report.verification_status = verification_status  # type: ignore[assignment]
        return report, metrics

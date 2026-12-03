from typing import Any

from .llm_client import LLMCallMetrics, StructuredLLMClient
from .schemas import HypothesisBatch, VerificationAssessment


class ReasoningAdapter:
    """Generates structured hypotheses and evaluates diagnostic test results."""

    def __init__(self, llm_client: StructuredLLMClient, max_repairs: int = 2):
        self.llm_client = llm_client
        self.max_repairs = max_repairs

    def generate_hypotheses(
        self,
        *,
        issue: str,
        context_summary: str,
        evidences: list[dict[str, Any]],
    ) -> tuple[HypothesisBatch, LLMCallMetrics]:
        ev_lines = []
        for ev in evidences[:12]:
            ev_lines.append(
                f"- id={ev['id']} file={ev.get('file_path')} lines={ev.get('line_start')}-{ev.get('line_end')} "
                f"score={ev.get('rerank_score')}\n{str(ev.get('content', ''))[:600]}"
            )
        ev_text = "\n---\n".join(ev_lines) if ev_lines else "No code evidence retrieved yet."

        prompt = (
            "You are a root-cause debugging analyst.\n"
            "Only cite file paths, line ranges, and evidence_ids that actually appear in the retrieved evidence below.\n\n"
            f"Issue:\n{issue}\n\n"
            f"Context:\n{context_summary}\n\n"
            f"Retrieved Evidence:\n{ev_text}\n\n"
            "Produce structured hypotheses with evidence_ids, citations, missing_info, and diagnostic_action."
        )
        return self.llm_client.generate_structured(
            prompt,
            HypothesisBatch,
            max_repairs=self.max_repairs,
        )

    def assess_verification(
        self,
        *,
        issue: str,
        hypothesis_id: str,
        hypothesis_root_cause: str,
        test_output: str,
        exit_code: int,
    ) -> tuple[VerificationAssessment, LLMCallMetrics]:
        prompt = (
            "You are a verification analyst.\n"
            "Compare the hypothesis against the actual sandbox test execution output.\n"
            "Do NOT mark verdict='verified' unless the test output directly confirms or reproduces the root cause.\n\n"
            f"Issue: {issue}\n"
            f"Hypothesis ({hypothesis_id}): {hypothesis_root_cause}\n"
            f"Sandbox Exit Code: {exit_code}\n"
            f"Sandbox Output:\n{test_output[:3500]}\n\n"
            "Return JSON with hypothesis_id, verdict (verified|likely|unverified|refuted), "
            "needs_more_retrieval, additional_queries, reason."
        )
        return self.llm_client.generate_structured(
            prompt,
            VerificationAssessment,
            max_repairs=self.max_repairs,
        )

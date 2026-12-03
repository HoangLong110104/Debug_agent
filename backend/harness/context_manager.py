from dataclasses import dataclass, field
from typing import Any


@dataclass
class StepRecord:
    step_index: int
    step_name: str
    content: str
    evidence_ids: list[str] = field(default_factory=list)
    compacted_summary: str | None = None


def estimate_tokens(text: str) -> int:
    """Rough token estimator (~4 chars per token for English/code)."""
    if not text:
        return 0
    return max(1, len(text) // 4)


class ContextManager:
    """Rolling Context Compaction for local Qwen2.5 models.

    Keeps the most recent `recent_steps_verbatim` steps in full, while older
    steps are compacted into concise state summaries preserving evidence IDs.
    """

    def __init__(self, max_context_tokens: int = 6000, recent_steps_verbatim: int = 2):
        self.max_context_tokens = max_context_tokens
        self.recent_steps_verbatim = recent_steps_verbatim
        self.steps: list[StepRecord] = []

    def add_step(
        self,
        step_name: str,
        content: str,
        evidence_ids: list[str] | None = None,
        summary_hint: str | None = None,
    ) -> dict[str, Any] | None:
        idx = len(self.steps) + 1
        record = StepRecord(
            step_index=idx,
            step_name=step_name,
            content=content,
            evidence_ids=list(evidence_ids or []),
            compacted_summary=summary_hint,
        )
        self.steps.append(record)
        return self.compact_if_needed()

    def _summarize_record(self, rec: StepRecord) -> str:
        if rec.compacted_summary:
            base = rec.compacted_summary
        else:
            first_line = rec.content.strip().splitlines()[0] if rec.content.strip() else ""
            base = first_line[:180]
        ev_part = f" [evidence: {', '.join(rec.evidence_ids)}]" if rec.evidence_ids else ""
        return f"Step {rec.step_index} ({rec.step_name}): {base}{ev_part}"

    def compact_if_needed(self) -> dict[str, Any] | None:
        """Compact steps older than `recent_steps_verbatim`."""
        if len(self.steps) <= self.recent_steps_verbatim:
            return None

        cutoff = len(self.steps) - self.recent_steps_verbatim
        newly_compacted = 0
        for rec in self.steps[:cutoff]:
            if rec.compacted_summary is None or len(rec.content) > len(rec.compacted_summary):
                rec.compacted_summary = self._summarize_record(rec)
                newly_compacted += 1

        if newly_compacted == 0:
            return None

        return {
            "compacted_steps": cutoff,
            "verbatim_steps": self.recent_steps_verbatim,
            "estimated_tokens": self.estimated_tokens(),
        }

    def render_context(self) -> str:
        if not self.steps:
            return ""
        cutoff = max(0, len(self.steps) - self.recent_steps_verbatim)
        parts: list[str] = []
        if cutoff > 0:
            parts.append("### Compacted History")
            for rec in self.steps[:cutoff]:
                parts.append(f"- {rec.compacted_summary or self._summarize_record(rec)}")
        parts.append("### Recent Steps")
        for rec in self.steps[cutoff:]:
            ev_part = f" (evidence_ids={rec.evidence_ids})" if rec.evidence_ids else ""
            parts.append(f"[Step {rec.step_index} - {rec.step_name}]{ev_part}\n{rec.content}")

        rendered = "\n".join(parts)
        # Hard cap if still exceeding token budget
        max_chars = self.max_context_tokens * 4
        if len(rendered) > max_chars:
            rendered = rendered[-max_chars:]
        return rendered

    def estimated_tokens(self) -> int:
        return estimate_tokens(self.render_context())

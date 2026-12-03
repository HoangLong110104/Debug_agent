import os
from dataclasses import dataclass

from agents.schemas import CodeCitation, HypothesisItem
from tools.file_inspection import PathTraversalError, resolve_safe_path


@dataclass
class CitationCheckResult:
    valid_citations: list[CodeCitation]
    rejected_citations: list[dict]


class StaticCitationVerifier:
    """Deterministic check ensuring LLM code citations exist at the workspace revision."""

    @staticmethod
    def verify_citations(
        workspace_root: str,
        citations: list[CodeCitation],
    ) -> CitationCheckResult:
        valid: list[CodeCitation] = []
        rejected: list[dict] = []

        if not workspace_root or not os.path.isdir(workspace_root):
            for c in citations:
                rejected.append({"citation": c.model_dump(), "reason": "workspace_unavailable"})
            return CitationCheckResult(valid_citations=valid, rejected_citations=rejected)

        for c in citations:
            try:
                safe_path = resolve_safe_path(workspace_root, c.file_path)
            except PathTraversalError:
                rejected.append({"citation": c.model_dump(), "reason": "path_traversal"})
                continue

            if not os.path.isfile(safe_path):
                rejected.append({"citation": c.model_dump(), "reason": "file_not_found"})
                continue

            try:
                with open(safe_path, "r", encoding="utf-8", errors="ignore") as f:
                    total_lines = sum(1 for _ in f)
            except OSError:
                rejected.append({"citation": c.model_dump(), "reason": "read_error"})
                continue

            if c.line_start < 1 or c.line_end < c.line_start or c.line_end > max(1, total_lines):
                rejected.append(
                    {
                        "citation": c.model_dump(),
                        "reason": f"line_range_out_of_bounds (1..{total_lines})",
                    }
                )
                continue

            valid.append(c)

        return CitationCheckResult(valid_citations=valid, rejected_citations=rejected)


class VerificationCoordinator:
    """Determines honest verification status (verified / likely / unverified)."""

    @staticmethod
    def resolve_status(
        *,
        hypotheses: list[HypothesisItem],
        valid_citation_count: int,
        sandbox_ran: bool,
        sandbox_confirmed: bool,
    ) -> str:
        if not hypotheses or valid_citation_count == 0:
            return "unverified"
        if sandbox_ran and sandbox_confirmed:
            return "verified"
        if valid_citation_count > 0:
            return "likely"
        return "unverified"

from typing import Literal
from pydantic import BaseModel, Field


class DebugPlan(BaseModel):
    goal: str = Field(..., min_length=1)
    suspected_areas: list[str] = Field(default_factory=list)
    retrieval_queries: list[str] = Field(default_factory=list)
    diagnostic_actions: list[str] = Field(default_factory=list)


class CodeCitation(BaseModel):
    file_path: str
    line_start: int = Field(..., ge=1)
    line_end: int = Field(..., ge=1)


class HypothesisItem(BaseModel):
    hypothesis_id: str = Field(..., min_length=1)
    root_cause: str = Field(..., min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    citations: list[CodeCitation] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    diagnostic_action: str = Field(default="run_selected_tests")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class HypothesisBatch(BaseModel):
    hypotheses: list[HypothesisItem] = Field(default_factory=list)
    needs_more_evidence: bool = False
    follow_up_queries: list[str] = Field(default_factory=list)


class VerificationAssessment(BaseModel):
    hypothesis_id: str
    verdict: Literal["verified", "likely", "unverified", "refuted"]
    needs_more_retrieval: bool = False
    additional_queries: list[str] = Field(default_factory=list)
    reason: str


class FinalDebugReport(BaseModel):
    summary: str
    root_cause: str
    verification_status: Literal["verified", "likely", "unverified"]
    recommended_fixes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

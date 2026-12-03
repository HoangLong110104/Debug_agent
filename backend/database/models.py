import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

JSONType = JSONB().with_variant(JSON(), "sqlite")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class DebugTask(Base):
    __tablename__ = "debug_tasks"

    id = Column(String(36), primary_key=True, default=_uuid_str)
    issue = Column(Text, nullable=False)
    status = Column(String(40), nullable=False, index=True, default="CREATED")
    repository_id = Column(String(255), nullable=False, index=True)
    commit_sha = Column(String(64), nullable=True)
    stack_trace = Column(Text, nullable=True)
    test_profile = Column(String(64), nullable=True)
    config = Column(JSONType, nullable=False, default=dict)
    result = Column(JSONType, nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)

    events = relationship("DebugEvent", back_populates="task", cascade="all, delete-orphan")
    evidences = relationship("DebugEvidence", back_populates="task", cascade="all, delete-orphan")
    tool_executions = relationship("ToolExecution", back_populates="task", cascade="all, delete-orphan")
    llm_usages = relationship("LLMUsage", back_populates="task", cascade="all, delete-orphan")


class DebugEvent(Base):
    __tablename__ = "debug_events"

    id = Column(String(36), primary_key=True, default=_uuid_str)
    task_id = Column(String(36), ForeignKey("debug_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    step_name = Column(String(64), nullable=True)
    payload = Column(JSONType, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    task = relationship("DebugTask", back_populates="events")


class DebugEvidence(Base):
    __tablename__ = "debug_evidence"

    id = Column(String(36), primary_key=True, default=_uuid_str)
    task_id = Column(String(36), ForeignKey("debug_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    hypothesis_id = Column(String(64), nullable=True, index=True)
    evidence_type = Column(String(32), nullable=False)  # CODE_SNIPPET, STACK_TRACE, TEST_OUTPUT, LINT_RESULT
    file_path = Column(Text, nullable=True)
    line_start = Column(Integer, nullable=True)
    line_end = Column(Integer, nullable=True)
    content = Column(Text, nullable=False)
    commit_sha = Column(String(64), nullable=True)
    rerank_score = Column(Float, nullable=True)
    is_verified = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    task = relationship("DebugTask", back_populates="evidences")


class ToolExecution(Base):
    __tablename__ = "tool_executions"

    id = Column(String(36), primary_key=True, default=_uuid_str)
    task_id = Column(String(36), ForeignKey("debug_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    tool_name = Column(String(64), nullable=False)
    command_id = Column(String(64), nullable=True)
    arguments = Column(JSONType, nullable=False, default=dict)
    status = Column(String(32), nullable=False)
    exit_code = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    output_summary = Column(Text, nullable=True)
    is_truncated = Column(Boolean, nullable=False, default=False)
    sandbox_container_id = Column(String(128), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    task = relationship("DebugTask", back_populates="tool_executions")


class LLMUsage(Base):
    __tablename__ = "llm_usage"

    id = Column(String(36), primary_key=True, default=_uuid_str)
    task_id = Column(String(36), ForeignKey("debug_tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    step_name = Column(String(64), nullable=False)
    model_name = Column(String(128), nullable=False)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    duration_ms = Column(Integer, nullable=False, default=0)
    repair_attempts = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    task = relationship("DebugTask", back_populates="llm_usages")

import asyncio
import os
from typing import Any

from agents.llm_client import SchemaValidationExhaustedError, StructuredLLMClient
from agents.planner import PlannerAdapter
from agents.reasoning import ReasoningAdapter
from agents.report import ReportAdapter
from agents.schemas import HypothesisItem
from database.repository import HarnessRepository
from database.session import get_db
from observability.events import EventBus, EventType
from observability.token_tracker import TokenTracker
from rag.retrieval import RetrievalAdapter, get_repo_commit_sha
from sandbox.docker_runner import DockerRunner
from sandbox.interface import SandboxInterface
from tools.code_search import search_code
from tools.executor import ToolExecutor
from tools.file_inspection import inspect_file
from tools.registry import ToolDefinition, ToolRegistry
from tools.test_runner import run_diagnostic_command

from .config import HarnessConfig
from .context_manager import ContextManager
from .policy import BudgetExceededError, BudgetTracker
from .state_manager import TERMINAL_STATES, StateManager, TaskState
from .task_manager import TaskManager
from .verification import StaticCitationVerifier, VerificationCoordinator


class AgentHarness:
    """Execution runtime orchestrating lifecycle, budgets, compaction, sandbox, and verification."""

    def __init__(
        self,
        *,
        session_factory,
        task_manager: TaskManager,
        event_bus: EventBus,
        llm_client: StructuredLLMClient | None = None,
        sandbox: SandboxInterface | None = None,
    ):
        self.session_factory = session_factory
        self.task_manager = task_manager
        self.event_bus = event_bus
        self.llm_client = llm_client or StructuredLLMClient()
        self.sandbox = sandbox or DockerRunner()

    def _emit_event(
        self,
        repo: HarnessRepository,
        task_id: str,
        event_type: EventType,
        step_name: str,
        payload: dict[str, Any],
    ) -> None:
        repo.add_event(
            task_id=task_id,
            event_type=event_type.value,
            step_name=step_name,
            payload=payload,
        )
        self.event_bus.publish(task_id, event_type.value, step_name, payload)

    def _check_cancelled(self, task_id: str) -> None:
        if self.task_manager.is_cancelled(task_id):
            raise asyncio.CancelledError(f"Task {task_id} was cancelled")

    def _resolve_workspace(self, repository_id: str) -> str | None:
        if repository_id and os.path.isdir(repository_id):
            return os.path.abspath(repository_id)
        return None

    def _build_tool_registry(self, workspace_path: str | None, task_id: str, cfg: HarnessConfig) -> ToolRegistry:
        registry = ToolRegistry()
        if workspace_path:
            registry.register(
                ToolDefinition(
                    name="inspect_file",
                    description="Read file lines safely within workspace",
                    read_only=True,
                    handler=lambda file_path, line_start=1, line_end=150: inspect_file(
                        workspace_path, file_path, line_start=line_start, line_end=line_end
                    ),
                )
            )
            registry.register(
                ToolDefinition(
                    name="search_code",
                    description="Search code in workspace",
                    read_only=True,
                    handler=lambda query, subdir=".": {
                        "matches": search_code(workspace_path, query, subdir=subdir)
                    },
                )
            )
            registry.register(
                ToolDefinition(
                    name="run_test",
                    description="Run allowlisted diagnostic command in sandbox",
                    read_only=True,
                    handler=lambda command_id="python_pytest", args=None: run_diagnostic_command(
                        self.sandbox,
                        task_id=task_id,
                        workspace_path=workspace_path,
                        command_id=command_id,
                        args=args,
                        max_output_chars=cfg.max_output_chars,
                    ),
                )
            )
        return registry

    async def run(self, task_id: str) -> None:
        with get_db(self.session_factory) as db:
            repo = HarnessRepository(db)
            task = repo.get_task(task_id)
            if task is None:
                return
            if TaskState(task.status) in TERMINAL_STATES:
                return
            cfg = HarnessConfig.model_validate(task.config or {})
            issue = task.issue
            repository_id = task.repository_id
            stack_trace = task.stack_trace
            test_profile = task.test_profile or "python_pytest"
            commit_sha = task.commit_sha

        budget = BudgetTracker(cfg)
        ctx = ContextManager(
            max_context_tokens=cfg.max_context_tokens,
            recent_steps_verbatim=cfg.recent_steps_verbatim,
        )
        planner = PlannerAdapter(self.llm_client, max_repairs=cfg.max_schema_repairs)
        reasoning = ReasoningAdapter(self.llm_client, max_repairs=cfg.max_schema_repairs)
        reporter = ReportAdapter(self.llm_client, max_repairs=cfg.max_schema_repairs)

        workspace_path = self._resolve_workspace(repository_id)
        if not commit_sha and workspace_path:
            commit_sha = get_repo_commit_sha(workspace_path)
        retriever = RetrievalAdapter(workspace_path=workspace_path, commit_sha=commit_sha)
        registry = self._build_tool_registry(workspace_path, task_id, cfg)

        try:
            # 1. INITIALIZING
            self._check_cancelled(task_id)
            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                sm = StateManager(repo, self.event_bus)
                sm.transition(task_id, TaskState.INITIALIZING, reason="Preparing workspace and index")

            # 2. PLANNING
            self._check_cancelled(task_id)
            budget.consume_loop()
            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                sm = StateManager(repo, self.event_bus)
                sm.transition(task_id, TaskState.PLANNING, reason="Generating structured debug plan")

            plan, plan_metrics = planner.create_plan(issue, stack_trace)
            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                TokenTracker(repo).record(
                    task_id,
                    "PLANNING",
                    plan_metrics.model_name,
                    prompt_tokens=plan_metrics.prompt_tokens,
                    completion_tokens=plan_metrics.completion_tokens,
                    duration_ms=plan_metrics.duration_ms,
                    repair_attempts=plan_metrics.repair_attempts,
                )
                self._emit_event(repo, task_id, EventType.PLAN_CREATED, "PLANNING", plan.model_dump())

            compaction = ctx.add_step(
                "PLANNING",
                f"Goal: {plan.goal}\nQueries: {plan.retrieval_queries}",
                summary_hint=f"Planned investigation: {plan.goal[:120]}",
            )
            if compaction:
                with get_db(self.session_factory) as db:
                    self._emit_event(
                        HarnessRepository(db), task_id, EventType.CONTEXT_COMPACTED, "COMPACTION", compaction
                    )

            # 3. RETRIEVING -> ANALYZING -> VALIDATING_HYPOTHESES loop
            evidences_list: list[dict[str, Any]] = []
            queries = list(plan.retrieval_queries) or [issue[:160]]
            valid_hypotheses: list[HypothesisItem] = []
            valid_citations_count = 0

            while True:
                self._check_cancelled(task_id)
                budget.consume_loop()
                budget.consume_retrieval()

                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    StateManager(repo, self.event_bus).transition(
                        task_id, TaskState.RETRIEVING, reason="Retrieving code evidence"
                    )

                newly_retrieved = []
                for q in queries[:3]:
                    newly_retrieved.extend(retriever.retrieve(q, repository_id, top_k=5))

                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    for item in newly_retrieved:
                        ev = repo.add_evidence(
                            task_id=task_id,
                            evidence_type="CODE_SNIPPET",
                            file_path=item.file_path,
                            line_start=item.line_start,
                            line_end=item.line_end,
                            content=item.content,
                            commit_sha=item.commit_sha,
                            rerank_score=item.rerank_score,
                            is_verified=True,
                        )
                        evidences_list.append(
                            {
                                "id": ev.id,
                                "file_path": ev.file_path,
                                "line_start": ev.line_start,
                                "line_end": ev.line_end,
                                "commit_sha": ev.commit_sha,
                                "rerank_score": ev.rerank_score,
                                "content": ev.content,
                            }
                        )
                    self._emit_event(
                        repo,
                        task_id,
                        EventType.RETRIEVAL_COMPLETED,
                        "RETRIEVING",
                        {"count": len(newly_retrieved), "total_evidences": len(evidences_list)},
                    )

                compaction = ctx.add_step(
                    "RETRIEVING",
                    f"Retrieved {len(newly_retrieved)} snippets.",
                    evidence_ids=[e["id"] for e in evidences_list[-5:]],
                )
                if compaction:
                    with get_db(self.session_factory) as db:
                        self._emit_event(
                            HarnessRepository(db), task_id, EventType.CONTEXT_COMPACTED, "COMPACTION", compaction
                        )

                # ANALYZING
                self._check_cancelled(task_id)
                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    StateManager(repo, self.event_bus).transition(
                        task_id, TaskState.ANALYZING, reason="Generating structured hypotheses"
                    )

                batch, reason_metrics = reasoning.generate_hypotheses(
                    issue=issue,
                    context_summary=ctx.render_context(),
                    evidences=evidences_list,
                )
                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    TokenTracker(repo).record(
                        task_id,
                        "ANALYZING",
                        reason_metrics.model_name,
                        prompt_tokens=reason_metrics.prompt_tokens,
                        completion_tokens=reason_metrics.completion_tokens,
                        duration_ms=reason_metrics.duration_ms,
                        repair_attempts=reason_metrics.repair_attempts,
                    )
                    for h in batch.hypotheses:
                        self._emit_event(
                            repo, task_id, EventType.HYPOTHESIS_CREATED, "ANALYZING", h.model_dump()
                        )

                # VALIDATING_HYPOTHESES (Static Citation Verification)
                self._check_cancelled(task_id)
                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    StateManager(repo, self.event_bus).transition(
                        task_id, TaskState.VALIDATING_HYPOTHESES, reason="Verifying code citations"
                    )

                valid_hypotheses = []
                valid_citations_count = 0
                for h in batch.hypotheses:
                    if workspace_path and h.citations:
                        check = StaticCitationVerifier.verify_citations(workspace_path, h.citations)
                        with get_db(self.session_factory) as db:
                            repo = HarnessRepository(db)
                            if check.valid_citations:
                                self._emit_event(
                                    repo,
                                    task_id,
                                    EventType.CITATION_VERIFIED,
                                    "VALIDATING_HYPOTHESES",
                                    {
                                        "hypothesis_id": h.hypothesis_id,
                                        "valid_count": len(check.valid_citations),
                                    },
                                )
                            if check.rejected_citations:
                                self._emit_event(
                                    repo,
                                    task_id,
                                    EventType.CITATION_REJECTED,
                                    "VALIDATING_HYPOTHESES",
                                    {
                                        "hypothesis_id": h.hypothesis_id,
                                        "rejected": check.rejected_citations,
                                    },
                                )
                        h.citations = check.valid_citations
                        valid_citations_count += len(check.valid_citations)
                    elif h.evidence_ids:
                        valid_citations_count += len(h.evidence_ids)
                    valid_hypotheses.append(h)

                if (batch.needs_more_evidence or valid_citations_count == 0) and budget.can_retrieve() and batch.follow_up_queries:
                    queries = batch.follow_up_queries
                    continue
                break

            # 4. SANDBOX & VERIFICATION
            sandbox_ran = False
            sandbox_confirmed = False
            test_summary = "No sandbox test executed."

            if workspace_path and "run_test" in registry.list_names() and budget.can_run_sandbox():
                self._check_cancelled(task_id)
                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    StateManager(repo, self.event_bus).transition(
                        task_id, TaskState.PREPARING_SANDBOX, reason="Preparing isolated sandbox"
                    )
                    StateManager(repo, self.event_bus).transition(
                        task_id, TaskState.RUNNING_DIAGNOSTICS, reason=f"Running {test_profile}"
                    )

                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    executor = ToolExecutor(registry, repo, budget, self.event_bus)
                    test_res = await executor.execute(
                        task_id=task_id,
                        tool_name="run_test",
                        command_id=test_profile,
                        arguments={"command_id": test_profile},
                    )
                sandbox_ran = True
                test_summary = str(test_res.get("output_summary") or "")
                exit_code = int(test_res.get("exit_code") or 0)

                with get_db(self.session_factory) as db:
                    repo = HarnessRepository(db)
                    StateManager(repo, self.event_bus).transition(
                        task_id, TaskState.VERIFYING, reason="Comparing test output with hypotheses"
                    )

                if valid_hypotheses:
                    top_h = valid_hypotheses[0]
                    assess, assess_metrics = reasoning.assess_verification(
                        issue=issue,
                        hypothesis_id=top_h.hypothesis_id,
                        hypothesis_root_cause=top_h.root_cause,
                        test_output=test_summary,
                        exit_code=exit_code,
                    )
                    with get_db(self.session_factory) as db:
                        TokenTracker(HarnessRepository(db)).record(
                            task_id,
                            "VERIFYING",
                            assess_metrics.model_name,
                            prompt_tokens=assess_metrics.prompt_tokens,
                            completion_tokens=assess_metrics.completion_tokens,
                            duration_ms=assess_metrics.duration_ms,
                            repair_attempts=assess_metrics.repair_attempts,
                        )
                    sandbox_confirmed = assess.verdict == "verified"
            else:
                with get_db(self.session_factory) as db:
                    StateManager(HarnessRepository(db), self.event_bus).transition(
                        task_id, TaskState.VERIFYING, reason="Finalizing verification without sandbox"
                    )

            verification_status = VerificationCoordinator.resolve_status(
                hypotheses=valid_hypotheses,
                valid_citation_count=valid_citations_count,
                sandbox_ran=sandbox_ran,
                sandbox_confirmed=sandbox_confirmed,
            )

            report, report_metrics = reporter.build_report(
                issue=issue,
                hypotheses=[h.model_dump() for h in valid_hypotheses],
                verification_status=verification_status,
                test_summary=test_summary,
            )

            final_result = {
                "report": report.model_dump(),
                "hypotheses": [h.model_dump() for h in valid_hypotheses],
                "verification_status": verification_status,
                "budget_used": budget.snapshot(),
                "commit_sha": commit_sha,
            }
            target_terminal = (
                TaskState.COMPLETED if verification_status in {"verified", "likely"} else TaskState.NEEDS_REVIEW
            )

            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                TokenTracker(repo).record(
                    task_id,
                    "REPORT",
                    report_metrics.model_name,
                    prompt_tokens=report_metrics.prompt_tokens,
                    completion_tokens=report_metrics.completion_tokens,
                    duration_ms=report_metrics.duration_ms,
                    repair_attempts=report_metrics.repair_attempts,
                )
                StateManager(repo, self.event_bus).transition(
                    task_id,
                    target_terminal,
                    reason=f"Finished with status {verification_status}",
                    result=final_result,
                )
                self._emit_event(
                    repo,
                    task_id,
                    EventType.TASK_COMPLETED,
                    target_terminal.value,
                    {"verification_status": verification_status},
                )

        except asyncio.CancelledError:
            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                task = repo.get_task(task_id)
                if task and TaskState(task.status) not in TERMINAL_STATES:
                    StateManager(repo, self.event_bus).transition(
                        task_id,
                        TaskState.CANCELLED,
                        reason="Execution cancelled",
                        error_code="USER_CANCELLED",
                    )
        except BudgetExceededError as exc:
            target = TaskState.TIMED_OUT if exc.code == "TIMED_OUT" else TaskState.NEEDS_REVIEW
            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                task = repo.get_task(task_id)
                if task and TaskState(task.status) not in TERMINAL_STATES:
                    StateManager(repo, self.event_bus).transition(
                        task_id,
                        target,
                        reason=str(exc),
                        error_code=exc.code,
                        error_message=str(exc),
                    )
        except SchemaValidationExhaustedError as exc:
            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                task = repo.get_task(task_id)
                if task and TaskState(task.status) not in TERMINAL_STATES:
                    StateManager(repo, self.event_bus).transition(
                        task_id,
                        TaskState.FAILED,
                        reason="LLM schema validation failed",
                        error_code="SCHEMA_VALIDATION_FAILED",
                        error_message=str(exc),
                    )
                    self._emit_event(
                        repo, task_id, EventType.TASK_FAILED, "FAILED", {"error": str(exc)}
                    )
        except Exception as exc:
            with get_db(self.session_factory) as db:
                repo = HarnessRepository(db)
                task = repo.get_task(task_id)
                if task and TaskState(task.status) not in TERMINAL_STATES:
                    StateManager(repo, self.event_bus).transition(
                        task_id,
                        TaskState.FAILED,
                        reason="Unhandled harness error",
                        error_code="INTERNAL_ERROR",
                        error_message=str(exc),
                    )
                    self._emit_event(
                        repo, task_id, EventType.TASK_FAILED, "FAILED", {"error": str(exc)}
                    )

import json
import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from agents.llm_client import StructuredLLMClient
from api.main import create_app
from database.repository import HarnessRepository
from database.session import create_db_engine, get_db, init_harness_db
from harness.config import HarnessConfig
from harness.context_manager import ContextManager
from harness.policy import BudgetExceededError, BudgetTracker
from harness.runtime import AgentHarness
from harness.state_manager import InvalidStateTransitionError, StateManager, TaskState
from harness.task_manager import TaskManager
from harness.worker import recover_zombie_tasks
from observability.events import EventBus
from sandbox.interface import SandboxInterface, SandboxResult


def _make_memory_session_factory():
    eng = create_db_engine("sqlite:///:memory:")
    init_harness_db(eng)
    return eng, sessionmaker(bind=eng, autocommit=False, autoflush=False, expire_on_commit=False)


def test_state_machine_and_terminal_lock():
    _, sf = _make_memory_session_factory()
    bus = EventBus()
    with get_db(sf) as db:
        repo = HarnessRepository(db)
        sm = StateManager(repo, bus)
        task = repo.create_task(issue="bug", repository_id=".")
        sm.transition(task.id, TaskState.QUEUED)
        sm.transition(task.id, TaskState.INITIALIZING)
        sm.transition(task.id, TaskState.CANCELLED)

        with pytest.raises(InvalidStateTransitionError):
            sm.transition(task.id, TaskState.PLANNING)


def test_budget_tracker_limits():
    cfg = HarnessConfig(max_agent_loops=2, max_retrieval_rounds=1, max_tool_calls=1, max_sandbox_runs=1)
    bt = BudgetTracker(cfg)
    bt.consume_loop()
    bt.consume_loop()
    with pytest.raises(BudgetExceededError):
        bt.consume_loop()

    bt.consume_retrieval()
    with pytest.raises(BudgetExceededError):
        bt.consume_retrieval()


def test_context_manager_rolling_compaction():
    ctx = ContextManager(max_context_tokens=2000, recent_steps_verbatim=2)
    ctx.add_step("PLANNING", "Long planning output " * 20, evidence_ids=["ev-1"])
    ctx.add_step("RETRIEVING", "Snippet A " * 20, evidence_ids=["ev-2"])
    compaction = ctx.add_step("ANALYZING", "Hypothesis H1", evidence_ids=["ev-3"])
    assert compaction is not None
    assert compaction["compacted_steps"] == 1
    rendered = ctx.render_context()
    assert "### Compacted History" in rendered
    assert "ev-1" in rendered
    assert "Hypothesis H1" in rendered


def test_startup_recovery_fails_zombie_tasks():
    _, sf = _make_memory_session_factory()
    bus = EventBus()
    with get_db(sf) as db:
        repo = HarnessRepository(db)
        t = repo.create_task(issue="stuck", repository_id=".", status=TaskState.ANALYZING.value)
        tid = t.id

    recovered = recover_zombie_tasks(sf, bus, mode="fail")
    assert tid in recovered

    with get_db(sf) as db:
        task = HarnessRepository(db).get_task(tid)
        assert task.status == TaskState.FAILED.value
        assert task.error_code == "WORKER_RESTARTED"


class FakeSandbox(SandboxInterface):
    async def run_command(self, *, task_id, workspace_path, command_id, args=None, timeout_seconds=60):
        return SandboxResult(
            command_id=command_id,
            exit_code=1,
            stdout="1 failed in 0.12s\nFAILURES: test_login_empty_password",
            stderr="",
            duration_ms=120,
            container_id="fake-container-1",
        )


def _make_fake_llm():
    def transport(prompt, payload):
        title = payload.get("format", {}).get("title", "")
        if title == "DebugPlan":
            return {
                "response": json.dumps(
                    {
                        "goal": "Investigate login bug",
                        "suspected_areas": ["auth.py"],
                        "retrieval_queries": ["login"],
                        "diagnostic_actions": ["run_selected_tests"],
                    }
                )
            }
        if title == "HypothesisBatch":
            return {
                "response": json.dumps(
                    {
                        "hypotheses": [
                            {
                                "hypothesis_id": "H1",
                                "root_cause": "login() does not reject empty password",
                                "evidence_ids": [],
                                "citations": [{"file_path": "auth.py", "line_start": 1, "line_end": 2}],
                                "missing_info": [],
                                "diagnostic_action": "run_selected_tests",
                                "confidence": 0.9,
                            }
                        ],
                        "needs_more_evidence": False,
                        "follow_up_queries": [],
                    }
                )
            }
        if title == "VerificationAssessment":
            return {
                "response": json.dumps(
                    {
                        "hypothesis_id": "H1",
                        "verdict": "verified",
                        "needs_more_retrieval": False,
                        "additional_queries": [],
                        "reason": "test_login_empty_password failed as predicted",
                    }
                )
            }
        return {
            "response": json.dumps(
                {
                    "summary": "Empty password causes 500 in login()",
                    "root_cause": "Missing empty password guard in auth.py",
                    "verification_status": "verified",
                    "recommended_fixes": ["Validate non-empty password before hashing"],
                    "limitations": [],
                }
            )
        }

    return StructuredLLMClient(transport=transport)


async def test_end_to_end_agent_harness_run(tmp_path):
    auth_file = tmp_path / "auth.py"
    auth_file.write_text("def login(user, password):\n    return user == 'a'\n", encoding="utf-8")

    _, sf = _make_memory_session_factory()
    bus = EventBus()
    tm = TaskManager(sf, bus)
    harness = AgentHarness(
        session_factory=sf,
        task_manager=tm,
        event_bus=bus,
        llm_client=_make_fake_llm(),
        sandbox=FakeSandbox(),
    )

    task_info = tm.create_and_queue_task(
        issue="Login returns 500 on empty password",
        repository_id=str(tmp_path),
    )
    await harness.run(task_info["id"])

    final = tm.get_task_info(task_info["id"])
    assert final["status"] == TaskState.COMPLETED.value
    assert final["result"]["verification_status"] == "verified"
    assert final["result"]["report"]["root_cause"] == "Missing empty password guard in auth.py"


def test_fastapi_endpoints_lifecycle(tmp_path):
    (tmp_path / "auth.py").write_text("def login(u, p):\n    return True\n", encoding="utf-8")
    eng, sf = _make_memory_session_factory()
    app = create_app(
        session_factory=sf,
        target_engine=eng,
        llm_client=_make_fake_llm(),
        sandbox=FakeSandbox(),
    )

    with TestClient(app) as client:
        res = client.post(
            "/api/debug/tasks",
            json={"issue": "login bug", "repository_id": str(tmp_path)},
        )
        assert res.status_code == 201
        task_id = res.json()["id"]

        ev_res = client.get(f"/api/debug/tasks/{task_id}/events")
        assert ev_res.status_code == 200
        assert len(ev_res.json()["events"]) >= 1

        cancel_res = client.post(f"/api/debug/tasks/{task_id}/cancel")
        assert cancel_res.status_code == 200

        usage_res = client.get(f"/api/debug/tasks/{task_id}/usage")
        assert usage_res.status_code == 200

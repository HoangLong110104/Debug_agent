import json
import pytest

from agents.llm_client import SchemaValidationExhaustedError, StructuredLLMClient
from agents.schemas import DebugPlan


def test_structured_llm_parses_valid_json():
    def fake_transport(prompt, payload):
        assert "format" in payload
        return {
            "response": json.dumps(
                {
                    "goal": "Find login 500 bug",
                    "suspected_areas": ["auth.py"],
                    "retrieval_queries": ["login empty password"],
                    "diagnostic_actions": ["run_selected_tests"],
                }
            ),
            "prompt_eval_count": 42,
            "eval_count": 20,
        }

    client = StructuredLLMClient(transport=fake_transport)
    plan, metrics = client.generate_structured("debug login", DebugPlan, max_repairs=2)
    assert plan.goal == "Find login 500 bug"
    assert metrics.repair_attempts == 0
    assert metrics.prompt_tokens == 42


def test_structured_llm_repairs_invalid_output():
    calls = {"n": 0}

    def fake_transport(prompt, payload):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"response": "not valid json at all"}
        return {
            "response": "```json\n"
            + json.dumps(
                {
                    "goal": "Recovered plan",
                    "suspected_areas": [],
                    "retrieval_queries": ["q1"],
                    "diagnostic_actions": [],
                }
            )
            + "\n```"
        }

    client = StructuredLLMClient(transport=fake_transport)
    plan, metrics = client.generate_structured("debug", DebugPlan, max_repairs=2)
    assert plan.goal == "Recovered plan"
    assert metrics.repair_attempts == 1


def test_structured_llm_raises_after_max_repairs():
    def fake_transport(prompt, payload):
        return {"response": "{bad json"}

    client = StructuredLLMClient(transport=fake_transport)
    with pytest.raises(SchemaValidationExhaustedError):
        client.generate_structured("debug", DebugPlan, max_repairs=2)

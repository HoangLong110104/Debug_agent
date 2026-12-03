import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Type, TypeVar

import requests
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMCallMetrics:
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    duration_ms: int
    repair_attempts: int


class SchemaValidationExhaustedError(RuntimeError):
    """Raised when LLM output fails Pydantic validation after all repair retries."""


def _extract_json_candidate(raw_text: str) -> str:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text


class StructuredLLMClient:
    """Wrapper around local Ollama (Qwen2.5) with JSON Schema enforcement and repair retries."""

    def __init__(
        self,
        *,
        ollama_url: str | None = None,
        model_name: str | None = None,
        timeout_seconds: int = 120,
        transport: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ):
        self.ollama_url = (ollama_url or os.getenv("OLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.model_name = model_name or os.getenv("OLAMA_MODEL", "qwen2.5:7b")
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    def _call_ollama(self, prompt: str, json_schema: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": False,
            "format": json_schema,
            "options": {"temperature": 0.1},
        }
        if self._transport is not None:
            return self._transport(prompt, payload)

        url = f"{self.ollama_url}/api/generate"
        res = requests.post(
            url,
            headers={"Content-Type": "application/json"},
            json=payload,
            timeout=self.timeout_seconds,
        )
        res.raise_for_status()
        return res.json()

    def generate_structured(
        self,
        prompt: str,
        schema_model: Type[T],
        *,
        max_repairs: int = 2,
    ) -> tuple[T, LLMCallMetrics]:
        json_schema = schema_model.model_json_schema()
        current_prompt = prompt
        total_prompt_tokens = 0
        total_completion_tokens = 0
        total_duration_ms = 0
        last_error: str = ""

        for attempt in range(max_repairs + 1):
            t0 = time.monotonic()
            raw_payload = self._call_ollama(current_prompt, json_schema)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            total_duration_ms += elapsed_ms

            total_prompt_tokens += int(raw_payload.get("prompt_eval_count") or max(1, len(current_prompt) // 4))
            raw_text = str(raw_payload.get("response") or "")
            total_completion_tokens += int(raw_payload.get("eval_count") or max(1, len(raw_text) // 4))

            candidate = _extract_json_candidate(raw_text)
            try:
                parsed = schema_model.model_validate_json(candidate)
                metrics = LLMCallMetrics(
                    model_name=self.model_name,
                    prompt_tokens=total_prompt_tokens,
                    completion_tokens=total_completion_tokens,
                    duration_ms=total_duration_ms,
                    repair_attempts=attempt,
                )
                return parsed, metrics
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_error = str(exc)
                if attempt >= max_repairs:
                    break
                current_prompt = (
                    f"{prompt}\n\n"
                    f"Previous output failed JSON schema validation with error:\n{last_error}\n"
                    f"Previous invalid output:\n{raw_text[:1000]}\n\n"
                    f"Return ONLY valid JSON matching the exact schema."
                )

        raise SchemaValidationExhaustedError(
            f"Failed to produce valid {schema_model.__name__} after {max_repairs + 1} attempts: {last_error}"
        )

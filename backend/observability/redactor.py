import re
from typing import Any

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # OpenAI / Anthropic / generic sk-* keys
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"), "sk-***REDACTED***"),
    # GitHub tokens
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"), "gh*_***REDACTED***"),
    # AWS access key id
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AKIA***REDACTED***"),
    # JWT tokens
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), "***JWT_REDACTED***"),
    # Bearer headers
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9\.\-_]{12,}"), r"\1***REDACTED***"),
    # Key=value secrets (password, secret, api_key, token, pwd)
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|api_key|apikey|access_token|auth_token|private_key)\b(\s*[:=]\s*)(['\"]?)([^\s'\";,]{4,})\3"
        ),
        r"\1\2\3***REDACTED***\3",
    ),
    # Postgres / URI credentials user:pass@host
    (re.compile(r"(?i)(://[^:\s]+:)([^@\s]+)(@)"), r"\1***REDACTED***\3"),
]


def redact_text(text: str | None) -> str:
    if not text:
        return "" if text == "" else ""
    result = text
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_dict(data: Any) -> Any:
    if isinstance(data, dict):
        out = {}
        for k, v in data.items():
            key_lower = str(k).lower()
            if any(s in key_lower for s in ("password", "secret", "token", "api_key", "apikey", "private_key")):
                out[k] = "***REDACTED***"
            else:
                out[k] = redact_dict(v)
        return out
    if isinstance(data, list):
        return [redact_dict(item) for item in data]
    if isinstance(data, str):
        return redact_text(data)
    return data


class SecretRedactor:
    """Wrapper class for redacting secrets from logs, tool arguments, and DB payloads."""

    @staticmethod
    def redact(text: str | None) -> str:
        return redact_text(text)

    @staticmethod
    def redact_data(data: Any) -> Any:
        return redact_dict(data)

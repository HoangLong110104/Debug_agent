import re


class OutputTruncator:
    """Smart truncation for pytest, ruff, and general tool output."""

    @staticmethod
    def truncate_pytest(output: str, max_chars: int = 4000) -> tuple[str, bool]:
        if len(output) <= max_chars:
            return output, False

        lines = output.splitlines()
        sections: list[str] = []

        # 1. Extract short test summary info if present
        summary_idx = None
        for idx, line in enumerate(lines):
            if "short test summary info" in line.lower():
                summary_idx = idx
                break

        # 2. Extract last 30 lines of FAILURES blocks
        failures_start = None
        for idx, line in enumerate(lines):
            if line.strip().startswith("===") and "FAILURES" in line:
                failures_start = idx
                break

        if failures_start is not None:
            end_failures = summary_idx if summary_idx is not None else len(lines)
            failure_lines = lines[failures_start:end_failures]
            if len(failure_lines) > 35:
                failure_lines = [failure_lines[0], "... (truncated) ..."] + failure_lines[-30:]
            sections.extend(failure_lines)

        if summary_idx is not None:
            sections.extend(lines[summary_idx:])

        # Fallback if neither section was detected
        if not sections:
            head = lines[:10]
            tail = lines[-40:]
            sections = head + ["... (truncated) ..."] + tail

        combined = "\n".join(sections)
        if len(combined) > max_chars:
            combined = combined[-max_chars:]
            combined = "... (truncated) ...\n" + combined
        return combined, True

    @staticmethod
    def truncate_general(output: str, max_chars: int = 4000) -> tuple[str, bool]:
        if len(output) <= max_chars:
            return output, False
        half = (max_chars - 30) // 2
        truncated = output[:half] + "\n... (truncated) ...\n" + output[-half:]
        return truncated, True

    @classmethod
    def truncate(cls, command_id: str, output: str, max_chars: int = 4000) -> tuple[str, bool]:
        if "pytest" in command_id:
            return cls.truncate_pytest(output, max_chars=max_chars)
        return cls.truncate_general(output, max_chars=max_chars)

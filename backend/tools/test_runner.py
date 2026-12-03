from observability.redactor import SecretRedactor
from sandbox.interface import SandboxInterface
from sandbox.output_truncator import OutputTruncator


async def run_diagnostic_command(
    sandbox: SandboxInterface,
    *,
    task_id: str,
    workspace_path: str,
    command_id: str,
    args: list[str] | None = None,
    max_output_chars: int = 4000,
    timeout_seconds: int = 60,
) -> dict:
    result = await sandbox.run_command(
        task_id=task_id,
        workspace_path=workspace_path,
        command_id=command_id,
        args=args,
        timeout_seconds=timeout_seconds,
    )
    combined = (result.stdout or "") + ("\n" + result.stderr if result.stderr else "")
    redacted = SecretRedactor.redact(combined)
    truncated_output, is_truncated = OutputTruncator.truncate(
        command_id, redacted, max_chars=max_output_chars
    )
    return {
        "command_id": command_id,
        "exit_code": result.exit_code,
        "duration_ms": result.duration_ms,
        "output_summary": truncated_output,
        "is_truncated": is_truncated,
        "container_id": result.container_id,
        "timed_out": result.timed_out,
    }

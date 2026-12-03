import pytest

from agents.schemas import CodeCitation
from harness.verification import StaticCitationVerifier
from observability.redactor import SecretRedactor
from sandbox.command_policy import CommandNotAllowedError, CommandPolicy
from sandbox.docker_runner import DockerRunner
from tools.file_inspection import PathTraversalError, inspect_file, resolve_safe_path


def test_path_traversal_blocked(tmp_path):
    (tmp_path / "ok.py").write_text("print(1)\n", encoding="utf-8")
    assert resolve_safe_path(str(tmp_path), "ok.py").endswith("ok.py")

    with pytest.raises(PathTraversalError):
        resolve_safe_path(str(tmp_path), "../secret.txt")

    with pytest.raises(PathTraversalError):
        resolve_safe_path(str(tmp_path), "ok.py\x00.txt")

    with pytest.raises(PathTraversalError):
        inspect_file(str(tmp_path), "../../Windows/System32/drivers/etc/hosts")


def test_command_policy_allowlist_and_injection():
    argv = CommandPolicy.build_argv("python_pytest", ["tests/unit"])
    assert argv == ["python", "-m", "pytest", "-q", "tests/unit"]

    with pytest.raises(CommandNotAllowedError):
        CommandPolicy.build_argv("rm_rf")

    with pytest.raises(CommandNotAllowedError):
        CommandPolicy.build_argv("python_pytest", ["tests; cat /etc/passwd"])

    with pytest.raises(CommandNotAllowedError):
        CommandPolicy.build_argv("python_pytest", ["../outside"])


def test_secret_redactor():
    raw = "OPENAI=sk-abcdef1234567890ghij GH=ghp_1234567890abcdef1234 password='mysecretvalue'"
    redacted = SecretRedactor.redact(raw)
    assert "sk-abcdef1234567890ghij" not in redacted
    assert "ghp_1234567890abcdef1234" not in redacted
    assert "mysecretvalue" not in redacted


def test_static_citation_verifier_rejects_hallucinations(tmp_path):
    (tmp_path / "real.py").write_text("line1\nline2\nline3\n", encoding="utf-8")
    res = StaticCitationVerifier.verify_citations(
        str(tmp_path),
        [
            CodeCitation(file_path="real.py", line_start=1, line_end=2),
            CodeCitation(file_path="fake_file.py", line_start=1, line_end=2),
            CodeCitation(file_path="real.py", line_start=1, line_end=999),
        ],
    )
    assert len(res.valid_citations) == 1
    assert res.valid_citations[0].file_path == "real.py"
    assert len(res.rejected_citations) == 2


def test_docker_runner_hardening_flags(tmp_path):
    runner = DockerRunner()
    argv = runner.build_docker_argv(
        container_name="c1",
        task_id="task-123",
        workspace_path=str(tmp_path),
        image="python:3.12-slim",
        cmd_argv=["python", "-m", "pytest"],
    )
    joined = " ".join(argv)
    assert "--network none" in joined
    assert "--user 1000:1000" in joined
    assert "--cap-drop=ALL" in joined
    assert "--security-opt=no-new-privileges" in joined
    assert "--read-only" in joined
    assert "app=debug-agent" in joined
    assert ":/workspace:ro" in joined

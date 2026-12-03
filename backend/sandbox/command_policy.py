import re
from dataclasses import dataclass


class CommandNotAllowedError(ValueError):
    """Raised when a command_id or argument violates the sandbox allowlist."""


@dataclass(frozen=True)
class AllowedCommand:
    command_id: str
    base_argv: tuple[str, ...]
    allow_extra_paths: bool = True


ALLOWLIST: dict[str, AllowedCommand] = {
    "python_pytest": AllowedCommand(
        command_id="python_pytest",
        base_argv=("python", "-m", "pytest", "-q"),
        allow_extra_paths=True,
    ),
    "python_unittest": AllowedCommand(
        command_id="python_unittest",
        base_argv=("python", "-m", "unittest"),
        allow_extra_paths=True,
    ),
    "ruff_check": AllowedCommand(
        command_id="ruff_check",
        base_argv=("ruff", "check"),
        allow_extra_paths=True,
    ),
    "git_diff": AllowedCommand(
        command_id="git_diff",
        base_argv=("git", "diff", "--stat"),
        allow_extra_paths=False,
    ),
}

_FORBIDDEN_ARG_PATTERN = re.compile(r"[;&|`$><\n\r]|\.\.")


class CommandPolicy:
    """Maps allowlisted command_id to safe argv arrays (never shell=True)."""

    @staticmethod
    def build_argv(command_id: str, extra_args: list[str] | None = None) -> list[str]:
        spec = ALLOWLIST.get(command_id)
        if spec is None:
            raise CommandNotAllowedError(f"Command '{command_id}' is not in allowlist")

        argv = list(spec.base_argv)
        if extra_args:
            if not spec.allow_extra_paths:
                raise CommandNotAllowedError(
                    f"Command '{command_id}' does not accept extra arguments"
                )
            for arg in extra_args:
                if not isinstance(arg, str) or _FORBIDDEN_ARG_PATTERN.search(arg):
                    raise CommandNotAllowedError(f"Unsafe argument rejected: {arg!r}")
                if arg.startswith("/") or arg.startswith("\\"):
                    raise CommandNotAllowedError(f"Absolute path argument rejected: {arg!r}")
                argv.append(arg)
        return argv

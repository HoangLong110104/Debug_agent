import asyncio
import os
import subprocess
import time
import uuid

from .command_policy import CommandPolicy
from .image_builder import ImageBuilder
from .interface import SandboxInterface, SandboxResult


class DockerRunner(SandboxInterface):
    """Hardened Docker sandbox runner (Run Phase: --network none, non-root, read-only)."""

    def __init__(
        self,
        *,
        image_builder: ImageBuilder | None = None,
        cpus: str = "1.0",
        memory: str = "512m",
        pids_limit: int = 64,
    ):
        self.image_builder = image_builder or ImageBuilder()
        self.cpus = cpus
        self.memory = memory
        self.pids_limit = pids_limit

    def build_docker_argv(
        self,
        *,
        container_name: str,
        task_id: str,
        workspace_path: str,
        image: str,
        cmd_argv: list[str],
    ) -> list[str]:
        abs_ws = os.path.abspath(workspace_path)
        return [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--label",
            "app=debug-agent",
            "--label",
            f"task_id={task_id}",
            "--network",
            "none",
            "--user",
            "1000:1000",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--cpus",
            self.cpus,
            "--memory",
            self.memory,
            "--pids-limit",
            str(self.pids_limit),
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "-v",
            f"{abs_ws}:/workspace:ro",
            "-w",
            "/workspace",
            image,
            *cmd_argv,
        ]

    @staticmethod
    def _force_cleanup_container(container_name: str) -> None:
        try:
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                text=True,
                shell=False,
                timeout=10,
            )
        except Exception:
            pass

    async def run_command(
        self,
        *,
        task_id: str,
        workspace_path: str,
        command_id: str,
        args: list[str] | None = None,
        timeout_seconds: int = 60,
    ) -> SandboxResult:
        cmd_argv = CommandPolicy.build_argv(command_id, args)
        image = self.image_builder.ensure_image(workspace_path)
        container_name = f"debug-agent-{task_id[:8]}-{uuid.uuid4().hex[:8]}"
        docker_argv = self.build_docker_argv(
            container_name=container_name,
            task_id=task_id,
            workspace_path=workspace_path,
            image=image,
            cmd_argv=cmd_argv,
        )

        t0 = time.monotonic()
        proc: asyncio.subprocess.Process | None = None
        timed_out = False
        try:
            proc = await asyncio.create_subprocess_exec(
                *docker_argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(
                    proc.communicate(), timeout=timeout_seconds
                )
            except asyncio.TimeoutError:
                timed_out = True
                proc.kill()
                await proc.wait()
                stdout_b, stderr_b = b"", b"Sandbox command timed out"

            duration_ms = int((time.monotonic() - t0) * 1000)
            return SandboxResult(
                command_id=command_id,
                exit_code=124 if timed_out else (proc.returncode or 0),
                stdout=stdout_b.decode("utf-8", errors="replace"),
                stderr=stderr_b.decode("utf-8", errors="replace"),
                duration_ms=duration_ms,
                container_id=container_name,
                timed_out=timed_out,
            )
        finally:
            self._force_cleanup_container(container_name)

import hashlib
import os
import subprocess

DEPENDENCY_FILES = ("requirements.txt", "pyproject.toml", "package-lock.json")


class ImageBuilder:
    """Two-phase sandbox Build Phase: builds & caches Docker images by dependency hash."""

    def __init__(self, base_image: str = "python:3.12-slim"):
        self.base_image = base_image

    def compute_dependency_hash(self, workspace_path: str) -> str:
        h = hashlib.sha256()
        h.update(self.base_image.encode("utf-8"))
        found = False
        for rel in DEPENDENCY_FILES:
            p = os.path.join(workspace_path, rel)
            if os.path.isfile(p):
                found = True
                h.update(rel.encode("utf-8"))
                with open(p, "rb") as f:
                    h.update(f.read())
        if not found:
            h.update(b"no-deps")
        return h.hexdigest()[:16]

    def get_image_tag(self, workspace_path: str) -> str:
        dep_hash = self.compute_dependency_hash(workspace_path)
        return f"debug-agent-sandbox:{dep_hash}"

    def ensure_image(self, workspace_path: str) -> str:
        tag = self.get_image_tag(workspace_path)
        inspect = subprocess.run(
            ["docker", "image", "inspect", tag],
            capture_output=True,
            text=True,
            shell=False,
            timeout=15,
        )
        if inspect.returncode == 0:
            return tag

        req_path = os.path.join(workspace_path, "requirements.txt")
        if not os.path.isfile(req_path):
            return self.base_image

        dockerfile_content = (
            f"FROM {self.base_image}\n"
            "WORKDIR /workspace\n"
            "COPY requirements.txt /tmp/requirements.txt\n"
            "RUN pip install --no-cache-dir -r /tmp/requirements.txt pytest || true\n"
            "USER 1000:1000\n"
        )
        dockerfile_path = os.path.join(workspace_path, ".Dockerfile.debug_sandbox")
        try:
            with open(dockerfile_path, "w", encoding="utf-8") as f:
                f.write(dockerfile_content)
            subprocess.run(
                ["docker", "build", "-f", dockerfile_path, "-t", tag, workspace_path],
                capture_output=True,
                text=True,
                shell=False,
                timeout=300,
                check=True,
            )
            return tag
        finally:
            if os.path.exists(dockerfile_path):
                os.remove(dockerfile_path)

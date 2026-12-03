import os
import re

from .file_inspection import resolve_safe_path


def search_code(
    workspace_root: str,
    query: str,
    *,
    subdir: str = ".",
    max_matches: int = 30,
) -> list[dict]:
    safe_dir = resolve_safe_path(workspace_root, subdir)
    if not os.path.isdir(safe_dir):
        return []

    pattern = re.compile(re.escape(query), re.IGNORECASE)
    matches: list[dict] = []
    skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv"}
    root_real = os.path.realpath(workspace_root)

    for dirpath, dirnames, filenames in os.walk(safe_dir):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fname in filenames:
            full = os.path.realpath(os.path.join(dirpath, fname))
            try:
                if os.path.commonpath([root_real, full]) != root_real:
                    continue
            except ValueError:
                continue

            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as f:
                    for idx, line in enumerate(f, start=1):
                        if pattern.search(line):
                            matches.append(
                                {
                                    "file_path": os.path.relpath(full, root_real).replace("\\", "/"),
                                    "line": idx,
                                    "text": line.rstrip()[:240],
                                }
                            )
                            if len(matches) >= max_matches:
                                return matches
            except OSError:
                continue

    return matches

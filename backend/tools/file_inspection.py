import os


class PathTraversalError(PermissionError):
    """Raised when a requested path escapes the task workspace."""


def resolve_safe_path(workspace_root: str, target_path: str) -> str:
    if not target_path or "\x00" in target_path:
        raise PathTraversalError("Invalid empty or null-byte path")

    root_real = os.path.realpath(workspace_root)
    if os.path.isabs(target_path):
        candidate_real = os.path.realpath(target_path)
    else:
        candidate_real = os.path.realpath(os.path.join(root_real, target_path))

    try:
        common = os.path.commonpath([root_real, candidate_real])
    except ValueError as exc:
        raise PathTraversalError(f"Path outside workspace: {target_path}") from exc

    if common != root_real:
        raise PathTraversalError(f"Path traversal blocked: {target_path}")
    return candidate_real


def inspect_file(
    workspace_root: str,
    file_path: str,
    line_start: int = 1,
    line_end: int = 150,
    max_lines_per_read: int = 150,
) -> dict:
    safe_path = resolve_safe_path(workspace_root, file_path)
    if not os.path.isfile(safe_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    start = max(1, int(line_start))
    end = max(start, min(int(line_end), start + max_lines_per_read - 1))

    with open(safe_path, "r", encoding="utf-8", errors="replace") as f:
        all_lines = f.readlines()

    total_lines = len(all_lines)
    clamped_end = min(end, total_lines)
    selected = all_lines[start - 1 : clamped_end] if start <= total_lines else []

    rel = os.path.relpath(safe_path, os.path.realpath(workspace_root)).replace("\\", "/")
    return {
        "file_path": rel,
        "line_start": start,
        "line_end": clamped_end,
        "total_lines": total_lines,
        "content": "".join(selected),
    }

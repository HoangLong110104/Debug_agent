import os
import re
from dataclasses import dataclass
from typing import Any

from git import InvalidGitRepositoryError, Repo


@dataclass
class RetrievedEvidence:
    file_path: str
    line_start: int
    line_end: int
    commit_sha: str | None
    rerank_score: float
    content: str
    function_name: str | None = None


def get_repo_commit_sha(workspace_path: str | None) -> str | None:
    if not workspace_path or not os.path.isdir(workspace_path):
        return None
    try:
        repo = Repo(workspace_path, search_parent_directories=True)
        return repo.head.commit.hexsha
    except (InvalidGitRepositoryError, ValueError, Exception):
        return None


class RetrievalAdapter:
    """Adapter wrapping existing retriever.py with workspace fallback and provenance."""

    def __init__(self, workspace_path: str | None = None, commit_sha: str | None = None):
        self.workspace_path = workspace_path
        self.commit_sha = commit_sha or get_repo_commit_sha(workspace_path)

    def is_index_stale(self, indexed_commit_sha: str | None) -> bool:
        if not self.commit_sha or not indexed_commit_sha:
            return False
        return self.commit_sha != indexed_commit_sha

    def retrieve(self, query: str, repository_id: str, top_k: int = 5) -> list[RetrievedEvidence]:
        # 1. Try existing pgvector + reranker pipeline when explicitly enabled
        if os.getenv("ENABLE_LEGACY_PGVECTOR", "0") == "1":
            try:
                import retriever  # existing module in backend/
                from parser import normalize_error

                parsed, clean = normalize_error(query)
                candidates = retriever.retrieve(clean, parsed, repository_id, top_k=top_k)
                if candidates:
                    results: list[RetrievedEvidence] = []
                    for c in candidates:
                        results.append(
                            RetrievedEvidence(
                                file_path=str(c.get("file") or ""),
                                line_start=int(c.get("start_line") or 1),
                                line_end=int(c.get("end_line") or 1),
                                commit_sha=self.commit_sha,
                                rerank_score=float(c.get("rerank_score") or c.get("score") or 0.0),
                                content=str(c.get("code") or ""),
                                function_name=c.get("function"),
                            )
                        )
                    return results
            except Exception:
                # Fall back to local workspace lexical search when pgvector/HF is unavailable
                pass

        if self.workspace_path and os.path.isdir(self.workspace_path):
            return self._workspace_lexical_search(query, self.workspace_path, top_k=top_k)
        return []

    def _workspace_lexical_search(
        self, query: str, root_dir: str, top_k: int = 5
    ) -> list[RetrievedEvidence]:
        tokens = [t.lower() for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", query)]
        if not tokens:
            return []

        scored: list[RetrievedEvidence] = []
        skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv"}
        exts = {".py", ".js", ".jsx", ".ts", ".tsx", ".md", ".json", ".yaml", ".yml"}

        for dirpath, dirnames, filenames in os.walk(root_dir):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for fname in filenames:
                if os.path.splitext(fname)[1].lower() not in exts:
                    continue
                full_path = os.path.join(dirpath, fname)
                rel_path = os.path.relpath(full_path, root_dir).replace("\\", "/")
                try:
                    with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
                        lines = f.readlines()
                except OSError:
                    continue

                if not lines:
                    continue
                text_lower = "".join(lines).lower()
                hits = sum(text_lower.count(tok) for tok in set(tokens))
                file_bonus = sum(2 for tok in set(tokens) if tok in rel_path.lower())
                total_score = float(hits + file_bonus)
                if total_score <= 0:
                    continue

                # Find best window around first matching line
                best_line = 1
                for idx, line in enumerate(lines, start=1):
                    line_l = line.lower()
                    if any(tok in line_l for tok in tokens):
                        best_line = idx
                        break

                line_start = max(1, best_line - 10)
                line_end = min(len(lines), best_line + 30)
                snippet = "".join(lines[line_start - 1 : line_end])

                scored.append(
                    RetrievedEvidence(
                        file_path=rel_path,
                        line_start=line_start,
                        line_end=line_end,
                        commit_sha=self.commit_sha,
                        rerank_score=round(total_score, 4),
                        content=snippet,
                    )
                )

        scored.sort(key=lambda x: x.rerank_score, reverse=True)
        return scored[:top_k]

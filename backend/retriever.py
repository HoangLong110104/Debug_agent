import json
import math
import os
import re
import requests
import time
from db import cursor

EMBED_URL = os.getenv("EMBED_URL", "https://aiportalapi.stu-platform.live/jpe/embeddings")
EMBED_KEY = os.getenv("EMBED_KEY", "sk-yhghzbzKpWRo5eLULDK6cQ")
# Backend selection: 'remote' or 'hf'.
# Default to local HF to avoid cloud key/budget issues.
EMBED_BACKEND = os.getenv("EMBED_BACKEND", "hf")
# all-mpnet-base-v2 is a strong general-purpose embedding model.
HF_EMBED_MODEL = os.getenv("HF_EMBED_MODEL", "all-mpnet-base-v2")
# Keep DB/query dimensions aligned with `vector(1536)` in schema.
EMBED_DIM = int(os.getenv("EMBED_DIM", "1536"))

# Olama embedding options
OLAMA_URL = os.getenv("OLAMA_URL", os.getenv("ANALYZE_URL", "http://localhost:11434"))
OLAMA_EMBED_MODEL = os.getenv("OLAMA_EMBED_MODEL", "embed-model")
_OLAMA_CANDIDATE_MODELS = [
    OLAMA_EMBED_MODEL,
    os.getenv("OLAMA_EMBED_MODEL_1", "text-embedding-3-small"),
    os.getenv("OLAMA_EMBED_MODEL_2", "all-mpnet-base-v2"),
    os.getenv("OLAMA_EMBED_MODEL_3", "sentence-transformers/all-mpnet-base-v2"),
    os.getenv("OLAMA_EMBED_MODEL_4", "embed-model"),
    os.getenv("OLAMA_EMBED_MODEL_5", "oembed"),
]

_hf_embedder = None

_TOKEN_STOPWORDS = {
    "the", "and", "for", "with", "from", "this", "that", "into", "when", "while",
    "error", "errors", "bug", "issue", "file", "line", "function", "repo", "code",
    "where", "what", "which", "could", "would", "should", "have", "has", "had",
    "cannot", "can", "will", "need", "does", "doesn", "dont", "don't", "there",
    "their", "about", "more", "less", "than", "then", "top", "likely", "possible",
    "maybe", "error_type", "traceback", "typeerror",
}


def _normalize_dim(embedding):
    values = embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)
    if len(values) > EMBED_DIM:
        return values[:EMBED_DIM]
    if len(values) < EMBED_DIM:
        return values + [0.0] * (EMBED_DIM - len(values))
    return values


def _tokenize(text):
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]+", text.lower())
    return [t for t in tokens if t not in _TOKEN_STOPWORDS and len(t) > 2]


def _derive_error_type(text):
    m = re.search(r"\b([A-Za-z_]*Error)\b", text)
    return m.group(1).lower() if m else None


def _normalize_score(distance):
    try:
        return 1.0 / (1.0 + float(distance))
    except Exception:
        return 0.0


def _rerank_candidates(query_text, candidates, parsed=None, repo=None):
    """Apply a lightweight rerank to candidate chunks.

    Returns the same candidate dicts with:
      - base_score: normalized vector similarity component
      - rerank_score: final ranking score
      - rerank_reasons: explanation signals used for ranking
    """
    tokens = _tokenize(query_text)
    error_type = _derive_error_type(query_text)
    parsed_file = None
    if parsed and parsed.get("file"):
        parsed_file = os.path.basename(str(parsed["file"])).lower()

    infra_tokens = {"vector", "collection", "chroma", "database", "db", "embedding", "rag", "retrieve", "search", "store"}
    query_has_infra = bool(infra_tokens.intersection(tokens))

    ranked = []
    for c in candidates:
        file_path = str(c.get("file") or "")
        file_lower = file_path.lower().replace("\\", "/")
        function_lower = str(c.get("function") or "").lower()
        code_lower = str(c.get("code") or "").lower()
        distance = c.get("score")

        reasons = []
        score = _normalize_score(distance)

        if parsed_file and parsed_file in file_lower:
            score += 1.20
            reasons.append("file-match")

        if error_type and error_type in code_lower:
            score += 0.45
            reasons.append("error-type-in-code")

        file_hits = sum(1 for tok in tokens if tok in file_lower)
        if file_hits:
            score += min(0.35, 0.12 * file_hits)
            reasons.append("file-token-match")

        function_hits = sum(1 for tok in tokens if tok in function_lower)
        if function_hits:
            score += min(0.30, 0.10 * function_hits)
            reasons.append("function-token-match")

        code_hits = sum(1 for tok in tokens if tok in code_lower)
        if code_hits:
            score += min(0.35, 0.06 * code_hits)
            reasons.append("code-token-match")

        if "except:" in code_lower or "except exception" in code_lower:
            score += 0.22
            reasons.append("broad-except")

        if "todo" in code_lower or "pass" in code_lower:
            score += 0.12
            reasons.append("placeholder")

        if query_has_infra and any(x in file_lower for x in ["vector", "chroma", "db", "rag", "embedding"]):
            score += 0.28
            reasons.append("infra-file-match")

        item = dict(c)
        item["base_score"] = _normalize_score(distance)
        item["rerank_score"] = round(score, 6)
        item["rerank_reasons"] = reasons
        ranked.append(item)

    ranked.sort(
        key=lambda x: (
            x.get("rerank_score", 0.0),
            x.get("base_score", 0.0),
        ),
        reverse=True,
    )
    return ranked


def _embed_with_hf(text):
    global _hf_embedder
    if _hf_embedder is None:
        from sentence_transformers import SentenceTransformer

        _hf_embedder = SentenceTransformer(HF_EMBED_MODEL)

    emb = _hf_embedder.encode(text)
    return _normalize_dim(emb)


def _embed_with_olama(text):
    # Try several likely Olama endpoints to request embeddings
    endpoints = ["/api/embeddings", "/api/embed", "/embeddings", "/v1/embeddings"]
    headers = {"Content-Type": "application/json"}
    tried = []
    for ep in endpoints:
        url = OLAMA_URL.rstrip("/") + ep
        tried.append(url)
        for model_name in _OLAMA_CANDIDATE_MODELS:
            payloads = [
                {"model": model_name, "input": text},
                {"model": model_name, "input": [text]},
                {"model": model_name, "texts": [text]},
            ]
            for payload in payloads:
                try:
                    r = requests.post(url, headers=headers, json=payload, timeout=30)
                except requests.RequestException:
                    continue
                if not r.ok:
                    continue
                try:
                    data = r.json()
                except ValueError:
                    continue
            else: data = None
            if data and isinstance(data, dict):
                # common shape: {"data": [{"embedding": [...] }]}
                d = data.get("data")
                if isinstance(d, list) and d and isinstance(d[0], dict) and "embedding" in d[0]:
                    return _normalize_dim(d[0]["embedding"])
                # or {"embedding": [...]}
                if "embedding" in data and isinstance(data["embedding"], list):
                    return _normalize_dim(data["embedding"])
                # or {'embeddings': [...]}
                if "embeddings" in data and isinstance(data["embeddings"], list) and data["embeddings"]:
                    return _normalize_dim(data["embeddings"][0])
            # unknown shape -> continue
    raise RuntimeError(f"Olama embedding endpoints failed: tried {tried}")


def _embed_dummy(text):
    # Deterministic pseudo-embedding for fast tests: hash the text
    import hashlib
    h = hashlib.sha256(text.encode('utf-8')).digest()
    vals = []
    # expand bytes to floats in range [-0.5,0.5]
    i = 0
    while len(vals) < EMBED_DIM:
        b = h[i % len(h)]
        vals.append((b / 255.0) - 0.5)
        i += 1
    return vals[:EMBED_DIM]


def embed(text):
    # Dummy backend for fast local testing
    if EMBED_BACKEND == "dummy":
        return _embed_dummy(text)

    # Olama backend: try Olama embedding endpoints first
    if EMBED_BACKEND == "olama":
        # Olama-only mode: do not fallback to HF per user request
        return _embed_with_olama(text)

    if EMBED_BACKEND == "hf":
        try:
            return _embed_with_hf(text)
        except Exception as exc:
            raise RuntimeError(f"Local HF embedder failed: {exc}") from exc

    last_error = None

    for attempt in range(3):
        try:
            res = requests.post(
                EMBED_URL,
                headers={
                    "Authorization": f"Bearer {EMBED_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "text-embedding-3-small",
                    "input": text
                },
                timeout=60
            )
            break
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 2:
                raise RuntimeError(
                    f"Embedding API connection failed after 3 attempts: {exc}"
                ) from exc
            time.sleep(1 + attempt)

    if not res.ok:
        body_preview = res.text[:300]
        if (
            EMBED_BACKEND == "remote"
            and res.status_code == 400
            and "budget_exceeded" in body_preview.lower()
        ):
            try:
                return _embed_with_hf(text)
            except Exception as exc:
                raise RuntimeError(
                    f"Embedding API budget exceeded and local HF fallback failed: {exc}"
                ) from exc

        raise RuntimeError(
            f"Embedding API failed with HTTP {res.status_code} at {EMBED_URL}: {body_preview}"
        )

    try:
        payload = res.json()
    except ValueError as exc:
        raise RuntimeError(
            f"Embedding API returned non-JSON response from {EMBED_URL}: {res.text[:300]}"
        ) from exc

    try:
        return _normalize_dim(payload["data"][0]["embedding"])
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            f"Embedding API response is missing embedding data from {EMBED_URL}: {payload}"
        ) from exc


def _cosine_distance(vec_a, vec_b):
    if not vec_a or not vec_b:
        return 1.0
    n = min(len(vec_a), len(vec_b))
    dot = sum(vec_a[i] * vec_b[i] for i in range(n))
    norm_a = math.sqrt(sum(vec_a[i] * vec_a[i] for i in range(n)))
    norm_b = math.sqrt(sum(vec_b[i] * vec_b[i] for i in range(n)))
    if norm_a == 0.0 or norm_b == 0.0:
        return 1.0
    return max(0.0, 1.0 - (dot / (norm_a * norm_b)))


def retrieve(error_text, parsed, repo, top_k=5, search_k=None):
    query_emb = embed(error_text)
    search_k = search_k or max(top_k * 4, 12)

    # If user provided exact file+line, return code chunks that cover that line.
    if parsed and parsed.get("file") and parsed.get("line"):
        cursor.execute(
            """
            SELECT file, function, code, start_line, end_line
            FROM code_chunks
            WHERE repo = ?
              AND LOWER(file) LIKE LOWER(?)
              AND start_line <= ?
              AND end_line >= ?
            LIMIT ?
            """,
            (repo, f"%{parsed['file']}%", parsed["line"], parsed["line"], top_k),
        )

        rows = cursor.fetchall()
        if rows:
            candidates = [
                {"file": r[0], "function": r[1], "code": r[2], "start_line": r[3], "end_line": r[4], "score": None}
                for r in rows
            ]
            return _rerank_candidates(error_text, candidates, parsed=parsed, repo=repo)[:top_k]

    # If user provided a file name only, restrict search to that file and rank by cosine distance.
    if parsed and parsed.get("file") and not parsed.get("line"):
        cursor.execute(
            """
            SELECT file, function, code, start_line, end_line, embedding
            FROM code_chunks
            WHERE repo = ?
              AND LOWER(file) LIKE LOWER(?)
            """,
            (repo, f"%{parsed['file']}%"),
        )
        rows = cursor.fetchall()
        scored = []
        for f_path, func, code, s_line, e_line, emb_json in rows:
            try:
                emb = json.loads(emb_json) if emb_json else []
            except Exception:
                emb = []
            dist = _cosine_distance(query_emb, emb)
            scored.append({"file": f_path, "function": func, "code": code, "start_line": s_line, "end_line": e_line, "score": dist})
        scored.sort(key=lambda x: x["score"])
        return _rerank_candidates(error_text, scored[:search_k], parsed=parsed, repo=repo)[:top_k]

    # Default: global vector search across repo in SQLite
    cursor.execute(
        """
        SELECT file, function, code, start_line, end_line, embedding
        FROM code_chunks
        WHERE repo = ?
        """,
        (repo,),
    )
    rows = cursor.fetchall()
    scored = []
    for f_path, func, code, s_line, e_line, emb_json in rows:
        try:
            emb = json.loads(emb_json) if emb_json else []
        except Exception:
            emb = []
        dist = _cosine_distance(query_emb, emb)
        scored.append({"file": f_path, "function": func, "code": code, "start_line": s_line, "end_line": e_line, "score": dist})
    scored.sort(key=lambda x: x["score"])
    return _rerank_candidates(error_text, scored[:search_k], parsed=parsed, repo=repo)[:top_k]


def _parse_stack_trace(text):
    # Try common Python traceback pattern: File "...", line N
    m = re.search(r'File \"([^\"]+)\", line (\d+)', text)
    if m:
        return (m.group(1), int(m.group(2)))

    # Try simple filename:line pattern e.g. path/to/file.py:123
    m = re.search(r'([\w\./\\-]+\.py):(\d+)', text)
    if m:
        return (m.group(1), int(m.group(2)))

    return (None, None)


def _grep_repo_for_tokens(text, repo, max_files=10):
    # Find candidate files by token frequency match in repo folder
    cwd = os.getcwd()
    repo_path = os.path.join(cwd, repo)
    if not os.path.isdir(repo_path):
        # fallback: search workspace root
        repo_path = cwd

    tokens = re.findall(r"\w{4,}", text)
    tokens = list({t.lower() for t in tokens})
    scores = {}
    for root, _, files in os.walk(repo_path):
        for fn in files:
            if not fn.endswith('.py'):
                continue
            path = os.path.join(root, fn)
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = f.read().lower()
            except Exception:
                continue
            count = 0
            for t in tokens:
                count += data.count(t)
            if count > 0:
                rel = os.path.relpath(path, cwd).replace('\\', '/')
                scores[rel] = count

    # Return top N files (relative paths)
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:max_files]
    return [r[0] for r in ranked]


def smart_retrieve(raw_input, repo, top_k=5):
    """Higher-level retrieve that parses stack traces and narrows search via grep+rerank.

    Returns a list of candidate dicts with keys: file,function,code,score
    """
    # 1) try to parse stack trace
    file_path, line = _parse_stack_trace(raw_input)
    if file_path and line:
        # pass basename to SQL ILIKE matching
        basename = os.path.basename(file_path)
        results = retrieve(raw_input, {'file': basename, 'line': line}, repo, top_k=top_k)
        if results:
            return results

    # 2) grep repo for tokens and rerank per-file
    candidate_files = _grep_repo_for_tokens(raw_input, repo, max_files=10)
    aggregated = []
    seen = set()
    for f in candidate_files:
        # pass basename to retrieve to match code_chunks.file
        basename = os.path.basename(f)
        res = retrieve(raw_input, {'file': basename}, repo, top_k=top_k)
        for r in res:
            key = (r.get('file'), r.get('function'))
            if key in seen:
                continue
            seen.add(key)
            aggregated.append(r)
            if len(aggregated) >= top_k:
                break
        if len(aggregated) >= top_k:
            break

    if aggregated:
        # sort by score where available (None treated as large)
        aggregated.sort(key=lambda x: x.get('score') if x.get('score') is not None else 1e6)
        return aggregated[:top_k]

    # 3) fallback to global retrieve
    return retrieve(raw_input, {}, repo, top_k=top_k)


def explain_query(raw_input, repo, top_k=5):
    """Return structured explanation of how a query is resolved.

    Keys:
      - tokens: list of tokens extracted from input
      - candidate_files: list of files matched by token grep
      - per_file: mapping file -> list of results (with score)
      - final: final ordered list of candidates returned
    """
    tokens = re.findall(r"\w{4,}", raw_input)
    tokens = list({t.lower() for t in tokens})
    candidate_files = _grep_repo_for_tokens(raw_input, repo, max_files=10)
    per_file = {}
    final_candidates = []

    # collect per-file results
    for f in candidate_files:
        basename = os.path.basename(f)
        res = retrieve(raw_input, {'file': basename}, repo, top_k=top_k)
        per_file[f] = res
        for r in res:
            final_candidates.append(r)

    # If no candidates from files, use global retrieve
    if not final_candidates:
        final_candidates = retrieve(raw_input, {}, repo, top_k=top_k)

    # dedupe and sort by score
    seen = set()
    ordered = []
    for r in final_candidates:
        key = (r.get('file'), r.get('function'))
        if key in seen:
            continue
        seen.add(key)
        ordered.append(r)

    ordered.sort(key=lambda x: x.get('score') if x.get('score') is not None else 1e6)

    return {
        'tokens': tokens,
        'candidate_files': candidate_files,
        'per_file': per_file,
        'final': ordered[:top_k]
    }

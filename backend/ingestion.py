import json
import os
import ast
from retriever import embed
from db import cursor, conn, init_db


TEXT_EXTENSIONS = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".js", ".jsx", ".ts", ".tsx",
    ".html", ".css", ".scss", ".py", ".go", ".java", ".c", ".cc", ".cpp", ".h",
    ".hpp", ".rs", ".rb", ".php", ".sh", ".ps1", ".toml", ".ini", ".cfg", ".env",
}

MAX_CHUNK_LINES = 120
MAX_CHUNK_CHARS = 4000


def extract_functions(file_path):
    with open(file_path, "r", encoding="utf-8") as f:
        code = f.read()

    tree = ast.parse(code)
    results = []

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            start = node.lineno
            end = node.end_lineno

            func_code = "\n".join(code.splitlines()[start-1:end])

            results.append({
                "file": file_path,
                "function": node.name,
                "start_line": start,
                "end_line": end,
                "code": func_code
            })

    return results


def _extract_text_chunks(file_path):
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    results = []
    start = 0
    chunk_index = 1
    total_lines = len(lines)

    while start < total_lines:
        end = min(start + MAX_CHUNK_LINES, total_lines)
        chunk_lines = lines[start:end]
        chunk_text = "".join(chunk_lines).strip()

        if len(chunk_text) > MAX_CHUNK_CHARS:
            # If the slice is still too large, split again by characters.
            for sub_index, offset in enumerate(range(0, len(chunk_text), MAX_CHUNK_CHARS), start=1):
                sub_text = chunk_text[offset:offset + MAX_CHUNK_CHARS].strip()
                if not sub_text:
                    continue
                results.append({
                    "file": file_path,
                    "function": f"whole_file_{chunk_index}_{sub_index}",
                    "start_line": start + 1,
                    "end_line": end,
                    "code": sub_text,
                })
        elif chunk_text:
            results.append({
                "file": file_path,
                "function": f"whole_file_{chunk_index}",
                "start_line": start + 1,
                "end_line": end,
                "code": chunk_text,
            })

        start = end
        chunk_index += 1

    return results


def load_repo(folder):
    chunks = []

    for root, _, files in os.walk(folder):
        for f in files:
            path = os.path.join(root, f)
            ext = os.path.splitext(f)[1].lower()

            if ext == ".py":
                try:
                    chunks.extend(extract_functions(path))
                except:
                    pass
                continue

            if ext in TEXT_EXTENSIONS:
                try:
                    chunks.extend(_extract_text_chunks(path))
                except:
                    pass

    return chunks


def insert_chunks(chunks, repo):
    init_db()
    for c in chunks:
        emb = embed(c["code"])
        emb_json = json.dumps(list(emb) if hasattr(emb, "__iter__") else emb)

        cursor.execute(
            """
            INSERT INTO code_chunks
            (repo, file, function, start_line, end_line, code, embedding)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                repo,
                c["file"],
                c["function"],
                c["start_line"],
                c["end_line"],
                c["code"],
                emb_json,
            ),
        )

    conn.commit()
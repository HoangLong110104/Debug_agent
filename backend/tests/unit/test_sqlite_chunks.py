import os
import sqlite3
import tempfile


def test_sqlite_chunks_ingest_and_retrieve(monkeypatch, tmp_path):
    db_file = tmp_path / "test_chunks.db"
    monkeypatch.setenv("CHUNKS_DB_PATH", str(db_file))
    monkeypatch.setenv("EMBED_BACKEND", "dummy")

    import importlib
    import db as legacy_db
    import retriever as legacy_retriever
    import ingestion as legacy_ingestion

    importlib.reload(legacy_db)
    importlib.reload(legacy_retriever)
    importlib.reload(legacy_ingestion)

    sample_py = tmp_path / "sample.py"
    sample_py.write_text(
        "def authenticate(username, password):\n"
        "    if not password:\n"
        "        raise ValueError('empty password')\n"
        "    return True\n",
        encoding="utf-8",
    )

    chunks = legacy_ingestion.extract_functions(str(sample_py))
    assert len(chunks) == 1

    legacy_db.init_db()
    legacy_db.delete_repo("demo_repo")
    legacy_ingestion.insert_chunks(chunks, "demo_repo")

    results = legacy_retriever.retrieve(
        "ValueError empty password authenticate",
        {"file": "sample.py"},
        "demo_repo",
        top_k=3,
    )
    assert len(results) == 1
    assert results[0]["function"] == "authenticate"

    legacy_db.delete_repo("demo_repo")
    legacy_db.cursor.execute("SELECT COUNT(*) FROM code_chunks WHERE repo = ?", ("demo_repo",))
    assert legacy_db.cursor.fetchone()[0] == 0
    legacy_db.conn.close()

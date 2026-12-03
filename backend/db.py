import os
import sqlite3

DEFAULT_CHUNKS_DB = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "debug_chunks.db")
)


def get_chunks_db_path() -> str:
    return os.getenv("CHUNKS_DB_PATH", DEFAULT_CHUNKS_DB)


conn = sqlite3.connect(get_chunks_db_path(), check_same_thread=False)
cursor = conn.cursor()


def init_db():
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS code_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            repo TEXT,
            file TEXT,
            function TEXT,
            start_line INTEGER,
            end_line INTEGER,
            code TEXT,
            embedding TEXT
        );
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_code_chunks_repo ON code_chunks(repo);"
    )
    conn.commit()


def delete_repo(repo_name):
    init_db()
    cursor.execute(
        "DELETE FROM code_chunks WHERE repo = ?",
        (repo_name,),
    )
    conn.commit()


init_db()

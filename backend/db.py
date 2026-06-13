import psycopg2
from pgvector.psycopg2 import register_vector

conn = psycopg2.connect(
    dbname="postgres",
    user="postgres",
    password="11012004",
    host="localhost",
    port=5432
)

cursor = conn.cursor()

# Ensure the pgvector adapter is registered on import so lists are adapted to vector
try:
    register_vector(conn)
except Exception:
    # init_db will create extension if missing; ignore errors here
    pass


def init_db():
    cursor.execute("""
    CREATE EXTENSION IF NOT EXISTS vector;
    """)

    register_vector(conn)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS code_chunks (
        id SERIAL PRIMARY KEY,
        repo TEXT,
        file TEXT,
        function TEXT,
        start_line INT,
        end_line INT,
        code TEXT,
        embedding vector(1536)
    );
    """)

    cursor.execute("""
    SELECT data_type, udt_name
    FROM information_schema.columns
    WHERE table_name = 'code_chunks'
      AND column_name = 'embedding'
    """)

    column = cursor.fetchone()
    if column and column[1] != 'vector':
        cursor.execute("""
        ALTER TABLE code_chunks
        ALTER COLUMN embedding TYPE vector(1536)
        USING embedding::vector;
        """)

    conn.commit()

def delete_repo(repo_name):
    cursor.execute("""
        DELETE FROM code_chunks
        WHERE repo = %s
    """, (repo_name,))

    conn.commit()
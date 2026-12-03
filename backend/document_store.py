import json
import sqlite3
from collections import Counter
from contextlib import closing

from turbovec import IdMapIndex

from config import INDEX_PATH


def load_snapshot(model_name):
    if INDEX_PATH is None or not INDEX_PATH.exists() or INDEX_PATH.stat().st_size == 0:
        return None, {}, {}

    with closing(sqlite3.connect(f"{INDEX_PATH.as_uri()}?mode=ro", uri=True)) as connection:
        row = connection.execute(
            "SELECT model, vectors, metadata FROM document_index WHERE id = 1"
        ).fetchone()
    if row is None or row[0] != model_name:
        raise ValueError("The document store does not match the configured embedding model.")

    documents, chunks = json.loads(row[2])
    chunks = {int(key): value for key, value in chunks.items()}
    row_counts = Counter(document_id for document_id, _ in chunks.values())
    if row_counts != {key: doc["chunks"] for key, doc in documents.items()}:
        raise ValueError("The stored document counts are inconsistent.")

    index = IdMapIndex.from_bytes(row[1]) if row[1] is not None else None
    if (index is None and chunks) or (
        index is not None and (index.dim != 384
         or index.bit_width != 4
         or len(index) != len(chunks)
         or any(chunk_id not in index for chunk_id in chunks))
    ):
        raise ValueError("The stored TurboVec index is inconsistent.")
    return index, documents, chunks


def save_snapshot(model_name, index, documents, chunks):
    if INDEX_PATH is None:
        return

    vectors = index.to_bytes() if index is not None else None
    metadata = json.dumps([documents, chunks], ensure_ascii=False)
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(INDEX_PATH)) as connection, connection:
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS document_index (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                model TEXT NOT NULL,
                vectors BLOB,
                metadata TEXT NOT NULL
            )
        """)
        connection.execute("""
            INSERT INTO document_index (id, model, vectors, metadata) VALUES (1, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                model = excluded.model,
                vectors = excluded.vectors,
                metadata = excluded.metadata
        """, (model_name, vectors, metadata))


def save_original(document_id, owner, filename, content):
    if INDEX_PATH is None:
        return
    with closing(sqlite3.connect(INDEX_PATH, timeout=5)) as connection, connection:
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS document_content (
                document_id TEXT PRIMARY KEY,
                owner_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                content BLOB NOT NULL
            )
        """)
        connection.execute(
            """INSERT INTO document_content (document_id, owner_id, filename, content)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(document_id) DO UPDATE SET
                   owner_id = excluded.owner_id,
                   filename = excluded.filename,
                   content = excluded.content""",
            (document_id, owner or "", filename, sqlite3.Binary(content)),
        )


def load_original(document_id, owner):
    if INDEX_PATH is None or not INDEX_PATH.is_file():
        return None
    with closing(sqlite3.connect(f"{INDEX_PATH.as_uri()}?mode=ro", uri=True)) as connection:
        try:
            row = connection.execute(
                "SELECT filename, content FROM document_content WHERE document_id = ? AND owner_id = ?",
                (document_id, owner or ""),
            ).fetchone()
        except sqlite3.OperationalError:
            return None
    return {"filename": row[0], "content": bytes(row[1])} if row else None


def delete_original(document_id, owner):
    if INDEX_PATH is None or not INDEX_PATH.is_file():
        return
    with closing(sqlite3.connect(INDEX_PATH, timeout=5)) as connection, connection:
        connection.execute("PRAGMA secure_delete = ON")
        try:
            connection.execute(
                "DELETE FROM document_content WHERE document_id = ? AND owner_id = ?",
                (document_id, owner or ""),
            )
        except sqlite3.OperationalError:
            return

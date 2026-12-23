import hashlib
import re
import sqlite3
from pathlib import Path
from typing import Iterable


DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "knowledge.sqlite3"


def normalize_text(text: str) -> str:
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_chunks(text: str, chunk_size: int = 1_200, overlap: int = 180) -> list[str]:
    text = normalize_text(text)
    if not text:
        return []

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            boundary = text.rfind("\n\n", start + chunk_size // 2, end)
            if boundary == -1:
                boundary = text.rfind(". ", start + chunk_size // 2, end)
            if boundary != -1:
                end = boundary + 1

        chunk = normalize_text(text[start:end])
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


class KnowledgeBase:
    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY,
                    document_id INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
                    UNIQUE(document_id, chunk_index)
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    content,
                    title,
                    source,
                    content='chunks',
                    content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
                    INSERT INTO chunks_fts(rowid, content, title, source)
                    SELECT new.id,
                           new.content,
                           documents.title,
                           documents.source
                    FROM documents WHERE documents.id = new.document_id;
                END;

                CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
                    INSERT INTO chunks_fts(chunks_fts, rowid, content, title, source)
                    VALUES ('delete', old.id, old.content, '', '');
                END;

                CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
                    INSERT INTO chunks_fts(chunks_fts, rowid, content, title, source)
                    VALUES ('delete', old.id, old.content, '', '');
                    INSERT INTO chunks_fts(rowid, content, title, source)
                    SELECT new.id,
                           new.content,
                           documents.title,
                           documents.source
                    FROM documents WHERE documents.id = new.document_id;
                END;
                """
            )

    def add_document(self, title: str, content: str, source: str) -> bool:
        content = normalize_text(content)
        if not content:
            return False

        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT id, content_hash FROM documents WHERE source = ?", (source,)
            ).fetchone()
            if existing and existing["content_hash"] == content_hash:
                return False

            if existing:
                connection.execute("DELETE FROM chunks WHERE document_id = ?", (existing["id"],))
                document_id = existing["id"]
                connection.execute(
                    "UPDATE documents SET title = ?, content_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (title, content_hash, document_id),
                )
            else:
                cursor = connection.execute(
                    "INSERT INTO documents(source, title, content_hash) VALUES (?, ?, ?)",
                    (source, title, content_hash),
                )
                document_id = cursor.lastrowid

            connection.executemany(
                "INSERT INTO chunks(document_id, chunk_index, content) VALUES (?, ?, ?)",
                [
                    (document_id, index, chunk)
                    for index, chunk in enumerate(split_chunks(content))
                ],
            )
        return True

    def ingest_directory(self, directory: Path, extensions: Iterable[str] = (".txt", ".md", ".html")) -> int:
        count = 0
        if not directory.exists():
            return count

        for path in sorted(directory.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in extensions:
                continue
            if path.name.startswith("."):
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if self.add_document(path.stem.replace("-", " ").replace("_", " "), content, str(path.relative_to(directory))):
                count += 1
        return count

    def search(self, query: str, limit: int = 6) -> list[dict[str, str]]:
        query = normalize_text(query)
        if not query:
            return []

        words = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
        if not words:
            return []
        fts_query = " OR ".join(f'"{word.replace("\"", "\"\"")}"' for word in words[:30])

        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT chunks.content, documents.title, documents.source
                FROM chunks_fts
                JOIN chunks ON chunks.id = chunks_fts.rowid
                JOIN documents ON documents.id = chunks.document_id
                WHERE chunks_fts MATCH ?
                ORDER BY bm25(chunks_fts)
                LIMIT ?
                """,
                (fts_query, limit),
            ).fetchall()

        return [
            {"title": row["title"], "source": row["source"], "content": row["content"]}
            for row in rows
        ]

    def stats(self) -> dict[str, int]:
        with self._connect() as connection:
            documents = connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            chunks = connection.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return {"documents": documents, "chunks": chunks}

    def local_answer(self, prompt: str, limit: int = 5) -> str | None:
        hits = self.search(prompt, limit)
        if not hits:
            return None

        sections = []
        seen_sources: set[str] = set()
        for hit in hits:
            source = hit["source"]
            if source in seen_sources:
                continue
            seen_sources.add(source)
            sections.append(
                f"**{hit['title']}** ({source})\n{hit['content']}"
            )
        return (
            "Voici les informations les plus pertinentes trouvées dans la base locale "
            "FLY IA :\n\n"
            + "\n\n---\n\n".join(sections)
        )

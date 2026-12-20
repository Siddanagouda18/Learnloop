"""Small SQLite helpers for lessons, document chunks, and quiz progress."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "learnloop.db"


def _open_connection(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def _database(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    connection = _open_connection(db_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Create the lesson, document-chunk, and quiz-attempt tables if needed."""

    with _database(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS lessons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                topic TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lesson_id INTEGER REFERENCES lessons(id) ON DELETE SET NULL,
                topic TEXT NOT NULL,
                score REAL NOT NULL CHECK (score >= 0),
                max_score REAL NOT NULL CHECK (max_score > 0 AND score <= max_score),
                questions_json TEXT NOT NULL,
                answers_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS lesson_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
                chunk_number INTEGER NOT NULL,
                source TEXT NOT NULL,
                page INTEGER,
                text TEXT NOT NULL,
                UNIQUE (lesson_id, chunk_number)
            );
            """
        )


def _lesson_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "topic": row["topic"],
        "content": row["content"],
        "created_at": row["created_at"],
    }


def save_lesson(
    title: str,
    topic: str,
    content: str,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    if not title.strip() or not topic.strip() or not content.strip():
        raise ValueError("title, topic, and content must all contain text")

    initialize_database(db_path)
    with _database(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO lessons (title, topic, content) VALUES (?, ?, ?)",
            (title.strip(), topic.strip(), content.strip()),
        )
        row = connection.execute(
            "SELECT * FROM lessons WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return _lesson_dict(row)


def get_lesson(
    lesson_id: int, db_path: str | Path = DEFAULT_DB_PATH
) -> dict[str, Any] | None:
    initialize_database(db_path)
    with _database(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM lessons WHERE id = ?", (lesson_id,)
        ).fetchone()
        return _lesson_dict(row) if row else None


def list_lessons(
    topic: str | None = None, db_path: str | Path = DEFAULT_DB_PATH
) -> list[dict[str, Any]]:
    initialize_database(db_path)
    with _database(db_path) as connection:
        if topic:
            rows = connection.execute(
                "SELECT * FROM lessons WHERE topic = ? ORDER BY id DESC", (topic,)
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM lessons ORDER BY id DESC"
            ).fetchall()
        return [_lesson_dict(row) for row in rows]


def replace_lesson_chunks(
    lesson_id: int,
    chunks: list[dict[str, Any]],
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Replace a lesson's stored passages and return the saved chunks."""

    if not chunks:
        raise ValueError("At least one document chunk is required")

    prepared_chunks = []
    for index, chunk in enumerate(chunks, start=1):
        text = chunk.get("text")
        source = chunk.get("source") or "study material"
        chunk_number = chunk.get("chunk_id", index)
        page = chunk.get("page")

        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Chunk {index} must contain text")
        if not isinstance(source, str) or not source.strip():
            raise ValueError(f"Chunk {index} must have a source name")
        if not isinstance(chunk_number, int) or chunk_number < 1:
            raise ValueError(f"Chunk {index} must have a positive chunk_id")
        if page is not None and (not isinstance(page, int) or page < 1):
            raise ValueError(f"Chunk {index} page must be a positive number or None")

        prepared_chunks.append(
            (lesson_id, chunk_number, source.strip(), page, text.strip())
        )

    initialize_database(db_path)
    with _database(db_path) as connection:
        connection.execute(
            "DELETE FROM lesson_chunks WHERE lesson_id = ?", (lesson_id,)
        )
        connection.executemany(
            """
            INSERT INTO lesson_chunks (lesson_id, chunk_number, source, page, text)
            VALUES (?, ?, ?, ?, ?)
            """,
            prepared_chunks,
        )
        rows = connection.execute(
            """
            SELECT chunk_number, source, page, text
            FROM lesson_chunks
            WHERE lesson_id = ?
            ORDER BY chunk_number
            """,
            (lesson_id,),
        ).fetchall()
        return [
            {
                "chunk_id": row["chunk_number"],
                "source": row["source"],
                "page": row["page"],
                "text": row["text"],
            }
            for row in rows
        ]


def get_lesson_chunks(
    lesson_id: int, db_path: str | Path = DEFAULT_DB_PATH
) -> list[dict[str, Any]]:
    initialize_database(db_path)
    with _database(db_path) as connection:
        rows = connection.execute(
            """
            SELECT chunk_number, source, page, text
            FROM lesson_chunks
            WHERE lesson_id = ?
            ORDER BY chunk_number
            """,
            (lesson_id,),
        ).fetchall()
        return [
            {
                "chunk_id": row["chunk_number"],
                "source": row["source"],
                "page": row["page"],
                "text": row["text"],
            }
            for row in rows
        ]


def _attempt_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "lesson_id": row["lesson_id"],
        "topic": row["topic"],
        "score": row["score"],
        "max_score": row["max_score"],
        "percentage": round(row["score"] / row["max_score"] * 100, 1),
        "questions": json.loads(row["questions_json"]),
        "answers": json.loads(row["answers_json"]),
        "created_at": row["created_at"],
    }


def record_quiz_attempt(
    topic: str,
    score: float,
    max_score: float,
    *,
    lesson_id: int | None = None,
    questions: list[dict[str, Any]] | None = None,
    answers: list[Any] | dict[str, Any] | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    if not topic.strip():
        raise ValueError("topic cannot be empty")
    if max_score <= 0 or score < 0 or score > max_score:
        raise ValueError("score must be between 0 and a positive max_score")

    questions_json = json.dumps(questions or [], ensure_ascii=False)
    answers_json = json.dumps(answers or [], ensure_ascii=False)

    initialize_database(db_path)
    with _database(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO quiz_attempts
                (lesson_id, topic, score, max_score, questions_json, answers_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                lesson_id,
                topic.strip(),
                score,
                max_score,
                questions_json,
                answers_json,
            ),
        )
        row = connection.execute(
            "SELECT * FROM quiz_attempts WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return _attempt_dict(row)


def list_quiz_attempts(
    *,
    lesson_id: int | None = None,
    limit: int = 50,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    if limit < 1:
        raise ValueError("limit must be at least 1")

    initialize_database(db_path)
    with _database(db_path) as connection:
        if lesson_id is None:
            rows = connection.execute(
                "SELECT * FROM quiz_attempts ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT * FROM quiz_attempts
                WHERE lesson_id = ? ORDER BY id DESC LIMIT ?
                """,
                (lesson_id, limit),
            ).fetchall()
        return [_attempt_dict(row) for row in rows]
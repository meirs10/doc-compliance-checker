"""SQLite storage. Each record is one Pydantic model saved as JSON."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel


class Storage:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        self._path = data_dir / "app.db"
        with self._connect() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS records (
                       position INTEGER PRIMARY KEY AUTOINCREMENT,
                       kind TEXT NOT NULL,
                       id TEXT NOT NULL,
                       body TEXT NOT NULL,
                       UNIQUE (kind, id)
                   )"""
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def save(self, record_id: str, record: BaseModel) -> None:
        with self._connect() as db:
            db.execute(
                """INSERT INTO records (kind, id, body) VALUES (?, ?, ?)
                   ON CONFLICT (kind, id) DO UPDATE SET body = excluded.body""",
                (type(record).__name__, record_id, record.model_dump_json()),
            )

    def get[T: BaseModel](self, model: type[T], record_id: str) -> T | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT body FROM records WHERE kind = ? AND id = ?", (model.__name__, record_id)
            ).fetchone()
        return model.model_validate_json(row[0]) if row else None

    def list[T: BaseModel](self, model: type[T]) -> list[T]:
        """All records of one kind, oldest first."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT body FROM records WHERE kind = ? ORDER BY position", (model.__name__,)
            ).fetchall()
        return [model.model_validate_json(row[0]) for row in rows]

    def delete(self, model: type[BaseModel], record_id: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM records WHERE kind = ? AND id = ?", (model.__name__, record_id))

    def source_path(self, run_id: str) -> Path:
        return self._run_dir(run_id) / "source.docx"

    def images_dir(self, run_id: str) -> Path:
        path = self._run_dir(run_id) / "images"
        path.mkdir(exist_ok=True)
        return path

    def _run_dir(self, run_id: str) -> Path:
        path = self._data_dir / "runs" / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


MIGRATIONS = (
    """
    CREATE TABLE IF NOT EXISTS schema_meta(version INTEGER NOT NULL);
    INSERT INTO schema_meta(version)
      SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM schema_meta);
    CREATE TABLE IF NOT EXISTS pinned_folder(
      relative_path TEXT PRIMARY KEY, position INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS operation_log(
      operation_id TEXT PRIMARY KEY, kind TEXT NOT NULL, created_at TEXT NOT NULL,
      status TEXT NOT NULL, detail_json TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS trash_entry(
      trash_id TEXT PRIMARY KEY, original_relative_path TEXT NOT NULL,
      stored_relative_path TEXT NOT NULL, deleted_at TEXT NOT NULL,
      is_directory INTEGER NOT NULL DEFAULT 0
    );
    UPDATE schema_meta SET version=1;
    """,
    """
    CREATE TABLE IF NOT EXISTS print_job(
      document_id TEXT PRIMARY KEY, source_name TEXT NOT NULL,
      pdf_relative_path TEXT NOT NULL, started_at TEXT NOT NULL,
      ssid TEXT NOT NULL, page_count INTEGER NOT NULL,
      status TEXT NOT NULL, metadata_json TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS upload_queue(
      document_id TEXT PRIMARY KEY, pdf_path TEXT NOT NULL,
      remote_pdf_path TEXT NOT NULL, remote_meta_path TEXT NOT NULL,
      metadata_json TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
      last_error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
    );
    UPDATE schema_meta SET version=2;
    """,
)


class StateDatabase:
    def __init__(self, shared_data: Path):
        self.path = shared_data.resolve() / "state.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def migrate(self) -> int:
        with self.connect() as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'"
            ).fetchone()
            current = db.execute("SELECT version FROM schema_meta").fetchone()[0] if exists else 0
            for index, sql in enumerate(MIGRATIONS, start=1):
                if current < index:
                    db.executescript(sql)
            return len(MIGRATIONS)

    def set_pins(self, relative_paths: list[str]) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM pinned_folder")
            db.executemany("INSERT INTO pinned_folder(relative_path, position) VALUES(?,?)",
                           ((path, index) for index, path in enumerate(relative_paths)))

    def get_pins(self) -> list[str]:
        with self.connect() as db:
            rows = db.execute("SELECT relative_path FROM pinned_folder ORDER BY position").fetchall()
        return [row[0] for row in rows]

    def recent_operations(self, limit: int = 50) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT operation_id,kind,created_at,status,detail_json FROM operation_log ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

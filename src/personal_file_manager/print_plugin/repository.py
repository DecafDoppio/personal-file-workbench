from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from ..database import StateDatabase
from .contracts import PrintJob


class PrintRepository:
    def __init__(self, database: StateDatabase): self.database = database

    def save(self, job: PrintJob, shared_data: Path, metadata: dict) -> None:
        relative = Path(job.prepared_pdf).resolve().relative_to(shared_data.resolve()).as_posix()
        with self.database.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO print_job VALUES(?,?,?,?,?,?,?,?)",
                (job.document_id, job.source_name, relative, job.started_at, job.ssid,
                 job.page_count, job.status, json.dumps(metadata, ensure_ascii=False)),
            )

    def get(self, document_id: str) -> dict | None:
        with self.database.connect() as db:
            row = db.execute("SELECT * FROM print_job WHERE document_id=?", (document_id,)).fetchone()
        if not row: return None
        result = dict(row); result["metadata"] = json.loads(result.pop("metadata_json"))
        return result

    def history(self, limit: int = 100) -> list[dict]:
        with self.database.connect() as db:
            rows = db.execute("SELECT * FROM print_job ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]


class UploadQueueRepository:
    def __init__(self, database: StateDatabase): self.database = database

    def enqueue(self, document_id: str, pdf_path: Path, remote_pdf: str, remote_meta: str, metadata: dict) -> None:
        with self.database.connect() as db:
            db.execute("INSERT OR REPLACE INTO upload_queue VALUES(?,?,?,?,?,?,?,?)", (
                document_id, str(pdf_path.resolve()), remote_pdf, remote_meta,
                json.dumps(metadata, ensure_ascii=False), 0, "", datetime.now().astimezone().isoformat()))

    def pending(self) -> list[dict]:
        with self.database.connect() as db:
            rows = db.execute("SELECT * FROM upload_queue ORDER BY created_at").fetchall()
        return [dict(row) for row in rows]

    def fail(self, document_id: str, error: str) -> None:
        with self.database.connect() as db:
            db.execute("UPDATE upload_queue SET attempts=attempts+1,last_error=? WHERE document_id=?",
                       (error[:1000], document_id))

    def complete(self, document_id: str) -> None:
        with self.database.connect() as db:
            db.execute("DELETE FROM upload_queue WHERE document_id=?", (document_id,))

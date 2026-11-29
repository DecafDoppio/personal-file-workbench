from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .broker.base import FileOperationBroker
from .contracts import OperationItem, OperationKind, OperationPlan, SafetyError
from .database import StateDatabase
from .operations import OperationPlanner


@dataclass(frozen=True, slots=True)
class TrashEntry:
    trash_id: str
    original_relative_path: str
    stored_relative_path: str
    deleted_at: str
    is_directory: bool


class TrashService:
    def __init__(self, library_root: Path, shared_data: Path, db: StateDatabase, broker: FileOperationBroker):
        self.library_root = library_root.resolve(strict=True)
        self.shared_data = shared_data.resolve(strict=True)
        self.trash_root = self.shared_data / "trash"
        self.trash_root.mkdir(parents=True, exist_ok=True)
        self.db, self.broker = db, broker
        self._empty_nonce: str | None = None

    def preview_put(self, sources: list[Path]) -> tuple[OperationPlan, tuple[TrashEntry, ...]]:
        operation_id = str(uuid4())
        project_dir = self.trash_root / operation_id
        project_dir.mkdir(parents=True, exist_ok=False)
        entries: list[TrashEntry] = []
        items: list[OperationItem] = []
        for index, raw in enumerate(sources):
            source = raw.resolve(strict=True)
            try:
                relative = source.relative_to(self.library_root).as_posix()
            except ValueError as exc:
                raise SafetyError("回收站仅接收资料库内项目") from exc
            if source == self.library_root:
                raise SafetyError("禁止回收资料库根目录")
            stat = source.stat()
            stored = project_dir / f"{index:04d}_{source.name}"
            entry = TrashEntry(str(uuid4()), relative, stored.relative_to(self.trash_root).as_posix(),
                               datetime.now().astimezone().isoformat(), source.is_dir())
            entries.append(entry)
            items.append(OperationItem(str(source), str(stored), stat.st_mtime_ns, stat.st_size))
        (project_dir / "manifest.json").write_text(
            json.dumps([asdict(entry) for entry in entries], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        plan = OperationPlan(operation_id, OperationKind.TRASH, str(self.library_root), tuple(items),
                             datetime.now().astimezone().isoformat())
        return plan, tuple(entries)

    def commit_put(self, plan: OperationPlan, entries: tuple[TrashEntry, ...]) -> None:
        result = self.broker.execute(OperationPlanner.approve(plan))
        with self.db.connect() as db:
            for entry in entries:
                db.execute("INSERT INTO trash_entry VALUES(?,?,?,?,?)", (
                    entry.trash_id, entry.original_relative_path, entry.stored_relative_path,
                    entry.deleted_at, int(entry.is_directory)))
            db.execute("INSERT INTO operation_log VALUES(?,?,?,?,?)", (
                plan.operation_id, plan.kind.value, plan.created_at, "completed",
                json.dumps({"completed": len(result.completed)}, ensure_ascii=False)))

    def list_entries(self) -> list[TrashEntry]:
        with self.db.connect() as db:
            rows = db.execute("SELECT * FROM trash_entry ORDER BY deleted_at DESC").fetchall()
        return [TrashEntry(row["trash_id"], row["original_relative_path"], row["stored_relative_path"],
                           row["deleted_at"], bool(row["is_directory"])) for row in rows]

    def preview_restore(self, entry: TrashEntry, conflict: str = "error") -> OperationPlan | None:
        source = (self.trash_root / entry.stored_relative_path).resolve(strict=True)
        destination = self.library_root / entry.original_relative_path
        if destination.exists():
            if conflict == "skip":
                return None
            if conflict == "replace":
                raise SafetyError("明确替换需先将冲突项移入应用回收站，再恢复")
            if conflict != "error":
                raise ValueError("冲突策略只能是 error/skip/replace")
            raise FileExistsError(
                "原路径已有同名项目，为避免覆盖未执行恢复。"
                "请先在工作台处理该同名项目，再重新恢复。"
            )
        stat = source.stat()
        return OperationPlan(str(uuid4()), OperationKind.RESTORE, str(self.library_root),
                             (OperationItem(str(source), str(destination), stat.st_mtime_ns, stat.st_size),),
                             datetime.now().astimezone().isoformat())

    def preview_replace_restore(self, entry: TrashEntry) -> tuple[OperationPlan, tuple[TrashEntry, ...], OperationPlan]:
        """Explicit replace is recoverable: trash the conflict first, then restore the selected entry."""
        source = (self.trash_root / entry.stored_relative_path).resolve(strict=True)
        destination = self.library_root / entry.original_relative_path
        if not destination.exists():
            raise SafetyError("目标没有冲突，无需替换策略")
        conflict_plan, conflict_entries = self.preview_put([destination])
        stat = source.stat()
        restore_plan = OperationPlan(
            str(uuid4()), OperationKind.RESTORE, str(self.library_root),
            (OperationItem(str(source), str(destination), stat.st_mtime_ns, stat.st_size),),
            datetime.now().astimezone().isoformat(),
        )
        return conflict_plan, conflict_entries, restore_plan

    def commit_replace_restore(self, entry: TrashEntry, conflict_plan: OperationPlan,
                               conflict_entries: tuple[TrashEntry, ...], restore_plan: OperationPlan) -> None:
        self.commit_put(conflict_plan, conflict_entries)
        self.commit_restore(entry, restore_plan)

    def commit_restore(self, entry: TrashEntry, plan: OperationPlan) -> None:
        result = self.broker.execute(OperationPlanner.approve(plan))
        with self.db.connect() as db:
            db.execute("DELETE FROM trash_entry WHERE trash_id=?", (entry.trash_id,))
            db.execute("INSERT OR REPLACE INTO operation_log VALUES(?,?,?,?,?)", (
                plan.operation_id, plan.kind.value, plan.created_at, "completed",
                json.dumps({"completed": len(result.completed)}, ensure_ascii=False),
            ))

    def request_empty_confirmation(self) -> str:
        self._empty_nonce = str(uuid4())
        return self._empty_nonce

    def empty_to_system_trash(self, first_confirmation: str, second_confirmation: str) -> int:
        if not self._empty_nonce or first_confirmation != self._empty_nonce or second_confirmation != "确认移入系统回收站":
            raise SafetyError("清空应用回收站需要两次明确确认")
        children = [child for child in self.trash_root.iterdir() if child.name != ".keep"]
        items = []
        for child in children:
            stat = child.stat()
            items.append(OperationItem(str(child), None, stat.st_mtime_ns, stat.st_size))
        plan = OperationPlan(str(uuid4()), OperationKind.SYSTEM_TRASH, str(self.library_root), tuple(items),
                             datetime.now().astimezone().isoformat(), approved=True)
        result = self.broker.execute(plan)
        with self.db.connect() as db:
            db.execute("DELETE FROM trash_entry")
            db.execute("INSERT OR REPLACE INTO operation_log VALUES(?,?,?,?,?)", (
                plan.operation_id, plan.kind.value, plan.created_at, "completed",
                json.dumps({"completed": len(result.completed)}, ensure_ascii=False),
            ))
        self._empty_nonce = None
        return len(items)

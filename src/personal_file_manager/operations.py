from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .contracts import OperationItem, OperationKind, OperationPlan, SafetyError


def _snapshot(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size


class OperationPlanner:
    """UI-side planner. It never mutates bytes; only serializes previewable intent."""

    def __init__(self, library_root: Path):
        self.root = library_root.resolve(strict=True)

    def _source(self, path: Path) -> Path:
        resolved = path.resolve(strict=True)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise SafetyError("源路径不在资料库内") from exc
        if resolved == self.root:
            raise SafetyError("禁止操作资料库根目录")
        return resolved

    def _plan(self, kind: OperationKind, items: list[OperationItem]) -> OperationPlan:
        return OperationPlan(str(uuid4()), kind, str(self.root), tuple(items),
                             datetime.now().astimezone().isoformat())

    def copy_to(self, sources: list[Path], selected_directory: Path) -> OperationPlan:
        target = selected_directory.resolve(strict=True)
        items = []
        for raw in sources:
            source = self._source(raw)
            mtime, size = _snapshot(source)
            items.append(OperationItem(str(source), str(target / source.name), mtime, size))
        return self._plan(OperationKind.COPY, items)

    def copy_generated(self, source: Path, selected_directory: Path, staging_root: Path) -> OperationPlan:
        """Plan an export from a tightly scoped application staging directory."""
        source = source.resolve(strict=True)
        staging_root = staging_root.resolve(strict=True)
        try:
            source.relative_to(staging_root)
        except ValueError as exc:
            raise SafetyError("导出暂存文件越过允许边界") from exc
        target = selected_directory.resolve(strict=True)
        if not target.is_dir():
            raise SafetyError("导出目标必须是文件夹")
        mtime, size = _snapshot(source)
        return self._plan(
            OperationKind.COPY,
            [OperationItem(str(source), str(target / source.name), mtime, size)],
        )

    def move_within_library(self, sources: list[Path], destination_directory: Path) -> OperationPlan:
        target = destination_directory.resolve(strict=True)
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise SafetyError("移动目标必须在资料库内部") from exc
        items = []
        for raw in sources:
            source = self._source(raw)
            mtime, size = _snapshot(source)
            items.append(OperationItem(str(source), str(target / source.name), mtime, size))
        return self._plan(OperationKind.MOVE, items)

    def new_folder(self, parent: Path, name: str) -> OperationPlan:
        from .naming import validate_portable_name
        validate_portable_name(name)
        parent = parent.resolve(strict=True)
        try:
            parent.relative_to(self.root)
        except ValueError as exc:
            raise SafetyError("新文件夹必须位于资料库内部") from exc
        return self._plan(OperationKind.MKDIR, [OperationItem(None, str(parent / name))])

    @staticmethod
    def approve(plan: OperationPlan) -> OperationPlan:
        payload = plan.to_dict()
        payload["kind"] = OperationKind(payload["kind"])
        payload["items"] = tuple(OperationItem(**item) for item in payload["items"])
        payload["approved"] = True
        return OperationPlan(**payload)

    @staticmethod
    def preview_json(plan: OperationPlan) -> str:
        return json.dumps(plan.to_dict(), ensure_ascii=False, indent=2)

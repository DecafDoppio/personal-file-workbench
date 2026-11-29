from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path

from ..contracts import OperationFailure, OperationItem, OperationKind, OperationPlan, OperationResult, SafetyError
from ..naming import intermediate_name, portable_key


class BrokerBackend(ABC):
    @abstractmethod
    def copy(self, source: Path, destination: Path) -> None: ...
    @abstractmethod
    def move(self, source: Path, destination: Path) -> None: ...
    @abstractmethod
    def mkdir(self, destination: Path) -> None: ...
    @abstractmethod
    def system_trash(self, path: Path) -> None: ...


class PathPolicy:
    def __init__(self, library_root: Path, shared_data: Path):
        self.library_root = library_root.resolve(strict=True)
        self.shared_data = shared_data.resolve(strict=True)

    @staticmethod
    def _contains(root: Path, candidate: Path) -> bool:
        try:
            candidate.relative_to(root)
            return True
        except ValueError:
            return False

    def resolve_source(self, raw: str, allowed_roots: tuple[Path, ...] | None = None) -> Path:
        lexical = Path(raw)
        if lexical.is_symlink():
            raise SafetyError("拒绝操作符号链接/目录联接")
        resolved = lexical.resolve(strict=True)
        roots = allowed_roots or (self.library_root,)
        if not any(self._contains(root, resolved) for root in roots):
            raise SafetyError("源路径越过允许边界")
        if resolved in {self.library_root, self.shared_data, *roots}:
            raise SafetyError("拒绝对根目录执行操作")
        return resolved

    def resolve_destination(self, raw: str, allowed_roots: tuple[Path, ...], may_not_exist: bool = True) -> Path:
        candidate = Path(raw)
        parent = candidate.parent.resolve(strict=True)
        resolved = parent / candidate.name
        if not any(self._contains(root, resolved) for root in allowed_roots):
            raise SafetyError("目标路径越过允许边界")
        if resolved in {self.library_root, self.shared_data}:
            raise SafetyError("拒绝根目录成为目标")
        if candidate.exists() or candidate.is_symlink():
            existing = candidate.resolve(strict=True)
            if candidate.is_symlink() or existing != resolved:
                raise SafetyError("拒绝符号链接/目录联接目标")
        return resolved


class FileOperationBroker:
    """Audited enforcement point. UI passes plans; broker revalidates all facts."""

    def __init__(self, policy: PathPolicy, backend: BrokerBackend):
        self.policy = policy
        self.backend = backend

    def execute(self, plan: OperationPlan, copy_destination_root: Path | None = None) -> OperationResult:
        if not plan.approved:
            raise SafetyError("操作计划尚未由用户确认")
        if Path(plan.library_root).resolve(strict=True) != self.policy.library_root:
            raise SafetyError("操作计划资料库与代理配置不一致")
        if plan.allow_replace:
            raise SafetyError("普通操作禁止静默覆盖")
        result = OperationResult(plan.operation_id, pending=list(plan.items))
        try:
            if plan.kind == OperationKind.RENAME:
                self._execute_batch_rename(plan, result)
                return result
            for item in plan.items:
                self._execute_one(plan.kind, item, copy_destination_root)
                result.completed.append(item)
                result.pending.pop(0)
            return result
        except Exception as exc:
            result.error = str(exc)
            raise OperationFailure(str(exc), result) from exc

    def _check_snapshot(self, source: Path, item: OperationItem) -> None:
        stat = source.stat()
        if item.expected_source_mtime_ns is not None and stat.st_mtime_ns != item.expected_source_mtime_ns:
            raise SafetyError(f"源文件在预览后已变化：{source.name}")
        if item.expected_source_size is not None and stat.st_size != item.expected_source_size:
            raise SafetyError(f"源文件大小在预览后已变化：{source.name}")

    def _execute_one(self, kind: OperationKind, item: OperationItem, copy_destination_root: Path | None) -> None:
        if kind == OperationKind.MKDIR:
            if not item.destination:
                raise SafetyError("缺少目录目标")
            destination = self.policy.resolve_destination(item.destination, (self.policy.library_root,))
            if destination.exists():
                raise SafetyError("目标已存在")
            self.backend.mkdir(destination)
            return
        if not item.source:
            raise SafetyError("缺少源路径")
        if kind == OperationKind.RESTORE:
            allowed_sources = (self.policy.shared_data / "trash",)
        elif kind == OperationKind.SYSTEM_TRASH:
            allowed_sources = (self.policy.shared_data / "trash",)
        elif kind == OperationKind.COPY:
            allowed_sources = (
                self.policy.library_root,
                self.policy.shared_data / "print-temp",
                self.policy.shared_data / "certificate-temp",
            )
        else:
            allowed_sources = None
        source = self.policy.resolve_source(item.source, allowed_sources)
        self._check_snapshot(source, item)
        if kind == OperationKind.SYSTEM_TRASH:
            trash_root = (self.policy.shared_data / "trash").resolve(strict=True)
            if not self.policy._contains(trash_root, source) or source == trash_root:
                raise SafetyError("仅允许清空应用回收站的条目")
            self.backend.system_trash(source)
            return
        if not item.destination:
            raise SafetyError("缺少目标路径")
        if kind == OperationKind.COPY:
            if copy_destination_root is None:
                raise SafetyError("复制必须带用户选择的目标目录")
            destination_root = copy_destination_root.resolve(strict=True)
            destination = self.policy.resolve_destination(item.destination, (destination_root,))
            action = self.backend.copy
        elif kind in {OperationKind.MOVE, OperationKind.RENAME}:
            destination = self.policy.resolve_destination(item.destination, (self.policy.library_root,))
            action = self.backend.move
        elif kind == OperationKind.TRASH:
            trash_root = (self.policy.shared_data / "trash").resolve(strict=True)
            destination = self.policy.resolve_destination(item.destination, (trash_root,))
            action = self.backend.move
        elif kind == OperationKind.RESTORE:
            destination = self.policy.resolve_destination(item.destination, (self.policy.library_root,))
            action = self.backend.move
        else:
            raise SafetyError(f"不支持的操作：{kind}")
        if destination.exists() or destination.is_symlink():
            raise SafetyError(f"默认拒绝覆盖：{destination}")
        action(source, destination)

    def _execute_batch_rename(self, plan: OperationPlan, result: OperationResult) -> None:
        resolved: list[tuple[OperationItem, Path, Path]] = []
        source_keys = set()
        destination_keys = set()
        for item in plan.items:
            if not item.source or not item.destination:
                raise SafetyError("重命名项不完整")
            source = self.policy.resolve_source(item.source)
            destination = self.policy.resolve_destination(item.destination, (self.policy.library_root,))
            self._check_snapshot(source, item)
            dkey = portable_key(destination.name)
            if dkey in destination_keys:
                raise SafetyError("批量目标存在大小写冲突")
            source_keys.add(portable_key(source.name))
            destination_keys.add(dkey)
            resolved.append((item, source, destination))
        for _, _, destination in resolved:
            if destination.exists() and portable_key(destination.name) not in source_keys:
                raise SafetyError(f"默认拒绝覆盖：{destination.name}")
        staged: list[tuple[OperationItem, Path, Path]] = []
        for index, (item, source, destination) in enumerate(resolved):
            temp = intermediate_name(source, plan.operation_id, index)
            if temp.exists():
                raise SafetyError("中间名称冲突")
            self.backend.move(source, temp)
            staged.append((item, temp, destination))
        for item, temp, destination in staged:
            try:
                self.backend.move(temp, destination)
                result.completed.append(item)
                result.pending.pop(0)
            except Exception:
                # Best effort: leave explicit intermediate file and report pending; never overwrite.
                raise

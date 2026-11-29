from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable
from uuid import uuid4

from .contracts import NamingTemplate, OperationItem, OperationKind, OperationPlan, SafetyError


INVALID_WINDOWS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def validate_portable_name(name: str) -> None:
    if not name or name in {".", ".."}:
        raise SafetyError("文件名不能为空")
    if INVALID_WINDOWS_CHARS.search(name):
        raise SafetyError(f"文件名含 Windows 禁止字符：{name}")
    if name.endswith((" ", ".")):
        raise SafetyError(f"文件名不能以空格或点结尾：{name}")
    if Path(name).stem.upper() in RESERVED_NAMES:
        raise SafetyError(f"Windows 保留名称：{name}")
    if len(name.encode("utf-16-le")) // 2 > 255:
        raise SafetyError("文件名超过 255 个 UTF-16 字符")


def portable_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold().rstrip(" .")


@dataclass(frozen=True, slots=True)
class RenameSource:
    path: Path
    modified_ns: int
    version_group: str | None = None


class BatchNamingPlanner:
    def __init__(self, library_root: Path):
        self.root = library_root.resolve(strict=True)

    def preview(self, sources: Iterable[RenameSource], template: NamingTemplate, project_name: str,
                software: str = "", now: datetime | None = None) -> OperationPlan:
        ordered = sorted(sources, key=lambda item: (item.modified_ns, item.path.name.casefold()))
        groups: dict[str, int] = {}
        next_version = template.sequence_start
        used: set[str] = set()
        items: list[OperationItem] = []
        for sequence, source in enumerate(ordered, start=template.sequence_start):
            path = source.path.resolve(strict=True)
            try:
                path.relative_to(self.root)
            except ValueError as exc:
                raise SafetyError("批量命名源越过资料库") from exc
            group = source.version_group or f"__item_{sequence}"
            if group not in groups:
                groups[group] = next_version
                next_version += 1
            values = {
                "custom": "", "original": path.stem, "project": project_name,
                "date": datetime.fromtimestamp(source.modified_ns / 1e9).strftime("%y.%m.%d"),
                "version": f"V{groups[group]:02d}", "software": software,
                "sequence": str(sequence).zfill(template.sequence_width), "separator": template.separator,
            }
            parts: list[str] = []
            for token in template.tokens:
                value = token.value if token.kind == "custom" else values.get(token.kind, token.value)
                if value:
                    parts.append(value)
            stem = template.separator.join(parts)
            destination = path.with_name(stem + path.suffix)
            validate_portable_name(destination.name)
            key = portable_key(destination.name)
            if key in used:
                raise SafetyError(f"预览中存在大小写/Unicode 冲突：{destination.name}")
            used.add(key)
            if destination.exists() and portable_key(destination.name) != portable_key(path.name):
                raise SafetyError(f"目标已存在，默认拒绝覆盖：{destination.name}")
            stat = path.stat()
            items.append(OperationItem(str(path), str(destination), stat.st_mtime_ns, stat.st_size))
        return OperationPlan(str(uuid4()), OperationKind.RENAME, str(self.root), tuple(items),
                             datetime.now().astimezone().isoformat(), approved=False)


def intermediate_name(path: Path, operation_id: str, index: int) -> Path:
    return path.with_name(f".__pfw_{operation_id}_{index}{path.suffix}")

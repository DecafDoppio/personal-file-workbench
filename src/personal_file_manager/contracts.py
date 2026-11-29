from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any


class FileKind(StrEnum):
    DOCUMENT = "文档"
    PDF = "PDF"
    SPREADSHEET = "表格"
    PRESENTATION = "演示"
    IMAGE = "图片"
    MEDIA = "音视频"
    ARCHIVE = "压缩包"
    OTHER = "其他"


class OperationKind(StrEnum):
    COPY = "copy"
    MOVE = "move"
    RENAME = "rename"
    MKDIR = "mkdir"
    TRASH = "trash"
    RESTORE = "restore"
    SYSTEM_TRASH = "system_trash"


@dataclass(frozen=True, slots=True)
class FileRecord:
    relative_path: str
    name: str
    extension: str
    kind: FileKind
    size: int
    modified_ns: int
    is_directory: bool = False

    @property
    def modified_iso(self) -> str:
        return datetime.fromtimestamp(self.modified_ns / 1e9, timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class OperationItem:
    source: str | None
    destination: str | None
    expected_source_mtime_ns: int | None = None
    expected_source_size: int | None = None


@dataclass(frozen=True, slots=True)
class OperationPlan:
    operation_id: str
    kind: OperationKind
    library_root: str
    items: tuple[OperationItem, ...]
    created_at: str
    approved: bool = False
    allow_replace: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["kind"] = self.kind.value
        return data


@dataclass(frozen=True, slots=True)
class NamingToken:
    kind: str
    value: str = ""


@dataclass(frozen=True, slots=True)
class NamingTemplate:
    tokens: tuple[NamingToken, ...]
    separator: str = "_"
    sequence_start: int = 1
    sequence_width: int = 2


@dataclass(frozen=True, slots=True)
class PluginManifest:
    plugin_id: str
    name: str
    version: str
    api_version: int
    platforms: tuple[str, ...]
    permissions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UpdateFile:
    path: str
    sha256: str


@dataclass(frozen=True, slots=True)
class UpdateManifest:
    version: str
    platform: str
    architecture: str
    min_compatible_version: str
    data_version: int
    files: tuple[UpdateFile, ...]
    signature: str
    migrations: tuple[str, ...] = ()
    notes: str = ""
    broker_upgrade: bool = False
    broker_permissions: tuple[str, ...] = ()


@dataclass(slots=True)
class OperationResult:
    operation_id: str
    completed: list[OperationItem] = field(default_factory=list)
    pending: list[OperationItem] = field(default_factory=list)
    error: str | None = None


class SafetyError(RuntimeError):
    """Raised when an operation violates a security invariant."""


class OperationFailure(RuntimeError):
    def __init__(self, message: str, result: OperationResult):
        super().__init__(message)
        self.result = result


from __future__ import annotations

import os
import re
import stat as stat_module
from dataclasses import dataclass
from pathlib import Path

from .contracts import FileKind, FileRecord, SafetyError


DATE_PROJECT_RE = re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})\s+(.+)$")
HIDDEN_PREFIXES = ("~$", "~WRL")
KIND_EXTENSIONS = {
    FileKind.DOCUMENT: {".doc", ".docx", ".odt", ".rtf", ".txt", ".md"},
    FileKind.PDF: {".pdf"},
    FileKind.SPREADSHEET: {".xls", ".xlsx", ".ods", ".csv", ".tsv"},
    FileKind.PRESENTATION: {".ppt", ".pptx", ".odp"},
    FileKind.IMAGE: {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".tif", ".tiff"},
    FileKind.MEDIA: {".mp3", ".wav", ".flac", ".mp4", ".mov", ".mkv", ".avi", ".webm"},
    FileKind.ARCHIVE: {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2"},
}


def is_hidden_name(name: str) -> bool:
    return name.startswith(".") or name.startswith(HIDDEN_PREFIXES)


def classify(path: Path) -> FileKind:
    suffix = path.suffix.casefold()
    for kind, extensions in KIND_EXTENSIONS.items():
        if suffix in extensions:
            return kind
    return FileKind.OTHER


@dataclass(frozen=True, slots=True)
class HomeGroups:
    dated_projects: tuple[FileRecord, ...]
    long_term: tuple[FileRecord, ...]
    root_files: tuple[FileRecord, ...]


class MetadataIndexer:
    """Metadata-only indexer. It never opens or parses a user's file."""

    def __init__(self, library_root: Path):
        self.root = library_root.resolve(strict=True)

    def _safe_directory(self, relative: str | Path) -> Path:
        candidate = self.root / relative
        if self._is_linklike(candidate):
            raise SafetyError("索引拒绝符号链接目录")
        resolved = candidate.resolve(strict=True)
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise SafetyError("索引路径越过资料库边界") from exc
        if not resolved.is_dir():
            raise NotADirectoryError(resolved)
        return resolved

    @staticmethod
    def _is_linklike(path: Path) -> bool:
        """Treat Windows junctions like symlinks without requiring a newer Python."""
        try:
            if path.is_symlink():
                return True
            is_junction = getattr(path, "is_junction", None)
            return bool(is_junction and is_junction())
        except OSError:
            return True

    def _safe_walk_directory(self, path: Path) -> bool:
        if self._is_linklike(path):
            return False
        try:
            path.resolve(strict=True).relative_to(self.root)
            return True
        except (OSError, ValueError):
            return False

    def list_directory(self, relative: str | Path = ".", show_hidden: bool = False) -> list[FileRecord]:
        directory = self._safe_directory(relative)
        records: list[FileRecord] = []
        # scandir + stat are the only data calls: no file content is opened.
        with os.scandir(directory) as entries:
            for entry in entries:
                if not show_hidden and is_hidden_name(entry.name):
                    continue
                try:
                    stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                path = Path(entry.path)
                records.append(FileRecord(
                    relative_path=path.relative_to(self.root).as_posix(),
                    name=entry.name,
                    extension=path.suffix[1:].upper(),
                    kind=classify(path),
                    size=0 if entry.is_dir(follow_symlinks=False) else stat.st_size,
                    modified_ns=stat.st_mtime_ns,
                    is_directory=entry.is_dir(follow_symlinks=False),
                ))
        return records

    def home_groups(self, show_hidden: bool = False) -> HomeGroups:
        dated: list[FileRecord] = []
        long_term: list[FileRecord] = []
        root_files: list[FileRecord] = []
        for record in self.list_directory(show_hidden=show_hidden):
            if record.is_directory:
                (dated if DATE_PROJECT_RE.match(record.name) else long_term).append(record)
            else:
                root_files.append(record)
        dated.sort(key=lambda item: DATE_PROJECT_RE.match(item.name).group(1, 2, 3), reverse=True)  # type: ignore[union-attr]
        long_term.sort(key=lambda item: item.name.casefold())
        root_files.sort(key=lambda item: item.modified_ns, reverse=True)
        return HomeGroups(tuple(dated), tuple(long_term), tuple(root_files))

    def project_sections(self, relative: str | Path, show_hidden: bool = False) -> dict[FileKind, list[FileRecord]]:
        sections = {kind: [] for kind in FileKind}
        for record in self.list_directory(relative, show_hidden):
            if not record.is_directory:
                sections[record.kind].append(record)
        for records in sections.values():
            records.sort(key=lambda item: item.modified_ns, reverse=True)
        return sections

    def search(self, query: str, show_hidden: bool = False) -> list[FileRecord]:
        needle = query.casefold().strip()
        if not needle:
            return []
        found: list[FileRecord] = []
        for current, dirs, files in os.walk(self.root, followlinks=False):
            dirs[:] = [
                name for name in dirs
                if self._safe_walk_directory(Path(current, name))
                and (show_hidden or not is_hidden_name(name))
            ]
            for name in files:
                if (show_hidden or not is_hidden_name(name)) and needle in name.casefold():
                    path = Path(current, name)
                    if self._is_linklike(path):
                        continue
                    try:
                        stat = path.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    found.append(FileRecord(
                        relative_path=path.relative_to(self.root).as_posix(), name=name,
                        extension=path.suffix[1:].upper(), kind=classify(path),
                        size=stat.st_size, modified_ns=stat.st_mtime_ns,
                    ))
        return sorted(found, key=lambda item: item.modified_ns, reverse=True)

    def directory_size(self, relative: str | Path) -> int:
        """Sum file sizes using stat metadata only; never opens file content and never follows symlinks."""
        directory = self._safe_directory(relative)
        total = 0
        for current, dirs, files in os.walk(directory, followlinks=False):
            dirs[:] = [name for name in dirs if self._safe_walk_directory(Path(current, name))]
            for name in files:
                path = Path(current, name)
                if self._is_linklike(path):
                    continue
                try:
                    file_stat = path.stat(follow_symlinks=False)
                    if stat_module.S_ISREG(file_stat.st_mode):
                        total += file_stat.st_size
                except OSError:
                    continue
        return total


def reorder_pins(current: list[str], moved: str, new_index: int) -> list[str]:
    result = [value for value in current if value != moved]
    result.insert(max(0, min(new_index, len(result))), moved)
    return result

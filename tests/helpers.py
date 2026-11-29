from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from personal_file_manager.broker.base import BrokerBackend


class LocalTestBackend(BrokerBackend):
    """Synthetic-tree backend. It is never used by the production application."""

    def __init__(self, fail_on_call: int | None = None):
        self.calls: list[tuple[str, Path, Path | None]] = []
        self.fail_on_call = fail_on_call
        self.system_trashed: list[Path] = []

    def _record(self, kind: str, source: Path, destination: Path | None = None) -> None:
        self.calls.append((kind, source, destination))
        if self.fail_on_call == len(self.calls):
            raise RuntimeError("synthetic failure")

    def copy(self, source: Path, destination: Path) -> None:
        self._record("copy", source, destination)
        if source.is_dir(): shutil.copytree(source, destination)
        else: shutil.copy2(source, destination)

    def move(self, source: Path, destination: Path) -> None:
        self._record("move", source, destination)
        shutil.move(source, destination)

    def mkdir(self, destination: Path) -> None:
        self._record("mkdir", destination)
        destination.mkdir()

    def system_trash(self, path: Path) -> None:
        self._record("system_trash", path)
        self.system_trashed.append(path)
        if path.is_dir(): shutil.rmtree(path)
        else: path.unlink()


def write(path: Path, content: bytes = b"x", mtime: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if mtime is not None: os.utime(path, ns=(mtime, mtime))
    return path


def make_symlink(link: Path, target: Path, *, target_is_directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=target_is_directory)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows account cannot create symbolic links")
        raise


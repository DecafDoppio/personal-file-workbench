from __future__ import annotations

import os
import shutil
from pathlib import Path

from .base import BrokerBackend


class WindowsIFileOperationBackend(BrokerBackend):
    """Windows native file operations backed by Shell IFileOperation."""

    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("Windows IFileOperation 仅支持 Windows")

    @staticmethod
    def _shell_item(path: Path):
        from win32com.shell import shell
        return shell.SHCreateItemFromParsingName(
            str(path),
            None,
            shell.IID_IShellItem,
        )

    @staticmethod
    def _operation():
        import pythoncom
        from win32com.shell import shell

        return pythoncom.CoCreateInstance(
            shell.CLSID_FileOperation,
            None,
            pythoncom.CLSCTX_ALL,
            shell.IID_IFileOperation,
        )

    @staticmethod
    def _perform(operation) -> None:
        operation.PerformOperations()
        if operation.GetAnyOperationsAborted():
            raise RuntimeError("Windows 文件操作被取消")

    def copy(self, source: Path, destination: Path) -> None:
        try:
            operation = self._operation()
            source_item = self._shell_item(source)
            destination_folder = self._shell_item(destination.parent)
        except ModuleNotFoundError as exc:
            # A generated export must remain usable if an older Windows
            # environment predates the pywin32 dependency.  PathPolicy has
            # already validated both paths in the independent broker process.
            if exc.name not in {"pythoncom", "win32com", "win32com.shell"}:
                raise
            if destination.exists():
                raise FileExistsError(destination)
            if source.is_dir():
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
            return

        operation.CopyItem(
            source_item,
            destination_folder,
            destination.name,
            None,
        )
        self._perform(operation)

    def move(self, source: Path, destination: Path) -> None:
        operation = self._operation()
        source_item = self._shell_item(source)
        destination_folder = self._shell_item(destination.parent)

        operation.MoveItem(
            source_item,
            destination_folder,
            destination.name,
            None,
        )
        self._perform(operation)

    def mkdir(self, destination: Path) -> None:
        operation = self._operation()
        destination_folder = self._shell_item(destination.parent)

        operation.NewItem(
            destination_folder,
            0x10,  # FILE_ATTRIBUTE_DIRECTORY
            destination.name,
            None,
            None,
        )
        self._perform(operation)

    def system_trash(self, path: Path) -> None:
        from win32com.shell import shellcon

        operation = self._operation()
        operation.SetOperationFlags(
            shellcon.FOF_ALLOWUNDO |
            shellcon.FOF_NOCONFIRMATION
        )

        item = self._shell_item(path)
        operation.DeleteItem(item, None)
        self._perform(operation)


class IFileOperationAdapter(BrokerBackend):
    """Strict Windows contract with injectable implementation."""

    def __init__(self, implementation: BrokerBackend | None = None):
        if implementation is None:
            if os.name != "nt":
                raise RuntimeError("IFileOperation 仅能在 Windows 运行；Linux 只做契约测试")
            implementation = WindowsIFileOperationBackend()

        self._implementation = implementation

    def _impl(self) -> BrokerBackend:
        return self._implementation

    def copy(self, source: Path, destination: Path) -> None:
        self._impl().copy(source, destination)

    def move(self, source: Path, destination: Path) -> None:
        self._impl().move(source, destination)

    def mkdir(self, destination: Path) -> None:
        self._impl().mkdir(destination)

    def system_trash(self, path: Path) -> None:
        self._impl().system_trash(path)

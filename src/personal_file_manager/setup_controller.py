from __future__ import annotations

from pathlib import Path

from .bootstrap import BootstrapSettings
from .config import AppConfig, platform_key
from .database import StateDatabase

try:
    from PySide6.QtCore import QObject, QUrl, Signal, Slot
except ImportError:
    QObject = object  # type: ignore[assignment,misc]


def local_path(value: str) -> Path:
    if value.startswith("file:"):
        try: return Path(QUrl(value).toLocalFile())
        except NameError: pass
    return Path(value)


if QObject is not object:
    class SetupController(QObject):
        completed = Signal(str, str)
        errorRaised = Signal(str)

        def __init__(self, bootstrap: BootstrapSettings):
            super().__init__(); self.bootstrap = bootstrap

        @Slot(str, str)
        def configure(self, shared_value: str, library_value: str) -> None:
            try:
                if not shared_value or not library_value: raise ValueError("请选择共享数据目录和资料库目录")
                shared = local_path(shared_value).resolve(); library = local_path(library_value).resolve(strict=True)
                if not library.is_dir(): raise ValueError("资料库必须是已有文件夹")
                shared.mkdir(parents=True, exist_ok=True)
                if shared == library or shared in library.parents or library in shared.parents:
                    raise ValueError("共享数据目录必须与资料库相互独立，不能互相包含")
                for name in ("trash", "print-temp", "backups"):
                    (shared / name).mkdir(exist_ok=True)
                config = AppConfig(shared); config.load()
                config.data["library_roots"][platform_key()] = str(library); config.save()
                StateDatabase(shared).migrate(); self.bootstrap.save(shared)
                self.completed.emit(str(shared), str(library))
            except Exception as exc:
                self.errorRaised.emit(str(exc))


from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from .config import AppConfig, platform_description
from .bootstrap import BootstrapSettings
from .database import StateDatabase
from .input_method import configure_application_input_method
from .locking import DataLock
from .logging_setup import configure_logging


def core_smoke(shared_data: Path) -> str:
    shared_data.mkdir(parents=True, exist_ok=True)
    for directory in ("trash", "print-temp", "backups"):
        (shared_data / directory).mkdir(exist_ok=True)
    config = AppConfig(shared_data)
    config.load()
    StateDatabase(shared_data).migrate()
    configure_logging(shared_data).info("core_smoke_ok")
    return f"核心启动冒烟通过：{platform_description()}"


def main(argv: list[str] | None = None) -> int:
    # This must run before the first PySide6 import.  The launcher also sets the
    # value, but enforcing it here covers every supported way of starting the app.
    configure_application_input_method()
    # Native Qt Quick styles can ignore custom Button backgrounds on Windows.
    # Basic is fully customizable and makes hover/selected states deterministic.
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    parser = argparse.ArgumentParser(description="个人文件工作台")
    parser.add_argument("--shared-data", type=Path)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--smoke", action="store_true", help="不加载 UI 的最小启动自检")
    parser.add_argument("--reset-setup", action="store_true", help="重新显示首次设置向导")
    args = parser.parse_args(argv)
    bootstrap = BootstrapSettings()
    if args.reset_setup: bootstrap.clear()
    saved = bootstrap.load()
    shared_data = (args.shared_data or (Path(saved["shared_data"]) if saved.get("shared_data") else None)
                   or Path(os.environ.get("PFW_SHARED_DATA", Path.cwd() / ".dev/shared-data"))).resolve()
    if args.smoke:
        print(core_smoke(shared_data))
        return 0
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlApplicationEngine
    except ImportError:
        print("缺少 PySide6。请运行：python -m pip install -r requirements.txt", file=sys.stderr)
        return 2
    from .controller import WorkbenchController
    from .setup_controller import SetupController
    app = QGuiApplication(sys.argv); app.setApplicationName("个人文件工作台")
    engine = QQmlApplicationEngine(); active_lock: DataLock | None = None

    def load_workbench(shared_value: str, library_value: str) -> None:
        nonlocal active_lock
        shared = Path(shared_value).resolve(); library = Path(library_value).resolve(strict=True)
        app.setQuitOnLastWindowClosed(False)
        for root in list(engine.rootObjects()): root.close()
        active_lock = DataLock(shared); active_lock.acquire(); app.aboutToQuit.connect(active_lock.release)
        StateDatabase(shared).migrate(); logger = configure_logging(shared)
        controller = WorkbenchController(library, shared); controller.setParent(engine)
        engine.rootContext().setContextProperty("workbench", controller)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Main.qml")))
        if not engine.rootObjects(): logger.error("QML startup failed")
        else:
            logger.info(
                "application_started qt_im_module=%s ibus_use_portal=%s gtk_im_module=%s xmodifiers=%s qt_plugin_path=%s quick_style=%s",
                os.environ.get("QT_IM_MODULE", ""),
                os.environ.get("IBUS_USE_PORTAL", ""),
                os.environ.get("GTK_IM_MODULE", ""),
                os.environ.get("XMODIFIERS", ""),
                os.environ.get("QT_PLUGIN_PATH", ""),
                os.environ.get("QT_QUICK_CONTROLS_STYLE", ""),
            )
        app.setQuitOnLastWindowClosed(True)

    configured_library: Path | None = args.library.resolve(strict=True) if args.library else None
    if saved.get("shared_data") or args.shared_data:
        try:
            config = AppConfig(shared_data); config.load()
            configured_library = configured_library or config.library_root()
        except Exception:
            configured_library = None
    if configured_library is not None:
        load_workbench(str(shared_data), str(configured_library))
    else:
        setup = SetupController(bootstrap); setup.setParent(engine)
        setup.completed.connect(load_workbench)
        engine.rootContext().setContextProperty("setupController", setup)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Setup.qml")))
    if not engine.rootObjects(): return 3
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path


PROJECT = Path(__file__).resolve().parent.parent
RUNTIME_ROOT = PROJECT / ".runtime"


def platform_cache_root(platform_name: str | None = None, environment: dict | None = None,
                        home: Path | None = None) -> Path:
    """Keep rebuildable dependencies outside the shared project directory."""
    name = platform_name or os.name
    values = environment if environment is not None else os.environ
    user_home = home or Path.home()
    if name == "nt":
        base = Path(values.get("LOCALAPPDATA") or (user_home / "AppData" / "Local"))
        return base / "PersonalFileWorkbench"
    base = Path(values.get("XDG_CACHE_HOME") or (user_home / ".cache"))
    return base / "personal-file-workbench"


def platform_venv(platform_name: str | None = None, environment: dict | None = None,
                  home: Path | None = None) -> Path:
    """Use an OS-local Python environment; dual-boot systems never share binary wheels."""
    return platform_cache_root(platform_name, environment, home) / "venv-py312"


def configure_linux_input_method(environment: dict[str, str], cache_root: Path | None = None,
                                 plugin_candidates: tuple[Path, ...] | None = None,
                                 platform_name: str | None = None) -> dict[str, str]:
    """Connect Deepin Fcitx through its portal IBus service.

    The distribution's native plugin depends on private system-Qt symbols and
    cannot safely mix with PySide's bundled Qt.  PFW_QT_IM_MODULE remains an
    explicit diagnostic override.
    """
    if (platform_name or os.name) == "nt":
        return environment
    input_method_markers = " ".join((
        environment.get("QT_IM_MODULE", ""),
        environment.get("GTK_IM_MODULE", ""),
        environment.get("XMODIFIERS", ""),
    )).casefold()
    if "fcitx" not in input_method_markers:
        return environment
    default_bridge = "ibus"
    requested_bridge = environment.get("PFW_QT_IM_MODULE", default_bridge).strip().casefold()
    if requested_bridge != "fcitx":
        environment["QT_IM_MODULE"] = requested_bridge
        if requested_bridge == "ibus":
            environment.setdefault("IBUS_USE_PORTAL", "1")
        return environment
    candidates = plugin_candidates or tuple(
        Path("/usr/lib").glob("*/qt6/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so")
    )
    source = next((path for path in candidates if path.is_file()), None)
    if source is None:
        return environment
    try:
        # Deepin desktop launchers may export only GTK_IM_MODULE and
        # XMODIFIERS.  Qt will otherwise silently fall back to direct Latin
        # keyboard input even though Fcitx itself is running.
        environment["QT_IM_MODULE"] = "fcitx"
        plugin_root = cache_root or (platform_cache_root() / "qt-plugins")
        destination_dir = plugin_root / "platforminputcontexts"
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = destination_dir / source.name
        if not destination.exists() or destination.stat().st_size != source.stat().st_size:
            shutil.copy2(source, destination)
        existing = environment.get("QT_PLUGIN_PATH", "")
        roots = [str(plugin_root)]
        if existing:
            roots.append(existing)
        environment["QT_PLUGIN_PATH"] = os.pathsep.join(roots)
    except OSError:
        # Input-method integration is best effort and must not block app startup.
        pass
    return environment


def active_runtime_root(runtime_root: Path = RUNTIME_ROOT) -> Path:
    """Resolve the installed release selected by the updater, or use source checkout."""
    pointer = runtime_root / "versions.json"
    try:
        current = str(json.loads(pointer.read_text(encoding="utf-8")).get("current", ""))
        releases = (runtime_root / "releases").resolve()
        candidate = (releases / current).resolve()
        candidate.relative_to(releases)
        if current and (candidate / "src" / "personal_file_manager" / "main.py").is_file():
            return candidate
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return PROJECT


VENV = platform_venv()
ACTIVE_ROOT = active_runtime_root()
REQUIREMENTS = ACTIVE_ROOT / "requirements.txt"
MARKER = VENV / ".pfw-requirements.sha256"
LEGACY_ADDON_MARKER = VENV / ".pfw-legacy-addons-checked"


def pip_command(*arguments: str) -> list[str]:
    return [str(venv_python()), "-m", "pip", "--disable-pip-version-check", *arguments]


def requirements_digest() -> str:
    return hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()


def installed_requirements_satisfy() -> bool:
    """Check the existing environment without contacting a package index.

    A changed requirements-file hash does not necessarily mean that packages
    changed.  Asking pip to resolve strictly from installed distributions lets
    us reuse a compatible environment even when Linux is offline.
    """
    result = subprocess.run(
        pip_command("install", "--dry-run", "--no-index", "-r", str(REQUIREMENTS)),
        cwd=PROJECT,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def venv_python(windowed: bool = False) -> Path:
    if os.name == "nt":
        name = "pythonw.exe" if windowed else "python.exe"
        return VENV / "Scripts" / name
    return VENV / "bin" / "python"


def venv_is_ready() -> bool:
    python = venv_python()
    if not python.exists(): return False
    result = subprocess.run([str(python), "-m", "pip", "--version"], capture_output=True, text=True)
    return result.returncode == 0


def is_missing_ensurepip(detail: str) -> bool:
    return re.search(r"ensurepip\s+is\s+not\s+available", detail, flags=re.IGNORECASE) is not None


def create_venv_with_graphical_repair(status) -> None:
    if VENV.exists(): shutil.rmtree(VENV)
    VENV.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run([sys.executable, "-m", "venv", str(VENV)], capture_output=True, text=True)
    if result.returncode == 0: return
    detail = result.stderr or result.stdout
    missing_ensurepip = is_missing_ensurepip(detail)
    if os.name != "nt" and missing_ensurepip and shutil.which("pkexec") and shutil.which("apt-get"):
        status("Deepin 缺少运行环境组件，即将弹出管理员授权窗口…")
        install = subprocess.run(["pkexec", "apt-get", "install", "-y", "python3.12-venv"],
                                 capture_output=True, text=True)
        if install.returncode != 0:
            raise RuntimeError("未能安装 Deepin 运行组件。可能取消了管理员授权，或软件源暂时不可用。")
        if VENV.exists(): shutil.rmtree(VENV)
        retry = subprocess.run([sys.executable, "-m", "venv", str(VENV)], capture_output=True, text=True)
        if retry.returncode == 0: return
        detail = retry.stderr or retry.stdout
    raise RuntimeError("无法创建专用运行环境。\n\n" + detail[-1800:])


def prepare(status) -> None:
    if sys.version_info < (3, 12):
        raise RuntimeError("需要 Python 3.12 或更高版本。请先安装 Python 3.12，然后再次双击启动。")
    if not venv_is_ready():
        status("正在创建专用运行环境…")
        create_venv_with_graphical_repair(status)
    digest = requirements_digest()
    if not MARKER.exists() or MARKER.read_text(encoding="utf-8").strip() != digest:
        if installed_requirements_satisfy():
            status("已检测到完整的本地运行环境，直接复用…")
        else:
            status("首次运行：正在安装界面和安全组件，可能需要几分钟…")
            result = subprocess.run(pip_command("install", "-r", str(REQUIREMENTS)),
                                    cwd=PROJECT, capture_output=True, text=True)
            if result.returncode:
                detail = (result.stderr or result.stdout)[-1800:]
                raise RuntimeError("组件安装失败。请检查网络连接后重试。\n\n" + detail)
        MARKER.write_text(digest, encoding="utf-8")
    remove_legacy_qt_addons(status)


def remove_legacy_qt_addons(status) -> None:
    """Remove only the obsolete Qt Addons wheel left by pre-split installations.

    Essentials owns every Qt module imported by this application.  This migration
    never touches application data and is deliberately best-effort so a packaging
    metadata problem cannot prevent the workbench from opening.
    """
    if LEGACY_ADDON_MARKER.exists():
        return
    probe = subprocess.run(pip_command("show", "PySide6_Addons"), cwd=PROJECT,
                           capture_output=True, text=True)
    if probe.returncode == 0:
        status("正在精简旧版未使用的界面组件（不影响资料）…")
        cleanup = subprocess.run(pip_command("uninstall", "-y", "PySide6", "PySide6_Addons"),
                                 cwd=PROJECT, capture_output=True, text=True)
        if cleanup.returncode:
            status("本次未能完成体积精简，下次启动会自动重试。")
            return
    LEGACY_ADDON_MARKER.write_text("checked\n", encoding="utf-8")


def launch() -> None:
    executable = venv_python(windowed=(os.name == "nt"))
    active = active_runtime_root()
    env = configure_linux_input_method(os.environ.copy())
    env["PYTHONPATH"] = str(active / "src")
    env["PFW_PROJECT_ROOT"] = str(PROJECT)
    env["PFW_RUNTIME_ROOT"] = str(RUNTIME_ROOT)
    env["PFW_ACTIVE_VERSION"] = active.name if active != PROJECT else "source"
    subprocess.Popen([str(executable), "-m", "personal_file_manager.main"], cwd=active, env=env,
                     start_new_session=(os.name != "nt"))


def notification_mode() -> int:
    """Dependency-free Linux fallback using standard desktop notifications and xmessage."""
    def status(text: str) -> None:
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", "个人文件工作台", text], check=False)
    try:
        status("正在检查并准备运行环境，首次启动可能需要几分钟…")
        prepare(status); launch(); status("工作台已启动")
        return 0
    except Exception as exc:
        status("启动失败，需要处理一个问题")
        if shutil.which("xmessage"):
            subprocess.run(["xmessage", "-center", "-title", "个人文件工作台无法启动", str(exc)], check=False)
        else:
            print(str(exc), file=sys.stderr)
        return 2


def main() -> int:
    try:
        import tkinter as tk
        from tkinter import messagebox, ttk
    except ImportError:
        if os.name != "nt": return notification_mode()
        print("Windows 图形启动组件不可用。请重新安装带 Tcl/Tk 的 Python 3.12。", file=sys.stderr)
        return 2
    root = tk.Tk(); root.title("个人文件工作台"); root.geometry("470x190"); root.resizable(False, False)
    try: root.iconname("个人文件工作台")
    except Exception: pass
    title = tk.Label(root, text="正在准备个人文件工作台", font=("Microsoft YaHei UI", 16, "bold"))
    title.pack(pady=(30, 12)); status_var = tk.StringVar(value="正在检查运行环境…")
    tk.Label(root, textvariable=status_var, font=("Microsoft YaHei UI", 10), fg="#52605b").pack(pady=4)
    progress = ttk.Progressbar(root, mode="indeterminate", length=370); progress.pack(pady=15); progress.start(12)

    def set_status(text: str) -> None: root.after(0, status_var.set, text)
    def worker() -> None:
        try:
            prepare(set_status); set_status("准备完成，正在打开…"); launch(); root.after(500, root.destroy)
        except Exception as exc:
            root.after(0, lambda: (progress.stop(), messagebox.showerror("无法启动", str(exc)), root.destroy()))
    threading.Thread(target=worker, daemon=True).start(); root.mainloop(); return 0


if __name__ == "__main__": raise SystemExit(main())

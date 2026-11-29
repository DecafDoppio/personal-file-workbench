from __future__ import annotations

"""Dependency-free graphical installer for optional, heavyweight features.

The settings page may launch this file with the existing virtual-environment
Python.  It intentionally has no PySide dependency so it can also repair a
partially installed feature.
"""

import hashlib
import argparse
import subprocess
import threading
from pathlib import Path

try:
    from scripts import launcher
except ImportError:  # Direct execution from the scripts directory.
    import launcher  # type: ignore[no-redef]


FEATURES = {
    "print": ("打印与归档", launcher.PROJECT / "requirements-print.txt"),
    "scan": ("摄像头扫码", launcher.PROJECT / "requirements-scan.txt"),
}


def feature_marker(name: str) -> Path:
    return launcher.VENV / f".pfw-feature-{name}.sha256"


def feature_digest(name: str) -> str:
    try:
        requirement = FEATURES[name][1]
    except KeyError as exc:
        raise ValueError(f"未知功能：{name}") from exc
    return hashlib.sha256(requirement.read_bytes()).hexdigest()


def feature_is_ready(name: str) -> bool:
    marker = feature_marker(name)
    digest = feature_digest(name)
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == digest:
        return True
    if not launcher.venv_is_ready():
        return False
    requirement = FEATURES[name][1]
    result = subprocess.run(
        launcher.pip_command("install", "--dry-run", "--no-index", "-r", str(requirement)),
        cwd=launcher.PROJECT, capture_output=True, text=True,
    )
    if result.returncode == 0:
        marker.write_text(digest, encoding="utf-8")
        return True
    return False


def install_feature(name: str, status=lambda _text: None) -> None:
    if not launcher.venv_is_ready():
        raise RuntimeError("请先双击启动一次个人文件工作台，再安装可选功能。")
    title, requirement = FEATURES[name]
    status(f"正在安装：{title}…")
    result = subprocess.run(launcher.pip_command("install", "-r", str(requirement)),
                            cwd=launcher.PROJECT, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{title}安装失败，请检查网络后重试。\n\n"
                           + (result.stderr or result.stdout)[-1800:])
    feature_marker(name).write_text(feature_digest(name), encoding="utf-8")
    status(f"{title}已安装")


def graphical_main() -> int:
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk(); root.title("可选功能管理"); root.geometry("520x330"); root.resizable(False, False)
    tk.Label(root, text="按需安装功能", font=("Microsoft YaHei UI", 17, "bold")).pack(pady=(24, 5))
    tk.Label(root, text="日常文件管理不需要这些大型组件，只在需要时勾选。",
             fg="#66788a").pack(pady=(0, 15))
    selections: dict[str, tk.BooleanVar] = {}
    for name, (title, _) in FEATURES.items():
        ready = feature_is_ready(name)
        value = tk.BooleanVar(value=not ready); selections[name] = value
        suffix = "  已安装" if ready else ""
        tk.Checkbutton(root, text=f"{title}{suffix}", variable=value, anchor="w",
                       font=("Microsoft YaHei UI", 11), width=36).pack(pady=5)
    status_var = tk.StringVar(value="选择后点击‘安装所选功能’")
    tk.Label(root, textvariable=status_var, fg="#527eac").pack(pady=12)
    progress = ttk.Progressbar(root, mode="indeterminate", length=390); progress.pack(pady=4)

    def install() -> None:
        names = [name for name, selected in selections.items() if selected.get()]
        if not names:
            messagebox.showinfo("无需安装", "没有选中需要安装的功能。"); return
        install_button.configure(state="disabled"); progress.start(12)
        def worker() -> None:
            try:
                for name in names:
                    install_feature(name, lambda text: root.after(0, status_var.set, text))
                root.after(0, lambda: messagebox.showinfo("安装完成", "所选功能已安装，重新打开工作台后生效。"))
            except Exception as exc:
                root.after(0, lambda detail=str(exc): messagebox.showerror("安装失败", detail))
            finally:
                root.after(0, lambda: (progress.stop(), install_button.configure(state="normal")))
        threading.Thread(target=worker, daemon=True).start()

    install_button = tk.Button(root, text="安装所选功能", command=install, width=22, height=2)
    install_button.pack(pady=12); root.mainloop(); return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="个人文件工作台可选功能安装器")
    parser.add_argument("--install", nargs="+", choices=tuple(FEATURES))
    args = parser.parse_args(argv)
    if args.install:
        try:
            for name in args.install:
                if feature_is_ready(name):
                    print(f"{FEATURES[name][0]}已安装，直接复用")
                else:
                    install_feature(name, print)
            return 0
        except Exception as exc:
            print(str(exc), file=__import__("sys").stderr)
            return 2
    return graphical_main()


if __name__ == "__main__":
    raise SystemExit(main())

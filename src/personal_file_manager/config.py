from __future__ import annotations

import json
import os
import platform
from copy import deepcopy
from pathlib import Path
from typing import Any


DEFAULT_CONFIG: dict[str, Any] = {
    "schema_version": 1,
    "library_roots": {"windows": "", "linux": ""},
    "shared_data": "",
    "show_hidden": False,
    "pinned_folders": [],
    "ui": {"language": "zh-CN", "theme": "light"},
    "webdav": {"url": "", "username": "", "archive_root": "", "certificate_root": ""},
}


def _merge_defaults(current: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(current)
    for key, value in defaults.items():
        if key not in result:
            result[key] = deepcopy(value)
        elif isinstance(value, dict) and isinstance(result[key], dict):
            result[key] = _merge_defaults(result[key], value)
    return result


class AppConfig:
    def __init__(self, shared_data: Path):
        self.shared_data = shared_data.resolve()
        self.path = self.shared_data / "config.json"
        self.data: dict[str, Any] = {}

    def load(self) -> dict[str, Any]:
        self.shared_data.mkdir(parents=True, exist_ok=True)
        current: dict[str, Any] = {}
        if self.path.exists():
            try:
                current = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"配置文件损坏：{self.path}") from exc
        self.data = _merge_defaults(current, DEFAULT_CONFIG)
        self.data["shared_data"] = str(self.shared_data)
        self.save()
        return self.data

    def save(self) -> None:
        temp = self.path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.path)

    def library_root(self) -> Path:
        key = "windows" if os.name == "nt" else "linux"
        value = self.data.get("library_roots", {}).get(key, "")
        if not value:
            raise RuntimeError(f"尚未配置 {key} 资料库根目录")
        return Path(value).resolve()


def platform_key() -> str:
    return "windows" if os.name == "nt" else "linux"


def is_mount_read_only(path: Path) -> bool:
    """Conservative read-only check; never attempts to remount anything."""
    if not path.exists() or not os.access(path, os.R_OK):
        return True
    if not os.access(path, os.W_OK):
        return True
    if os.name != "nt":
        try:
            best_mount = Path("/")
            best_options = ""
            for line in Path("/proc/mounts").read_text(encoding="utf-8").splitlines():
                fields = line.split()
                if len(fields) < 4:
                    continue
                mount = Path(fields[1].replace("\\040", " "))
                try:
                    path.relative_to(mount)
                except ValueError:
                    continue
                if len(mount.parts) >= len(best_mount.parts):
                    best_mount, best_options = mount, fields[3]
            return "ro" in best_options.split(",")
        except OSError:
            return True
    return False


def platform_description() -> str:
    return f"{platform.system()} {platform.machine()} / Python {platform.python_version()}"

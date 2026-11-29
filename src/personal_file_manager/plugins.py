from __future__ import annotations

import json
import os
from pathlib import Path

from .contracts import PluginManifest, SafetyError


class PluginRegistry:
    """Manifest-only registry reserved for phase two; it never imports plugin code while indexing."""

    API_VERSION = 1

    def load_manifest(self, path: Path) -> PluginManifest:
        data = json.loads(path.read_text(encoding="utf-8"))
        manifest = PluginManifest(
            plugin_id=data["plugin_id"], name=data["name"], version=data["version"],
            api_version=int(data["api_version"]), platforms=tuple(data["platforms"]),
            permissions=tuple(data.get("permissions", [])),
        )
        if manifest.api_version != self.API_VERSION:
            raise SafetyError("插件 API 版本不兼容")
        current = "windows" if os.name == "nt" else "linux"
        if current not in manifest.platforms:
            raise SafetyError("插件不支持当前平台")
        return manifest


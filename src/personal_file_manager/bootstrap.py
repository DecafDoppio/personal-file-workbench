from __future__ import annotations

import json
import os
from pathlib import Path


def default_bootstrap_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "PersonalFileWorkbench" / "bootstrap.json"


class BootstrapSettings:
    """Small local pointer only; personal state remains in the selected shared-data directory."""

    def __init__(self, path: Path | None = None):
        self.path = (path or default_bootstrap_path()).resolve()

    def load(self) -> dict[str, str]:
        if not self.path.exists(): return {}
        try: return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): return {}

    def save(self, shared_data: Path) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"shared_data": str(shared_data.resolve())}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)


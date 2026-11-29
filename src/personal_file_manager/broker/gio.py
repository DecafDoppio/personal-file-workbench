from __future__ import annotations

import subprocess
from pathlib import Path

from .base import BrokerBackend


class GioBackend(BrokerBackend):
    """Linux/DDE backend using the desktop's GIO service for byte operations."""

    def __init__(self, runner=subprocess.run):
        self.runner = runner

    def _run(self, *args: str) -> None:
        self.runner(["gio", *args], check=True, capture_output=True, text=True)

    def copy(self, source: Path, destination: Path) -> None:
        self._run("copy", str(source), str(destination))

    def move(self, source: Path, destination: Path) -> None:
        self._run("move", str(source), str(destination))

    def mkdir(self, destination: Path) -> None:
        self._run("mkdir", str(destination))

    def system_trash(self, path: Path) -> None:
        self._run("trash", str(path))


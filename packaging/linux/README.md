# Linux / Deepin packaging

Target: Python 3.12 + PySide6. Byte-changing file operations are delegated to the desktop GIO service.
Package the application runtime into a versioned directory; never include `shared-data` in an update archive.

Use `PySide6-Essentials`, not the full `PySide6` meta-package. Build the daily runtime from
`requirements.txt`; ship printing/archive and `opencv-python-headless` as separate optional feature
packs. Do not collect Qt WebEngine, 3D, Charts, Multimedia or PDF modules. Retain the QML modules used
by QtQuick Controls/Layout/Window and the Chinese Qt base translation. Strip copied ELF binaries only
in the staged runtime, never in the development environment.

Suggested first artifact: AppImage or Deepin-compatible `.deb`, with `gio` declared as a runtime
dependency. Keep `shared-data`, `.venv`, `.dev`, tests, caches and update backups out of the artifact.

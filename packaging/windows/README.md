# Windows packaging

Target: Python 3.12 x64 + PySide6-Essentials + PyInstaller. The application bundle installs under a versioned
`runtime/releases/<version>` directory. `shared-data` must remain outside the bundle. The production
IFileOperation COM broker is separately signed, installed and updated only after an extra permission prompt.

Build from `requirements.txt`; do not install the full PySide6 meta-package. Printing/archive and
camera scan are separate optional feature packs. Exclude `.venv`, `.dev`, tests, caches, Qt WebEngine,
3D, Charts, Multimedia and PDF. Keep the QtQuick Controls/Layout/Window QML modules actually imported
by the UI. Build from a clean staging environment so an old Addons wheel cannot leak into the artifact.

Suggested build command after installing build dependencies:

`pyinstaller --noconfirm --windowed --name PersonalFileWorkbench src/personal_file_manager/main.py`

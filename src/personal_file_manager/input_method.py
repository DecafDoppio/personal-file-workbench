from __future__ import annotations

import os
import shutil
from collections.abc import MutableMapping
from pathlib import Path


def configure_application_input_method(
    environment: MutableMapping[str, str] | None = None,
    platform_name: str | None = None,
    cache_root: Path | None = None,
    plugin_candidates: tuple[Path, ...] | None = None,
) -> str:
    """Select the safest available Fcitx connection before Qt is imported.

    Deepin's system Fcitx Qt plugin uses private system-Qt symbols and cannot be
    loaded into the Qt bundled with PySide.  Qt's direct IBus and XIM paths also
    fail to establish a usable context on this desktop.  Fcitx exposes a portal
    IBus service which works with PySide's bundled IBus plugin on X11 and Wayland.
    A native plugin remains available only as an explicit diagnostic override.

    This deliberately lives in the application package instead of only in the
    desktop launcher: updates, command-line starts and alternate shortcuts all
    reach this code before PySide6 is imported.
    """
    values = environment if environment is not None else os.environ
    system = platform_name if platform_name is not None else os.name
    if system == "nt":
        return values.get("QT_IM_MODULE", "")

    markers = " ".join(
        values.get(name, "")
        for name in ("QT_IM_MODULE", "GTK_IM_MODULE", "XMODIFIERS")
    ).casefold()
    if "fcitx" not in markers:
        return values.get("QT_IM_MODULE", "")

    default_bridge = "ibus"
    requested = values.get("PFW_QT_IM_MODULE", default_bridge).strip().casefold() or default_bridge
    if requested != "fcitx":
        values["QT_IM_MODULE"] = requested
        if requested == "ibus":
            values.setdefault("IBUS_USE_PORTAL", "1")
        return requested

    candidates = plugin_candidates or tuple(
        Path("/usr/lib").glob(
            "*/qt6/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so"
        )
    )
    source = next((path for path in candidates if path.is_file()), None)
    if source is None:
        # The bundled IBus module remains a usable fallback on distributions
        # which do not package the native Qt frontend.
        values["QT_IM_MODULE"] = "ibus"
        return "ibus"

    try:
        if cache_root is None:
            base = Path(values.get("XDG_CACHE_HOME") or (Path.home() / ".cache"))
            cache_root = base / "personal-file-workbench" / "qt-plugins"
        destination_dir = cache_root / "platforminputcontexts"
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = destination_dir / source.name
        if not destination.exists() or destination.stat().st_size != source.stat().st_size:
            shutil.copy2(source, destination)
        existing = values.get("QT_PLUGIN_PATH", "")
        roots = [str(cache_root)]
        if existing:
            roots.append(existing)
        values["QT_PLUGIN_PATH"] = os.pathsep.join(roots)
        values["QT_IM_MODULE"] = "fcitx"
        return "fcitx"
    except OSError:
        values["QT_IM_MODULE"] = "ibus"
        return "ibus"

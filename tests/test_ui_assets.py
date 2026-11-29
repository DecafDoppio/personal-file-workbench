from __future__ import annotations

import fnmatch
import re
import struct
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from scripts.create_linux_shortcut import create_shortcut


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = PROJECT_ROOT / "src" / "personal_file_manager"
ASSETS = PACKAGE_ROOT / "assets"
ICONS = ASSETS / "icons"

EXPECTED_ICONS = {
    "circle-help.svg",
    "file-archive.svg",
    "file-audio.svg",
    "file-image.svg",
    "file-pdf.svg",
    "file-spreadsheet.svg",
    "file-text.svg",
    "file-video.svg",
    "file.svg",
    "folder.svg",
    "history.svg",
    "house.svg",
    "nav-circle-help.svg",
    "nav-history.svg",
    "nav-house.svg",
    "nav-id-card.svg",
    "nav-printer.svg",
    "nav-settings.svg",
    "nav-star.svg",
    "nav-trash-2.svg",
    "pin.svg",
    "presentation.svg",
    "printer.svg",
    "settings.svg",
    "star.svg",
    "trash-2.svg",
}


def test_offline_lucide_icon_set_is_complete_and_self_contained():
    actual = {path.name for path in ICONS.glob("*.svg")}
    assert actual == EXPECTED_ICONS

    for path in ICONS.glob("*.svg"):
        source = path.read_text(encoding="utf-8")
        assert source.lstrip().startswith("<svg")
        assert "currentColor" not in source
        assert re.search(r'stroke="#[0-9A-Fa-f]{6}"', source)
        assert "<script" not in source.casefold()
        assert "<image" not in source.casefold()
        assert "href=" not in source.casefold()
        assert "url(" not in source.casefold()
        external_urls = re.findall(r"https?://[^\"'\s>]+", source)
        assert external_urls in ([], ["http://www.w3.org/2000/svg"])

    type_colors = {
        re.search(r'stroke="(#[0-9A-Fa-f]{6})"', (ICONS / name).read_text(encoding="utf-8")).group(1)
        for name in ("file-text.svg", "file-pdf.svg", "file-spreadsheet.svg", "presentation.svg",
                     "file-image.svg", "file-audio.svg", "file-video.svg", "file-archive.svg")
    }
    assert len(type_colors) >= 6


def test_lucide_license_is_shipped_with_both_required_notices():
    license_text = (ICONS / "LICENSE").read_text(encoding="utf-8")
    assert "ISC License" in license_text
    assert "The MIT License (MIT)" in license_text
    assert "Lucide Icons and Contributors" in license_text
    assert "Cole Bemis" in license_text


def test_blue_application_icon_is_a_real_square_png():
    data = (ASSETS / "app-icon-blue.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    assert width == height
    assert width >= 256


def test_windows_blue_shortcut_icon_is_packaged_and_launcher_creates_link():
    icon = ASSETS / "app-icon-blue.ico"
    assert icon.read_bytes()[:4] == b"\x00\x00\x01\x00"
    launcher = (PROJECT_ROOT / "启动个人文件工作台.vbs").read_text(encoding="utf-8-sig")
    assert "CreateShortcut(shortcutPath)" in launcher
    assert "app-icon-blue.ico" in launcher
    assert "shortcut.IconLocation" in launcher


def test_all_ui_assets_are_covered_by_setuptools_package_data():
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = pyproject["tool"]["setuptools"]["package-data"]["personal_file_manager"]

    required = [ASSETS / "app-icon-blue.png", ASSETS / "app-icon-blue.ico", ICONS / "LICENSE"]
    required.extend(sorted(ICONS.glob("*.svg")))
    for path in required:
        relative = path.relative_to(PACKAGE_ROOT).as_posix()
        assert any(fnmatch.fnmatch(relative, pattern) for pattern in patterns), relative


def test_every_literal_qml_asset_reference_resolves_locally():
    qml_root = PACKAGE_ROOT / "qml"
    references: list[tuple[Path, str]] = []
    for qml_path in qml_root.glob("*.qml"):
        source = qml_path.read_text(encoding="utf-8")
        for reference in re.findall(r"(?:\.\./)?assets/[A-Za-z0-9_./-]+", source):
            references.append((qml_path, reference))

    assert references, "QML should reference packaged local UI assets"
    for qml_path, reference in references:
        resolved = (qml_path.parent / reference).resolve()
        assert resolved.is_relative_to(PACKAGE_ROOT.resolve())
        if reference.endswith("/"):
            assert resolved.is_dir(), f"missing QML asset directory: {reference}"
        else:
            assert resolved.is_file(), f"missing QML asset: {reference}"


def test_deepin_shortcut_uses_blue_icon_and_launcher_in_the_current_checkout(tmp_path):
    checkout = tmp_path / "我的 工作台"
    template_path = Path("packaging/linux/personal-file-workbench.desktop.in")
    template = checkout / template_path
    template.parent.mkdir(parents=True)
    template.write_bytes((PROJECT_ROOT / template_path).read_bytes())
    shortcut = create_shortcut(checkout).read_text(encoding="utf-8")
    icon_line = next(line for line in shortcut.splitlines() if line.startswith("Icon="))
    exec_line = next(line for line in shortcut.splitlines() if line.startswith("Exec="))
    icon = checkout / ASSETS.relative_to(PROJECT_ROOT) / "app-icon-blue.png"
    launcher = checkout / "scripts/launcher.py"
    assert icon_line == f"Icon={icon.resolve().as_posix()}"
    assert exec_line == f'Exec=python3 "{launcher.resolve().as_posix()}"'
    assert shortcut.rstrip().endswith("StartupNotify=true")


def test_workbench_qml_compiles_with_the_installed_qt(monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    check_qml = """
import sys
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine

app = QGuiApplication([])
engine = QQmlEngine()
for path in sys.argv[1:]:
    component = QQmlComponent(engine, QUrl.fromLocalFile(path))
    assert component.isReady(), component.errorString()
"""
    screens = [PACKAGE_ROOT / "qml" / screen for screen in ("Setup.qml", "Main.qml")]
    result = subprocess.run(
        [sys.executable, "-c", check_qml, *map(str, screens)],
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_main_qml_uses_gray_navigation_and_subtle_blue_green_background():
    source = (PACKAGE_ROOT / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert 'function navIcon(name)' in source
    assert all('stroke="#46515C"' in path.read_text(encoding="utf-8") for path in ICONS.glob("nav-*.svg"))
    assert 'GradientStop { position: 0; color: "#EEF5FC" }' in source
    assert 'GradientStop { position: 1; color: "#EEF9F3" }' in source
    assert 'parent.hovered ? "#F0F1F2"' in source
    assert 'HoverHandler { id: fileHover }' in source
    assert 'source: modelData.iconSource' in source
    assert 'model: workbench.scanLookupRows' in source
    assert 'text: modelData.network' in source
    assert 'onDoubleTapped' not in source[source.index('id: scanDetailList'):source.index('visible: workbench.scanLookupRows.length === 0')]


def test_certificate_calling_page_exposes_encryption_watermark_and_size_limit_controls():
    source = (PACKAGE_ROOT / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert 'text: "证照调用"' in source
    assert "workbench.addCertificate" in source
    assert "workbench.previewCertificateExport" in source
    assert "本地密钥自动管理" not in source
    assert "component ChineseTextField: TextField" in source
    assert "inputMethodHints: Qt.ImhNone" in source
    assert "leftPadding: 14" in source
    assert "focusPolicy: Qt.NoFocus" in source
    assert 'model: ["300 KB", "500 KB", "1 MB", "2 MB", "5 MB"]' in source
    assert "最小 28、最大 64 像素" in source
    assert "30°" in source and "4–6 次" in source
    assert "workbench.webDavCertificateFolder" in source
    assert "workbench.saveWebDavTargets" in source

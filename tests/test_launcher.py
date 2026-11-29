from pathlib import Path
from types import SimpleNamespace

import scripts.launcher as launcher
import scripts.feature_installer as feature_installer


def test_launcher_paths_and_digest_are_stable():
    assert launcher.REQUIREMENTS.name == "requirements.txt"
    assert len(launcher.requirements_digest()) == 64
    assert launcher.venv_python().name in {"python", "python.exe"}
    requirements = launcher.REQUIREMENTS.read_text(encoding="utf-8")
    project_requirements = (launcher.PROJECT / "requirements.txt").read_text(encoding="utf-8")
    assert "PySide6-Essentials" in requirements
    assert "PySide6-Essentials==6.8.0.2" in project_requirements
    assert "PySide6>=" not in requirements
    assert "opencv" not in requirements


def test_dual_boot_virtual_environments_are_platform_specific(tmp_path):
    assert launcher.platform_venv("posix", {}, tmp_path) == (
        tmp_path / ".cache" / "personal-file-workbench" / "venv-py312"
    )
    assert launcher.platform_venv("nt", {}, tmp_path) == (
        tmp_path / "AppData" / "Local" / "PersonalFileWorkbench" / "venv-py312"
    )


def test_fcitx_plugin_is_exposed_without_loading_all_system_qt_plugins(tmp_path):
    source = tmp_path / "system" / "libfcitx5platforminputcontextplugin.so"
    source.parent.mkdir(); source.write_bytes(b"synthetic-fcitx-plugin")
    plugin_root = tmp_path / "private-plugins"
    environment = {
        "QT_IM_MODULE": "fcitx", "QT_PLUGIN_PATH": "/existing/plugins",
        "PFW_QT_IM_MODULE": "fcitx",
    }

    result = launcher.configure_linux_input_method(
        environment, plugin_root, (source,), platform_name="posix"
    )

    copied = plugin_root / "platforminputcontexts" / source.name
    assert copied.read_bytes() == source.read_bytes()
    assert result["QT_PLUGIN_PATH"].split(__import__("os").pathsep) == [
        str(plugin_root), "/existing/plugins"
    ]


def test_deepin_desktop_fcitx_markers_use_private_native_plugin(tmp_path):
    source = tmp_path / "system" / "libfcitx5platforminputcontextplugin.so"
    source.parent.mkdir(); source.write_bytes(b"synthetic-fcitx-plugin")
    environment = {
        "GTK_IM_MODULE": "fcitx", "XMODIFIERS": "@im=fcitx", "DISPLAY": ":0",
        "PFW_QT_IM_MODULE": "fcitx",
    }

    result = launcher.configure_linux_input_method(
        environment, tmp_path / "private-plugins", (source,), platform_name="posix"
    )

    assert result["QT_IM_MODULE"] == "fcitx"
    assert result["QT_PLUGIN_PATH"] == str(tmp_path / "private-plugins")


def test_deepin_x11_launcher_defaults_to_portal_ibus():
    environment = {"GTK_IM_MODULE": "fcitx", "XMODIFIERS": "@im=fcitx", "DISPLAY": ":0"}

    result = launcher.configure_linux_input_method(environment, platform_name="posix")

    assert result["QT_IM_MODULE"] == "ibus"
    assert result["IBUS_USE_PORTAL"] == "1"
    assert "QT_PLUGIN_PATH" not in result


def test_active_runtime_uses_valid_pointer_and_falls_back_safely(tmp_path):
    runtime = tmp_path / ".runtime"
    assert launcher.active_runtime_root(runtime) == launcher.PROJECT
    release = runtime / "releases" / "0.2.0"
    (release / "src" / "personal_file_manager").mkdir(parents=True)
    (release / "src" / "personal_file_manager" / "main.py").write_text("", encoding="utf-8")
    runtime.mkdir(exist_ok=True)
    (runtime / "versions.json").write_text('{"current":"0.2.0"}', encoding="utf-8")
    assert launcher.active_runtime_root(runtime) == release.resolve()


def test_windows_vbscript_is_ascii_safe_for_script_host():
    source = (Path(__file__).resolve().parents[1] / "启动个人文件工作台.vbs").read_bytes()
    source.decode("ascii")
    assert b"scripts\\launcher.py" in source


def test_notification_fallback_can_prepare_and_launch(monkeypatch):
    events = []
    monkeypatch.setattr(launcher, "prepare", lambda status: events.append("prepared"))
    monkeypatch.setattr(launcher, "launch", lambda: events.append("launched"))
    monkeypatch.setattr(launcher.shutil, "which", lambda _: None)
    assert launcher.notification_mode() == 0
    assert events == ["prepared", "launched"]


def test_incomplete_venv_is_not_considered_ready(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "VENV", tmp_path / "broken")
    (launcher.VENV / "bin").mkdir(parents=True)
    assert launcher.venv_is_ready() is False


def test_installed_requirements_are_checked_without_network(monkeypatch):
    calls = []
    class Result:
        returncode = 0
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda command, **kwargs: (calls.append((command, kwargs)) or Result()),
    )

    assert launcher.installed_requirements_satisfy()
    command, kwargs = calls[0]
    assert "--dry-run" in command
    assert "--no-index" in command
    assert str(launcher.REQUIREMENTS) in command
    assert kwargs["capture_output"] is True


def test_deepin_wrapped_ensurepip_error_is_detected():
    detail = "The virtual environment failed because ensurepip is not\navailable."
    assert launcher.is_missing_ensurepip(detail)


def test_graphical_repair_installs_deepin_venv_package(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(launcher, "VENV", tmp_path / "venv")
    monkeypatch.setattr(launcher.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []
    class Result:
        def __init__(self, code, stdout=""): self.returncode=code; self.stdout=stdout; self.stderr=""
    results = iter([Result(1, "ensurepip is not\navailable"), Result(0), Result(0)])
    def fake_run(command, **kwargs): calls.append(command); return next(results)
    monkeypatch.setattr(launcher.subprocess, "run", fake_run)
    launcher.create_venv_with_graphical_repair(lambda _: None)
    assert ["pkexec", "apt-get", "install", "-y", "python3.12-venv"] in calls


def test_legacy_qt_addons_are_removed_once_without_touching_venv(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "VENV", tmp_path / "venv")
    monkeypatch.setattr(launcher, "LEGACY_ADDON_MARKER", tmp_path / "venv" / ".checked")
    launcher.VENV.mkdir()
    calls = []
    class Result:
        returncode = 0; stdout = ""; stderr = ""
    monkeypatch.setattr(launcher.subprocess, "run", lambda command, **kwargs: (calls.append(command) or Result()))
    launcher.remove_legacy_qt_addons(lambda _: None)
    assert any("uninstall" in command and "PySide6_Addons" in command for command in calls)
    assert launcher.LEGACY_ADDON_MARKER.is_file()
    calls.clear(); launcher.remove_legacy_qt_addons(lambda _: None)
    assert calls == []
    assert launcher.VENV.is_dir()


def test_optional_features_have_separate_requirement_files_and_markers(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "VENV", tmp_path / "venv")
    launcher.VENV.mkdir()
    assert set(feature_installer.FEATURES) == {"print", "scan"}
    assert feature_installer.FEATURES["print"][1].name == "requirements-print.txt"
    assert feature_installer.FEATURES["scan"][1].name == "requirements-scan.txt"
    assert len(feature_installer.feature_digest("print")) == 64
    assert not feature_installer.feature_is_ready("print")
    feature_installer.feature_marker("print").write_text(
        feature_installer.feature_digest("print"), encoding="utf-8"
    )
    assert feature_installer.feature_is_ready("print")


def test_feature_installer_uses_only_selected_requirement_file(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "VENV", tmp_path / "venv")
    launcher.VENV.mkdir()
    monkeypatch.setattr(launcher, "venv_is_ready", lambda: True)
    calls = []
    class Result:
        returncode = 0; stdout = ""; stderr = ""
    monkeypatch.setattr(feature_installer.subprocess, "run",
                        lambda command, **kwargs: (calls.append(command) or Result()))
    feature_installer.install_feature("scan")
    assert len(calls) == 1
    assert str(feature_installer.FEATURES["scan"][1]) in calls[0]
    assert feature_installer.feature_is_ready("scan")

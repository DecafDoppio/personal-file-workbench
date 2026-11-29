from personal_file_manager.input_method import configure_application_input_method


def test_deepin_fcitx_uses_private_native_plugin_before_qt_import(tmp_path):
    source = tmp_path / "system" / "libfcitx5platforminputcontextplugin.so"
    source.parent.mkdir()
    source.write_bytes(b"native-fcitx")
    plugin_root = tmp_path / "plugins"
    environment = {
        "GTK_IM_MODULE": "fcitx",
        "XMODIFIERS": "@im=fcitx",
        "DISPLAY": ":0",
        "PFW_QT_IM_MODULE": "fcitx",
    }

    selected = configure_application_input_method(
        environment, platform_name="posix", cache_root=plugin_root,
        plugin_candidates=(source,),
    )

    assert selected == "fcitx"
    assert environment["QT_IM_MODULE"] == "fcitx"
    assert environment["QT_PLUGIN_PATH"] == str(plugin_root)
    assert (plugin_root / "platforminputcontexts" / source.name).read_bytes() == b"native-fcitx"


def test_explicit_input_method_override_is_preserved():
    environment = {
        "GTK_IM_MODULE": "fcitx",
        "PFW_QT_IM_MODULE": "ibus",
    }

    selected = configure_application_input_method(environment, platform_name="posix")

    assert selected == "ibus"
    assert environment["QT_IM_MODULE"] == "ibus"


def test_deepin_x11_defaults_to_portal_ibus_without_loading_system_qt_plugins():
    environment = {
        "DISPLAY": ":0",
        "GTK_IM_MODULE": "fcitx",
        "XMODIFIERS": "@im=fcitx",
    }

    selected = configure_application_input_method(environment, platform_name="posix")

    assert selected == "ibus"
    assert environment["QT_IM_MODULE"] == "ibus"
    assert environment["IBUS_USE_PORTAL"] == "1"
    assert "QT_PLUGIN_PATH" not in environment


def test_missing_native_plugin_falls_back_to_ibus(tmp_path):
    environment = {"GTK_IM_MODULE": "fcitx"}

    selected = configure_application_input_method(
        environment, platform_name="posix", plugin_candidates=(tmp_path / "missing.so",),
    )

    assert selected == "ibus"


def test_windows_environment_is_not_changed():
    environment = {"GTK_IM_MODULE": "fcitx"}

    assert configure_application_input_method(environment, platform_name="nt") == ""
    assert "QT_IM_MODULE" not in environment

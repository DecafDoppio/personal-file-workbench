from pathlib import Path

import pytest

from personal_file_manager.contracts import SafetyError
from personal_file_manager.update_package import build_package
from personal_file_manager.updater import LocalUpdater
from .helpers import write


def test_build_update_package_round_trip(tmp_path: Path):
    source = tmp_path / "runtime"; shared = tmp_path / "shared"; install = tmp_path / "install"
    source.mkdir(); shared.mkdir(); write(source / "app" / "main.py", b"print('synthetic')")
    package = build_package(source, tmp_path / "update.zip", "1.2.3", b"key", "linux", "x86_64")
    verified = LocalUpdater(install, shared, b"key", "linux", "x86_64").verify(package)
    assert verified.manifest["version"] == "1.2.3"


def test_builder_rejects_shared_data_content(tmp_path: Path):
    source = tmp_path / "runtime"; source.mkdir(); write(source / "shared-data" / "config.json")
    with pytest.raises(SafetyError): build_package(source, tmp_path / "bad.zip", "1", b"key")

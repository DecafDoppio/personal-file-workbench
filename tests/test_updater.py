from __future__ import annotations

import hashlib
import hmac
import json
import zipfile
from pathlib import Path

import pytest

from personal_file_manager.contracts import SafetyError
from personal_file_manager.updater import LocalUpdater


KEY = b"synthetic-test-key"


def make_package(path: Path, updater: LocalUpdater, *, version="2.0", system=None, arch=None,
                 file_name="app.py", content=b"print('ok')", bad_hash=False, bad_signature=False):
    digest = hashlib.sha256(content).hexdigest()
    manifest = {
        "version": version, "platform": system or updater.system_name,
        "architecture": arch or updater.architecture, "min_compatible_version": "1.0",
        "data_version": 1, "files": [{"path": file_name, "sha256": "0" * 64 if bad_hash else digest}],
        "migrations": [], "notes": "synthetic", "broker_upgrade": False,
    }
    signature = hmac.new(KEY, updater.canonical_manifest(manifest), hashlib.sha256).hexdigest()
    manifest["signature"] = "bad" if bad_signature else signature
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        archive.writestr(file_name, content)
    return path


def env(tmp_path: Path):
    shared = tmp_path / "shared"; runtime = tmp_path / "runtime"; shared.mkdir()
    (shared / "config.json").write_text('{"preserve":true}', encoding="utf-8")
    (shared / "state.sqlite3").write_bytes(b"state")
    return shared, runtime, LocalUpdater(runtime, shared, KEY, "linux", "x86_64")


def test_corrupt_wrong_platform_hash_signature_and_protected_path(tmp_path: Path):
    shared, runtime, updater = env(tmp_path)
    broken = tmp_path / "broken.zip"; broken.write_bytes(b"no")
    with pytest.raises(SafetyError): updater.verify(broken)
    with pytest.raises(SafetyError): updater.verify(make_package(tmp_path / "platform.zip", updater, system="windows"))
    with pytest.raises(SafetyError): updater.verify(make_package(tmp_path / "hash.zip", updater, bad_hash=True))
    with pytest.raises(SafetyError): updater.verify(make_package(tmp_path / "sig.zip", updater, bad_signature=True))
    with pytest.raises(SafetyError): updater.verify(make_package(tmp_path / "protected.zip", updater, file_name="shared-data/config.json"))
    with pytest.raises(SafetyError): updater.verify(make_package(tmp_path / "vault.zip", updater, file_name="certificates/original.pfwc"))
    with pytest.raises(SafetyError): updater.verify(make_package(tmp_path / "version.zip", updater, version="../../escape"))


def test_migration_and_startup_failure_do_not_switch(tmp_path: Path):
    shared, runtime, updater = env(tmp_path)
    verified = updater.verify(make_package(tmp_path / "ok.zip", updater))
    def bad_migration(_): raise RuntimeError("migration failed")
    with pytest.raises(RuntimeError): updater.install(verified, bad_migration, lambda _: True)
    assert not updater.pointer.exists() and (shared / "config.json").read_text() == '{"preserve":true}'
    verified2 = updater.verify(make_package(tmp_path / "ok2.zip", updater, version="2.1"))
    with pytest.raises(RuntimeError): updater.install(verified2, lambda _: None, lambda _: False)
    assert not updater.pointer.exists() and (shared / "state.sqlite3").read_bytes() == b"state"


def test_install_and_program_rollback_preserve_current_data(tmp_path: Path):
    shared, runtime, updater = env(tmp_path)
    v1 = updater.verify(make_package(tmp_path / "v1.zip", updater, version="1.0"))
    updater.install(v1, lambda _: None, lambda stage: (stage / "app.py").exists())
    v2 = updater.verify(make_package(tmp_path / "v2.zip", updater, version="2.0", content=b"v2"))
    updater.install(v2, lambda _: None, lambda _: True)
    (shared / "config.json").write_text('{"new_state":42}', encoding="utf-8")
    assert updater.rollback_program() == "1.0"
    assert json.loads(updater.pointer.read_text())["current"] == "1.0"
    assert (shared / "config.json").read_text() == '{"new_state":42}'
    assert len(list((shared / "backups").iterdir())) <= 3


def test_runtime_and_shared_data_must_be_isolated(tmp_path: Path):
    shared = tmp_path / "all" / "shared"; shared.mkdir(parents=True)
    with pytest.raises(SafetyError): LocalUpdater(tmp_path / "all", shared, KEY)

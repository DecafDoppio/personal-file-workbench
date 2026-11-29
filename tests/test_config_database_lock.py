import json
from pathlib import Path

import pytest

from personal_file_manager.config import AppConfig
from personal_file_manager.database import StateDatabase
from personal_file_manager.locking import DataLock


def test_config_adds_defaults_and_preserves_unknown(tmp_path: Path):
    shared = tmp_path / "shared"; shared.mkdir()
    (shared / "config.json").write_text(json.dumps({"future": {"x": 1}, "ui": {"theme": "custom"}}), encoding="utf-8")
    data = AppConfig(shared).load()
    assert data["future"] == {"x": 1}
    assert data["ui"]["theme"] == "custom" and data["ui"]["language"] == "zh-CN"


def test_migration_pins_recent_and_lock(tmp_path: Path):
    shared = tmp_path / "shared"; db = StateDatabase(shared)
    assert db.migrate() == 2 and db.migrate() == 2
    db.set_pins(["b", "a"]); assert db.get_pins() == ["b", "a"]
    with db.connect() as conn:
        conn.execute("INSERT INTO operation_log VALUES(?,?,?,?,?)", ("x", "move", "2026", "done", "{}"))
    assert db.recent_operations()[0]["operation_id"] == "x"
    first = DataLock(shared); second = DataLock(shared); first.acquire()
    try:
        with pytest.raises(RuntimeError): second.acquire()
    finally:
        first.release()

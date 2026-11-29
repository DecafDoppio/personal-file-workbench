from pathlib import Path

import pytest

from personal_file_manager.broker.base import FileOperationBroker, PathPolicy
from personal_file_manager.contracts import SafetyError
from personal_file_manager.database import StateDatabase
from personal_file_manager.trash import TrashService
from .helpers import LocalTestBackend, write


def service(tmp_path: Path, backend=None):
    root = tmp_path / "library"; shared = tmp_path / "shared"; root.mkdir(); shared.mkdir(); (shared / "trash").mkdir()
    db = StateDatabase(shared); db.migrate()
    backend = backend or LocalTestBackend()
    broker = FileOperationBroker(PathPolicy(root, shared), backend)
    return root, shared, backend, TrashService(root, shared, db, broker)


def test_put_restores_to_original_and_rejects_conflict_without_renaming(tmp_path: Path):
    root, shared, backend, trash = service(tmp_path)
    original = write(root / "project" / "report.pdf", b"old")
    plan, entries = trash.preview_put([original]); trash.commit_put(plan, entries)
    assert not original.exists() and len(trash.list_entries()) == 1
    write(original, b"new")
    with pytest.raises(FileExistsError, match="原路径已有同名项目"):
        trash.preview_restore(entries[0])
    assert original.read_bytes() == b"new"
    original.unlink()
    restore = trash.preview_restore(entries[0])
    assert restore.items[0].destination == str(original)
    trash.commit_restore(entries[0], restore)
    assert original.read_bytes() == b"old"


def test_restore_skip_and_replace_requires_explicit_prior_trash(tmp_path: Path):
    root, shared, backend, trash = service(tmp_path)
    original = write(root / "a.txt")
    plan, entries = trash.preview_put([original]); trash.commit_put(plan, entries); write(original, b"conflict")
    assert trash.preview_restore(entries[0], "skip") is None
    with pytest.raises(SafetyError): trash.preview_restore(entries[0], "replace")
    conflict_plan, conflict_entries, restore_plan = trash.preview_replace_restore(entries[0])
    trash.commit_replace_restore(entries[0], conflict_plan, conflict_entries, restore_plan)
    assert original.read_bytes() == b"x"
    assert any(item.original_relative_path == "a.txt" for item in trash.list_entries())


def test_empty_requires_two_confirmations_and_uses_system_trash(tmp_path: Path):
    root, shared, backend, trash = service(tmp_path)
    plan, entries = trash.preview_put([write(root / "a.txt")]); trash.commit_put(plan, entries)
    nonce = trash.request_empty_confirmation()
    with pytest.raises(SafetyError): trash.empty_to_system_trash(nonce, "wrong")
    count = trash.empty_to_system_trash(nonce, "确认移入系统回收站")
    assert count == 1 and len(backend.system_trashed) == 1 and trash.list_entries() == []
    assert trash.db.recent_operations(1)[0]["kind"] == "system_trash"


def test_external_and_roots_never_become_empty_target(tmp_path: Path):
    root, shared, backend, trash = service(tmp_path)
    outside = write(tmp_path / "outside.txt")
    with pytest.raises(SafetyError): trash.preview_put([outside])
    with pytest.raises(SafetyError): trash.preview_put([root])

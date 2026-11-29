from pathlib import Path

import pytest

from personal_file_manager.broker.base import FileOperationBroker, PathPolicy
from personal_file_manager.broker.windows import IFileOperationAdapter, WindowsIFileOperationBackend
from personal_file_manager.contracts import OperationItem, OperationKind, OperationPlan, SafetyError
from personal_file_manager.operations import OperationPlanner
from .helpers import LocalTestBackend, make_symlink, write


def env(tmp_path: Path):
    root = tmp_path / "library"; shared = tmp_path / "shared"; outside = tmp_path / "outside"
    root.mkdir(); shared.mkdir(); outside.mkdir(); (shared / "trash").mkdir()
    return root, shared, outside, FileOperationBroker(PathPolicy(root, shared), LocalTestBackend())


def plan(root: Path, kind: OperationKind, item: OperationItem, approved=True):
    return OperationPlan("op", kind, str(root), (item,), "now", approved=approved)


def test_unapproved_and_root_and_outside_refused(tmp_path: Path):
    root, shared, outside, broker = env(tmp_path); source = write(root / "a.txt")
    with pytest.raises(SafetyError): broker.execute(plan(root, OperationKind.MOVE, OperationItem(str(source), str(root / "b.txt")), False))
    with pytest.raises(Exception): broker.execute(plan(root, OperationKind.MOVE, OperationItem(str(root), str(root / "b"))))
    external = write(outside / "x.txt")
    with pytest.raises(Exception): broker.execute(plan(root, OperationKind.MOVE, OperationItem(str(external), str(root / "x.txt"))))


def test_symlink_escape_refused(tmp_path: Path):
    root, _, outside, broker = env(tmp_path)
    target = write(outside / "secret.txt")
    link = root / "link.txt"
    make_symlink(link, target)
    with pytest.raises(Exception): broker.execute(plan(root, OperationKind.MOVE, OperationItem(str(link), str(root / "x.txt"))))


def test_overwrite_refused(tmp_path: Path):
    root, _, _, broker = env(tmp_path)
    source = write(root / "a.txt")
    write(root / "b.txt")
    with pytest.raises(Exception): broker.execute(plan(root, OperationKind.MOVE, OperationItem(str(source), str(root / "b.txt"))))


def test_copy_may_leave_library_only_to_selected_root(tmp_path: Path):
    root, shared, outside, broker = env(tmp_path); source = write(root / "a.txt")
    p = plan(root, OperationKind.COPY, OperationItem(str(source), str(outside / "a.txt")))
    broker.execute(p, copy_destination_root=outside)
    assert (outside / "a.txt").exists()
    evil = tmp_path / "other"; evil.mkdir()
    p2 = plan(root, OperationKind.COPY, OperationItem(str(source), str(evil / "a.txt")))
    with pytest.raises(Exception): broker.execute(p2, copy_destination_root=outside)


def test_source_snapshot_revalidated(tmp_path: Path):
    root, shared, outside, broker = env(tmp_path); source = write(root / "a.txt", mtime=100)
    p = plan(root, OperationKind.MOVE, OperationItem(str(source), str(root / "b.txt"), 100, 1))
    source.write_bytes(b"changed")
    with pytest.raises(Exception): broker.execute(p)


def test_windows_adapter_contract_on_linux():
    import os
    if os.name != "nt":
        with pytest.raises(RuntimeError): IFileOperationAdapter()
    backend = LocalTestBackend()
    adapter = IFileOperationAdapter(backend)
    assert adapter is not None


def test_windows_copy_has_safe_fallback_when_legacy_environment_lacks_pythoncom(tmp_path: Path, monkeypatch):
    source = write(tmp_path / "generated.jpg", b"watermarked")
    destination = tmp_path / "export" / "generated.jpg"; destination.parent.mkdir()
    backend = object.__new__(WindowsIFileOperationBackend)
    missing = ModuleNotFoundError("No module named 'pythoncom'")
    missing.name = "pythoncom"
    monkeypatch.setattr(backend, "_operation", lambda: (_ for _ in ()).throw(missing))

    backend.copy(source, destination)

    assert destination.read_bytes() == b"watermarked"

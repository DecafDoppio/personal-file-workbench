from dataclasses import replace
from pathlib import Path

import pytest

from personal_file_manager.broker.base import FileOperationBroker, PathPolicy
from personal_file_manager.contracts import NamingTemplate, NamingToken, OperationFailure, SafetyError
from personal_file_manager.naming import BatchNamingPlanner, RenameSource, validate_portable_name
from personal_file_manager.operations import OperationPlanner
from .helpers import LocalTestBackend, write


def template() -> NamingTemplate:
    return NamingTemplate((NamingToken("custom", "成果"), NamingToken("version"), NamingToken("sequence")))


def setup_tree(tmp_path: Path):
    root = tmp_path / "library"; shared = tmp_path / "shared"; root.mkdir(); shared.mkdir(); (shared / "trash").mkdir()
    return root, shared


def test_numbering_old_to_new_and_extensions(tmp_path: Path):
    root, _ = setup_tree(tmp_path)
    old = write(root / "old.docx", mtime=100); new = write(root / "new.pdf", mtime=300)
    plan = BatchNamingPlanner(root).preview([RenameSource(new, 300), RenameSource(old, 100)], template(), "项目")
    names = [Path(item.destination).name for item in plan.items]
    assert names == ["成果_V01_01.docx", "成果_V02_02.pdf"]


def test_cross_format_version_group(tmp_path: Path):
    root, _ = setup_tree(tmp_path)
    doc = write(root / "same.docx", mtime=100); pdf = write(root / "same.pdf", mtime=200)
    plan = BatchNamingPlanner(root).preview([RenameSource(doc, 100, "g1"), RenameSource(pdf, 200, "g1")], template(), "项目")
    assert all("V01" in Path(item.destination).name for item in plan.items)


@pytest.mark.parametrize("name", ["CON.txt", "bad?.txt", "tail. ", "NUL", "a<b"])
def test_illegal_names(name: str):
    with pytest.raises(SafetyError): validate_portable_name(name)


def test_case_conflict_and_existing_conflict(tmp_path: Path):
    root, _ = setup_tree(tmp_path)
    first = write(root / "a.txt", mtime=100); second = write(root / "b.TXT", mtime=200)
    collision = NamingTemplate((NamingToken("custom", "Same"),))
    with pytest.raises(SafetyError):
        BatchNamingPlanner(root).preview([RenameSource(first, 100), RenameSource(second, 200)], collision, "p")
    write(root / "成果_V01_01.txt")
    with pytest.raises(SafetyError):
        BatchNamingPlanner(root).preview([RenameSource(first, 100)], template(), "p")


def test_swap_uses_intermediate_names(tmp_path: Path):
    root, shared = setup_tree(tmp_path)
    a = write(root / "a.txt", b"A", 100); b = write(root / "b.txt", b"B", 200)
    from personal_file_manager.contracts import OperationItem, OperationKind, OperationPlan
    plan = OperationPlan("swap", OperationKind.RENAME, str(root), (
        OperationItem(str(a), str(root / "b.txt"), 100, 1),
        OperationItem(str(b), str(root / "a.txt"), 200, 1)), "now", approved=True)
    backend = LocalTestBackend(); FileOperationBroker(PathPolicy(root, shared), backend).execute(plan)
    assert (root / "a.txt").read_bytes() == b"B" and (root / "b.txt").read_bytes() == b"A"
    assert backend.calls[0][2].name.startswith(".__pfw_")


def test_midway_failure_reports_completed_and_pending(tmp_path: Path):
    root, shared = setup_tree(tmp_path)
    a = write(root / "a.txt", mtime=100); b = write(root / "b.txt", mtime=200)
    plan = BatchNamingPlanner(root).preview([RenameSource(a, 100), RenameSource(b, 200)], template(), "p")
    backend = LocalTestBackend(fail_on_call=4)
    with pytest.raises(OperationFailure) as error:
        FileOperationBroker(PathPolicy(root, shared), backend).execute(OperationPlanner.approve(plan))
    assert len(error.value.result.completed) == 1
    assert len(error.value.result.pending) == 1


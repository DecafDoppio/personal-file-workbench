from pathlib import Path

from personal_file_manager.contracts import FileKind
from personal_file_manager.indexer import MetadataIndexer, reorder_pins
from .helpers import make_symlink, write


def test_home_grouping_hidden_search_and_sort(tmp_path: Path):
    root = tmp_path / "library"; root.mkdir()
    (root / "2025.01.02 旧项目").mkdir(); (root / "2026.08.03 新项目").mkdir(); (root / "长期资料").mkdir()
    write(root / "说明.txt", b"not indexed as content", 100)
    write(root / "~$草稿.docx", b"secret needle", 500)
    write(root / "项目ABC.PDF", b"", 300)
    indexer = MetadataIndexer(root)
    home = indexer.home_groups()
    assert [r.name for r in home.dated_projects] == ["2026.08.03 新项目", "2025.01.02 旧项目"]
    assert [r.name for r in home.long_term] == ["长期资料"]
    assert [r.name for r in home.root_files] == ["项目ABC.PDF", "说明.txt"]
    assert [r.name for r in indexer.search("abc")] == ["项目ABC.PDF"]
    assert indexer.search("needle") == []  # proves no full-text search
    assert any(r.name.startswith("~$") for r in indexer.search("草稿", show_hidden=True))


def test_sections_sort_and_kinds(tmp_path: Path):
    root = tmp_path / "library"; project = root / "2026.01.01 测试"; project.mkdir(parents=True)
    write(project / "旧.docx", mtime=100); write(project / "新.docx", mtime=300)
    write(project / "表.xlsx", mtime=200); write(project / "图.PNG", mtime=400)
    sections = MetadataIndexer(root).project_sections(project.relative_to(root))
    assert [r.name for r in sections[FileKind.DOCUMENT]] == ["新.docx", "旧.docx"]
    assert [r.name for r in sections[FileKind.SPREADSHEET]] == ["表.xlsx"]
    assert [r.name for r in sections[FileKind.IMAGE]] == ["图.PNG"]


def test_pin_reorder():
    assert reorder_pins(["a", "b", "c"], "c", 0) == ["c", "a", "b"]
    assert reorder_pins(["a", "b"], "x", 99) == ["a", "b", "x"]


def test_directory_size_uses_metadata_and_skips_symlinks(tmp_path: Path):
    root = tmp_path / "library"; folder = root / "folder"; folder.mkdir(parents=True)
    write(folder / "a.bin", b"1234"); write(folder / "nested" / "b.bin", b"123456")
    outside = write(tmp_path / "outside.bin", b"x" * 100)
    make_symlink(folder / "link.bin", outside)
    assert MetadataIndexer(root).directory_size("folder") == 10


def test_directory_size_does_not_descend_linked_directory(tmp_path: Path):
    root = tmp_path / "library"; folder = root / "folder"; folder.mkdir(parents=True)
    write(folder / "local.bin", b"123")
    outside = tmp_path / "outside"; write(outside / "large.bin", b"x" * 500)
    make_symlink(folder / "linked-outside", outside, target_is_directory=True)
    assert MetadataIndexer(root).directory_size("folder") == 3
    assert MetadataIndexer(root).search("large") == []

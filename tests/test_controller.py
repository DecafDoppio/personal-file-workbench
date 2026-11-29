from __future__ import annotations

import json
import platform
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from personal_file_manager.broker.base import FileOperationBroker, PathPolicy
from personal_file_manager.config import AppConfig
from personal_file_manager.controller import WorkbenchController
from .helpers import LocalTestBackend, write


def make_controller(tmp_path: Path) -> tuple[Path, Path, WorkbenchController]:
    root = tmp_path / "library"
    shared = tmp_path / "shared"
    root.mkdir(); shared.mkdir()
    QCoreApplication.instance() or QCoreApplication([])
    return root, shared, WorkbenchController(root, shared)


def test_directory_sizes_are_filled_asynchronously_from_metadata(tmp_path: Path):
    root = tmp_path / "library"; shared = tmp_path / "shared"
    root.mkdir(); shared.mkdir()
    write(root / "project" / "a.bin", b"x" * 1536)
    QCoreApplication.instance() or QCoreApplication([])
    controller = WorkbenchController(root, shared)
    deadline = time.monotonic() + 3
    while controller.rows[0]["size"] == "计算中…" and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    assert controller.rows[0]["size"] == "1.5 KB"
    assert controller.rows[0]["iconSource"].endswith("/folder.svg")


def test_pin_reorder_and_external_path_rejection(tmp_path: Path):
    root, _, controller = make_controller(tmp_path)
    (root / "a").mkdir(); (root / "b").mkdir()
    errors: list[str] = []
    controller.errorRaised.connect(errors.append)
    controller.pinFolder("a"); controller.pinFolder("b")
    controller.reorderPin("b", 0)
    assert controller._database.get_pins() == ["b", "a"]

    outside = tmp_path / "outside"; outside.mkdir()
    controller.pinFolder(str(outside))
    assert controller._database.get_pins() == ["b", "a"]
    assert errors and "越过资料库边界" in errors[-1]


def test_modular_batch_naming_can_group_selected_word_and_pdf(tmp_path: Path):
    root, _, controller = make_controller(tmp_path)
    write(root / "draft.docx", mtime=100)
    write(root / "export.pdf", mtime=200)
    write(root / "notes.txt", mtime=300)
    options = {
        "tokens": ["version"],
        "separator": "_",
        "sequenceStart": 1,
        "groupDocumentsTogether": True,
    }
    controller.previewBatchRename(["draft.docx", "export.pdf", "notes.txt"], json.dumps(options))
    destinations = [Path(item.destination).name for item in controller._pending_plan.items]
    assert destinations == ["V01.docx", "V01.pdf", "V02.txt"]


def test_modular_batch_naming_rejects_unknown_and_empty_fields(tmp_path: Path):
    root, _, controller = make_controller(tmp_path)
    write(root / "a.txt")
    errors: list[str] = []
    controller.errorRaised.connect(errors.append)
    controller.previewBatchRename(["a.txt"], json.dumps({"tokens": ["mystery"]}))
    assert controller._pending_plan is None and "未知字段" in errors[-1]
    controller.previewBatchRename(["a.txt"], json.dumps({"tokens": ["custom"], "custom": ""}))
    assert controller._pending_plan is None and "请输入内容" in errors[-1]


def test_cancel_trash_preview_removes_only_empty_staging_directory(tmp_path: Path):
    root, shared, controller = make_controller(tmp_path)
    write(root / "a.txt")
    controller.previewTrash(["a.txt"])
    staging = shared / "trash" / controller._pending_plan.operation_id
    assert staging.is_dir() and (staging / "manifest.json").is_file()
    controller.cancelPending()
    assert not staging.exists()
    assert (root / "a.txt").is_file()


def test_pending_modes_are_isolated_and_generic_log_is_json(tmp_path: Path):
    root, shared, controller = make_controller(tmp_path)
    controller._broker = FileOperationBroker(PathPolicy(root, shared), LocalTestBackend())
    write(root / "a.txt")
    controller.previewTrash(["a.txt"])
    controller.previewNewFolder("created")
    assert controller._pending_trash_entries is None
    controller.commitPending()
    assert (root / "created").is_dir()
    with controller._database.connect() as db:
        row = db.execute("SELECT kind, detail_json FROM operation_log WHERE kind='mkdir'").fetchone()
    assert row is not None
    detail = json.loads(row["detail_json"])
    assert detail["kind"] == "mkdir"


def test_go_up_stops_at_library_root(tmp_path: Path):
    root, _, controller = make_controller(tmp_path)
    (root / "one" / "two").mkdir(parents=True)
    controller.enter("one/two")
    assert controller.canGoUp and controller.breadcrumb.endswith("one / two")
    controller.goUp(); assert controller.relative == Path("one")
    controller.goUp(); assert controller.relative == Path(".") and not controller.canGoUp
    controller.goUp(); assert controller.relative == Path(".")


def test_recent_operation_has_chinese_description_without_paths(tmp_path: Path):
    root, _, controller = make_controller(tmp_path)
    controller._broker = FileOperationBroker(PathPolicy(root, controller.shared_data), LocalTestBackend())
    controller.previewNewFolder("private-name")
    controller.commitPending()
    controller.showPage("recent")
    recent = controller.recentRows[0]
    assert recent["description"] == "新建文件夹，共 1 项，已完成"
    assert "private-name" not in recent["description"]


def test_restore_to_original_reports_conflict_and_does_not_make_copy(tmp_path: Path):
    root, shared, controller = make_controller(tmp_path)
    controller._broker = FileOperationBroker(PathPolicy(root, shared), LocalTestBackend())
    write(root / "a.txt", b"old")
    controller.previewTrash(["a.txt"]); controller.commitPending()
    entry = controller.trashRows[0]
    write(root / "a.txt", b"new")
    errors = []; controller.errorRaised.connect(errors.append)
    controller.restoreToOriginal(entry["trashId"])
    assert controller._pending_plan is None
    assert errors and "原路径已有同名项目" in errors[-1]
    assert not list(root.glob("*（恢复 *）*"))


def test_camera_scan_slot_publishes_result_without_blocking_ui(tmp_path: Path, monkeypatch):
    _, _, controller = make_controller(tmp_path)
    from personal_file_manager.print_plugin import scanner
    class FakeScanner:
        def scan_once(self): return "PFW1:" + "a" * 32 + ":1"
    monkeypatch.setattr(scanner, "OpenCvCameraScanner", FakeScanner)
    controller.scanQrFromCamera()
    deadline = time.monotonic() + 2
    while controller.scanBusy and time.monotonic() < deadline:
        QCoreApplication.processEvents(); time.sleep(0.01)
    assert controller.qrScanResult == "PFW1:" + "a" * 32 + ":1"
    assert not controller.scanBusy


def test_scan_lookup_is_a_non_interactive_list_with_network_context(tmp_path: Path):
    _, _, controller = make_controller(tmp_path)
    assert "源码运行" in controller.runtimeVersion
    controller._apply_qr_lookup_result({
        "source_name": "report.pdf", "scanned_page": 2, "page_count": 8,
        "ssid": "Synthetic-WiFi", "started_at": "2026-08-30T20:52:00+08:00",
        "lookup_source": "WebDAV",
    })
    assert controller.scanLookupRows == [{
        "name": "report.pdf", "page": "2 / 8", "network": "Synthetic-WiFi",
        "startedAt": "2026-08-30 20:52:00", "source": "WebDAV",
    }]


def test_scan_lookup_prefers_webdav_over_existing_local_record(tmp_path: Path, monkeypatch):
    from personal_file_manager.print_plugin.contracts import PrintJob
    from personal_file_manager.print_plugin.repository import PrintRepository
    from personal_file_manager.print_plugin.webdav import WebDavArchiveService, WebDavSettings

    _, shared, controller = make_controller(tmp_path)
    document_id = "7" * 32
    PrintRepository(controller._database).save(
        PrintJob(document_id, "local.pdf", str(shared / "print-temp" / "local.pdf"),
                 "2026-08-30T20:00:00+08:00", "Local-WiFi", 2, "prepared"),
        shared,
        {"document_id": document_id, "source_name": "local.pdf", "page_count": 2},
    )

    class ImmediateThread:
        def __init__(self, target, **_): self.target = target
        def start(self): self.target()

    monkeypatch.setattr("personal_file_manager.controller.threading.Thread", ImmediateThread)
    monkeypatch.setattr(WebDavSettings, "client", lambda self: object())
    monkeypatch.setattr(WebDavArchiveService, "lookup_metadata", lambda self, _: {
        "document_id": document_id, "source_name": "cloud.pdf", "page_count": 9,
        "ssid": "Cloud-WiFi", "started_at": "2026-08-30T21:00:00+08:00",
    })
    results = []
    controller.qrLookupCompleted.connect(results.append)
    controller.lookupQr(f"PFW1:{document_id}:2")

    assert results[-1]["source_name"] == "cloud.pdf"
    assert results[-1]["lookup_source"] == "WebDAV"
    assert results[-1]["scanned_page"] == 2


def test_open_feature_installer_uses_current_python_and_bundled_script(tmp_path: Path, monkeypatch):
    import threading
    _, _, controller = make_controller(tmp_path)
    calls = []
    completed = threading.Event()
    class Result:
        returncode = 0; stdout = "installed"; stderr = ""
    def fake_run(command, **kwargs):
        calls.append((command, kwargs)); completed.set(); return Result()
    monkeypatch.setattr("personal_file_manager.controller.subprocess.run", fake_run)
    controller.openFeatureInstaller()
    assert completed.wait(2)
    assert len(calls) == 1
    command, options = calls[0]
    assert Path(command[0]).resolve() == Path(__import__("sys").executable).resolve()
    assert Path(command[1]).resolve().name == "feature_installer.py"
    assert command[-3:] == ["--install", "print", "scan"]
    assert Path(options["cwd"]).resolve() == Path(command[1]).resolve().parents[1]


def test_webdav_non_secret_fields_are_restored_for_qml_after_restart(tmp_path: Path):
    root = tmp_path / "library"; shared = tmp_path / "shared"
    root.mkdir(); shared.mkdir()
    config = AppConfig(shared); config.load()
    config.data["webdav"] = {
        "url": "https://dav.example/root",
        "username": "archiver",
        "archive_root": "Projects",
    }
    config.save()
    QCoreApplication.instance() or QCoreApplication([])
    controller = WorkbenchController(root, shared)
    assert controller.webDavUrl == "https://dav.example/root"
    assert controller.webDavUsername == "archiver"
    assert controller.webDavSelectedFolder == "Projects"


def test_controller_installs_verified_local_update_to_versioned_runtime(tmp_path: Path, monkeypatch):
    from personal_file_manager.update_channel import LOCAL_TEST_UPDATE_KEY
    from personal_file_manager.update_package import build_package

    root, shared, controller = make_controller(tmp_path)
    source = tmp_path / "release"
    package_dir = Path(__file__).resolve().parents[1] / "src" / "personal_file_manager"
    target = source / "src" / "personal_file_manager"; target.mkdir(parents=True)
    for name in ("__init__.py", "main.py", "config.py", "bootstrap.py", "database.py",
                 "input_method.py", "locking.py", "logging_setup.py", "contracts.py"):
        shutil.copy2(package_dir / name, target / name)
    shutil.copy2(Path(__file__).resolve().parents[1] / "requirements.txt", source / "requirements.txt")
    package = build_package(source, tmp_path / "update.zip", "0.2-test", LOCAL_TEST_UPDATE_KEY,
                            platform.system(), platform.machine(), notes="controller integration")
    runtime = tmp_path / "runtime"
    monkeypatch.setenv("PFW_RUNTIME_ROOT", str(runtime))
    ready = []; notices = []; errors = []
    controller.updateReady.connect(lambda version, notes: ready.append((version, notes)))
    controller.noticeRaised.connect(notices.append); controller.errorRaised.connect(errors.append)
    controller.inspectLocalUpdate(str(package))
    assert ready == [("0.2-test", "controller integration")]
    controller.installPendingUpdate()
    assert not errors
    assert (runtime / "releases" / "0.2-test" / "requirements.txt").is_file()
    assert "0.2-test" in (runtime / "versions.json").read_text(encoding="utf-8")


def test_controller_exposes_and_executes_program_only_rollback(tmp_path: Path, monkeypatch):
    root, shared, controller = make_controller(tmp_path)
    runtime = tmp_path / "runtime"
    (runtime / "releases" / "0.2.1").mkdir(parents=True)
    (runtime / "releases" / "0.2.2").mkdir(parents=True)
    (runtime / "versions.json").write_text(
        json.dumps({"current": "0.2.2", "previous": "0.2.1"}), encoding="utf-8"
    )
    marker = shared / "config.json"
    marker.write_text('{"preserve": true}', encoding="utf-8")
    monkeypatch.setenv("PFW_RUNTIME_ROOT", str(runtime))
    notices: list[str] = []
    controller.noticeRaised.connect(notices.append)

    assert controller.canRollbackProgram
    assert controller.previousRuntimeVersion == "0.2.1"
    controller.rollbackProgram()

    state = json.loads((runtime / "versions.json").read_text(encoding="utf-8"))
    assert state == {"current": "0.2.1", "previous": "0.2.2"}
    assert marker.read_text(encoding="utf-8") == '{"preserve": true}'
    assert notices and "shared-data 未改动" in notices[-1]


def test_certificate_export_preview_uses_broker_uploads_webdav_and_cleans_plaintext_stage(
    tmp_path: Path, monkeypatch,
):
    from PIL import Image
    from personal_file_manager.print_plugin.webdav import WebDavSettings

    root, shared, controller = make_controller(tmp_path)
    controller._broker = FileOperationBroker(PathPolicy(root, shared), LocalTestBackend())
    source = tmp_path / "identity.png"
    Image.new("RGB", (900, 600), (225, 232, 238)).save(source)
    target = tmp_path / "exports"
    target.mkdir()

    controller.showPage("certificates")
    controller.addCertificate(str(source), "身份证正面")
    identifier = controller.certificateRows[0]["id"]
    controller.previewCertificateExport(identifier, str(target), "仅用于入职", "2026-09-30", 300)
    first_stage = Path(controller._pending_plan.items[0].source)
    first_webdav_stage = controller._pending_certificate_upload[0]
    assert first_stage.is_file()
    assert first_webdav_stage.is_file()
    controller.cancelPending()
    assert not first_stage.exists()
    assert not first_webdav_stage.exists()

    controller.previewCertificateExport(identifier, str(target), "仅用于入职", "2026-09-30", 300)
    second_stage = Path(controller._pending_plan.items[0].source)
    second_webdav_stage = controller._pending_certificate_upload[0]
    output_name = Path(controller._pending_plan.items[0].destination).name
    class Remote:
        archive_root = "Certificates"
        puts = []
        def put(self, path, data, content_type): self.puts.append((path, data, content_type))
    remote = Remote()
    monkeypatch.setattr(WebDavSettings, "client", lambda self, **kwargs: remote)
    controller.commitPending()
    assert (target / output_name).is_file()
    assert len(remote.puts) == 1
    assert remote.puts[0][0].startswith("Certificates/")
    assert remote.puts[0][2] == "image/jpeg"
    assert len(remote.puts[0][1]) <= 300 * 1024
    assert not second_stage.exists()
    assert not second_webdav_stage.exists()

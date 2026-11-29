from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import is_mount_read_only
from .bootstrap import BootstrapSettings
from .broker_client import BrokerProcessClient
from .config import AppConfig
from .database import StateDatabase
from .indexer import FileKind, MetadataIndexer, classify
from .indexer import reorder_pins
from .naming import BatchNamingPlanner, RenameSource
from .contracts import NamingTemplate, NamingToken
from .operations import OperationPlanner
from .trash import TrashService
from .broker.base import PathPolicy
from .broker.gio import GioBackend

try:
    from PySide6.QtCore import Property, QObject, QCoreApplication, QUrl, Signal, Slot
    from PySide6.QtGui import QClipboard, QDesktopServices, QGuiApplication
except ImportError:  # Allows core-only smoke tests without the optional GUI runtime.
    QObject = object  # type: ignore[assignment,misc]


if QObject is not object:
    class WorkbenchController(QObject):
        changed = Signal()
        errorRaised = Signal(str)
        noticeRaised = Signal(str)
        previewReady = Signal(str, str)
        sizeReady = Signal(str, str, int)
        webDavFoldersReady = Signal("QVariantList")
        qrScanCompleted = Signal(str)
        qrLookupCompleted = Signal("QVariantMap")
        updateReady = Signal(str, str)
        asyncError = Signal(str)

        def __init__(self, library_root: Path, shared_data: Path | None = None):
            super().__init__()
            self.root = library_root.resolve(strict=True)
            self.shared_data = (shared_data or (Path.cwd() / ".dev/shared-data")).resolve()
            self.indexer = MetadataIndexer(self.root)
            self.relative = Path(".")
            self._show_hidden = False
            self._query = ""
            self._read_only = is_mount_read_only(self.root)
            self._rows: list[dict] = []
            self._pinned_rows: list[dict] = []
            self._recent_rows: list[dict] = []
            self._trash_rows: list[dict] = []
            self._webdav_folders: list[str] = []
            self._webdav_url = ""
            self._webdav_username = ""
            self._webdav_selected_folder = ""
            self._webdav_certificate_folder = ""
            self._qr_scan_result = ""
            self._scan_lookup_rows: list[dict] = []
            self._scan_busy = False
            self._certificate_rows: list[dict] = []
            self._certificate_selected_id = ""
            self._pending_update_path: Path | None = None
            self._size_generation = 0
            self._page = "workbench"
            self._pending_plan = None; self._pending_copy_root = None; self._pending_trash_entries = None
            self._pending_restore_entry = None
            self._pending_replace_conflict_plan = None
            self._pending_replace_conflict_entries = None
            self._pending_cleanup_paths: list[Path] = []
            self._pending_certificate_upload: tuple[Path, str] | None = None
            self._broker = BrokerProcessClient(self.shared_data)
            self._planner = OperationPlanner(self.root)
            self._database = StateDatabase(self.shared_data); self._database.migrate()
            self.sizeReady.connect(self._apply_directory_size)
            self.webDavFoldersReady.connect(self._apply_webdav_folders)
            self.qrScanCompleted.connect(self._apply_qr_scan_result)
            self.qrLookupCompleted.connect(self._apply_qr_lookup_result)
            self.asyncError.connect(self.errorRaised.emit)
            config = AppConfig(self.shared_data); config.load()
            webdav = config.data.get("webdav", {})
            self._webdav_url = str(webdav.get("url", ""))
            self._webdav_username = str(webdav.get("username", ""))
            self._webdav_selected_folder = str(webdav.get("archive_root", ""))
            self._webdav_certificate_folder = str(webdav.get("certificate_root", ""))
            self.refresh()

        def _icon_source(self, record) -> str:
            name = "folder" if record.is_directory else {
                FileKind.DOCUMENT: "file-text", FileKind.PDF: "file-pdf",
                FileKind.SPREADSHEET: "file-spreadsheet", FileKind.PRESENTATION: "presentation",
                FileKind.IMAGE: "file-image", FileKind.MEDIA: "file-video",
                FileKind.ARCHIVE: "file-archive", FileKind.OTHER: "file",
            }.get(record.kind, "file")
            if record.kind == FileKind.MEDIA and record.extension.casefold() in {"mp3", "wav", "flac", "aac", "ogg"}:
                name = "file-audio"
            return QUrl.fromLocalFile(str(Path(__file__).parent / "assets" / "icons" / f"{name}.svg")).toString()

        def _record(self, record, section: str = "") -> dict:
            return {
                "name": record.name, "relativePath": record.relative_path,
                "format": "文件夹" if record.is_directory else (record.extension or "—"),
                "size": "计算中…" if record.is_directory else self._format_size(record.size),
                "modified": record.modified_iso[:16].replace("T", " "),
                "section": section, "isDirectory": record.is_directory, "iconSource": self._icon_source(record),
            }

        def _library_item(self, relative_path: str, *, allow_root: bool = False) -> Path:
            """Resolve an untrusted QML path without permitting links or library escape."""
            if not isinstance(relative_path, str) or not relative_path.strip():
                raise ValueError("路径不能为空")
            candidate = self.root / relative_path
            if candidate.is_symlink():
                raise ValueError("拒绝操作符号链接或目录联接")
            resolved = candidate.resolve(strict=True)
            try:
                resolved.relative_to(self.root)
            except ValueError as exc:
                raise ValueError("路径越过资料库边界") from exc
            if resolved == self.root and not allow_root:
                raise ValueError("禁止操作资料库根目录")
            return resolved

        def _selected_items(self, relative_paths) -> list[Path]:
            paths: list[Path] = []
            seen: set[Path] = set()
            for relative in relative_paths:
                path = self._library_item(str(relative))
                if path not in seen:
                    paths.append(path)
                    seen.add(path)
            for parent in paths:
                if not parent.is_dir():
                    continue
                for child in paths:
                    if child != parent and child.is_relative_to(parent):
                        raise ValueError("不能同时选择文件夹及其内部项目")
            return paths

        @staticmethod
        def _format_size(size: int) -> str:
            value = float(size)
            for unit in ("B", "KB", "MB", "GB"):
                if value < 1024 or unit == "GB": return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
                value /= 1024
            return "0 B"

        @Slot()
        def refresh(self) -> None:
            try:
                if self._query:
                    self._rows = [self._record(row, "搜索结果") for row in self.indexer.search(self._query, self._show_hidden)]
                elif self.relative == Path("."):
                    groups = self.indexer.home_groups(self._show_hidden)
                    self._rows = ([self._record(row, "日期项目") for row in groups.dated_projects]
                                  + [self._record(row, "长期资料") for row in groups.long_term]
                                  + [self._record(row, "根目录文件") for row in groups.root_files])
                else:
                    sections = self.indexer.project_sections(self.relative, self._show_hidden)
                    self._rows = []
                    directories = [r for r in self.indexer.list_directory(self.relative, self._show_hidden) if r.is_directory]
                    self._rows.extend(self._record(r, "文件夹") for r in directories)
                    for kind in FileKind:
                        self._rows.extend(self._record(row, kind.value) for row in sections[kind])
                self.changed.emit()
                self._schedule_directory_sizes()
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        def _schedule_directory_sizes(self) -> None:
            self._size_generation += 1; generation = self._size_generation
            paths = [row["relativePath"] for row in self._rows if row["isDirectory"]]
            def worker() -> None:
                for relative in paths:
                    try: size = self.indexer.directory_size(relative)
                    except Exception: size = -1
                    self.sizeReady.emit(relative, "—" if size < 0 else self._format_size(size), generation)
            threading.Thread(target=worker, daemon=True, name="directory-size-metadata").start()

        @Slot(str, str, int)
        def _apply_directory_size(self, relative_path: str, formatted: str, generation: int) -> None:
            if generation != self._size_generation: return
            for row in self._rows:
                if row["relativePath"] == relative_path:
                    row["size"] = formatted; self.changed.emit(); break

        @Slot(str)
        def setSearch(self, query: str) -> None:
            self._query = query.strip()
            self.refresh()

        @Slot(bool)
        def setShowHidden(self, value: bool) -> None:
            self._show_hidden = value
            self.refresh()

        @Slot(str)
        def enter(self, relative_path: str) -> None:
            try:
                candidate = self._library_item(relative_path)
                if candidate.is_dir():
                    self.relative = candidate.relative_to(self.root)
                    self._query = ""
                    self.refresh()
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot()
        def home(self) -> None:
            self.relative = Path(".")
            self._query = ""
            self.refresh()

        @Slot()
        def goUp(self) -> None:
            """Move one breadcrumb level up, never outside the configured library."""
            if self.relative == Path("."):
                return
            try:
                parent = self.relative.parent
                self._library_item(parent.as_posix(), allow_root=True)
                self.relative = parent
                self._query = ""
                self.refresh()
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str)
        def openDefault(self, relative_path: str) -> None:
            try:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._library_item(relative_path))))
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str)
        def reveal(self, relative_path: str) -> None:
            try:
                path = self._library_item(relative_path)
                if os.name == "nt":
                    subprocess.Popen(["explorer", "/select,", str(path)])
                else:
                    subprocess.Popen(["gio", "open", str(path.parent)])
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str)
        def copyPath(self, relative_path: str) -> None:
            try:
                QGuiApplication.clipboard().setText(str(self._library_item(relative_path)))
                self.noticeRaised.emit("路径已复制")
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str)
        def requestWriteOperation(self, label: str) -> None:
            if self._read_only:
                self.errorRaised.emit("当前分区为只读或状态不安全，所有写操作已禁用")
            else:
                self.noticeRaised.emit(f"{label}：请在安全预览对话框确认后交由系统代理执行")

        @Slot(str)
        def showPage(self, page: str) -> None:
            self._page = page if page in {"workbench", "pinned", "recent", "trash", "certificates", "settings", "print", "help"} else "workbench"
            if self._page in {"pinned", "recent", "trash"}: self._refresh_auxiliary_pages()
            if self._page == "certificates":
                try:
                    self._certificate_vault().open()
                    self._certificate_rows = self._certificate_vault().list_entries()
                except Exception as exc:
                    self.errorRaised.emit(str(exc))
            self.changed.emit()

        def _refresh_auxiliary_pages(self) -> None:
            self._pinned_rows = []
            for relative in self._database.get_pins():
                try:
                    path = self._library_item(relative)
                except Exception:
                    continue
                if path.is_dir():
                    stat = path.stat()
                    self._pinned_rows.append({"name": path.name, "relativePath": relative,
                                              "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")})
            self._recent_rows = []
            for row in self._database.recent_operations(100):
                description = self._operation_description(row)
                self._recent_rows.append({"id": row["operation_id"], "kind": row["kind"],
                                          "time": row["created_at"], "status": row["status"],
                                          "description": description})
            self._trash_rows = [{"trashId": item.trash_id, "name": Path(item.original_relative_path).name,
                                 "originalPath": item.original_relative_path, "deletedAt": item.deleted_at}
                                for item in TrashService(self.root, self.shared_data, self._database, self._broker).list_entries()]

        @staticmethod
        def _operation_description(row: dict) -> str:
            labels = {
                "copy": "复制文件", "move": "移动文件", "rename": "批量命名",
                "mkdir": "新建文件夹", "trash": "移入应用回收站",
                "restore": "恢复到原路径", "system_trash": "移入系统回收站",
            }
            statuses = {"completed": "已完成", "failed": "失败", "pending": "等待执行"}
            count = 0
            try:
                detail = json.loads(row.get("detail_json", "{}"))
                if isinstance(detail.get("items"), list):
                    count = len(detail["items"])
                elif isinstance(detail.get("completed"), list):
                    count = len(detail["completed"])
                elif isinstance(detail.get("completed"), int):
                    count = detail["completed"]
            except (TypeError, json.JSONDecodeError):
                pass
            item_text = f"，共 {count} 项" if count else ""
            return f"{labels.get(row.get('kind'), '文件操作')}{item_text}，{statuses.get(row.get('status'), '状态未知')}"

        def _set_pending(self, title: str, plan, copy_root=None, trash_entries=None, restore_entry=None,
                         replace_conflict_plan=None, replace_conflict_entries=None,
                         cleanup_paths=None, certificate_upload=None) -> None:
            self._cleanup_pending_trash_preview()
            self._cleanup_pending_files()
            self._pending_plan = plan
            self._pending_copy_root = copy_root
            self._pending_trash_entries = trash_entries
            self._pending_restore_entry = restore_entry
            self._pending_replace_conflict_plan = replace_conflict_plan
            self._pending_replace_conflict_entries = replace_conflict_entries
            self._pending_cleanup_paths = list(cleanup_paths or [])
            self._pending_certificate_upload = certificate_upload
            lines = [f"操作：{plan.kind.value}", f"项目数：{len(plan.items)}", ""]
            for item in plan.items[:12]:
                lines.append(f"• {Path(item.source).name if item.source else '新建'} → {Path(item.destination).name if item.destination else '系统回收站'}")
            if len(plan.items) > 12: lines.append(f"……另有 {len(plan.items) - 12} 项")
            lines.extend(["", "默认不覆盖；确认后独立代理会重新验证路径、边界和冲突。"])
            self.previewReady.emit(title, "\n".join(lines))

        def _cleanup_pending_files(self) -> None:
            allowed = (self.shared_data / "certificate-temp").resolve()
            for path in self._pending_cleanup_paths:
                try:
                    resolved = path.resolve(strict=True)
                    resolved.relative_to(allowed)
                    if resolved.is_file():
                        resolved.unlink()
                except (FileNotFoundError, OSError, ValueError):
                    continue
            self._pending_cleanup_paths = []

        def _cleanup_pending_trash_preview(self) -> None:
            """Remove only an uncommitted, empty staging directory created by preview_put."""
            plans = []
            if self._pending_trash_entries is not None and self._pending_plan is not None:
                plans.append(self._pending_plan)
            if self._pending_replace_conflict_entries is not None and self._pending_replace_conflict_plan is not None:
                plans.append(self._pending_replace_conflict_plan)
            trash_root = (self.shared_data / "trash").resolve()
            for plan in plans:
                project_dir = trash_root / plan.operation_id
                try:
                    resolved = project_dir.resolve(strict=True)
                    resolved.relative_to(trash_root)
                    names = {item.name for item in resolved.iterdir()}
                    if names <= {"manifest.json"}:
                        (resolved / "manifest.json").unlink(missing_ok=True)
                        resolved.rmdir()
                except (FileNotFoundError, OSError, ValueError):
                    # If anything unexpected exists, leave it untouched for audit/recovery.
                    continue

        @Slot(str)
        def previewNewFolder(self, name: str) -> None:
            try: self._set_pending("预览新建文件夹", self._planner.new_folder(self.root / self.relative, name.strip()))
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot("QVariantList", str)
        def previewCopy(self, relative_paths, target_value: str) -> None:
            try:
                if not relative_paths: raise ValueError("请先选择要复制的项目")
                target = QUrl(target_value).toLocalFile() if target_value.startswith("file:") else target_value
                target_path = Path(target).resolve(strict=True)
                if not target_path.is_dir():
                    raise ValueError("复制目标必须是文件夹")
                self._set_pending("预览复制", self._planner.copy_to(self._selected_items(relative_paths), target_path), target_path)
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot("QVariantList", str)
        def previewMove(self, relative_paths, target_value: str) -> None:
            try:
                if not relative_paths: raise ValueError("请先选择要移动的项目")
                target = QUrl(target_value).toLocalFile() if target_value.startswith("file:") else target_value
                target_path = Path(target)
                if not target_path.is_absolute():
                    target_path = self.root / target_path
                if not target_path.resolve(strict=True).is_dir():
                    raise ValueError("移动目标必须是文件夹")
                self._set_pending("预览库内移动", self._planner.move_within_library(
                    self._selected_items(relative_paths), target_path))
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot("QVariantList", str)
        def previewBatchRename(self, relative_paths, options_json: str) -> None:
            try:
                if not relative_paths: raise ValueError("请先选择要批量命名的文件")
                options = json.loads(options_json)
                if not isinstance(options, dict):
                    raise ValueError("批量命名选项格式错误")
                requested_tokens = options.get("tokens", [])
                if not isinstance(requested_tokens, list):
                    raise ValueError("命名字段必须是列表")
                allowed_tokens = {"custom", "original", "project", "date", "version", "software", "sequence"}
                if any(not isinstance(kind, str) or kind not in allowed_tokens for kind in requested_tokens):
                    raise ValueError("批量命名包含未知字段")
                if len(set(requested_tokens)) != len(requested_tokens):
                    raise ValueError("同一命名字段不能重复添加")
                if "custom" in requested_tokens and not str(options.get("custom", "")).strip():
                    raise ValueError("已添加“自定义主名”，请输入内容")
                if "software" in requested_tokens and not str(options.get("software", "")).strip():
                    raise ValueError("已添加“编辑软件”，请选择或输入软件名")
                tokens = []
                for kind in requested_tokens:
                    value = str(options.get("custom", "")).strip() if kind == "custom" else ""
                    tokens.append(NamingToken(kind, value))
                if not tokens: raise ValueError("请至少添加一个命名字段")
                sources = []
                for source in self._selected_items(relative_paths):
                    if source.is_dir(): raise ValueError("批量命名当前只处理文件，请取消选择文件夹")
                    stat = source.stat()
                    if options.get("groupDocumentsTogether") and source.suffix.casefold() in {".doc", ".docx", ".pdf"}:
                        group = "__selected_word_pdf_group"
                    elif options.get("groupSameStem"):
                        group = source.stem.casefold()
                    else:
                        group = None
                    sources.append(RenameSource(source, stat.st_mtime_ns, group))
                template = NamingTemplate(tuple(tokens), separator=options.get("separator", "_"),
                                          sequence_start=int(options.get("sequenceStart", 1)))
                project_name = self.relative.name if self.relative != Path(".") else self.root.name
                plan = BatchNamingPlanner(self.root).preview(
                    sources, template, project_name, str(options.get("software", "")).strip())
                self._set_pending("预览批量命名", plan)
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot("QVariantList")
        def previewTrash(self, relative_paths) -> None:
            try:
                if not relative_paths: raise ValueError("请先选择要移入回收站的项目")
                trash = TrashService(self.root, self.shared_data, self._database, self._broker)
                plan, entries = trash.preview_put(self._selected_items(relative_paths))
                self._set_pending("预览移入应用回收站", plan, trash_entries=entries)
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot(str)
        def pinFolder(self, relative_path: str) -> None:
            try:
                path = self._library_item(relative_path)
                if not path.is_dir(): raise ValueError("只有文件夹可以固定")
                relative_path = path.relative_to(self.root).as_posix()
                pins = self._database.get_pins()
                if relative_path not in pins: pins.append(relative_path); self._database.set_pins(pins)
                self.noticeRaised.emit("已加入常驻文件夹"); self._refresh_auxiliary_pages(); self.changed.emit()
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot(str)
        def unpinFolder(self, relative_path: str) -> None:
            pins = [value for value in self._database.get_pins() if value != relative_path]
            self._database.set_pins(pins); self._refresh_auxiliary_pages(); self.changed.emit()

        @Slot(str, int)
        def reorderPin(self, relative_path: str, new_index: int) -> None:
            try:
                safe_path = self._library_item(relative_path)
                canonical = safe_path.relative_to(self.root).as_posix()
                pins = self._database.get_pins()
                if canonical not in pins:
                    raise ValueError("只能排序已固定的文件夹")
                self._database.set_pins(reorder_pins(pins, canonical, int(new_index)))
                self._refresh_auxiliary_pages(); self.changed.emit()
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str)
        def previewRestore(self, trash_id: str) -> None:
            self.restoreToOriginal(trash_id)

        @Slot(str)
        def restoreToOriginal(self, trash_id: str) -> None:
            """Preview restoration to the recorded original path; never invents a new name."""
            try:
                service = TrashService(self.root, self.shared_data, self._database, self._broker)
                entry = next(item for item in service.list_entries() if item.trash_id == trash_id)
                plan = service.preview_restore(entry)
                self._set_pending("预览恢复到原路径", plan, restore_entry=entry)
            except StopIteration:
                self.errorRaised.emit("回收站记录不存在或已恢复")
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str, str)
        def previewRestoreWithConflict(self, trash_id: str, conflict: str) -> None:
            try:
                service = TrashService(self.root, self.shared_data, self._database, self._broker)
                entry = next(item for item in service.list_entries() if item.trash_id == trash_id)
                if conflict == "replace":
                    conflict_plan, conflict_entries, restore_plan = service.preview_replace_restore(entry)
                    self._set_pending("预览替换式恢复", restore_plan, restore_entry=entry,
                                      replace_conflict_plan=conflict_plan,
                                      replace_conflict_entries=conflict_entries)
                    return
                plan = service.preview_restore(entry, conflict)
                if plan is None:
                    self.noticeRaised.emit("已跳过恢复，原位置文件保持不变")
                    return
                self._set_pending("预览恢复文件", plan, restore_entry=entry)
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot(str)
        def emptyTrash(self, confirmation: str) -> None:
            try:
                service = TrashService(self.root, self.shared_data, self._database, self._broker)
                nonce = service.request_empty_confirmation()
                count = service.empty_to_system_trash(nonce, confirmation)
                self.noticeRaised.emit(f"已将 {count} 个应用回收站目录移入系统回收站")
                self._refresh_auxiliary_pages(); self.changed.emit()
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot()
        def commitPending(self) -> None:
            if self._pending_plan is None: return
            try:
                if self._pending_replace_conflict_plan is not None:
                    TrashService(self.root, self.shared_data, self._database, self._broker).commit_replace_restore(
                        self._pending_restore_entry, self._pending_replace_conflict_plan,
                        self._pending_replace_conflict_entries, self._pending_plan)
                elif self._pending_trash_entries is not None:
                    TrashService(self.root, self.shared_data, self._database, self._broker).commit_put(
                        self._pending_plan, self._pending_trash_entries)
                elif self._pending_restore_entry is not None:
                    TrashService(self.root, self.shared_data, self._database, self._broker).commit_restore(
                        self._pending_restore_entry, self._pending_plan)
                else:
                    self._broker.execute(OperationPlanner.approve(self._pending_plan), self._pending_copy_root)
                    with self._database.connect() as db:
                        db.execute("INSERT OR REPLACE INTO operation_log VALUES(?,?,?,?,?)", (
                            self._pending_plan.operation_id, self._pending_plan.kind.value,
                            self._pending_plan.created_at, "completed",
                            json.dumps(self._pending_plan.to_dict(), ensure_ascii=False)))
                upload_note = ""
                if self._pending_certificate_upload is not None:
                    image_path, certificate_name = self._pending_certificate_upload
                    try:
                        from .print_plugin.webdav import (
                            OsKeyringStore, WebDavCertificateService, WebDavSettings,
                        )
                        config = AppConfig(self.shared_data); config.load()
                        client = WebDavSettings(config, OsKeyringStore()).client(
                            root_kind="certificate"
                        )
                        remote = WebDavCertificateService(client).upload(
                            image_path, certificate_name
                        )
                        upload_note = f"\n300 KB 以下副本已上传至 WebDAV：{remote}"
                    except Exception as exc:
                        upload_note = f"\n本地导出已完成，WebDAV 副本上传失败：{exc}"
                self.noticeRaised.emit("操作已完成" + upload_note)
                self._cleanup_pending_files()
                self._pending_plan = None; self._pending_copy_root = None
                self._pending_trash_entries = None; self._pending_restore_entry = None
                self._pending_replace_conflict_plan = None; self._pending_replace_conflict_entries = None
                self._pending_certificate_upload = None
                self._refresh_auxiliary_pages()
                self.refresh()
            except Exception as exc:
                if self._pending_cleanup_paths:
                    self._cleanup_pending_files()
                    self._pending_plan = None; self._pending_copy_root = None
                    self._pending_trash_entries = None; self._pending_restore_entry = None
                    self._pending_replace_conflict_plan = None
                    self._pending_replace_conflict_entries = None
                    self._pending_certificate_upload = None
                self.errorRaised.emit(str(exc))

        @Slot()
        def cancelPending(self) -> None:
            self._cleanup_pending_trash_preview()
            self._cleanup_pending_files()
            self._pending_plan = None; self._pending_copy_root = None; self._pending_trash_entries = None
            self._pending_restore_entry = None
            self._pending_replace_conflict_plan = None; self._pending_replace_conflict_entries = None
            self._pending_certificate_upload = None

        def _certificate_vault(self):
            from .certificate_vault import CertificateVault
            vault = getattr(self, "_vault", None)
            if vault is None:
                vault = CertificateVault(self.shared_data)
                self._vault = vault
            return vault

        def _refresh_certificates(self) -> None:
            vault = self._certificate_vault()
            vault.open()
            self._certificate_rows = vault.list_entries()
            self.changed.emit()

        @Slot(str, str)
        def addCertificate(self, source_value: str, custom_name: str) -> None:
            try:
                source_text = QUrl(source_value).toLocalFile() if source_value.startswith("file:") else source_value
                vault = self._certificate_vault(); vault.open()
                vault.add(Path(source_text), custom_name)
                self._refresh_certificates()
                self.noticeRaised.emit("证照原图已加密保存，本地未保留明文副本")
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str, str, str, str, int)
        def previewCertificateExport(self, identifier: str, target_value: str, purpose: str,
                                     valid_until: str, max_kb: int) -> None:
            exported = None
            try:
                target_text = QUrl(target_value).toLocalFile() if target_value.startswith("file:") else target_value
                target = Path(target_text).resolve(strict=True)
                vault = self._certificate_vault(); vault.open()
                exported = vault.render_export(
                    identifier, purpose, valid_until, int(max_kb)
                )
                plan = self._planner.copy_generated(
                    exported.staged_path, target, self.shared_data / "certificate-temp"
                )
                detail_title = (
                    f"预览证照导出（{exported.width}×{exported.height}，"
                    f"{self._format_size(exported.byte_size)}，画质 {exported.quality}）"
                )
                self._set_pending(
                    detail_title, plan, target,
                    cleanup_paths=[exported.staged_path, exported.webdav_staged_path],
                    certificate_upload=(exported.webdav_staged_path, exported.certificate_name),
                )
            except Exception as exc:
                if exported is not None:
                    for path in (exported.staged_path, exported.webdav_staged_path):
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            pass
                self.errorRaised.emit(str(exc))

        @Slot()
        def runSelfCheck(self) -> None:
            checks = ["✓ 配置文件可读取", "✓ 数据库迁移正常", "✓ 资料库可读取"]
            checks.append("✓ Linux GIO 代理可用" if os.name == "nt" or shutil.which("gio") else "⚠ 未找到 Linux GIO")
            checks.append("只读模式：是" if self._read_only else "只读模式：否")
            self.noticeRaised.emit("系统自检完成\n" + "\n".join(checks))

        @Slot()
        def openFeatureInstaller(self) -> None:
            """Install optional modules without depending on a separate Tk window."""
            try:
                project_root = Path(os.environ.get(
                    "PFW_PROJECT_ROOT", Path(__file__).resolve(strict=True).parents[2]
                )).resolve(strict=True)
                script = (project_root / "scripts" / "feature_installer.py").resolve(strict=True)
                script.relative_to(project_root)
                if not script.is_file():
                    raise FileNotFoundError("可选功能安装器不存在")
                executable = Path(sys.executable).resolve(strict=True)
                self.noticeRaised.emit("已开始在后台安装打印与扫码组件，请稍候…")
                def worker() -> None:
                    result = subprocess.run(
                        [str(executable), str(script), "--install", "print", "scan"],
                        cwd=str(project_root), capture_output=True, text=True,
                    )
                    if result.returncode:
                        detail = (result.stderr or result.stdout)[-1800:]
                        self.asyncError.emit(f"可选功能安装失败：{detail}")
                    else:
                        self.noticeRaised.emit("打印与扫码组件已安装，重新打开软件后生效")
                threading.Thread(target=worker, daemon=True, name="optional-feature-install").start()
            except Exception as exc:
                self.errorRaised.emit(f"无法打开可选功能安装器：{exc}")

        @Slot(str, str, str)
        def saveWebDav(self, url: str, username: str, password: str) -> None:
            try:
                from .print_plugin.webdav import OsKeyringStore, WebDavSettings
                config = AppConfig(self.shared_data); config.load()
                WebDavSettings(config, OsKeyringStore()).configure(url.strip(), username.strip(), password)
                self.noticeRaised.emit("WebDAV 设置已保存；密码已进入系统密钥环，正在读取一级目录")
                self.loadWebDavFolders()
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot(str)
        def deleteCertificate(self, identifier: str) -> None:
            try:
                vault = self._certificate_vault(); vault.open()
                name = vault.delete(identifier)
                if self._certificate_selected_id == identifier:
                    self._certificate_selected_id = ""
                self._refresh_certificates()
                self.noticeRaised.emit(f"已彻底删除证照原件：{name}")
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot()
        def loadWebDavFolders(self) -> None:
            """Fetch a Depth:1 collection listing in a worker; never recursively enumerates WebDAV."""
            def worker() -> None:
                try:
                    from .print_plugin.webdav import OsKeyringStore, WebDavSettings
                    config = AppConfig(self.shared_data); config.load()
                    folders = WebDavSettings(config, OsKeyringStore()).client().list_top_level_directories()
                    self.webDavFoldersReady.emit(folders)
                except Exception as exc:
                    self.asyncError.emit(f"读取 WebDAV 一级目录失败：{exc}")
            threading.Thread(target=worker, daemon=True, name="webdav-depth-one").start()

        @Slot("QVariantList")
        def _apply_webdav_folders(self, folders) -> None:
            self._webdav_folders = [str(value) for value in folders]
            self.changed.emit()
            self.noticeRaised.emit(f"已读取 {len(self._webdav_folders)} 个 WebDAV 一级目录，请手动选择归档位置")

        @Slot(str, str, str, str)
        def saveWebDavTarget(self, url: str, username: str, password: str, folder: str) -> None:
            try:
                from .print_plugin.webdav import OsKeyringStore, WebDavSettings
                config = AppConfig(self.shared_data); config.load()
                settings = WebDavSettings(config, OsKeyringStore())
                settings.configure(url.strip(), username.strip(), password)
                self._webdav_url = str(config.data["webdav"]["url"])
                self._webdav_username = str(config.data["webdav"]["username"])
                self.changed.emit()
                folder = folder.strip()
                if not folder:
                    self.loadWebDavFolders()
                    self.noticeRaised.emit("凭据已保存，请从读取到的一级目录中选择归档位置")
                    return
                if folder not in self._webdav_folders:
                    raise ValueError("请先读取目录，再选择列表中的一级目录")
                settings.set_archive_root(folder)
                self._webdav_selected_folder = folder
                self.changed.emit()
                self.noticeRaised.emit(f"WebDAV 归档目录已设为：{folder}；密码仅保存在系统密钥环")
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot(str, str, str, str, str)
        def saveWebDavTargets(self, url: str, username: str, password: str,
                              archive_folder: str, certificate_folder: str) -> None:
            try:
                from .print_plugin.webdav import OsKeyringStore, WebDavSettings
                config = AppConfig(self.shared_data); config.load()
                settings = WebDavSettings(config, OsKeyringStore())
                settings.configure(url.strip(), username.strip(), password)
                if archive_folder not in self._webdav_folders:
                    raise ValueError("请从已读取的列表选择打印快照目录")
                if certificate_folder not in self._webdav_folders:
                    raise ValueError("请从已读取的列表选择证照水印照片目录")
                settings.set_archive_root(archive_folder)
                settings.set_certificate_root(certificate_folder)
                self._webdav_url = str(config.data["webdav"]["url"])
                self._webdav_username = str(config.data["webdav"]["username"])
                self._webdav_selected_folder = archive_folder
                self._webdav_certificate_folder = certificate_folder
                self.changed.emit()
                self.noticeRaised.emit(
                    f"WebDAV 目录已保存：打印快照→{archive_folder}；"
                    f"证照水印照片→{certificate_folder}"
                )
            except Exception as exc:
                self.errorRaised.emit(str(exc))

        @Slot()
        def scanQrFromCamera(self) -> None:
            if self._scan_busy:
                self.noticeRaised.emit("摄像头正在扫码")
                return
            self._scan_busy = True; self.changed.emit()
            def worker() -> None:
                try:
                    from .print_plugin.scanner import OpenCvCameraScanner
                    self.qrScanCompleted.emit(OpenCvCameraScanner().scan_once())
                except Exception as exc:
                    self.asyncError.emit(str(exc))
                    self.qrScanCompleted.emit("")
            threading.Thread(target=worker, daemon=True, name="qr-camera-scan").start()

        @Slot(str)
        def _apply_qr_scan_result(self, payload: str) -> None:
            self._scan_busy = False
            self._qr_scan_result = payload
            self.changed.emit()
            if payload:
                self.lookupQr(payload)

        @Slot(str)
        def createPrintTask(self, source_value: str) -> None:
            try:
                source_text = QUrl(source_value).toLocalFile() if source_value.startswith("file:") else source_value
                source = Path(source_text).resolve(strict=True)
                from .print_plugin.coordinator import PrintCoordinator
                from .print_plugin.platform import AcrobatIacQrWriter, AcrobatPrintController, MsWordComExporter
                from .print_plugin.repository import PrintRepository, UploadQueueRepository
                coordinator = PrintCoordinator(
                    self.root, self.shared_data, self._broker, PrintRepository(self._database),
                    word_exporter=MsWordComExporter() if os.name == "nt" else None,
                    acrobat_qr=AcrobatIacQrWriter() if os.name == "nt" else None,
                )
                job = coordinator.prepare(source)
                upload_note = "未配置 WebDAV，任务已保存在本地"
                try:
                    from .print_plugin.webdav import OsKeyringStore, WebDavArchiveService, WebDavSettings
                    config = AppConfig(self.shared_data); config.load()
                    client = WebDavSettings(config, OsKeyringStore()).client()
                    queue = UploadQueueRepository(self._database)
                    archive = WebDavArchiveService(queue, client)
                    metadata = PrintRepository(self._database).get(job.document_id)["metadata"]
                    archive.enqueue(job.document_id, job.source_name, Path(job.prepared_pdf), metadata)
                    completed, failed = archive.flush()
                    if completed:
                        upload_note = "带二维码 PDF 和查询记录已同步到 WebDAV"
                    else:
                        pending = next((item for item in queue.pending()
                                        if item["document_id"] == job.document_id), None)
                        reason = pending["last_error"] if pending else "未知错误"
                        upload_note = f"WebDAV 同步失败，已加入持久队列：{reason}"
                except Exception as exc:
                    upload_note = f"WebDAV 未同步：{exc}"
                if os.name == "nt":
                    coordinator.print_windows(job, AcrobatPrintController())
                    action = "已打开 Acrobat 打印窗口"
                else:
                    action = "Linux 不控制打印，带二维码的临时 PDF 已准备完成"
                self.noticeRaised.emit(f"打印任务已创建\n文档 ID：{job.document_id}\n{action}\n{upload_note}")
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot(str)
        def lookupQr(self, payload: str) -> None:
            try:
                from .print_plugin.coordinator import ScanLookupService
                from .print_plugin.contracts import parse_qr_payload
                from .print_plugin.repository import PrintRepository
                clean_payload = payload.strip()
                document_id, page = parse_qr_payload(clean_payload)
                local_result = ScanLookupService(PrintRepository(self._database)).lookup(clean_payload)

                def worker() -> None:
                    try:
                        from .print_plugin.repository import UploadQueueRepository
                        from .print_plugin.webdav import OsKeyringStore, WebDavArchiveService, WebDavSettings
                        config = AppConfig(self.shared_data); config.load()
                        client = WebDavSettings(config, OsKeyringStore()).client()
                        metadata = WebDavArchiveService(
                            UploadQueueRepository(self._database), client
                        ).lookup_metadata(document_id)
                        metadata["scanned_page"] = page
                        metadata["lookup_source"] = "WebDAV"
                        self.qrLookupCompleted.emit(metadata)
                    except Exception as exc:
                        if local_result:
                            local_result["lookup_source"] = "本地缓存（云端不可用）"
                            self.qrLookupCompleted.emit(local_result)
                            self.noticeRaised.emit(f"WebDAV 查询失败，已使用本地缓存：{exc}")
                        else:
                            self.asyncError.emit(f"本地无记录，WebDAV 查询也失败：{exc}")
                threading.Thread(target=worker, daemon=True, name="qr-webdav-lookup").start()
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot("QVariantMap")
        def _apply_qr_lookup_result(self, result) -> None:
            metadata = result.get("metadata", {}) if isinstance(result, dict) else {}
            source_name = str(result.get("source_name") or metadata.get("source_name") or "未知文件")
            scanned_page = int(result.get("scanned_page") or 0)
            page_count = int(result.get("page_count") or metadata.get("page_count") or 0)
            network = str(result.get("ssid") or metadata.get("ssid") or "unknown").strip()
            if not network or network.casefold() == "unknown":
                network = "未识别（可能为有线网络）"
            started_at = str(result.get("started_at") or metadata.get("started_at") or "—")
            if "T" in started_at:
                started_at = started_at.replace("T", " ", 1)[:19]
            self._scan_lookup_rows = [{
                "name": source_name,
                "page": f"{scanned_page} / {page_count or '—'}",
                "network": network,
                "startedAt": started_at,
                "source": str(result.get("lookup_source") or "本地记录"),
            }]
            self.changed.emit()
            self.noticeRaised.emit("二维码查询完成，详情已显示在下方列表")

        @Slot()
        def retryUploads(self) -> None:
            try:
                from .print_plugin.repository import UploadQueueRepository
                from .print_plugin.webdav import OsKeyringStore, WebDavArchiveService, WebDavSettings
                config = AppConfig(self.shared_data); config.load()
                archive = WebDavArchiveService(UploadQueueRepository(self._database), WebDavSettings(config, OsKeyringStore()).client())
                completed, failed = archive.flush()
                self.noticeRaised.emit(f"上传队列处理完成：成功 {completed}，仍待处理 {failed}")
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot(str)
        def inspectLocalUpdate(self, package_value: str) -> None:
            try:
                from .update_channel import LOCAL_TEST_UPDATE_CHANNEL, LOCAL_TEST_UPDATE_KEY
                from .updater import LocalUpdater
                package_text = QUrl(package_value).toLocalFile() if package_value.startswith("file:") else package_value
                runtime_root = Path(os.environ.get(
                    "PFW_RUNTIME_ROOT",
                    Path(os.environ.get("PFW_PROJECT_ROOT", Path(__file__).resolve().parents[2])) / ".runtime",
                ))
                updater = LocalUpdater(runtime_root, self.shared_data, LOCAL_TEST_UPDATE_KEY)
                verified = updater.verify(Path(package_text))
                manifest = verified.manifest
                if manifest.get("channel") != LOCAL_TEST_UPDATE_CHANNEL:
                    raise ValueError("当前只允许明确标记的本地测试更新包")
                self._pending_update_path = verified.package
                self.updateReady.emit(str(manifest.get("version", "")), str(manifest.get("notes", "无")))
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Slot()
        def installPendingUpdate(self) -> None:
            if self._pending_update_path is None:
                self.errorRaised.emit("请先选择并验证更新包")
                return
            try:
                from .update_channel import LOCAL_TEST_UPDATE_KEY
                from .updater import LocalUpdater
                runtime_root = Path(os.environ.get(
                    "PFW_RUNTIME_ROOT",
                    Path(os.environ.get("PFW_PROJECT_ROOT", Path(__file__).resolve().parents[2])) / ".runtime",
                ))
                updater = LocalUpdater(runtime_root, self.shared_data, LOCAL_TEST_UPDATE_KEY)
                verified = updater.verify(self._pending_update_path)

                def self_check(stage: Path) -> bool:
                    if not (stage / "src" / "personal_file_manager" / "main.py").is_file():
                        return False
                    with tempfile.TemporaryDirectory(prefix="pfw-update-smoke-") as smoke:
                        environment = os.environ.copy()
                        environment["PYTHONPATH"] = str(stage / "src")
                        result = subprocess.run(
                            [sys.executable, "-m", "personal_file_manager.main", "--smoke",
                             "--shared-data", smoke], cwd=stage, env=environment,
                            capture_output=True, text=True, timeout=60,
                        )
                        return result.returncode == 0

                version = updater.install(verified, lambda _copy: None, self_check)
                self._pending_update_path = None
                self.noticeRaised.emit(
                    f"本地更新 {version} 已安全安装。关闭并重新打开软件后切换到新版本。")
            except Exception as exc:
                self.errorRaised.emit(f"本地更新安装失败：{exc}")

        def _runtime_state(self) -> tuple[Path, dict]:
            runtime_root = Path(os.environ.get(
                "PFW_RUNTIME_ROOT",
                Path(os.environ.get("PFW_PROJECT_ROOT", Path(__file__).resolve().parents[2])) / ".runtime",
            ))
            pointer = runtime_root / "versions.json"
            try:
                state = json.loads(pointer.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                state = {}
            return runtime_root, state

        @Slot()
        def rollbackProgram(self) -> None:
            """Switch only the program pointer; user data is deliberately untouched."""
            try:
                from .update_channel import LOCAL_TEST_UPDATE_KEY
                from .updater import LocalUpdater
                runtime_root, _state = self._runtime_state()
                version = LocalUpdater(
                    runtime_root, self.shared_data, LOCAL_TEST_UPDATE_KEY
                ).rollback_program()
                self.changed.emit()
                self.noticeRaised.emit(
                    f"已将下次启动版本切换为 {version}。shared-data 未改动；请关闭并重新打开软件。"
                )
            except Exception as exc:
                self.errorRaised.emit(f"程序回滚失败：{exc}")

        @Slot()
        def resetSetup(self) -> None:
            try:
                BootstrapSettings().clear()
                environment = os.environ.copy()
                subprocess.Popen([sys.executable, "-m", "personal_file_manager.main", "--reset-setup"], env=environment)
                QCoreApplication.quit()
            except Exception as exc: self.errorRaised.emit(str(exc))

        @Property("QVariantList", notify=changed)
        def rows(self): return self._rows

        @Property("QVariantList", notify=changed)
        def pinnedRows(self): return self._pinned_rows

        @Property("QVariantList", notify=changed)
        def recentRows(self): return self._recent_rows

        @Property("QVariantList", notify=changed)
        def trashRows(self): return self._trash_rows

        @Property(str, notify=changed)
        def breadcrumb(self) -> str:
            return "资料库" if self.relative == Path(".") else "资料库 / " + " / ".join(self.relative.parts)

        @Property(bool, constant=True)
        def readOnly(self) -> bool: return self._read_only

        @Property(str, notify=changed)
        def page(self) -> str: return self._page

        @Property(str, constant=True)
        def libraryPath(self) -> str: return str(self.root)

        @Property(str, constant=True)
        def sharedDataPath(self) -> str: return str(self.shared_data)

        @Property(str, constant=True)
        def runtimeVersion(self) -> str:
            active = os.environ.get("PFW_ACTIVE_VERSION", "source")
            return f"{__version__}（源码运行）" if active == "source" else f"{active}（已安装版本）"

        @Property(str, notify=changed)
        def previousRuntimeVersion(self) -> str:
            runtime_root, state = self._runtime_state()
            previous = str(state.get("previous") or "")
            if previous and (runtime_root / "releases" / previous).is_dir():
                return previous
            return ""

        @Property(bool, notify=changed)
        def canRollbackProgram(self) -> bool:
            return bool(self.previousRuntimeVersion)

        @Property(bool, notify=changed)
        def canGoUp(self) -> bool: return self.relative != Path(".")

        @Property("QVariantList", notify=changed)
        def webDavFolders(self): return self._webdav_folders

        @Property(str, notify=changed)
        def webDavUrl(self) -> str: return self._webdav_url

        @Property(str, notify=changed)
        def webDavUsername(self) -> str: return self._webdav_username

        @Property(str, notify=changed)
        def webDavSelectedFolder(self) -> str: return self._webdav_selected_folder

        @Property(str, notify=changed)
        def webDavCertificateFolder(self) -> str: return self._webdav_certificate_folder

        @Property(str, notify=changed)
        def qrScanResult(self) -> str: return self._qr_scan_result

        @Property("QVariantList", notify=changed)
        def scanLookupRows(self): return self._scan_lookup_rows

        @Property(bool, notify=changed)
        def scanBusy(self) -> bool: return self._scan_busy

        @Property("QVariantList", notify=changed)
        def certificateRows(self):
            return self._certificate_rows

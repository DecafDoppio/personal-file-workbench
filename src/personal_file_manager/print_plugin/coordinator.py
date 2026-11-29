from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from ..broker.base import FileOperationBroker
from ..contracts import OperationItem, OperationKind, OperationPlan, SafetyError
from ..operations import OperationPlanner
from .contracts import PrintJob, make_document_id, parse_qr_payload
from .pdf_overlay import BuiltInPdfQrWriter, payloads_for
from .platform import AcrobatPrintController, AcrobatQrBackend, WordExportBackend, detect_ssid
from .repository import PrintRepository


SUPPORTED = {".doc", ".docx", ".pdf"}


class PrintCoordinator:
    def __init__(self, library_root: Path, shared_data: Path, broker: FileOperationBroker,
                 repository: PrintRepository, word_exporter: WordExportBackend | None = None,
                 acrobat_qr: AcrobatQrBackend | None = None,
                 fallback_qr: BuiltInPdfQrWriter | None = None, ssid_provider=detect_ssid):
        self.library_root = library_root.resolve(strict=True); self.shared_data = shared_data.resolve(strict=True)
        self.print_temp = self.shared_data / "print-temp"; self.print_temp.mkdir(exist_ok=True)
        self.broker = broker; self.repository = repository; self.word_exporter = word_exporter
        self.acrobat_qr = acrobat_qr; self.fallback_qr = fallback_qr or BuiltInPdfQrWriter()
        self.ssid_provider = ssid_provider

    def prepare(self, source: Path) -> PrintJob:
        from pypdf import PdfReader

        source = source.resolve(strict=True)
        try: source.relative_to(self.library_root)
        except ValueError as exc: raise SafetyError("打印源必须在资料库内") from exc
        if source.suffix.casefold() not in SUPPORTED: raise ValueError("仅支持 .doc/.docx/.pdf")
        document_id = make_document_id(); task_dir = self.print_temp / document_id; task_dir.mkdir()
        base_pdf = task_dir / "source.pdf"
        if source.suffix.casefold() == ".pdf":
            stat = source.stat()
            plan = OperationPlan(document_id, OperationKind.COPY, str(self.library_root),
                                 (OperationItem(str(source), str(base_pdf), stat.st_mtime_ns, stat.st_size),),
                                 datetime.now().astimezone().isoformat())
            self.broker.execute(OperationPlanner.approve(plan), copy_destination_root=task_dir)
        else:
            if self.word_exporter is None: raise RuntimeError("需要 Windows MS Word 只读导出适配器")
            self.word_exporter.export_read_only(source, base_pdf)
        page_count = len(PdfReader(base_pdf).pages); output = task_dir / f"{document_id}_{source.stem}.pdf"
        payloads = payloads_for(document_id, page_count)
        if self.acrobat_qr is not None:
            try: self.acrobat_qr.add_page_qr_codes(base_pdf, output, payloads, 10)
            except Exception: self.fallback_qr.add_page_qr_codes(base_pdf, output, payloads, 10)
        else: self.fallback_qr.add_page_qr_codes(base_pdf, output, payloads, 10)
        job = PrintJob(document_id, source.name, str(output), datetime.now().astimezone().isoformat(),
                       self.ssid_provider(), page_count, "prepared")
        metadata = {"document_id": document_id, "source_name": source.name, "started_at": job.started_at,
                    "ssid": job.ssid, "page_count": page_count, "qr_version": "PFW1"}
        self.repository.save(job, self.shared_data, metadata)
        return job

    def print_windows(self, job: PrintJob, controller: AcrobatPrintController) -> None:
        if os.name != "nt" and controller.dispatch is None: raise RuntimeError("Linux 不提供打印控制")
        controller.open_and_show_print_dialog(Path(job.prepared_pdf))


class ScanLookupService:
    def __init__(self, repository: PrintRepository): self.repository = repository
    def lookup(self, payload: str) -> dict | None:
        document_id, page = parse_qr_payload(payload)
        result = self.repository.get(document_id)
        if result is not None: result["scanned_page"] = page
        return result

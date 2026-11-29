from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from personal_file_manager.broker.base import FileOperationBroker, PathPolicy
from personal_file_manager.database import StateDatabase
from personal_file_manager.print_plugin.contracts import make_document_id, make_qr_payload, parse_qr_payload
from personal_file_manager.print_plugin.coordinator import PrintCoordinator, ScanLookupService
from personal_file_manager.print_plugin.pdf_overlay import BuiltInPdfQrWriter, payloads_for
from personal_file_manager.print_plugin import platform
from personal_file_manager.print_plugin.platform import MsWordComExporter
from personal_file_manager.print_plugin.repository import PrintRepository
from .helpers import LocalTestBackend


def make_pdf(path: Path, pages: int = 2) -> Path:
    from reportlab.pdfgen.canvas import Canvas
    canvas = Canvas(str(path))
    for index in range(pages): canvas.drawString(30, 700, f"synthetic {index}"); canvas.showPage()
    canvas.save(); return path


def test_document_id_and_qr_contract():
    document_id = make_document_id()
    assert len(document_id) == 32 and len(bytes.fromhex(document_id)) == 16
    payload = make_qr_payload(document_id, 7)
    assert parse_qr_payload(payload) == (document_id, 7)
    with pytest.raises(ValueError): parse_qr_payload("bad")


def test_builtin_overlay_is_10mm_temp_copy_and_preserves_source(tmp_path: Path):
    from pypdf import PdfReader
    source = make_pdf(tmp_path / "source.pdf", 2); before = hashlib.sha256(source.read_bytes()).hexdigest()
    output = tmp_path / "output.pdf"; document_id = make_document_id()
    BuiltInPdfQrWriter().add_page_qr_codes(source, output, payloads_for(document_id, 2), 10)
    assert len(PdfReader(output).pages) == 2 and output.stat().st_size > source.stat().st_size
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_pdf_prepare_uses_broker_records_ssid_and_scan_lookup(tmp_path: Path):
    root = tmp_path / "library"; shared = tmp_path / "shared"; root.mkdir(); shared.mkdir()
    (shared / "trash").mkdir(); (shared / "print-temp").mkdir(); source = make_pdf(root / "report.pdf", 2)
    before = hashlib.sha256(source.read_bytes()).hexdigest(); database = StateDatabase(shared); database.migrate()
    repository = PrintRepository(database)
    coordinator = PrintCoordinator(root, shared, FileOperationBroker(PathPolicy(root, shared), LocalTestBackend()),
                                   repository, ssid_provider=lambda: "Synthetic-WiFi")
    job = coordinator.prepare(source)
    assert job.page_count == 2 and job.ssid == "Synthetic-WiFi" and Path(job.prepared_pdf).exists()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    found = ScanLookupService(repository).lookup(make_qr_payload(job.document_id, 2))
    assert found["scanned_page"] == 2 and found["source_name"] == "report.pdf"


class FakeDocument:
    def __init__(self): self.export = None; self.closed = False
    def ExportAsFixedFormat(self, path, kind): self.export = (path, kind); Path(path).write_bytes(b"pdf")
    def Close(self, save): self.closed = (save is False)


class FakeWord:
    def __init__(self):
        self.Visible = None; self.DisplayAlerts = None; self.document = FakeDocument(); self.open_kwargs = None
        self.Documents = self
    def Open(self, path, **kwargs): self.open_kwargs = kwargs; return self.document
    def Quit(self): self.quit = True


def test_word_export_is_read_only_contract(tmp_path: Path):
    word = FakeWord(); dispatch = lambda _: word
    destination = tmp_path / "out.pdf"
    MsWordComExporter(dispatch).export_read_only(tmp_path / "in.docx", destination)
    assert word.open_kwargs == {"ReadOnly": True, "AddToRecentFiles": False, "Visible": False}
    assert word.document.export[1] == 17 and word.document.closed and word.quit


@pytest.mark.parametrize(
    ("os_name", "tool", "output"),
    [("posix", "nmcli", "no:other\nyes:Synthetic SSID\n"),
     ("nt", "netsh", "    SSID : Synthetic SSID\n    BSSID : 00:00:00:00:00:00\n")],
)
def test_ssid_detection_with_injected_runner(monkeypatch, os_name, tool, output):
    monkeypatch.setattr(platform, "os", SimpleNamespace(name=os_name))

    def runner(command, **kwargs):
        assert command[0] == tool
        return SimpleNamespace(stdout=output)

    assert platform.detect_ssid(runner) == "Synthetic SSID"

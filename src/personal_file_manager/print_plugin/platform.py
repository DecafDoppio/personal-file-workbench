from __future__ import annotations

import locale
import os
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path


class WordExportBackend(ABC):
    @abstractmethod
    def export_read_only(self, source: Path, destination_pdf: Path) -> None: ...


class MsWordComExporter(WordExportBackend):
    def __init__(self, dispatch=None):
        if os.name != "nt" and dispatch is None:
            raise RuntimeError("MS Word ExportAsFixedFormat 仅支持 Windows")
        self.dispatch = dispatch

    def export_read_only(self, source: Path, destination_pdf: Path) -> None:
        dispatch = self.dispatch
        if dispatch is None:
            import win32com.client
            dispatch = win32com.client.DispatchEx

        word = dispatch("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        document = None

        try:
            document = word.Documents.Open(
                str(source),
                ReadOnly=True,
                AddToRecentFiles=False,
                Visible=False,
            )
            document.ExportAsFixedFormat(str(destination_pdf), 17)
        finally:
            if document is not None:
                document.Close(False)
            word.Quit()


class AcrobatQrBackend(ABC):
    @abstractmethod
    def add_page_qr_codes(
        self,
        source_pdf: Path,
        output_pdf: Path,
        payloads: list[str],
        size_mm: float,
    ) -> None: ...


class AcrobatIacQrWriter(AcrobatQrBackend):
    def __init__(self, implementation: AcrobatQrBackend | None = None):
        if os.name != "nt" and implementation is None:
            raise RuntimeError("Acrobat Pro IAC 仅支持 Windows")
        self.implementation = implementation

    def add_page_qr_codes(
        self,
        source_pdf: Path,
        output_pdf: Path,
        payloads: list[str],
        size_mm: float = 10,
    ) -> None:
        if self.implementation is None:
            raise RuntimeError("Acrobat IAC 二维码实现未注入；应回退到内置叠加器")

        self.implementation.add_page_qr_codes(
            source_pdf,
            output_pdf,
            payloads,
            size_mm,
        )


class AcrobatPrintController:
    def __init__(self, dispatch=None):
        if os.name != "nt" and dispatch is None:
            raise RuntimeError("打印控制仅支持 Windows")
        self.dispatch = dispatch

    def open_and_show_print_dialog(self, pdf: Path) -> None:
        dispatch = self.dispatch
        if dispatch is None:
            import win32com.client
            dispatch = win32com.client.Dispatch

        app = dispatch("AcroExch.App")
        avdoc = dispatch("AcroExch.AVDoc")

        if not avdoc.Open(str(pdf), "个人文件打印"):
            raise RuntimeError("Acrobat 无法打开临时 PDF")

        app.Show()
        avdoc.BringToFront()

        shell = dispatch("WScript.Shell")
        shell.AppActivate("Adobe Acrobat")
        shell.SendKeys("^p")


def detect_ssid(runner=subprocess.run) -> str:
    try:
        if os.name == "nt":
            result = runner(
                ["netsh", "wlan", "show", "interfaces"],
                check=True,
                capture_output=True,
                text=True,
                encoding=locale.getpreferredencoding(False),
                errors="replace",
            )

            for line in (result.stdout or "").splitlines():
                if "SSID" in line and "BSSID" not in line and ":" in line:
                    return line.split(":", 1)[1].strip()

        else:
            result = runner(
                ["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )

            for line in (result.stdout or "").splitlines():
                if line.startswith("yes:"):
                    return line.split(":", 1)[1].strip()

    except (OSError, subprocess.SubprocessError):
        pass

    return "unknown"

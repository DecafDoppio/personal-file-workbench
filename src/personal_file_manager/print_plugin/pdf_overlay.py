from __future__ import annotations

from io import BytesIO
from pathlib import Path

from .contracts import make_qr_payload


MM_TO_PT = 72 / 25.4


class BuiltInPdfQrWriter:
    """Fallback writer. It only receives a temporary PDF copy, never a library original."""

    def add_page_qr_codes(self, source_pdf: Path, output_pdf: Path, payloads: list[str], size_mm: float = 10) -> None:
        import qrcode
        from pypdf import PdfReader, PdfWriter
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen.canvas import Canvas

        reader = PdfReader(source_pdf)
        if len(payloads) != len(reader.pages): raise ValueError("二维码数量与 PDF 页数不一致")
        writer = PdfWriter(); qr_size = size_mm * MM_TO_PT; margin = 5 * MM_TO_PT
        for page, payload in zip(reader.pages, payloads, strict=True):
            width, height = float(page.mediabox.width), float(page.mediabox.height)
            image = qrcode.make(payload).convert("RGB")
            image_buffer = BytesIO(); image.save(image_buffer, format="PNG"); image_buffer.seek(0)
            overlay_buffer = BytesIO(); canvas = Canvas(overlay_buffer, pagesize=(width, height))
            canvas.setFillColorRGB(1, 1, 1)
            canvas.rect(width - margin - qr_size, margin, qr_size, qr_size, fill=1, stroke=0)
            canvas.drawImage(ImageReader(image_buffer), width - margin - qr_size, margin,
                             width=qr_size, height=qr_size, preserveAspectRatio=True, mask="auto")
            canvas.save(); overlay_buffer.seek(0)
            writer.add_page(page)
            writer.pages[-1].merge_page(PdfReader(overlay_buffer).pages[0])
        with output_pdf.open("wb") as handle: writer.write(handle)


def payloads_for(document_id: str, page_count: int) -> list[str]:
    return [make_qr_payload(document_id, page) for page in range(1, page_count + 1)]

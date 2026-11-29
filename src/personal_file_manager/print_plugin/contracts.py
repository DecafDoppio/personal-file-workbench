from __future__ import annotations

import re
import secrets
from dataclasses import dataclass


QR_VERSION = "PFW1"
DOCUMENT_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def make_document_id() -> str:
    return secrets.token_hex(16)


def make_qr_payload(document_id: str, page: int) -> str:
    if not DOCUMENT_ID_RE.fullmatch(document_id): raise ValueError("文档 ID 必须是 128 位十六进制")
    if page < 1: raise ValueError("页码必须从 1 开始")
    return f"{QR_VERSION}:{document_id}:{page}"


def parse_qr_payload(payload: str) -> tuple[str, int]:
    try: version, document_id, page_text = payload.split(":", 2)
    except ValueError as exc: raise ValueError("二维码格式错误") from exc
    if version != QR_VERSION or not DOCUMENT_ID_RE.fullmatch(document_id):
        raise ValueError("二维码版本或文档 ID 无效")
    page = int(page_text)
    if page < 1: raise ValueError("二维码页码无效")
    return document_id, page


@dataclass(frozen=True, slots=True)
class PrintJob:
    document_id: str
    source_name: str
    prepared_pdf: str
    started_at: str
    ssid: str
    page_count: int
    status: str


from __future__ import annotations

import base64
import io
import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image, ImageDraw, ImageFont, ImageOps


MAGIC = b"PFWCV1\0"
INDEX_AAD = b"personal-file-workbench/certificate-index/v1"
SUPPORTED_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


@dataclass(frozen=True, slots=True)
class CertificateExport:
    staged_path: Path
    webdav_staged_path: Path
    certificate_name: str
    width: int
    height: int
    quality: int
    byte_size: int
    webdav_quality: int
    webdav_byte_size: int


class CertificateVault:
    """Application-managed local-key storage for encrypted certificate photographs."""

    def __init__(self, shared_data: Path):
        self.root = shared_data.resolve(strict=True) / "certificates"
        self.items = self.root / "items"
        self.temp = shared_data.resolve(strict=True) / "certificate-temp"
        self.key_path = self.root / ".vault-key"
        self.index_path = self.root / "index.pfwc"
        self._key: bytes | None = None

    @property
    def initialized(self) -> bool:
        return self.key_path.is_file()

    @property
    def unlocked(self) -> bool:
        return self._key is not None

    @staticmethod
    def _seal(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
        nonce = os.urandom(12)
        return MAGIC + nonce + AESGCM(key).encrypt(nonce, plaintext, aad)

    @staticmethod
    def _open(key: bytes, payload: bytes, aad: bytes) -> bytes:
        if not payload.startswith(MAGIC) or len(payload) < len(MAGIC) + 13:
            raise ValueError("证照加密文件格式无效")
        nonce_at = len(MAGIC)
        nonce = payload[nonce_at:nonce_at + 12]
        try:
            return AESGCM(key).decrypt(nonce, payload[nonce_at + 12:], aad)
        except InvalidTag as exc:
            raise ValueError("本地密钥与证照不匹配，或加密文件已损坏") from exc

    @staticmethod
    def _atomic_bytes(path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def open(self) -> None:
        """Load the local key, creating it only for a genuinely empty new vault."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.items.mkdir(exist_ok=True)
        self.temp.mkdir(exist_ok=True)
        if self.key_path.exists():
            try:
                key = base64.b64decode(self.key_path.read_bytes().strip(), validate=True)
            except ValueError as exc:
                raise ValueError("证照库本地密钥格式无效") from exc
            if len(key) != 32:
                raise ValueError("证照库本地密钥长度无效")
        else:
            if self.index_path.exists() or any(self.items.glob("*.pfwc")):
                raise ValueError("证照库本地密钥丢失，拒绝生成新密钥覆盖现有证照")
            key = AESGCM.generate_key(bit_length=256)
            self._atomic_bytes(self.key_path, base64.b64encode(key) + b"\n")
        if not self.index_path.exists():
            self._atomic_bytes(self.index_path, self._seal(key, b"[]", INDEX_AAD))
        else:
            self._load_index(key)
        self._key = key

    def _require_key(self) -> bytes:
        if self._key is None:
            raise RuntimeError("证照库尚未由软件打开")
        return self._key

    def _load_index(self, key: bytes | None = None) -> list[dict]:
        active_key = key or self._require_key()
        if not self.index_path.exists():
            raise ValueError("证照索引不存在")
        raw = self._open(active_key, self.index_path.read_bytes(), INDEX_AAD)
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError("证照索引格式无效")
        return data

    def _save_index(self, rows: list[dict]) -> None:
        raw = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._atomic_bytes(self.index_path, self._seal(self._require_key(), raw, INDEX_AAD))

    @staticmethod
    def _clean_name(value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("请输入证照名称")
        if len(name) > 80 or re.search(r'[\\/:*?"<>|\x00-\x1f]', name):
            raise ValueError("证照名称过长或包含不安全字符")
        name = name.rstrip(" .")
        if not name:
            raise ValueError("证照名称不能为空或仅包含点号")
        return name

    def list_entries(self) -> list[dict]:
        return [dict(row) for row in self._load_index()]

    def add(self, source: Path, custom_name: str) -> dict:
        key = self._require_key()
        # Linux desktop portals commonly return a document-provider symlink.
        # Import is read-only, so resolve it to the selected regular file; all
        # mutating library operations continue to reject links in the broker.
        source = source.resolve(strict=True)
        if not source.is_file():
            raise ValueError("请选择普通图片文件")
        if source.suffix.casefold() not in SUPPORTED_SUFFIXES:
            raise ValueError("支持 JPG、PNG、WebP、BMP 和 TIFF 图片")
        if source.stat().st_size > 100 * 1024 * 1024:
            raise ValueError("单张证照原图不能超过 100 MB")
        payload = source.read_bytes()
        try:
            with Image.open(io.BytesIO(payload)) as image:
                image.verify()
        except Exception as exc:
            raise ValueError("所选文件不是有效图片") from exc
        identifier = uuid4().hex
        destination = self.items / f"{identifier}.pfwc"
        row = {
            "id": identifier,
            "name": self._clean_name(custom_name),
            "sourceSuffix": source.suffix.casefold(),
            "originalBytes": len(payload),
            "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        self._atomic_bytes(destination, self._seal(key, payload, f"certificate:{identifier}".encode()))
        try:
            rows = self._load_index()
            rows.append(row)
            self._save_index(rows)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return dict(row)

    def _entry(self, identifier: str) -> dict:
        if not re.fullmatch(r"[0-9a-f]{32}", identifier):
            raise ValueError("证照标识无效")
        try:
            return next(row for row in self._load_index() if row.get("id") == identifier)
        except StopIteration as exc:
            raise ValueError("证照不存在") from exc

    def delete(self, identifier: str) -> str:
        """Permanently remove one encrypted original and its encrypted index row."""
        row = self._entry(identifier)
        item = self.items / f"{identifier}.pfwc"
        if item.is_symlink() or not item.is_file():
            raise ValueError("证照加密原件不存在或类型异常")
        quarantine = self.items / f".{identifier}.{uuid4().hex}.deleting"
        os.replace(item, quarantine)
        try:
            rows = [entry for entry in self._load_index() if entry.get("id") != identifier]
            self._save_index(rows)
        except Exception:
            os.replace(quarantine, item)
            raise
        quarantine.unlink()
        return str(row["name"])

    @staticmethod
    def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        candidates = (
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/msyh.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        )
        for candidate in candidates:
            if Path(candidate).is_file():
                return ImageFont.truetype(candidate, size=size)
        return ImageFont.load_default()

    @staticmethod
    def watermark_font_size(image_size: tuple[int, int]) -> int:
        """Keep watermark text legible from ordinary photos through 4K scans."""
        return min(64, max(28, round(min(image_size) / 50)))

    @classmethod
    def _watermark(cls, image: Image.Image, text: str) -> Image.Image:
        canvas = image.convert("RGBA")
        overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        font_size = cls.watermark_font_size(canvas.size)
        font = cls._font(font_size)
        count = 4 if canvas.height < 1200 else (5 if canvas.height < 2400 else 6)
        # One stamp contains the complete purpose + expiry phrase.  The count
        # therefore means four to six phrases in the whole image, not rows of
        # endlessly repeated text.
        probe = ImageDraw.Draw(overlay)
        bbox = probe.textbbox((0, 0), text, font=font)
        stamp = Image.new(
            "RGBA", (max(1, bbox[2] - bbox[0]) + 36, max(1, bbox[3] - bbox[1]) + 28),
            (0, 0, 0, 0),
        )
        ImageDraw.Draw(stamp).text((18 - bbox[0], 14 - bbox[1]), text, font=font,
                                   fill=(20, 28, 34, 82))
        rotated = stamp.rotate(30, resample=Image.Resampling.BICUBIC, expand=True)
        for index in range(count):
            center_x = int(canvas.width * (0.35 if index % 2 == 0 else 0.65))
            center_y = int((index + 1) * canvas.height / (count + 1))
            overlay.alpha_composite(
                rotated, (center_x - rotated.width // 2, center_y - rotated.height // 2)
            )
        return Image.alpha_composite(canvas, overlay).convert("RGB")

    @staticmethod
    def _jpeg_bytes(image: Image.Image, quality: int) -> bytes:
        stream = io.BytesIO()
        image.save(stream, format="JPEG", quality=quality, optimize=True, progressive=True)
        return stream.getvalue()

    @classmethod
    def _compress_below(cls, image: Image.Image, max_kb: int) -> tuple[int, bytes]:
        limit = max_kb * 1024
        best: tuple[int, bytes] | None = None
        low, high = 1, 95
        while low <= high:
            quality = (low + high) // 2
            candidate = cls._jpeg_bytes(image, quality)
            if len(candidate) <= limit:
                best = quality, candidate
                low = quality + 1
            else:
                high = quality - 1
        if best is None:
            raise ValueError(f"在不降低分辨率的前提下，无法压缩至 {max_kb} KB 以下")
        return best

    def render_export(self, identifier: str, purpose: str, valid_until: str, max_kb: int) -> CertificateExport:
        key = self._require_key()
        row = self._entry(identifier)
        purpose = purpose.strip()
        valid_until = valid_until.strip()
        if not purpose:
            raise ValueError("请填写证照调用用途")
        if not valid_until:
            raise ValueError("请填写水印有效期")
        if max_kb < 100 or max_kb > 20 * 1024:
            raise ValueError("文件上限必须在 100 KB 至 20 MB 之间")
        encrypted = (self.items / f"{identifier}.pfwc").read_bytes()
        raw = self._open(key, encrypted, f"certificate:{identifier}".encode())
        try:
            with Image.open(io.BytesIO(raw)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
        except Exception as exc:
            raise ValueError("证照原图无法解码") from exc
        watermarked = self._watermark(image, f"用途：{purpose}  ·  有效期：{valid_until}")
        best = self._compress_below(watermarked, max_kb)
        webdav = self._compress_below(watermarked, 300)
        safe_name = self._clean_name(str(row["name"]))
        self.temp.mkdir(parents=True, exist_ok=True)
        staged = self.temp / f"{safe_name}-水印-{uuid4().hex[:8]}.jpg"
        webdav_staged = self.temp / f"{safe_name}-水印-WebDAV-{uuid4().hex[:8]}.jpg"
        self._atomic_bytes(staged, best[1])
        try:
            self._atomic_bytes(webdav_staged, webdav[1])
        except Exception:
            staged.unlink(missing_ok=True)
            raise
        return CertificateExport(
            staged, webdav_staged, safe_name, watermarked.width, watermarked.height,
            best[0], len(best[1]), webdav[0], len(webdav[1]),
        )

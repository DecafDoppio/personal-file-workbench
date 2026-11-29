from __future__ import annotations

import io
import os
from pathlib import Path

import pytest
from PIL import Image

from personal_file_manager.certificate_vault import CertificateVault


def make_photo(path: Path, size: tuple[int, int] = (1200, 800)) -> bytes:
    image = Image.new("RGB", size, (236, 224, 205))
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    payload = stream.getvalue()
    path.write_bytes(payload)
    return payload


def test_original_is_authenticated_encrypted_and_local_key_reopens_automatically(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    original = make_photo(tmp_path / "identity.png")
    vault = CertificateVault(shared)
    vault.open()
    row = vault.add(tmp_path / "identity.png", "身份证正面")

    encrypted = (shared / "certificates" / "items" / f"{row['id']}.pfwc").read_bytes()
    assert original not in encrypted
    key_text = (shared / "certificates" / ".vault-key").read_text().strip()
    assert key_text.encode() not in encrypted
    if os.name != "nt":
        assert (shared / "certificates" / ".vault-key").stat().st_mode & 0o077 == 0
    assert vault.list_entries()[0]["name"] == "身份证正面"

    reopened = CertificateVault(shared)
    reopened.open()
    assert reopened.list_entries()[0]["id"] == row["id"]


def test_missing_local_key_never_silently_rekeys_existing_vault(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    make_photo(tmp_path / "identity.png")
    vault = CertificateVault(shared)
    vault.open()
    vault.add(tmp_path / "identity.png", "身份证正面")
    (shared / "certificates" / ".vault-key").unlink()

    with pytest.raises(ValueError, match="密钥丢失"):
        CertificateVault(shared).open()


def test_delete_permanently_removes_encrypted_original_and_index_row(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    make_photo(tmp_path / "identity.png")
    vault = CertificateVault(shared)
    vault.open()
    kept = vault.add(tmp_path / "identity.png", "保留")
    removed = vault.add(tmp_path / "identity.png", "删除")

    name = vault.delete(removed["id"])

    assert name == "删除"
    assert not (vault.items / f"{removed['id']}.pfwc").exists()
    assert [row["id"] for row in vault.list_entries()] == [kept["id"]]


def test_linux_portal_style_symlink_can_be_imported_read_only(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    source = tmp_path / "selected.png"
    make_photo(source)
    portal_path = tmp_path / "portal-selected.png"
    try:
        portal_path.symlink_to(source)
    except OSError:
        pytest.skip("当前平台不允许测试用户创建符号链接")
    vault = CertificateVault(shared)
    vault.open()

    row = vault.add(portal_path, "门户选择的证照")

    assert vault.list_entries()[0]["id"] == row["id"]
    assert portal_path.is_symlink() and source.is_file()


def test_export_watermark_compresses_below_limit_without_resizing(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    make_photo(tmp_path / "license.png", (1600, 1000))
    vault = CertificateVault(shared)
    vault.open()
    row = vault.add(tmp_path / "license.png", "营业执照")

    exported = vault.render_export(row["id"], "仅用于银行开户", "2026-12-31", 300)

    assert exported.byte_size <= 300 * 1024
    assert exported.webdav_byte_size <= 300 * 1024
    assert exported.webdav_staged_path.is_file()
    assert exported.certificate_name == "营业执照"
    assert (exported.width, exported.height) == (1600, 1000)
    with Image.open(exported.staged_path) as result:
        assert result.size == (1600, 1000)
        assert result.format == "JPEG"
        assert len(result.getcolors(maxcolors=1_000_000) or []) > 1
    with Image.open(exported.webdav_staged_path) as webdav_result:
        assert webdav_result.size == (1600, 1000)


def test_watermark_font_scales_for_high_resolution_originals():
    assert CertificateVault.watermark_font_size((1600, 1000)) == 28
    assert CertificateVault.watermark_font_size((3000, 2000)) == 40
    assert CertificateVault.watermark_font_size((6000, 4000)) == 64


def test_export_rejects_unsafe_names_and_impossible_tiny_limits(tmp_path: Path):
    shared = tmp_path / "shared"
    shared.mkdir()
    make_photo(tmp_path / "license.png", (4000, 3000))
    vault = CertificateVault(shared)
    vault.open()
    with pytest.raises(ValueError, match="不安全字符"):
        vault.add(tmp_path / "license.png", "../证照")

    row = vault.add(tmp_path / "license.png", "大图")
    with pytest.raises(ValueError, match="100 KB"):
        vault.render_export(row["id"], "测试", "今天", 50)

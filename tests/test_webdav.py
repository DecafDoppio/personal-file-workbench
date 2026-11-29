import json
from pathlib import Path

from personal_file_manager.database import StateDatabase
from personal_file_manager.print_plugin.repository import UploadQueueRepository
from personal_file_manager.config import AppConfig
from personal_file_manager.broker.base import FileOperationBroker, PathPolicy
from personal_file_manager.print_plugin.webdav import ArchiveDownloadService, CredentialStore, WebDavArchiveService, WebDavCertificateService, WebDavClient, WebDavSettings, safe_archive_name
from .helpers import LocalTestBackend


class FakeWebDav:
    def __init__(self, fail=False): self.fail = fail; self.puts = []; self.collections = []; self.archive_root = ""
    def ensure_collection(self, path): self.collections.append(path)
    def put(self, path, data, content_type):
        if self.fail: raise OSError("offline")
        self.puts.append((path, data, content_type))
    def get(self, path): return b"downloaded-pdf"


def test_offline_queue_survives_repository_restart_and_flushes(tmp_path: Path):
    shared = tmp_path / "shared"; database = StateDatabase(shared); database.migrate()
    pdf = tmp_path / "prepared.pdf"; pdf.write_bytes(b"synthetic-pdf")
    first_queue = UploadQueueRepository(database); offline = FakeWebDav(fail=True)
    service = WebDavArchiveService(first_queue, offline)
    service.enqueue("a" * 32, "报告?.docx", pdf, {"ssid": "wifi"})
    assert service.flush() == (0, 1) and first_queue.pending()[0]["attempts"] == 1
    restarted_queue = UploadQueueRepository(StateDatabase(shared)); online = FakeWebDav()
    assert WebDavArchiveService(restarted_queue, online).flush() == (1, 0)
    assert restarted_queue.pending() == []
    assert online.puts[0][0] == f"_meta/{'a' * 32}.json"
    assert online.puts[1][0] == f"pdf/{'a' * 32}_报告_.docx.pdf"
    assert online.collections == ["pdf", "_meta"]


def test_qr_metadata_reaches_cloud_even_if_local_pdf_was_lost(tmp_path: Path):
    shared = tmp_path / "shared"; database = StateDatabase(shared); database.migrate()
    missing_pdf = tmp_path / "missing.pdf"; remote = FakeWebDav()
    queue = UploadQueueRepository(database); service = WebDavArchiveService(queue, remote)
    document_id = "b" * 32
    service.enqueue(document_id, "lost.pdf", missing_pdf, {
        "document_id": document_id, "source_name": "lost.pdf", "page_count": 3,
    })

    assert service.flush() == (0, 1)
    assert [item[0] for item in remote.puts] == [f"_meta/{document_id}.json"]
    assert queue.pending()[0]["document_id"] == document_id


def test_safe_archive_name_removes_path_and_windows_characters():
    assert safe_archive_name("folder/bad?.pdf") == "bad_.pdf"


class MemoryCredentials(CredentialStore):
    def __init__(self): self.values = {}
    def get(self, service, username): return self.values.get((service, username))
    def set(self, service, username, password): self.values[(service, username)] = password


def test_webdav_configuration_remembers_non_secret_and_keyring_keeps_password(tmp_path: Path):
    shared = tmp_path / "shared"; config = AppConfig(shared); config.load(); credentials = MemoryCredentials()
    settings = WebDavSettings(config, credentials); settings.configure("https://dav.example/root/", "user", "secret")
    raw = (shared / "config.json").read_text(encoding="utf-8")
    assert "dav.example" in raw and "secret" not in raw
    assert settings.client(opener=lambda *a, **k: None).base_url == "https://dav.example/root/"


def test_webdav_blank_password_preserves_existing_keyring_secret(tmp_path: Path):
    config = AppConfig(tmp_path / "shared"); config.load(); credentials = MemoryCredentials()
    settings = WebDavSettings(config, credentials)
    settings.configure("https://dav.example/root", "user", "secret")
    settings.configure("https://dav.example/changed", "user", "")
    assert credentials.get(settings.SERVICE, "user") == "secret"
    assert settings.client(opener=lambda *a, **k: None).base_url == "https://dav.example/changed/"


def test_print_and_certificate_folders_are_configured_independently(tmp_path: Path):
    config = AppConfig(tmp_path / "shared"); config.load(); credentials = MemoryCredentials()
    settings = WebDavSettings(config, credentials)
    settings.configure("https://dav.example/root", "user", "secret")
    settings.set_archive_root("Prints")
    settings.set_certificate_root("证照照片")

    assert settings.client(opener=lambda *a, **k: None).archive_root == "Prints"
    assert settings.client(opener=lambda *a, **k: None, root_kind="certificate").archive_root == "证照照片"


def test_certificate_copy_uploads_below_300kb_to_dedicated_folder(tmp_path: Path):
    image = tmp_path / "watermarked.jpg"; image.write_bytes(b"jpeg" * 100)
    remote = FakeWebDav(); remote.archive_root = "Certificates"

    path = WebDavCertificateService(remote).upload(image, "身份证正面")

    assert path.startswith("Certificates/") and path.endswith("身份证正面.jpg")
    assert remote.puts == [(path, image.read_bytes(), "image/jpeg")]


class PropfindResponse:
    status = 207
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self):
        return b'''<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">
          <d:response><d:href>/root/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
          <d:response><d:href>/root/Projects/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
          <d:response><d:href>/root/%E6%A1%A3%E6%A1%88/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
          <d:response><d:href>/root/file.txt</d:href><d:propstat><d:prop><d:resourcetype/></d:prop></d:propstat></d:response>
          <d:response><d:href>/root/Projects/nested/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>
        </d:multistatus>'''


def test_webdav_reads_only_depth_one_collection_names():
    calls = []
    def opener(request, timeout):
        calls.append((request, timeout)); return PropfindResponse()
    client = WebDavClient("https://dav.example/root", "user", "secret", opener)
    assert client.list_top_level_directories() == ["Projects", "档案"]
    assert calls[0][0].method == "PROPFIND"
    assert calls[0][0].headers["Depth"] == "1"


def test_selected_first_level_folder_prefixes_archive_paths(tmp_path: Path):
    shared = tmp_path / "shared"; database = StateDatabase(shared); database.migrate()
    pdf = tmp_path / "prepared.pdf"; pdf.write_bytes(b"pdf")
    remote = FakeWebDav(); remote.archive_root = "Projects"
    service = WebDavArchiveService(UploadQueueRepository(database), remote)
    service.enqueue("a" * 32, "report.docx", pdf, {})
    pending = UploadQueueRepository(database).pending()[0]
    assert pending["remote_pdf_path"].startswith("Projects/pdf/")
    assert pending["remote_meta_path"].startswith("Projects/_meta/")


def test_webdav_metadata_lookup_uses_memory_only_and_selected_archive_root(tmp_path: Path):
    shared = tmp_path / "shared"; database = StateDatabase(shared); database.migrate()
    document_id = "a" * 32
    remote = FakeWebDav(); remote.archive_root = "Projects"
    metadata = {"document_id": document_id, "source_name": "report.pdf", "ssid": "Office-WiFi"}
    paths = []
    remote.get = lambda path: (paths.append(path) or json.dumps(metadata).encode("utf-8"))
    result = WebDavArchiveService(UploadQueueRepository(database), remote).lookup_metadata(document_id)
    assert result["ssid"] == "Office-WiFi"
    assert paths == [f"Projects/_meta/{document_id}.json"]
    assert list(shared.rglob("*.pdf")) == []


def test_download_uses_temp_then_broker_copy_to_selected_directory(tmp_path: Path):
    root = tmp_path / "library"; shared = tmp_path / "shared"; selected = tmp_path / "selected"
    root.mkdir(); shared.mkdir(); selected.mkdir(); (shared / "trash").mkdir(); (shared / "print-temp").mkdir()
    database = StateDatabase(shared); database.migrate(); backend = LocalTestBackend()
    broker = FileOperationBroker(PathPolicy(root, shared), backend)
    archive = WebDavArchiveService(UploadQueueRepository(database), FakeWebDav())
    output = ArchiveDownloadService(root, shared, broker, archive).download("pdf/id_report.pdf", selected)
    assert output.read_bytes() == b"downloaded-pdf"
    assert backend.calls[-1][0] == "copy"

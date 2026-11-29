from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path

from ..broker.base import FileOperationBroker
from ..config import AppConfig
from ..contracts import OperationItem, OperationKind, OperationPlan
from ..operations import OperationPlanner
from .repository import UploadQueueRepository


class CredentialStore(ABC):
    @abstractmethod
    def get(self, service: str, username: str) -> str | None: ...
    @abstractmethod
    def set(self, service: str, username: str, password: str) -> None: ...


class OsKeyringStore(CredentialStore):
    def get(self, service: str, username: str) -> str | None:
        try:
            import keyring
        except ImportError as exc:
            raise RuntimeError("请先在“设置与维护 → 功能组件”安装打印与归档组件") from exc
        return keyring.get_password(service, username)

    def set(self, service: str, username: str, password: str) -> None:
        try:
            import keyring
        except ImportError as exc:
            raise RuntimeError("请先在“设置与维护 → 功能组件”安装打印与归档组件") from exc
        keyring.set_password(service, username, password)


class WebDavSettings:
    SERVICE = "personal-file-workbench-webdav"

    def __init__(self, config: AppConfig, credentials: CredentialStore):
        self.config, self.credentials = config, credentials

    def configure(self, url: str, username: str, password: str) -> None:
        url, username = url.strip(), username.strip()
        if not url.casefold().startswith(("https://", "http://")):
            raise ValueError("WebDAV 地址必须是 HTTP(S)")
        if not username:
            raise ValueError("请输入 WebDAV 用户名")
        if not password and self.credentials.get(self.SERVICE, username) is None:
            raise ValueError("请输入 WebDAV 密码或应用专用密钥")
        self.config.data.setdefault("webdav", {}).update({"url": url.rstrip("/"), "username": username})
        self.config.save()
        if password:
            self.credentials.set(self.SERVICE, username, password)

    def set_archive_root(self, folder: str) -> None:
        self._set_root("archive_root", folder)

    def set_certificate_root(self, folder: str) -> None:
        self._set_root("certificate_root", folder)

    def _set_root(self, key: str, folder: str) -> None:
        folder = folder.strip().strip("/")
        if not folder or "/" in folder or "\\" in folder or folder in {".", ".."}:
            raise ValueError("请选择有效的 WebDAV 一级目录")
        self.config.data.setdefault("webdav", {})[key] = folder
        self.config.save()

    @property
    def archive_root(self) -> str:
        return str(self.config.data.get("webdav", {}).get("archive_root", "")).strip().strip("/")

    @property
    def certificate_root(self) -> str:
        return str(self.config.data.get("webdav", {}).get("certificate_root", "")).strip().strip("/")

    def client(self, opener=urllib.request.urlopen, root_kind: str = "archive") -> "WebDavClient":
        settings = self.config.data.get("webdav", {}); username = settings.get("username", "")
        password = self.credentials.get(self.SERVICE, username)
        if not settings.get("url") or not username or password is None:
            raise RuntimeError("请先在“设置与维护”中配置 WebDAV")
        if root_kind not in {"archive", "certificate"}:
            raise ValueError("WebDAV 目录类型无效")
        selected_root = self.certificate_root if root_kind == "certificate" else self.archive_root
        return WebDavClient(settings["url"], username, password, opener, selected_root)


class WebDavClient:
    def __init__(self, base_url: str, username: str, password: str, opener=urllib.request.urlopen,
                 archive_root: str = ""):
        self.base_url = base_url.rstrip("/") + "/"; self.opener = opener
        self.archive_root = archive_root.strip().strip("/")
        token = base64.b64encode(f"{username}:{password}".encode()).decode()
        self.headers = {"Authorization": f"Basic {token}", "User-Agent": "PersonalFileWorkbench/0.1"}

    def _url(self, remote_path: str) -> str:
        return urllib.parse.urljoin(self.base_url, urllib.parse.quote(remote_path.lstrip("/"), safe="/_-.") )

    def put(self, remote_path: str, data: bytes, content_type: str) -> None:
        request = urllib.request.Request(self._url(remote_path), data=data, method="PUT",
                                         headers={**self.headers, "Content-Type": content_type})
        with self.opener(request, timeout=20) as response:
            if getattr(response, "status", 200) >= 300: raise RuntimeError("WebDAV PUT 失败")

    def get(self, remote_path: str) -> bytes:
        request = urllib.request.Request(self._url(remote_path), method="GET", headers=self.headers)
        with self.opener(request, timeout=20) as response: return response.read()

    def ensure_collection(self, remote_path: str) -> None:
        """Create one WebDAV collection; an existing collection is also success."""
        request = urllib.request.Request(self._url(remote_path.rstrip("/") + "/"), method="MKCOL",
                                         headers=self.headers)
        try:
            with self.opener(request, timeout=20) as response:
                status = getattr(response, "status", 201)
                if status not in {200, 201, 204, 405}:
                    raise RuntimeError(f"WebDAV 创建目录失败（HTTP {status}）")
        except urllib.error.HTTPError as exc:
            if exc.code != 405:
                raise RuntimeError(f"WebDAV 创建目录失败（HTTP {exc.code}）") from exc

    def list_top_level_directories(self) -> list[str]:
        """Return only direct child collections; never walks or reads file content."""
        body = b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/></d:prop></d:propfind>'
        request = urllib.request.Request(
            self.base_url, data=body, method="PROPFIND",
            headers={**self.headers, "Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        )
        with self.opener(request, timeout=20) as response:
            payload = response.read()
            if getattr(response, "status", 207) >= 300:
                raise RuntimeError("WebDAV 目录读取失败")
        try:
            document = ET.fromstring(payload)
        except ET.ParseError as exc:
            raise RuntimeError("WebDAV 返回的目录数据无效") from exc
        base_path = urllib.parse.unquote(urllib.parse.urlsplit(self.base_url).path).rstrip("/")
        result: set[str] = set()
        for response in document.findall("{DAV:}response"):
            href = response.findtext("{DAV:}href", default="")
            remote_path = urllib.parse.unquote(urllib.parse.urlsplit(href).path).rstrip("/")
            relative = remote_path.removeprefix(base_path).strip("/") if remote_path.startswith(base_path) else ""
            is_collection = response.find(".//{DAV:}collection") is not None
            if is_collection and relative and "/" not in relative:
                result.add(relative)
        return sorted(result, key=str.casefold)


def safe_archive_name(name: str) -> str:
    cleaned = "".join("_" if char in '<>:"/\\|?*' else char for char in Path(name).name).rstrip(" .")
    return cleaned or "document.pdf"


class WebDavArchiveService:
    def __init__(self, queue: UploadQueueRepository, client: WebDavClient):
        self.queue, self.client = queue, client

    def enqueue(self, document_id: str, source_name: str, pdf_path: Path, metadata: dict) -> None:
        prefix = (getattr(self.client, "archive_root", "").strip("/") + "/") if getattr(self.client, "archive_root", "") else ""
        remote_pdf = f"{prefix}pdf/{document_id}_{safe_archive_name(source_name)}.pdf"
        remote_meta = f"{prefix}_meta/{document_id}.json"
        self.queue.enqueue(document_id, pdf_path, remote_pdf, remote_meta, metadata)

    def _archive_path(self, relative: str) -> str:
        prefix = getattr(self.client, "archive_root", "").strip("/")
        return f"{prefix}/{relative}" if prefix else relative

    def ensure_archive_layout(self) -> None:
        ensure = getattr(self.client, "ensure_collection", None)
        if ensure is None:
            return
        ensure(self._archive_path("pdf"))
        ensure(self._archive_path("_meta"))

    def lookup_metadata(self, document_id: str) -> dict:
        """Read only a small JSON record into memory; never downloads the archived PDF."""
        payload = self.client.get(self._archive_path(f"_meta/{document_id}.json"))
        try:
            result = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("WebDAV 查询记录损坏") from exc
        if not isinstance(result, dict) or result.get("document_id") != document_id:
            raise RuntimeError("WebDAV 查询记录与二维码不匹配")
        return result

    def flush(self) -> tuple[int, int]:
        completed = failed = 0
        pending = self.queue.pending()
        if pending:
            try:
                self.ensure_archive_layout()
            except Exception as exc:
                for item in pending:
                    self.queue.fail(item["document_id"], str(exc)); failed += 1
                return completed, failed
        for item in pending:
            try:
                # Persist the QR lookup record first.  It is small, idempotent and
                # remains useful even if the prepared PDF later disappears locally.
                self.client.put(item["remote_meta_path"], item["metadata_json"].encode(), "application/json")
                pdf = Path(item["pdf_path"])
                if not pdf.exists(): raise FileNotFoundError("待上传临时 PDF 不存在")
                self.client.put(item["remote_pdf_path"], pdf.read_bytes(), "application/pdf")
                self.queue.complete(item["document_id"]); completed += 1
            except Exception as exc:
                self.queue.fail(item["document_id"], str(exc)); failed += 1
        return completed, failed

    def download_to_temp(self, remote_pdf: str, print_temp: Path) -> Path:
        print_temp = print_temp.resolve(strict=True)
        destination = print_temp / ("download-" + safe_archive_name(Path(remote_pdf).name))
        if destination.exists(): raise FileExistsError(destination)
        destination.write_bytes(self.client.get(remote_pdf))
        return destination


class WebDavCertificateService:
    """Upload one already-watermarked JPEG to its dedicated top-level folder."""

    def __init__(self, client: WebDavClient):
        self.client = client

    def upload(self, image_path: Path, certificate_name: str) -> str:
        image = image_path.resolve(strict=True)
        payload = image.read_bytes()
        if len(payload) > 300 * 1024:
            raise ValueError("WebDAV 证照副本超过 300 KB，拒绝上传")
        root = getattr(self.client, "archive_root", "").strip("/")
        if not root:
            raise RuntimeError("尚未选择证照水印照片 WebDAV 目录")
        timestamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
        remote_path = f"{root}/{timestamp}_{safe_archive_name(certificate_name)}.jpg"
        self.client.put(remote_path, payload, "image/jpeg")
        return remote_path


class ArchiveDownloadService:
    """Downloads into shared print-temp, then asks the independent broker to copy to a user-selected directory."""

    def __init__(self, library_root: Path, shared_data: Path, broker: FileOperationBroker,
                 archive: WebDavArchiveService):
        self.library_root = library_root.resolve(strict=True); self.shared_data = shared_data.resolve(strict=True)
        self.broker, self.archive = broker, archive

    def download(self, remote_pdf: str, selected_directory: Path) -> Path:
        print_temp = self.shared_data / "print-temp"; print_temp.mkdir(exist_ok=True)
        temporary = self.archive.download_to_temp(remote_pdf, print_temp)
        selected = selected_directory.resolve(strict=True); destination = selected / temporary.name.removeprefix("download-")
        stat = temporary.stat()
        plan = OperationPlan(
            "download-" + temporary.stem, OperationKind.COPY, str(self.library_root),
            (OperationItem(str(temporary), str(destination), stat.st_mtime_ns, stat.st_size),),
            datetime.now().astimezone().isoformat(),
        )
        self.broker.execute(OperationPlanner.approve(plan), copy_destination_root=selected)
        return destination

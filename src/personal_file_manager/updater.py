from __future__ import annotations

import hashlib
import hmac
import json
import os
import platform
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

from .contracts import SafetyError


PROTECTED_NAMES = {
    "shared-data", "state.sqlite3", "config.json", "trash", "print-temp", "backups",
    "certificates", "certificate-temp",
}
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


@dataclass(frozen=True, slots=True)
class VerifiedUpdate:
    package: Path
    manifest: dict


class LocalUpdater:
    """Offline updater. Program releases and shared data always live in separate roots."""

    def __init__(self, runtime_root: Path, shared_data: Path, trusted_key: bytes,
                 system_name: str | None = None, architecture: str | None = None):
        self.runtime_root = runtime_root.resolve()
        self.shared_data = shared_data.resolve(strict=True)
        if (self.runtime_root == self.shared_data or self.shared_data in self.runtime_root.parents
                or self.runtime_root in self.shared_data.parents):
            raise SafetyError("运行目录必须与 shared-data 隔离")
        self.releases = self.runtime_root / "releases"
        self.snapshots = self.shared_data / "backups"
        self.releases.mkdir(parents=True, exist_ok=True)
        self.snapshots.mkdir(parents=True, exist_ok=True)
        self.pointer = self.runtime_root / "versions.json"
        self.trusted_key = trusted_key
        self.system_name = (system_name or platform.system()).casefold()
        self.architecture = (architecture or platform.machine()).casefold()

    @staticmethod
    def canonical_manifest(manifest: dict) -> bytes:
        unsigned = {key: value for key, value in manifest.items() if key != "signature"}
        return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

    def verify(self, package: Path) -> VerifiedUpdate:
        try:
            with zipfile.ZipFile(package) as archive:
                names = archive.namelist()
                if "manifest.json" not in names:
                    raise SafetyError("更新包缺少 manifest.json")
                for name in names:
                    pure = PurePosixPath(name)
                    if pure.is_absolute() or ".." in pure.parts:
                        raise SafetyError("更新包含路径穿越")
                    if any(part.casefold() in PROTECTED_NAMES for part in pure.parts):
                        raise SafetyError("更新包禁止包含 shared-data 或本地资料")
                manifest = json.loads(archive.read("manifest.json"))
                expected = hmac.new(self.trusted_key, self.canonical_manifest(manifest), hashlib.sha256).hexdigest()
                if not hmac.compare_digest(expected, str(manifest.get("signature", ""))):
                    raise SafetyError("更新包签名无效")
                if str(manifest.get("platform", "")).casefold() != self.system_name:
                    raise SafetyError("更新包平台不匹配")
                if str(manifest.get("architecture", "")).casefold() != self.architecture:
                    raise SafetyError("更新包架构不匹配")
                if not VERSION_RE.fullmatch(str(manifest.get("version", ""))):
                    raise SafetyError("更新包版本号无效")
                declared = {item["path"]: item["sha256"] for item in manifest.get("files", [])}
                archive_files = {name for name in names if name != "manifest.json" and not name.endswith("/")}
                if archive_files != set(declared):
                    raise SafetyError("更新包含未声明文件或 manifest 声明不完整")
                has_broker_files = any(PurePosixPath(name).parts[:1] == ("broker",) for name in declared)
                if has_broker_files != bool(manifest.get("broker_upgrade")):
                    raise SafetyError("代理文件与 broker_upgrade 声明不一致")
                for name, digest in declared.items():
                    if name not in names:
                        raise SafetyError(f"更新包缺少文件：{name}")
                    actual = hashlib.sha256(archive.read(name)).hexdigest()
                    if not hmac.compare_digest(actual, digest):
                        raise SafetyError(f"文件哈希错误：{name}")
                if manifest.get("broker_upgrade") and not manifest.get("broker_permissions"):
                    raise SafetyError("代理升级必须声明权限变化并单独确认")
        except (zipfile.BadZipFile, json.JSONDecodeError, KeyError) as exc:
            raise SafetyError("更新包损坏") from exc
        return VerifiedUpdate(package.resolve(), manifest)

    def _snapshot(self, version: str) -> Path:
        snapshot = self.snapshots / f"{version}-{os.getpid()}"
        snapshot.mkdir(parents=True, exist_ok=False)
        for name in ("state.sqlite3", "config.json"):
            source = self.shared_data / name
            if source.exists():
                shutil.copy2(source, snapshot / name)
        existing = sorted(self.snapshots.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in existing[3:]:
            shutil.rmtree(old)
        return snapshot

    def install(self, verified: VerifiedUpdate, migrate: Callable[[Path], None],
                self_check: Callable[[Path], bool], broker_confirmed: bool = False) -> str:
        manifest = verified.manifest
        if manifest.get("broker_upgrade") and not broker_confirmed:
            raise SafetyError("代理升级需要额外确认权限变化")
        version = str(manifest["version"])
        final = self.releases / version
        if final.exists():
            raise SafetyError("该程序版本已经安装")
        stage = Path(tempfile.mkdtemp(prefix="pfw-update-", dir=self.runtime_root))
        try:
            with zipfile.ZipFile(verified.package) as archive:
                archive.extractall(stage)
            (stage / "manifest.json").unlink(missing_ok=True)
            snapshot = self._snapshot(version)
            # Migration runs on snapshot/copy, never directly on the live DB.
            migration_copy = stage / ".migration-copy"
            migration_copy.mkdir()
            for name in ("state.sqlite3", "config.json"):
                source = self.shared_data / name
                if source.exists(): shutil.copy2(source, migration_copy / name)
            migrate(migration_copy)
            if not self_check(stage):
                raise RuntimeError("新版本启动自检失败")
            # Only after migration and startup checks succeed do migrated copies replace live small data.
            for name in ("state.sqlite3", "config.json"):
                migrated = migration_copy / name
                if migrated.exists():
                    live_temp = self.shared_data / f".{name}.update"
                    shutil.copy2(migrated, live_temp)
                    os.replace(live_temp, self.shared_data / name)
            shutil.rmtree(migration_copy)
            if manifest.get("broker_upgrade"):
                broker_source = stage / "broker"
                broker_releases = self.runtime_root / "broker-releases"
                broker_releases.mkdir(exist_ok=True)
                broker_final = broker_releases / version
                os.replace(broker_source, broker_final)
                broker_pointer = self.runtime_root / "broker-versions.json"
                broker_state = {"current": None, "previous": None}
                if broker_pointer.exists(): broker_state.update(json.loads(broker_pointer.read_text(encoding="utf-8")))
                broker_state = {"current": version, "previous": broker_state.get("current"),
                                "permissions": manifest.get("broker_permissions", [])}
                broker_temp = broker_pointer.with_suffix(".tmp")
                broker_temp.write_text(json.dumps(broker_state, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(broker_temp, broker_pointer)
            os.replace(stage, final)
            state = {"current": None, "previous": None}
            if self.pointer.exists(): state.update(json.loads(self.pointer.read_text(encoding="utf-8")))
            state = {"current": version, "previous": state.get("current")}
            temp = self.pointer.with_suffix(".tmp")
            temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, self.pointer)
            keep = {value for value in state.values() if value}
            for release in self.releases.iterdir():
                if release.is_dir() and release.name not in keep: shutil.rmtree(release)
            return version
        except Exception:
            if stage.exists(): shutil.rmtree(stage)
            raise

    def rollback_program(self) -> str:
        if not self.pointer.exists(): raise RuntimeError("没有可回滚版本")
        state = json.loads(self.pointer.read_text(encoding="utf-8"))
        previous = state.get("previous")
        if not previous or not (self.releases / previous).exists():
            raise RuntimeError("上一版程序不存在")
        new_state = {"current": previous, "previous": state.get("current")}
        temp = self.pointer.with_suffix(".tmp")
        temp.write_text(json.dumps(new_state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.pointer)
        return previous

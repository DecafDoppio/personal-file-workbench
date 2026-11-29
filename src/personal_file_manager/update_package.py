from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import platform
import zipfile
from pathlib import Path

from .contracts import SafetyError
from .update_channel import LOCAL_TEST_UPDATE_CHANNEL
from .updater import LocalUpdater, PROTECTED_NAMES


def build_package(source: Path, output: Path, version: str, signing_key: bytes,
                  system_name: str | None = None, architecture: str | None = None,
                  min_compatible_version: str = "0.1.0", data_version: int = 1,
                  notes: str = "", channel: str = LOCAL_TEST_UPDATE_CHANNEL) -> Path:
    source = source.resolve(strict=True)
    if not source.is_dir(): raise NotADirectoryError(source)
    files: list[dict[str, str]] = []
    paths: list[tuple[Path, str]] = []
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(source).as_posix()
        if any(part.casefold() in PROTECTED_NAMES for part in Path(relative).parts):
            raise SafetyError(f"运行包含受保护路径：{relative}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        files.append({"path": relative, "sha256": digest})
        paths.append((path, relative))
    manifest = {
        "version": version, "platform": (system_name or platform.system()).casefold(),
        "architecture": (architecture or platform.machine()).casefold(),
        "min_compatible_version": min_compatible_version, "data_version": data_version,
        "files": files, "migrations": [], "notes": notes,
        "channel": channel, "broker_upgrade": False, "broker_permissions": [],
    }
    manifest["signature"] = hmac.new(
        signing_key, LocalUpdater.canonical_manifest(manifest), hashlib.sha256
    ).hexdigest()
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for path, relative in paths: archive.write(path, relative)
    temporary.replace(output)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成本地离线更新包")
    parser.add_argument("source", type=Path); parser.add_argument("output", type=Path)
    parser.add_argument("--version", required=True); parser.add_argument("--signing-key-file", type=Path, required=True)
    parser.add_argument("--min-compatible-version", default="0.1.0"); parser.add_argument("--data-version", type=int, default=1)
    parser.add_argument("--platform", dest="system_name"); parser.add_argument("--architecture")
    parser.add_argument("--channel", default=LOCAL_TEST_UPDATE_CHANNEL)
    parser.add_argument("--notes", default="")
    args = parser.parse_args(argv)
    key = args.signing_key_file.read_bytes()
    print(build_package(args.source, args.output, args.version, key, args.system_name, args.architecture,
                        min_compatible_version=args.min_compatible_version,
                        data_version=args.data_version, notes=args.notes, channel=args.channel))
    return 0


if __name__ == "__main__": raise SystemExit(main())

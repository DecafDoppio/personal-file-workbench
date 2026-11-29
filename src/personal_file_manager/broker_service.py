from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

from .broker.base import FileOperationBroker, PathPolicy
from .broker.gio import GioBackend
from .broker.windows import IFileOperationAdapter
from .config import AppConfig, is_mount_read_only
from .contracts import OperationItem, OperationKind, OperationPlan, OperationFailure, SafetyError
from .logging_setup import configure_logging


def decode_plan(data: dict) -> OperationPlan:
    return OperationPlan(
        operation_id=str(data["operation_id"]), kind=OperationKind(data["kind"]),
        library_root=str(data["library_root"]),
        items=tuple(OperationItem(**item) for item in data["items"]),
        created_at=str(data["created_at"]), approved=bool(data.get("approved", False)),
        allow_replace=bool(data.get("allow_replace", False)),
    )


def execute_plan_file(shared_data: Path, plan_file: Path, copy_destination_root: Path | None = None) -> dict:
    shared_data = shared_data.resolve(strict=True)
    config = AppConfig(shared_data); config.load()
    library_root = config.library_root()
    raw = plan_file.resolve(strict=True).read_text(encoding="utf-8")
    plan = decode_plan(json.loads(raw))
    if plan.kind not in {OperationKind.COPY, OperationKind.SYSTEM_TRASH} and is_mount_read_only(library_root):
        raise SafetyError("资料库只读或挂载状态不安全，代理拒绝写操作")
    backend = IFileOperationAdapter() if os.name == "nt" else GioBackend()
    broker = FileOperationBroker(PathPolicy(library_root, shared_data), backend)
    result = broker.execute(plan, copy_destination_root)
    return {"operation_id": result.operation_id, "completed": len(result.completed),
            "pending": len(result.pending), "error": result.error}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="独立、安全、可审计的文件操作代理")
    parser.add_argument("--shared-data", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--copy-destination-root", type=Path)
    args = parser.parse_args(argv)
    logger = configure_logging(args.shared_data)
    try:
        output = execute_plan_file(args.shared_data, args.plan, args.copy_destination_root)
        logger.info("broker_completed %s", json.dumps(output, ensure_ascii=False))
        print(json.dumps(output, ensure_ascii=False))
        return 0
    except OperationFailure as exc:
        output = {"operation_id": exc.result.operation_id, "completed": len(exc.result.completed),
                  "pending": len(exc.result.pending), "error": str(exc)}
        logger.error("broker_partial_failure %s", json.dumps(output, ensure_ascii=False))
        print(json.dumps(output, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        logger.exception("broker_rejected")
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())


from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from .contracts import OperationFailure, OperationPlan, OperationResult


class BrokerProcessClient:
    """UI-side IPC client. The separate broker process revalidates and performs all byte operations."""

    def __init__(self, shared_data: Path):
        self.shared_data = shared_data.resolve(strict=True)
        self.plan_dir = self.shared_data / "plans"; self.plan_dir.mkdir(exist_ok=True)

    def execute(self, plan: OperationPlan, copy_destination_root: Path | None = None) -> OperationResult:
        plan_path = self.plan_dir / f"{plan.operation_id}.json"
        plan_path.write_text(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            command = [sys.executable, "-m", "personal_file_manager.broker_service",
                       "--shared-data", str(self.shared_data), "--plan", str(plan_path)]
            if copy_destination_root is not None:
                command.extend(["--copy-destination-root", str(copy_destination_root.resolve(strict=True))])
            result = subprocess.run(command, capture_output=True, text=True)
            stream = result.stdout if result.returncode == 0 else result.stderr
            try: payload = json.loads(stream.strip().splitlines()[-1])
            except (json.JSONDecodeError, IndexError) as exc:
                raise RuntimeError(stream.strip() or "文件操作代理没有返回结果") from exc
            completed_count = int(payload.get("completed", 0))
            operation_result = OperationResult(plan.operation_id, list(plan.items[:completed_count]),
                                               list(plan.items[completed_count:]), payload.get("error"))
            if result.returncode != 0: raise OperationFailure(payload.get("error", "代理拒绝操作"), operation_result)
            return operation_result
        finally:
            plan_path.unlink(missing_ok=True)


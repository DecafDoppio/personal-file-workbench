import json
from pathlib import Path

import pytest

from personal_file_manager.broker_service import decode_plan
from personal_file_manager.contracts import OperationKind


def test_decode_plan_contract():
    plan = decode_plan({
        "operation_id": "synthetic", "kind": "move", "library_root": "/tmp/library",
        "items": [{"source": "/tmp/library/a", "destination": "/tmp/library/b",
                   "expected_source_mtime_ns": 1, "expected_source_size": 2}],
        "created_at": "now", "approved": True, "allow_replace": False,
    })
    assert plan.kind is OperationKind.MOVE and plan.items[0].expected_source_size == 2


def test_decode_plan_rejects_unknown_operation():
    with pytest.raises(ValueError):
        decode_plan({"operation_id": "x", "kind": "erase", "library_root": "/tmp/x",
                     "items": [], "created_at": "now"})

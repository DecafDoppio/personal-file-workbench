#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$project_dir/src"
sample_dir="$project_dir/.dev/synthetic-library"
shared_dir="$project_dir/.dev/shared-data"
python3 -m personal_file_manager.sample_data "$sample_dir"
exec python3 -m personal_file_manager.main --library "$sample_dir" --shared-data "$shared_dir"


from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path


SAMPLE_FILES = {
    "2026.08.18 城市更新汇报": ["方案初稿.docx", "方案审阅.pdf", "数据清单.xlsx", "~$临时稿.docx"],
    "2026.07.03 社区调研": ["访谈纪要.docx", "照片01.jpg", "汇报V02.pptx"],
    "长期资料": ["品牌规范.pdf", "联系人.csv", ".索引缓存"],
}


def generate(target: Path, allowed_project_root: Path | None = None) -> Path:
    target = target.resolve()
    allowed_project_root = (allowed_project_root or Path.cwd()).resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if not (target == allowed_project_root or allowed_project_root in target.parents or target == temp_root or temp_root in target.parents):
        raise RuntimeError("合成示例只允许生成在当前项目或系统临时目录")
    target.mkdir(parents=True, exist_ok=True)
    for folder, files in SAMPLE_FILES.items():
        directory = target / folder
        directory.mkdir(exist_ok=True)
        for index, name in enumerate(files):
            path = directory / name
            path.write_bytes(f"synthetic-{index}\n".encode())
            timestamp = 1_754_000_000 + index * 100
            os.utime(path, (timestamp, timestamp))
    (target / "根目录说明.txt").write_text("仅用于合成测试。\n", encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="生成不会读取真实资料的合成示例树")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    print(generate(args.target))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


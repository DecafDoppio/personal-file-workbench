import re
from pathlib import Path


PROJECT = Path(__file__).resolve().parent.parent


def escape_value(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\n", r"\n")
        .replace("\r", r"\r")
        .replace("\t", r"\t")
    )


def create_shortcut(project: Path) -> Path:
    project = project.resolve()
    template = project / "packaging/linux/personal-file-workbench.desktop.in"
    launcher = (project / "scripts/launcher.py").as_posix().replace("%", "%%")
    # Exec quoting is applied on top of the desktop entry's string escaping.
    launcher = re.sub(r'(["`$\\])', r'\\\1', launcher)
    icon = (project / "src/personal_file_manager/assets/app-icon-blue.png").as_posix()
    replacements = {"@LAUNCHER@": f'"{escape_value(launcher)}"', "@ICON@": escape_value(icon)}
    entry = re.sub(r"@LAUNCHER@|@ICON@", lambda match: replacements[match[0]],
                   template.read_text(encoding="utf-8"))

    shortcut = project / "启动个人文件工作台.desktop"
    shortcut.write_text(entry, encoding="utf-8", newline="\n")
    shortcut.chmod(shortcut.stat().st_mode | 0o100)
    return shortcut


if __name__ == "__main__":
    print(create_shortcut(PROJECT))

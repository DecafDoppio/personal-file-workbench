# 个人文件工作台

文件越攒越多，光靠文件夹和临时起的文件名，很快就找不回来了。个人文件工作台把找文件、整理资料、给图片加水印和打印归档放在一个窗口里。

## 主要功能

- **找文件**　按日期、项目、类型浏览，也可以按名称搜索。常用文件夹可以固定，索引只读取文件名、大小和时间等元数据。
- **批量改名和整理**　批量改名、移动、复制和回收都可以先看预览。操作有记录，误移入应用回收站的文件可以恢复。
- **图片水印**　在「证照调用」里选一张已保存的图片，填上用途和有效期，就能导出铺满斜向文字水印的副本。可以限制导出大小，原图加密保留。配置 WebDAV 后，还可以上传一份 300 KB 以下的水印副本。
- **打印归档**　给 PDF 每页加二维码，之后扫码就能查到归档。打印控制在 Windows 上使用，Linux 可以查询、扫码和下载。

## 第一次打开

到 [GitHub Releases](https://github.com/DecafDoppio/personal-file-workbench/releases/latest) 下载启动 ZIP，完整解压后再打开。需要先安装 Python 3.12。第一次启动会联网准备独立的运行环境，可能要等几分钟。

- **Windows**　确认 `py -3.12 -V` 能找到 Python，再双击 `启动个人文件工作台.vbs`。第一次运行会生成带蓝色图标的快捷方式。如果只有 `python -V` 显示 3.12，也可以在项目目录运行 `python scripts/launcher.py`。
- **Linux / Deepin**　如果 `python3 -V` 显示 3.12，在项目目录运行 `bash 启动个人文件工作台.sh`。想双击打开，可以先运行 `python3 scripts/create_linux_shortcut.py`，再打开生成的 `启动个人文件工作台.desktop`。如果系统的 `python3` 是旧版本，可以直接运行 `python3.12 scripts/launcher.py`。

在设置向导中，先选存放配置和应用状态的目录，再选要管理的资料库。建议先建个临时文件夹，放几份可丢弃的样本，试试批量改名和恢复。需要打印归档或摄像头扫码时，再到「设置与维护 → 可选功能」安装。

## 开发和测试

开发脚本会在 `.dev/` 下生成合成资料和独立状态。请用这些样本做开发测试。

| | Windows PowerShell | Linux / Deepin |
|---|---|---|
| 创建环境 | `py -3.12 -m venv .venv` | `python3.12 -m venv .venv` |
| 安装开发依赖 | `.venv\Scripts\python -m pip install -r requirements-dev.txt` | `.venv/bin/python -m pip install -r requirements-dev.txt` |
| 启动开发版 | `.\scripts\dev.ps1` | `./scripts/dev.sh` |
| 运行测试 | `$env:PYTHONPATH = "src"; .venv\Scripts\python -m pytest` | `PYTHONPATH=src .venv/bin/python -m pytest` |

代码在 `src/personal_file_manager/`。界面在 `qml/`，文件操作由 `broker/` 中的平台实现负责，打印归档在 `print_plugin/`。可选依赖分别列在 `requirements-print.txt` 和 `requirements-scan.txt`。平台打包说明见 [Windows](packaging/windows/README.md) 和 [Linux](packaging/linux/README.md)。

## 本地测试更新

GitHub Releases 提供的启动 ZIP 请解压后直接使用。程序内的 ZIP 更新入口用于 `local-test` 通道，内置 HMAC 密钥随源码公开，只适合在隔离环境中验证更新和回滚流程。

## 许可证

项目采用 [MIT 许可证](LICENSE)。随附的 [Lucide 图标许可](src/personal_file_manager/assets/icons/LICENSE) 保留在资源目录。

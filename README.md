# 个人文件工作台

文件越攒越多，光靠文件夹和临时起的文件名，很快就找不回来了。个人文件工作台可以把现有资料库按日期、类型和项目归拢起来，常用文件夹可以固定，改名、移动和恢复都有记录可查。

一批文件要改名时，可以先看每个文件会改成什么样，再决定是否执行。移动、复制和回收也会先给出预览，默认保留同名文件。索引只读取文件名、大小、时间等元数据。

另外几件事也能在同一个窗口做完。证照可以加密保存，按用途和有效期导出带水印的副本。打印归档能给 PDF 每页加二维码，之后扫一下就能找回文档。打印控制在 Windows 上使用，Linux 可以查询、扫码和下载归档。

## 第一次打开

需要 Python 3.12。第一次启动会准备独立的运行环境并安装基本依赖，可能要等几分钟。

- **Windows**　双击 `启动个人文件工作台.vbs`。第一次运行会在同一目录生成带蓝色图标的快捷方式。
- **Linux / Deepin**　在项目目录运行 `bash 启动个人文件工作台.sh`。想双击打开，可以先运行 `python3 scripts/create_linux_shortcut.py`，再打开生成的 `启动个人文件工作台.desktop`。移动项目目录后，重新生成一次即可。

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

`0.3.7` 的 GitHub 首发提供源码。程序的 ZIP 更新入口仅用于显式的 `local-test` 通道，内置 HMAC 密钥随源码公开，只适合在隔离环境中验证更新和回滚流程。正式分发更新包需要独立的签名方案。请勿把来源不明的 ZIP 交给此入口。

## 许可证

项目采用 [MIT 许可证](LICENSE)。随附的 [Lucide 图标许可](src/personal_file_manager/assets/icons/LICENSE) 保留在资源目录。

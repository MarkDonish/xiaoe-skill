# Xiaoetong Codex 技能

本仓库提供一个可公开发布、离线优先的 Codex 技能：把操作者已经获准
访问的一场小鹅通回放，处理为本地逐字稿、受边界约束的课程产物，以及由
操作者指定的 Obsidian 笔记。Agent 只负责轻量编排；媒体、语音识别、状态、
哈希和日志都留在本机。

仓库不包含浏览器状态、Cookie、Token、凭据、课程媒体、逐字稿、模型文件、
二进制依赖或个人知识库数据。clear-HLS 路径有明确边界：必须先取得个人离线
备份授权，只接受浏览器已经观察到的一个 clear VOD manifest（通过 stdin 传递），
拒绝 DRM、加密、非 VOD 和不安全主机，并且绝不持久化签名 URL 或会话材料。

## 包结构

下面两个目录都是可独立安装的技能包。每个包都含有 `SKILL.md`、平台说明、
references，以及它所调用的 portable Python/Node runtime 的完整副本。

```text
macos/xiaoeskill/   # copy this folder as a skill on macOS
windows/xiaoeskill/ # copy this folder as a skill on Windows
shared/             # canonical runtime/references used for parity checks
```

包内 runtime 是有意复制的，因此复制任一平台目录时不依赖仓库相对路径。
`shared/` 是审阅与一致性检查副本，不要把它作为第三个技能包安装。

## macOS 安装

1. 将 `macos/xiaoeskill` 复制到控制器使用的技能目录（例如
   `<skill-install-root>/xiaoeskill`）。确保 `runtime/` 与 `references/` 和
   `SKILL.md` 位于同一包内。
2. 安装 Python 3.10+；验证 `python3 --version`。
3. 安装 `ffmpeg` 与 `ffprobe`；验证二者均可执行。
4. 安装本地 `whisper.cpp` CLI 和你获准使用、单独下载的模型；不要提交模型。
5. 如需浏览器 HLS bridge，安装 Node.js 18+ 并配置控制器支持的浏览器 bridge。
   不要导出 Cookie 或浏览器存储。
6. 阅读 [`CUSTOMIZATION.md`](CUSTOMIZATION.md)，在处理回放前设置数据/任务、
   浏览器、可执行文件/模型、音频和 Obsidian 选项。

快速检查：

```sh
python3 shared/checks/verify_package.py
python3 -m py_compile macos/xiaoeskill/runtime/*.py
```

## Windows 安装

1. 将 `windows/xiaoeskill` 复制到控制器使用的技能目录（例如
   `<skill-install-root>\xiaoeskill`）。确保 `runtime\` 与 `references\` 和
   `SKILL.md` 位于同一包内。
2. 安装 Python 3.10+；验证 `py -3 --version`。
3. 安装 `ffmpeg.exe` 与 `ffprobe.exe`；验证它们已在 `PATH`，或按
   [`CUSTOMIZATION.md`](CUSTOMIZATION.md) 设置明确的环境变量。
4. 安装本地 `whisper.cpp` CLI 和你获准使用、单独下载的模型；不要提交模型。
5. 如需浏览器 HLS bridge，安装 Node.js 18+ 并配置控制器支持的浏览器 bridge。
   不要导出 Cookie 或浏览器存储。
6. 阅读 [`CUSTOMIZATION.md`](CUSTOMIZATION.md)，在处理回放前设置数据/任务、
   浏览器、可执行文件/模型、音频和 Obsidian 选项。

PowerShell 快速检查：

```powershell
py -3 shared/checks/verify_package.py
py -3 -m py_compile (Get-ChildItem windows/xiaoeskill/runtime/*.py)
```

## 可移植配置

只有在没有提供环境变量时，runtime 才会根据当前主机用户目录推导默认值。
为了让安装可复现，请显式设置以下变量：

| 变量 | 用途 |
|---|---|
| `XIAOESKILL_DATA_DIR` | 每用户数据根目录 |
| `XIAOESKILL_JOBS_DIR` | 数据根目录下的任务根目录 |
| `XIAOESKILL_WHISPER_MODEL` | 本地 Whisper 模型路径 |
| `XIAOESKILL_WHISPER_CLI` | 本地 Whisper 可执行文件 |
| `XIAOESKILL_FFMPEG` / `XIAOESKILL_FFPROBE` | 媒体工具 |
| `XIAOESKILL_CHUNKER` | 可选的分块器覆盖路径 |
| `XIAOESKILL_PYTHON` | Node bridge 使用的 Python 命令 |
| `XIAOESKILL_BROWSER_CDP_URL` | 使用浏览器时的明确 CDP endpoint |
| `XIAOESKILL_OBSIDIAN_VAULT` | 操作者选择的主库 |
| `XIAOESKILL_OBSIDIAN_MIRROR` | 操作者选择的可选镜像库 |

这里的路径只是示例/占位符。runtime 不假设任何个人绝对路径，以上变量值也
不会写入仓库。

## 授权、隐私与安全边界

技能只处理操作者已经能够访问且获准处理的回放，不是登录、爬虫、绕过付费墙、
恢复凭据或解除 DRM 的工具。媒体获取按离线优先顺序执行：本地文件、可见的
官方下载/导出、授权的浏览器 page-asset、明确确认个人离线备份后观察到的单个
clear-HLS VOD、操作者控制的官方 API，最后才是明确批准的正常播放音频捕获。
如果前五条路径都不可用，必须记录 `MEDIA_ACQUISITION_BLOCKED`，不能猜测 URL
或伪造课程内容。

不得读取或导出 Cookie、localStorage、sessionStorage、历史记录、凭据、隐藏 Token、
播放器内部数据或 DRM 材料；不得把媒体、逐字稿、签名 URL、密钥、许可证或浏览器
存储上传到外部服务。HLS 下载器会拒绝加密/密钥请求、非 VOD、私有或保留地址、
不安全跳转和媒体时长不匹配，并只写入脱敏状态、哈希、计数与时长。

处理结果、浏览器数据和任务文件默认留在本机；不要把完整逐字稿或详细日志粘贴到
Agent 上下文或公开 issue。技能不会创建 cron、服务、启动钩子、watchdog 或后台
worker。详见平台包中的 `references/`，以及安装后必须完成的
[`CUSTOMIZATION.md`](CUSTOMIZATION.md)。

## 检查与许可证

仓库内的 focused checker 会验证双平台包结构与 parity、路径解析、文档链接、私有
绝对路径/secret 缺失，以及 Windows 包的平台边界。发布前请从仓库根目录运行：

```sh
python3 shared/checks/verify_package.py
python3 -m py_compile shared/runtime/*.py macos/xiaoeskill/runtime/*.py windows/xiaoeskill/runtime/*.py
```

本项目使用 MIT License，详见 [`LICENSE`](LICENSE)。

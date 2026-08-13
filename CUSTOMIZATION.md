# 安装后的本地定制清单

这个包故意不携带个人配置。首次处理真实回放前，接收者必须在目标主机完成以下
每一项选择和验证；清单中的值只留在本机，不要提交回公共仓库。这里不请求凭据、
Cookie、Token 或浏览器存储。

## 1. 安装位置与包副本

- 让目标 Agent 从自己的配置发现 skill root，由操作者确认后再复制**一个**平台包：
  `macos/xiaoeskill` 或 `windows/xiaoeskill`。
- 保持 `SKILL.md`、`runtime/`、`references/` 和 `agents/openai.yaml` 在同一包内；
  `shared/` 只用于 parity/checker，不作为第三个技能安装。
- 目标目录若已存在，先人工决定备份/迁移，不要静默覆盖。
- 不要把朋友机器的 skill 目录、浏览器 profile、缓存或 job tree 复制进仓库，也不
  要把仓库路径当成目标主机的默认路径。

## 2. 数据与任务路径

- 设置 `XIAOESKILL_DATA_DIR` 为目标主机上的私有本地数据根目录。
- 设置 `XIAOESKILL_JOBS_DIR` 为该数据根目录下、用于可恢复任务的子目录。
- 验证 jobs 目录存在、可写、不是符号链接，也不是公共同步目录；HLS 下载器会拒绝
  超出该根目录的任务。
- 将媒体、ASR 日志、原始逐字稿和状态回执留在本机，不放进 Git、公共 issue 或
  Obsidian 阅读目录。

## 3. 本地工具与模型

- 根据主机选择 Python 3.10+ 命令：macOS 通常为 `python3`，Windows 通常为
  `py -3`。只有浏览器 bridge 需要非默认 Python 时才设置 `XIAOESKILL_PYTHON`。
- 安装 `ffmpeg` 与 `ffprobe`；如果不在 `PATH`，分别设置
  `XIAOESKILL_FFMPEG` 和 `XIAOESKILL_FFPROBE`。
- 安装本地 `whisper.cpp` CLI 和有权使用的模型，设置
  `XIAOESKILL_WHISPER_CLI` 与 `XIAOESKILL_WHISPER_MODEL`；二进制和模型不加入本仓库。
- 默认使用包内 `chunk_whisper_json.py`。只有在审阅过本地替代品后，才通过
  `XIAOESKILL_CHUNKER` 显式覆盖。
- 先用版本命令验证工具，再开始作业；回报只包含工具名称/版本和通过/失败状态，
  不要发送环境变量 dump 或凭据。

## 4. 浏览器选择与能力契约

- 选择能显示操作者本人已授权回放页的宿主浏览器整合。Codex 优先使用 Codex
  Browser；其他 Agent 只有在自己的浏览器契约通过后才可复用浏览器路线。
- 由目标 Agent 报告并由操作者确认 `XIAOESKILL_BROWSER_CDP_URL`（如该宿主使用
  CDP）；不要猜端口、进程、profile 或朋友的登录态。
- 只选择一个可见 URL 或回放 ID 对应的回放标签页。不得使用无登录态 profile，
  不得导出 Cookie、localStorage、sessionStorage、历史或隐藏播放器数据。
- HLS acquisition 需要本次作业新取得的个人离线备份确认；`distribution` 仍为
  `prohibited`。一个 clear、VOD、授权 manifest 才能进入受控 bridge。
- 若 bridge 报告零/多个 HLS 候选、加密/DRM、live playlist、时长不符或安全跳转
  失败，记录 `BROWSER_HLS_UNAVAILABLE`，转到合法离线路径；不得放宽检查。
- 没有浏览器契约时，直接使用本地媒体、可见官方下载/导出、官方 API 或经批准的
  音频路径；都不可用时记录 `MEDIA_ACQUISITION_BLOCKED`。

## 5. 音频降级选择

- 优先顺序是本地媒体、可见官方下载/导出、授权 page-asset、授权 clear-HLS 和
  文档化官方 API；正常播放系统音频仅为最后路线。
- 只有操作者明确接受实时播放时长和输出设备影响，才选择系统音频捕获；必须先
  获得捕获设备和时长批准。
- **macOS**：选择并验证获准的系统音频设备（例如 BlackHole 2ch），确认设备名称
  和采样率；详见 `macos/xiaoeskill/references/audio-transcription.md`。
- **Windows**：选择并验证已安装的 Windows mixer 或 virtual cable，确认设备名称和
  采样率；详见 `windows/xiaoeskill/references/audio-transcription.md`。
- 没有音频设备契约的通用 Agent 只能接收本地媒体。未经单独批准不得捕获麦克风，
  不得用捕获绕过 DRM、登录、购买、反爬或播放限制。

## 6. Obsidian 目标

- 选择一个现有且可写的主 vault，设置 `XIAOESKILL_OBSIDIAN_VAULT`。
- 如需镜像，选择另一个独立且可写的目录并设置 `XIAOESKILL_OBSIDIAN_MIRROR`；
  不需要镜像时保持未设置，不要声称 `MIRROR_VERIFIED`。
- 只通过 renderer 的显式 `--library-name` 选择课程库名称。读者单笔记和详细伴随
  目录应追加写入，不自动删除旧笔记。
- 在进入 `COMPLETE` 前，用 `validate_vault_mirror.py` 验证主库/镜像的 hash parity。
- 没有操作者明确提供的 vault 路径或个人上下文时，使用 `information missing`；
  不创建、猜测或复制个人文件夹。

## 7. 隐私与保留

- 浏览器状态、Cookie、Token、密钥、签名 URL、媒体、逐字稿和私有 vault 数据只留在
  本机；不要把完整逐字稿、ASR 日志或 URL 粘贴到 Agent 上下文或公共 issue。
- 对外只返回脱敏的计数、状态、哈希、时长和本地 artifact 路径。定期按自己的保留
  政策审查并删除本地 job/media 数据。
- 包不会创建 scheduled task、daemon、服务、watchdog、startup hook 或后台 worker。

## 8. 许可与第三方选择

- 仓库使用 MIT License。接收者仍需确认 ffmpeg、whisper.cpp、模型权重、浏览器整合、
  音频设备、Obsidian 和课程内容各自的许可/条款。
- 没有权利人的明确许可，不要再分发课程媒体或派生笔记。内置 HLS 授权回执有意将
  distribution 记为 `prohibited`。

完成清单后，再按 [`docs/INSTALLATION.md`](docs/INSTALLATION.md) 的首轮验证回报实际
安装路径、工具结果、浏览器契约/降级状态、音频设备、vault/mirror 可写性和剩余
`information missing`。清单完成不等于课程媒体获取或最终发布已经成功。

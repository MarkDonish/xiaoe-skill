# Agent 兼容性与能力契约

`xiaoeskill` 是一个可移植的本地处理流水线：把操作者已经获准访问的
小鹅通回放交给本地媒体/转写工具，再写入操作者指定的 Obsidian 库。它不是
“安装到任意 Agent 就自动拥有浏览器抓取能力”的承诺。每个接收者都必须在
自己的主机上完成能力发现和一次新鲜验证；无法验证的能力必须标为
`information missing`，不能靠猜测路径、工具名或登录状态补齐。

## 能力分层

| 层级 | 目标宿主 | 默认可做什么 | 浏览器 HLS 状态 | 需要的证据 | 不满足时的降级 |
| --- | --- | --- | --- | --- | --- |
| A：Codex（优先） | 已启用 Codex Browser、文件读写和本地 shell 的 Codex | 可编排完整本地流水线；优先尝试 Codex Browser 的可见回放页，再走本地媒体、官方导出和本地转写 | 只有浏览器契约全部通过、且本次观察到一个授权的 clear VOD manifest 才可用；`pageAssets` 本身不等于媒体导出 | Agent 报告实际浏览器工具、明确 CDP endpoint、可见授权页、可读元信息和可复核的媒体状态 | 转到本地文件/官方导出/合法音频路径；否则记录 `MEDIA_ACQUISITION_BLOCKED` |
| B：宿主原生 skill agent | 具备自己 skill loader、文件读写、shell、浏览器/音频/Obsidian 适配器的 Agent | 复用同一份 `runtime/` 和 references；路径、命令、浏览器和音频设备由宿主适配 | 只有宿主能逐项满足浏览器契约才可用；不能把“有浏览器工具”当成“有小鹅通登录态” | 宿主 Agent 自报配置根目录、工具版本、浏览器会话和 vault 权限，并完成 smoke check | 优先接收操作者提供的本地媒体或官方导出；没有合法媒体则阻塞 |
| C：通用 agent | 没有可验证 skill loader、浏览器会话或本地工具契约的通用 Agent | 只能在操作者提供本地媒体/官方导出、工具和目标目录后编排离线流水线 | **不可用**；不得声称支持浏览器 HLS、登录态桥接或隐藏播放器访问 | 仅需验证本地文件可读、工具可执行、目标目录可写 | 继续离线处理；缺少任一输入时报告 `information missing` 或 `MEDIA_ACQUISITION_BLOCKED` |

“支持”在这里表示：本层级的能力契约通过了当前主机验证，不表示所有版本、浏览器
或账户都能访问课程。SkillSpector 的既有 override 状态保持不变；本文件不授予
任何额外的登录、下载或分发权限。

## 浏览器能力契约

浏览器路线是可选能力，并且必须逐项核验。目标 Agent 在尝试浏览器前应输出一份
不含 Cookie、Token、浏览器存储或完整课程内容的能力报告：

| 契约项 | 必须满足的条件 | 失败含义 |
| --- | --- | --- |
| 浏览器入口 | Agent 能调用自己宿主明确提供的浏览器工具，并指向一个明确的 CDP endpoint（如宿主使用 CDP） | 没有可确认 endpoint 时，不得猜端口、进程或 profile |
| 会话与页面 | 操作者已在该浏览器中打开并登录有权访问的**单个**回放页；页面 URL、标题和回放 ID 可见 | 登录重定向、空白页或多个候选页都不能算通过 |
| 读取范围 | 只能读取可见标题、日期、正文、回放 ID 和小范围 video 状态（`readyState`、`duration`、`paused`、`currentTime`） | 不得读取 Cookie、localStorage、sessionStorage、历史、隐藏 Token、播放器内部数据或 DRM |
| 媒体证据 | page-asset 结果只能作为候选；HLS 只有在同一会话**新观察到一个** clear、VOD、授权的 manifest，且操作者已确认个人离线备份后才可进入下载器 | `video_count=0`、多个/零个候选、加密/DRM、live playlist、时长不符或不安全跳转都是路线阻塞 |
| 交接边界 | URL 只在浏览器内存到受控 stdin bridge；日志、状态、对话和环境变量不得保存签名 URL 或会话材料 | 不能证明安全交接时，停止 HLS 路线并改用离线路径 |

Codex Browser 是本仓库的首选浏览器整合，但它仍须满足上表。浏览器工具存在、页面
看起来已加载或 `pageAssets` 返回成功，都不足以证明有媒体访问权。

## 浏览器不可用时的降级政策

按 `SKILL.md` 的离线优先顺序逐项尝试，不改变授权和安全边界：

1. 接收操作者已经在本机准备好的媒体文件。
2. 使用页面上可见且获准的官方下载/导出。
3. 使用宿主确实能提供的授权 page-asset 导出。
4. 仅当浏览器契约通过且有明确的个人离线备份确认时，使用单个 clear-HLS VOD。
5. 使用操作者批准的官方 API；凭据只能由宿主的本地安全机制注入。
6. 最后才考虑经单独批准的正常播放系统音频捕获。

如果某一层没有浏览器能力，直接跳过第 3、4 项，不要伪造浏览器结果。若前五项
都不可用，且操作者没有批准并配置合法的第 6 项，必须保留
`MEDIA_ACQUISITION_BLOCKED`，说明缺少哪项能力。降级不等于绕过登录、购买、反爬、
DRM 或分发规则；也不能把“浏览器 HLS unavailable”改写成成功。

## 安装后的逐项适配清单

每位接收者都要在自己的主机上补齐以下选择，并把结果留在本地，不提交回公共仓库：

- **路径**：由目标 Agent 报告已配置的 skill root、`XIAOESKILL_DATA_DIR`、
  `XIAOESKILL_JOBS_DIR`、主 Obsidian vault 和可选 mirror；不得复制朋友机器的绝对路径。
- **工具**：验证 Python 3.10+、`ffmpeg`、`ffprobe`、本地 `whisper.cpp` CLI 与模型；
  只有确实启用浏览器 bridge 时才需要 Node.js 18+。
- **浏览器**：记录宿主浏览器工具名、可用的明确 endpoint、可见回放页和契约结果；
  不导出浏览器存储。契约失败就按降级政策走。
- **音频**：选择主机上获准的系统音频设备并确认采样率；macOS 可用经批准的
  BlackHole 2ch 等设备，Windows 使用已安装的 Windows mixer/virtual cable。通用
  Agent 若没有音频设备契约，只能接收本地媒体。
- **知识库**：选择可写的主 vault 和独立 mirror，确认相对目录与镜像校验；没有
  明确路径时使用 `information missing`，不要创建或猜测个人文件夹。

## 给接收者 Agent 的中文 onboarding prompt

将下面的提示原样交给你自己的 Agent；把尖括号内容换成它在本机发现并得到你确认的
值，不要填入 Cookie、Token 或其他秘密：

```text
我要在这台主机安装公开的 xiaoeskill。请先做能力发现，不要猜路径，也不要读取或导出 Cookie、localStorage、sessionStorage、浏览器历史、隐藏播放器数据或凭据。

1. 报告你的 Agent/宿主名称、版本、操作系统、shell、已配置的 skill root、文件读写范围、Python/Node/ffmpeg/ffprobe/whisper.cpp 能力，以及可写的 Obsidian 主库和可选镜像路径。路径必须来自你的配置或我的明确确认；找不到就写 information missing。
2. 先按本机系统选择仓库中的 windows/xiaoeskill 或 macos/xiaoeskill，只安装到我确认的 <skill-root>，不要覆盖现有目录。安装后运行仓库 checker 和 Python 编译检查，并报告实际结果。
3. 逐项验证 XIAOESKILL_DATA_DIR、XIAOESKILL_JOBS_DIR、XIAOESKILL_WHISPER_MODEL、XIAOESKILL_WHISPER_CLI、XIAOESKILL_FFMPEG、XIAOESKILL_FFPROBE、XIAOESKILL_OBSIDIAN_VAULT，以及需要时的 XIAOESKILL_OBSIDIAN_MIRROR。不要把这些值提交或发送到外部。
4. 如果你有浏览器工具，说明工具名和明确的 XIAOESKILL_BROWSER_CDP_URL（若适用），只在我已登录且打开的单个小鹅通回放页上验证可见 URL/标题/回放 ID/小范围 video 状态。只有完整满足浏览器契约并观察到单个授权 clear-VOD manifest 时才报告 browser-HLS 可用；否则明确报告 browser-HLS unavailable 并按离线优先路线降级。
5. 先请求我提供或确认合法的本地媒体/官方导出和 Obsidian 目标。没有合法媒体、工具或目标目录时，停止并报告 information missing 或 MEDIA_ACQUISITION_BLOCKED；不要猜 URL、猜登录态、绕过 DRM/付费/反爬，也不要上传课程内容。

最后只返回：发现的能力、实际安装路径、每项验证命令和结果、浏览器契约/降级状态、仍缺少的输入。不要返回秘密、完整逐字稿或浏览器存储。
```

安装命令和 PowerShell 变体见 [`INSTALLATION.md`](INSTALLATION.md)，完整的每项本地
选择见 [`CUSTOMIZATION.md`](../CUSTOMIZATION.md)。

# AI看B站（vlm-watch）更新日志

## 2.16.0 — 内置视觉描述兜底（默认关闭，opt-in）

- 新增 `skills/vlm-watch/scripts/vision_desc.py`，并在 `vlm_watch.py`（`bili` / `frames`，含旧扫描模式）与 `adapters/vlm_watch_mcp.py`（`vlm_watch_bili` / `vlm_watch_frames`）接入；其他命令与工具保持原样。
- 默认 `off`，原有默认行为、输出字段与耗时不变。显式开启后，在拼图生成后串行逐张调用视觉模型生成中文描述，写入 CLI JSON `vision`、`manifest.json:vision`、`<out>/vision.txt`，并在非 JSON stdout 追加“画面描述”、MCP 文本内容块加 `[vision]` 前缀（原 PNG 图片块保留，不覆盖 `summary.txt`，base64 不落盘）。
- 参数：CLI `--vision-backend/--vision-base-url/--vision-model/--vision-max-tokens/--vision-timeout/--vision-max-sheets`；MCP `vision/vision_base_url/vision_model/vision_max_tokens/vision_timeout/vision_max_sheets`；环境变量 `VLM_WATCH_VISION_*`；API key 只走 `VLM_WATCH_VISION_API_KEY`，不进命令行/MCP/日志/输出。默认 `backend=off`、`base_url=http://127.0.0.1:1234`、`model=""`（自动）、`max_tokens=1536`、`timeout=120`、`max_sheets=4`；配置文件为 `<VLM_WATCH_HOME>/config.json`（或 `VLM_WATCH_CONFIG`）的顶层 `vision` 段；优先级为单次调用参数 > 环境变量 > 配置文件 > 默认值，显式 `off` 覆盖下层，空 `model` 不覆盖下层。
- 后端语义：`lmstudio` 只从 `GET /api/v0/models` 选 `state=="loaded"` 且 `type=="vlm"` 的已加载视觉模型（多个需显式 `model` 匹配，0 个报 `no_loaded_vlm`，不自动加载/切换）；`openai` 必须显式 `model`，调用 `POST {base_url}/v1/chat/completions`；`auto` 先探测 LM Studio 管理接口，仅 HTTP 404/405 才回退 `openai`（且必须显式 `model`），连接失败/超时不回退。
- 隐私与降级：请求只发送拼图（长边 >1024px 或 >4MiB 时在内存重采样，原 PNG 不改）与中性拼图元数据，不发送 B 站标题/简介/评论/弹幕/字幕/Cookie；视觉失败不使主流程失败，返回 `vision.ok=false` 与 `error_code`；超出 `max_sheets` 记 `skipped_max_sheets`，`connect_failed`/`timeout` 后剩余拼图记 `skipped_after_error`；多张串行不并发。
- 实测与限制：作者本机（RTX 4050 Laptop 6GB、Qwen3.8-9B IQ3_XXS、`mmproj` 在 CPU）3×3 竖屏 9 格、1024px 长边、最终提示词单张 `43.24s`（`prompt_tokens=1194, completion_tokens=347`）；LM Studio 0.4.28 build 2 聊天内嵌套调用 `vlm_watch_bili(target="BV1GxUjzgELA", tier="low", vision="lmstudio")` 整条 `52.77s`（`vision.elapsed_sec=48.38`），主模型仅凭文本正确答出 6 格带“补”（格 1/3/4/5/7/8）、水印 `Rocky`、衣袖粉色偏淡紫。LM Studio 0.4.28 的 MCP 工具调用约 60 秒固定超时（超时 `MCP error -32001: Request timed out`），建议 LM Studio 内低档单张 + `vision_max_sheets=1`；多张用 CLI 或无 60s 限制的客户端。`openai` 后端只在 LM Studio `http://127.0.0.1:1234/v1/chat/completions` 显式指定模型做过协议层冒烟（`frames samples/demo.mp4 --tier low`：`vision.ok=true`、`model_state=configured`、1920×1080→1024×576、114.46s、`usage prompt_tokens=1057/completion_tokens=1215`，未附带 `reasoning_effort` 故思考型模型更慢/更耗词元）与 mock 覆盖，**独立 OpenAI 兼容视觉端点未测**；`selftest` 含配置优先级、三种后端、错误码与降级 mock 用例。
- 同步更新 `VERSION`/`plugin.json`/`SKILL.md`/`README.md`/`README.en.md`/`references/cli.md`/`references/workflows-video.md`/`references/CHANGELOG.md` 与版本号；`docs` 写明 opt-in 额外耗时与 60 秒 MCP 超时限制。

## 2.15.6 — 更换双手捧 B 图标

- 将 Skill / README 展示图标 `skills/vlm-watch/assets/icon.png` 从旧版紫色胶片眼睛图标替换为“双手上下合捧 B”的奶油底图标（512×512 PNG，由 1536×1536 原图重采样，≤500 KB）；无依赖或行为变更。

## 2.15.5 — 支持项目与中文免责声明

- 中英文 README 新增“支持这个项目 / Support the project”小节：邀请用户自愿关注作者 B站主页、点赞与给仓库点 Star，不构成许可条件，也不影响任何功能。
- 在“许可证”一节补充中英文免责声明：软件按“现状”提供、使用风险自担，并提醒评估非官方 B站接口与登录态的平台规则风险。
- `LICENSE` 保持标准 MIT 文本不变，GitHub 仍可识别为 MIT 许可证。

## 2.15.4 — 一句话让 AI 安装并使用

- 中英文 README 顶部新增“一句话让 AI 用起来 / Tell your AI to use it”模块：复制一段提示词发给 AI 客户端，由 AI 读取仓库、检查 Python 3.10+ 与 FFmpeg、执行 `npx skills add` 或手动安装，并给出首个视频示例；同时补充 `npx skills use` 免安装试用提示。
- 原“一行安装”与手动方式保留为备选，并标注“一句话”为最省事入口。

## 2.15.3 — 独立实现二维码编码器

- 按 ISO/IEC 18004 独立重写 `bili_qr.py`（字节模式、纠错等级 M、版本 1–40、标准掩码评分），不再包含或改编任何第三方代码；删除第三方声明文件，并移除 README、贡献指南与源码中的第三方署名，项目仅保留根目录 MIT `LICENSE`。二维码编码接口 `encode_qr_matrix(data)` 与 Reed-Solomon 辅助函数保持不变。

## 2.15.2 — 去客户端绑定与一键安装

- 去除公开副本中的客户端专属打包目录与文案：移除客户端专属图标目录与 `plugin.json` 的客户端专属 `extensions` 字段，`plugin.json` 现在是通用 Agent Plugins 1.0.0 清单；`SKILL.md`、`cli.md`、`workflows-video.md` 与 `vlm_watch.py --help` 的二维码样式说明改为“宿主支持富媒体卡片时”（不改变 `--qr-card-style richmedia` 行为）。
- 中英文 README 新增 `npx skills add LongYuLing211/vlm-watch --skill vlm-watch -g -y` 一行安装说明：Skills CLI 自动识别本机 AI 客户端并安装到用户级 skills 目录；手动复制与可选 MCP 配置保留为备选方案。

## 2.15.1 — 公开发布准备与跨平台修正

- 新增 MIT `LICENSE`，`plugin.json` 补充作者、许可、主页、仓库与关键词字段。
- 缺少 `ffmpeg`/`ffprobe` 时给出安装命令与环境变量提示；README 补充三平台安装验证、可选依赖（`yt-dlp`、`faster-whisper`、字体）与 `python3` 使用说明。
- 明确浏览器 Cookie 自动读取的平台范围：Chromium 系自动读取仅 Windows，macOS/Linux 自动读取仅 Firefox；非 Windows 提示改用 Firefox、扫码登录或 `cookie set`。
- 主 CLI 新增 `--version`，更新 `--help` 标题与跨平台示例，并隐藏内部扫码守护进程；自检清理内部修复编号注释与带版本号的临时目录前缀，版本断言改为核对仓库根 `VERSION`；文本文件统一 LF 行尾（`.gitattributes`）。
- 内置自检改用通用合成示例，便于公开仓库独立使用。
- README 重写为项目门面并提供中英双语入口（`README.md` + `README.en.md`）：新增效果演示（合成视频与真实生成的 2×2 拼图）、按客户端分类的安装步骤、常见问题与文档索引；补充贡献指南与 Issue 模板。

## 2.15.0 — 文件管理精简与共享原始数据缓存

- 统一 `~/.vlm-watch/` 目录布局：Cookie、登记表、缓存、MCP 默认输出与临时目录各归其位，旧顶层缓存目录保持兼容。
- 新增共享原始数据缓存 `cache/bili/<BV>_p<分P>/`，元数据、弹幕、字幕、分段弹幕与热评候选跨档位、跨输出目录复用；新增 `--refresh-data` 强制刷新。
- 档位输出目录精简为文字稿、音频转写、拼图、清单与账本；缓存登记折叠为目录级，并增加默认 1GB 的 LRU 配额（`VLM_WATCH_CACHE_MAX_MB` 可调，`0` 关闭）。
- MCP 适配器默认输出到 `~/.vlm-watch/mcp-runs/<BV>_p<分P>/` 并复用目录，视频工具新增 `refresh_data` 参数。

## 2.14.0 — 源视频清晰度策略与共享缓存

- 固定档源视频最高 720P，原片无 720P 时自动选择不高于 720P 的最高可用流；显式 `--resolution >720` 报错并提示改用自定义档。
- 仅 `--tier custom` 可显式 `--resolution 1080`；全局最高 1080P，不下载 4K/8K。
- 源视频与 AI 字幕按“分辨率上限 / 编码 / 音频档位”共享缓存，跨档位、跨输出目录复用；`cleanup` 可清理缓存。

## 2.13.0 — 视频档位体系与结构化文字稿

- 新增固定五档 `minimum/low/medium/high/max`（别名：最低/低/中/高/最高）与 `custom` 自定义档；横屏 2×2、竖屏 3×3，默认 `low`。
- 最低/低档永久解锁；中/高/最高按 5 秒/帧估算解锁，未解锁只返回提示与参数，加 `--confirm-tier` 可强制执行；自定义超出自动放行范围或使用进阶参数需加 `--confirm-advanced`。
- 新增 `--range START-END` 时段采样；采样不足时自动加密补帧并按时间顺序入图，补充帧标注“补”。
- 输出确定性结构化文字稿 `summary.txt`：必填字段超预算时先删 tag、再从简介末尾裁剪；余额按“评论 3 条、弹幕 1 条”轮流纳入，评论跳过带图/GIF，弹幕限定在采样时间窗内并优先大会员样式、置顶与带色弹幕。
- 新增统一的文本/图像 Token 估算与账本；MCP 适配器同步支持档位、时段、补帧与确认参数。

## 2.12.1 — 收藏夹专用 MCP 工具

- MCP 适配器新增 `bili_ro_favorites`，支持按收藏夹标题或 `media_id` 查询内容；标题匹配忽略空格与大小写，同名或未匹配时返回候选列表。
- 通用 `bili_ro` 参数错误时补充专用工具与正确参数提示，改进未加载完整说明的客户端体验。

## 2.12.0 — 下载清晰度、编码与音频档位

- B站下载默认改为 720P HEVC 视频 + 64K 音频；HEVC 不可用时按 AV1、AVC 顺序回退并提示。
- `bili` 新增 `--resolution`（默认 720，按短边计算）、`--video-codec {hevc,avc,av1}` 与 `--audio-quality {64,132,192}`。
- 下载结果记录实际分辨率、编码与音频参数；高文本路径和 yt-dlp 备用路径同步遵循所选策略。

## 2.11.0 — 跨客户端二维码输出

- `cookie qr-start` 新增 `--qr-card-style plain|markdown|richmedia`（默认 `plain`），不再绑定单一宿主的富媒体标记。
- 扫码与媒体展示说明改为通用路径/Markdown/附件描述，兼容不同 AI 客户端与操作系统。

## 2.10.1 — 文档权威范围对齐

- 明确通用参数、默认值与预算规则以 `references/cli.md` 为准，`bili-ro` 子命令、字段与错误码以 `references/biliro.md` 为准。

## 2.10.0 — 评论区图片与 GIF

- 视频、回复、动态和专栏评论解析图片元数据（尺寸、GIF 标记、大小）。
- 评论图片默认下载到 `~/.vlm-watch/cache/media/comments/`，支持 `--comment-media-out` 另存与 `--no-comment-media` 仅保留元数据。
- GIF 评论可抽取均匀帧生成拼图（`--gif-frames`，默认 6 帧），并记录帧数、网格与时长信息。

## 2.9.0 — 搜索筛选、热搜推荐与图文阅读

- `search` 支持发布日期与时长筛选，`click/dm/scores` 排序在相关结果池内重排。
- 新增 `hot`、`recommend`、`related` 子命令，以及视频标签与封面获取选项。
- 新增动态图文 `opus` 与专栏 `article` 正文、图片选择和评论读取；`bili-ro --help` 按功能分组。

## 更早版本

2.8.1 及更早版本的基础能力已并入上述版本，不再逐条列出。
---
name: vlm-watch
description: 当用户想按档位总结或定位B站/本地视频、指定时间段细看、调整采样档位与文字稿预算，或宿主收不到图片像素需要让已加载的本地视觉模型/OpenAI兼容端点把拼图转成中文描述，或只读查看B站账号、投稿/收藏、追番、投币/点赞、关注/粉丝、消息中心、搜索筛选、热搜、首页与相关推荐、视频标签封面、动态图文/专栏、评论图片/GIF，或解析B站分享卡片/截图时使用。
metadata:
  display_name: AI看B站
  display_description: 「AI看B站」把B站/本地视频变成带时间码的拼图与结构化文字稿：固定五档与自定义采样（张数/网格/画布/文本预算/间隔/时间段/确认进阶）、自动补帧标“补”、5秒/帧解锁拦截、热评与采样帧弹幕轮流分配、必填字段优先裁剪、共享原始数据缓存与配额；v2.16.0 新增默认关闭的视觉描述兜底（bili/frames 的 --vision-backend 或 MCP 的 vision），可调用已加载的本地视觉模型或 OpenAI 兼容端点把每张拼图转成中文描述；并支持只读B站查询（资料/投稿/收藏/追番/投币点赞/播放数/关注粉丝/消息/搜索/热搜/推荐/视频图文/评论图片与GIF）、分享卡解析与落盘清理；固定档源最高720P，仅自定义可1080P（不抓4K/8K），HEVC+64K音频。
  version: "2.16.0"
  icon: ./assets/icon.png
---
# AI看B站（原 VLM 看视频）

> `<脚本>` = 用 `python`（Windows）或 `python3`（macOS/Linux）运行 `<本 Skill>/scripts/vlm_watch.py`。本页只做速查与路由；**通用参数/默认值/档位/字段唯一权威见 `references/cli.md`**，**`bili-ro` 子命令/字段/错误码唯一权威见 `references/biliro.md`**，流程见 `workflows-*.md`，版本历史在 `CHANGELOG.md`（无需读）。

## 30 秒速查卡
**最常用**
- 看视频：`<脚本> bili "<链接/BV>" --out "<目录>"`；本地视频或其它链接用 `frames "<路径/链接>" --out "<目录>"`。默认 **低档**。
- 固定档 `--tier minimum|low|medium|high|max`（也接受 最低/低/中/高/最高）：

| 档位 | 横屏 2×2（每张4格） | 竖屏 3×3（每张9格） | 文字稿预算 |
|---|---|---|---|
| `minimum` 最低 | 0 张 / 0 帧 | 0 张 / 0 帧 | 512 字 |
| `low` 低（默认） | 1 张 / 4 帧 | 1 张 / 9 帧 | 512 字 |
| `medium` 中 | 3 张 / 12 帧 | 3 张 / 27 帧 | 1024 字 |
| `high` 高 | 6 张 / 24 帧 | 6 张 / 54 帧 | 1024 字 |
| `max` 最高 | 9 张 / 36 帧 | 9 张 / 81 帧 | 1024 字 |

- **解锁规则**：最低/低永久解锁；中/高/最高按 5 秒/帧估算 `P=(时长÷5)÷每张格数`，`P>1` 解锁中、`P>3` 解锁高、`P>6` 解锁最高（阈值：横屏 >20s / >60s / >120s，竖屏 >45s / >135s / >270s）。不足返回 `tier_locked`（不下载、不抽帧）；把 `hint` 告诉用户，确认后加 `--confirm-tier` 重跑。
- **补帧与拼图**：基础采样不足时自动加密补帧，图左上角标 `补`，JSON/manifest 记 `kind:"fill"` / `fill:true` / `supplement:true`；所有帧按时间顺序入图，固定档正常铺满、无黑格。极短时段缩减帧数时末页自适应网格/画布，不外采、不重复帧。
- **自定义档**：`--tier custom [--sheets N] [--grid CxR] [--sheet-size 1080p|WxH] [--text-budget N] [--sample-interval SEC] [--range START-END] [--resolution 720|1080]`。自动放行区：`sheets 0–12`（0=纯文本）、`grid ≤3×3`、`≤1080P`、`text-budget 0–2048`、`sample-interval 1–30s`；超出须用户确认后加 `--confirm-advanced`（不设硬上限，负值/0格/时间倒置等语法错误直接报错）。仅传自定义参数也会按 custom 处理。参考：先选 1–2 张 2×2/3×3、5–10 秒间隔、512–1024 字。
- **时间段**：`--range 01:10-02:30`（或 `1:10-2:30`、`70-150`），只在区间内采样、帧时间用视频绝对时间；结束超片尾截断并标 `range_clamped`。细看某段用新 `--out` 重跑；单帧用 `frame`/`zoom`。旧 `range` 命令只服务旧版 manifest，遇档位目录会提示改用 `--range`。
- **文字稿**：`<out>/summary.txt` 是插件生成的确定性结构化文字稿（不是模型总结）。必填：作者昵称+UID、标题+BVID+简介+tag、投稿时间、播放/弹幕/点赞/投币/收藏/转发/评论数。超预算先删全部 tag，再从简介末尾往前裁；仍超则保留必填并标 `text_over_budget`。只有必填完整且仍有余额才分配额外内容：评论 3 条→弹幕 1 条轮流，整条纳入不截半句；评论取热评（按赞降序，跳过带图/GIF，含昵称+UID+内容）；弹幕只取采样帧时间窗内（大会员渐变 > 顶部固定/置顶 > 带色，普通白色剔除）。冷门返回 `额外内容: 无（评论 0 条、弹幕 0 条）`。
- **字幕/ASR**：另存 `transcript.txt`（有字幕或 ASR 时），不计入文字稿字数预算；`--asr off` 关闭 ASR。`--json` 看 `summary_text/text_stats/frames/sheets/tokens_est_*/text_budget_chars`；`--fields`/`--compact` 自动隐含 JSON。
- **源视频与清晰度**：固定档源最高 **720P**（无 720P 自动落到 ≤720P 的最高流，兼容 480P/360P），显式 `--resolution >720` 报错并提示改 custom；仅 `--tier custom` 可 `--resolution 1080`（默认仍 720P）；全局最高 **1080P**，不下载 4K/8K。HEVC 优先 + 64K 音频（`--video-codec/--audio-quality` 可调）。档位模式源视频/字幕共享缓存在 `~/.vlm-watch/cache/videos/<BV>_p<分P>_<上限>p_<编码>_<音频>k.{mp4,srt}`，各档位/各 `--out` 复用同一份，`<out>` 下不再放 `downloads/` 视频；`cleanup` 可清缓存。
- **共享数据缓存与精简产物（v2.15.0）**：B站元数据/弹幕/字幕/分段 VIP 弹幕/热评原始候选共享缓存在 `~/.vlm-watch/cache/bili/<BV>_p<分P>/`（`meta.json/danmaku.json/seg_<n>.json/subtitle.srt/comments_raw.json`），跨档位/跨 `<out>` 复用；`--refresh-data` 强制刷新。档位模式 `<out>` 只留 `manifest.json/summary.txt/transcript.*/sheets/`（不再写 `bili_meta.json/danmaku.*/manifest.txt`），JSON `data_cache` 记录来源 `api/cache`。缓存默认 **1GB LRU**（`VLM_WATCH_CACHE_MAX_MB`，0 关闭），`cleanup` 可清；其余媒体缓存统一在 `~/.vlm-watch/cache/media/`。
- **旧版兼容**：显式 `--profile/--preset/--quality/--max-frames/--overview/--with-danmaku/--with-timeline/--manifest/--min-gap/--scene-cut-gap/--scan-fps/--tokens-per-frame` 走 v2.12 旧扫描模式，不能与档位参数混用；新任务优先档位模式。
- **视觉描述兜底（v2.16.0，默认 off）**：仅 `bili`/`frames` 显式传 `--vision-backend auto|lmstudio|openai`（MCP 工具参数 `vision`，另有 `vision_base_url/vision_model/vision_max_tokens/vision_timeout/vision_max_sheets`）才在拼图后逐张调用已加载视觉模型/OpenAI 兼容端点，输出 JSON `vision`、`manifest.json:vision` 与 `<out>/vision.txt`，MCP 文本前加 `[vision]`；默认关闭、零额外耗时，失败不影响主流程。这是 opt-in 额外耗时（本机 1024px 约 43–48s/张）；参数/配置/优先级/错误码唯一权威见 `cli.md`「视觉描述兜底」。**LM Studio 0.4.28 聊天内 MCP 工具约 60 秒超时：建议低档单张 + `vision_max_sheets=1` 且只加载一个 VLM；多张用 CLI 或无 60s 限制的客户端。**
- **产物与登录**：`files`；`cleanup --dry-run`；`cookie status`（扫码 `cookie qr-start` → 立即 `qr-wait`）。

**3 条红线**
- **只读**：`bili-ro` 只发白名单 GET，不点赞/投币/收藏/关注/发评/投稿/删除/标已读；拿不到写「无法获取或为空」，不编造。
- **Cookie 不回显**：不读取或输出 Cookie/CSRF/`qrcode_key`/账号名，不让用户贴 Cookie；二维码只由插件生成，`qr-start` 后展示返回的 `qr_png`（宿主支持富媒体卡片时可加 `--qr-card-style richmedia`）并立即 `qr-wait`。
- **预算只传一次**：同一 `<out>` 仅首命令传 `--token-budget`，追问共用剩余；确认开新周期才加 `--reset-budget`，过期提示 `budget_expired`。

## 意图 → 命令
| 意图 | 入口 |
|---|---|
| 看视频/总结/精确看某段 | `bili` / `frames`（`--tier`，或 `--tier custom --range`）→ 看 `<out>/summary.txt` + `sheets/*.png`；单帧 `frame` / `zoom` |
| B站只读 | 账号 `profile/upstat/followings/followers` · 投稿 `posts` · 收藏追番 `favorites/bangumi` · 互动 `coins/likes` · 消息 `messages` · 搜索推荐 `hot/search/recommend/related` · 视频图文 `video/opus/article/comment-replies`（同 `bili-ro --help` 分组；评论图片看 `pictures[].path`，GIF 看 `sheet_path`） |
| 刷视频/图文 | 首页流 `recommend --fresh-idx N` → 挑 `bvid` 用 `bili` 看；相关推荐 `related <BV>`；图文 `opus <id>` / 专栏 `article cv<id>` 默认前 3 张图，`--images 2,4` 自选 |
| 分享卡 | `sharecard "<图片>"`（二维码解不出时用 `--title "标题" --up "UP主"` 搜索兜底） |
| 清理 | `files` 查登记；`cleanup --dry-run` 预演后清理（永不删 Cookie 与用户无关文件） |

## 视频必做步骤
1. **取回**：`bili`/`frames`，记下 `<out>`。若返回 `tier_locked` 或 `advanced_confirmation_required`，原样概括原因/可用档位并等用户确认；确认后分别加 `--confirm-tier` 或 `--confirm-advanced` 重跑，不擅自绕过。
2. **读文字稿+看图**：先读 `<out>/summary.txt`（或 JSON `summary_text`），再逐张看 `sheets/sheet_*.png`（格上 `#帧号 时间码`，带 `补` 为加密补帧）；完整结构在 `manifest.json`。不得把 `summary.txt` 说成模型总结。若显式开启视觉并有 `vision.txt`/JSON `vision`（MCP 文本前缀 `[vision]`），可用其中中文画面描述；未开启视觉且宿主收不到图片像素时，明说看不到画面而不是编造。
3. **字幕**：需要台词时看 `transcript_file`（`transcript.txt`）或用 `transcript` 切片；无字幕/未开 ASR 时明说，不编造。
4. **补看**：细看时段用 `bili/frames --tier custom --range START-END --out <新目录>`，或对清单帧 `zoom`/`frame`；不要对档位产物用旧 `range`。
5. **作答**：结论带 `[mm:ss]`/`[mm:ss–mm:ss]`，镜头用 `#帧号 @ 时间码`；只依据所见画面/文字稿/台词/弹幕（弹幕须标「弹幕」，ASR 标「本地语音识别，非官方字幕」）。
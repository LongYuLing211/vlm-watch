# vlm_watch.py 参数与行为（v2.16.0 · AI看B站）

> 通用参数/默认值/档位/预算与视频命令的唯一权威；`bili-ro` 子命令/字段/错误码唯一权威见 `biliro.md`。快速上手看 `SKILL.md`；步骤看 `workflows-*.md`；版本历史看 `CHANGELOG.md`。单命令完整选项用 `vlm_watch.py <命令> --help` / `bili-ro <子命令> --help`。

## 视频模式（先看这一节）

- **v2.13.0 起 `frames`/`bili` 默认走档位模式**（等价 `--tier low`）：固定五档或 `--tier custom`；见「视频档位模式」。
- **旧版扫描模式保留**：只有显式传入旧参数（`--profile`、`--preset` 非 auto、`--quality` 非 auto、`--max-frames`、`--overview`、`--with-danmaku`、`--with-timeline`、`--manifest`、`--min-gap`、`--scene-cut-gap`、`--flash-max-sec`、非默认 `--scan-fps`、`--tokens-per-frame` 任一）时走 v2.12 旧路径（「默认值（旧版模式）」及其后旧章节）。
- **不能混用**：档位参数（`--tier/--sheets/--grid/--sheet-size/--text-budget/--sample-interval/--range/--confirm-tier/--confirm-advanced`）与任何旧参数同时出现直接报 `ERROR` rc=2，避免静默忽略。
- 档位模式仍兼容：`--out`、`--json`、`--fields`、`--compact`、`--dry-run`、`--lean/--no-lean`、`--token-budget/--reset-budget/--ledger-dir`、`--asr/--asr-model`、`--refresh-data`（B站强制刷新共享元数据/热评及采样分段 VIP 弹幕）；`bili` 另兼容 `--resolution/--max-height`、`--video-codec`、`--audio-quality`；`frame/zoom` 仍是单帧补看入口；`--vision-*` 在档位模式与旧扫描模式都可用（默认 off，见「视觉描述兜底」）。
- **源分辨率与共享缓存（v2.14.0+）**：固定档源视频最高 **720P**（原片无 720P 自动选 ≤720P 的最高流，如 480P/360P），显式 `--resolution >720` 直接 `ERROR` rc=2 并提示改 custom；仅 `--tier custom` 可 `--resolution 1080`（默认仍 720P，未指定时跟随 `VLM_WATCH_MAX_HEIGHT`）；全局硬上限 **1080P**（`--resolution 2160/4k/8k` 报错；`VLM_WATCH_MAX_HEIGHT` 超过 1080 自动截到 1080；`bili_playurl` 请求 `qn=80, fourk=0` 且严格筛选 ≤cap，无可用流时报错不回退超限流）。
- **共享原始数据缓存（v2.15.0）**：档位模式源视频/AI 字幕缓存在 `~/.vlm-watch/cache/videos/<BV>_p<分P>_<cap>p_<codec>_<aq>k.{mp4,srt,json}`；B站元数据、弹幕、字幕、采样分段 VIP 弹幕、热评原始候选统一缓存在 `~/.vlm-watch/cache/bili/<BV>_p<分P>/`（`meta.json`、`danmaku.json`、`seg_<n>.json`、`subtitle.srt`、`comments_raw.json`）。跨档位/跨 `--out` 复用；`--refresh-data` 忽略缓存重取（元数据/热评 API + 采样分段 VIP 弹幕），网络失败可回退旧缓存并记 `data_cache.api_error`。元数据缓存命中时不再请求 view/pagelist API；`comments_raw.json` 保留原始候选与 `has_picture/pictures_count`，采样文字稿时才过滤带图/GIF 评论。`<out>` 不再生成 `downloads/` 视频/字幕、`bili_meta.json`、`danmaku.json/.txt`、`manifest.txt`；缓存登记为 `cache`，`cleanup` 可清，清后下次重下。

## 视频档位模式（v2.13.0）

### 固定档

| 档位 `--tier`（别名） | 横屏 2×2 | 竖屏 3×3 | 文字稿字数 | 画布默认 |
|---|---|---|---|---|
| `minimum`（min/最低） | 0 张/0 帧 | 0 张/0 帧 | 512 | 不出图（纯文字稿） |
| `low`（低/默认） | 1 张/4 帧 | 1 张/9 帧 | 512 | 横 1920×1080 / 竖 1080×1920 |
| `medium`（mid/中） | 3 张/12 帧 | 3 张/27 帧 | 1024 | 同上 |
| `high`（高） | 6 张/24 帧 | 6 张/54 帧 | 1024 | 同上 |
| `max`（maximum/最高） | 9 张/36 帧 | 9 张/81 帧 | 1024 | 同上 |

- **朝向判定**：`height > width×1.05` 为竖屏（B站 view 的 width/height/rotate 同样换算）；B站 `dimension` 优先，下载后 probe 再校正。
- **采样**：固定档基础间隔 5 秒；先在 `[0,时长]` 内按时长÷间隔向上取整分段并取各段中点；目标帧数不足时自动用最大间隔二分补帧（最小间隔 0.1s），补帧记 `kind:"fill"`、`fill:true`、`supplement:true`，画面左上角烧 `补 #帧号 时间`。所有帧按时间顺序入图；正常固定档铺满目标帧数，不出现黑格。
- **解锁判定**（只看全片时长，不看 `--range` 区间）：`P=(duration÷5)÷每张格数`（横屏每张 4、竖屏每张 9）。最低/低永远解锁；中 `P>1`、高 `P>3`、最高 `P>6`（严格大于），即最短时长：横屏 中 >20s / 高 >60s / 最高 >120s；竖屏 中 >45s / 高 >135s / 最高 >270s。
- **未解锁拦截**：无 `--confirm-tier` 时不下载、不抽帧、不生成图片，返回 JSON `{ok:false, code:"tier_locked", requested_tier, max_feasible_tier, duration_sec, layout, estimated_frames, calc:{p,per_sheet,duration_sec}, hint}`；rc=0。人类文本为一行提示。加 `--confirm-tier` 强制执行，并按需自动加密补帧；`notes` 记录强制原因。
- **最短/最长**：低于 20s 横屏或 45s 竖屏仍可用低档/最低档（低档不受阈值限制）；长视频可按需选最高档，无硬拒绝上限。

### 自定义档 `--tier custom`

- 也可不写 `--tier`，只要出现 `--sheets/--grid/--sheet-size/--text-budget/--sample-interval` 即按 custom 解析。
- 参数与默认：`--sheets N`（默认 1，`0`=纯文本不出图）；`--grid CxR`（列×行，默认横 2×2、竖 3×3）；`--sheet-size`（默认 `1080p`；支持 `720p`/`1080p` 或 `WxH` 如 `1920x1080`、`1080x1920`）；`--text-budget N`（默认 1024 字，`0`=完全不输出正文）；`--sample-interval SEC`（默认 5 秒基础间隔）；`--resolution`（源视频上限，默认 720，可显式 1080；最高 1080，不抓 4K/8K）。
- **自动放行区（不需要确认、不受固定档 5s/帧解锁限制）**：`0 ≤ sheets ≤ 12`；`grid` 每边 `1–3`（如 1×1、2×2、3×3、2×3、3×2）；画布不超过 1080P（横最大 1920×1080、竖最大 1080×1920）；`0 ≤ text-budget ≤ 2048`；`1 ≤ sample-interval ≤ 30`；合法 `--range`。
- **进阶区（需 `--confirm-advanced`）**：`sheets > 12`、任一边 `>3`、`>1080P`、`text-budget > 2048`、`sample-interval` 不在 1–30s 等。未确认时在下载前返回 `{ok:false, code:"advanced_confirmation_required", reasons:[...], requested:{...}, hint}`，rc=0。确认后放行，**不设硬拒绝上限**（模型确认后仍可继续放大张数/网格/分辨率/字数/更小间隔）；只有语法错误（负数、0 格、无法解析、`start≥end`、`start<0`、`NaN`/`≤0` 间隔等）报 `ERROR` rc=2。
- 自定义目标帧数 = `sheets × grid列 × grid行`；按 `--sample-interval` 基础采样后不足同样自动补帧标 `补`，按时间顺序入图；正常铺满所选网格。`--grid 3x3 --sheets 1` 即 9 帧一张。
- **参考配置（避免乱填）**：默认 1 张 2×2（横）/3×3（竖）+ 5s + 512–1024 字即可；细看 1–3 张、5–10s；要完整看 10 分钟视频可用 6–9 张 2×2/3×3 + 1024 字（先确认）；`--sheets 0` 仅文字稿省图像 token。

### 时间段 `--range`

- 写法：`--range 01:10-02:30`、`1:10-2:30`、`70-150`（秒）；帧时间标签/manifest 用视频绝对时间。
- 只在区间内采样；区间内帧数不足时优先补帧；若区间短到最小间隔 0.1s 也放不下目标帧数，则减少实际帧数并记 `reduced`，末页用因子网格自适应（不补区间外帧、不重复帧），并按视频朝向收紧格子/画布避免大片黑边；`notes` 记录“时段/时长过短，自动减少帧数”。
- `end` 超过视频时长截到片尾并记 `range_clamped:true`；`start ≥ end`、`start < 0`、`start ≥ 时长` 报 `ERROR` rc=2。
- 补看某段建议用**新 `--out`** 跑 `bili/frames ... --tier custom --range START-END`；旧 `range` 命令不适用于档位模式产物（会直接报错并提示改用 `--range`）；`frame`/`zoom` 可读档位 manifest 单帧补看。

### 结构化文字稿与裁剪

- `summary.txt` / JSON `summary_text` 是插件按模板生成的确定性文字稿，**不是 LLM 总结**。
- **必填字段**（始终完整）：`作者: 昵称 (UID:...)`、`标题: ...`、`BVID: ...`、`投稿时间: YYYY-MM-DD HH:MM`、`统计: 播放/弹幕/点赞/投币/收藏/转发/评论`、简介与标签（预算允许时）。本地视频无 B站元数据时用文件名/「本地视频」/未知。
- **必填超预算**（`len(mandatory) > text_budget`）：① 先剔除全部 tag（`tags_dropped:true`）；② 仍超则从简介末尾往前裁（`desc_truncated:true`）至不超预算；③ 极端情况 tag 与简介删完仍超：完整保留标题/作者+UID/投稿时间/统计并标记 `text_over_budget:true`（此时正文可超字数）。裁剪发生时不再追加额外内容（`extra_status:"skipped"`）。
- **额外内容分配**（仅必填完整且 `used < text_budget`）：按「评论 3 条 → 弹幕 1 条 → 评论 3 条 → 弹幕 1 条…」轮流；每条整条纳入不截半句（放不下就跳过找下一条），某边没料或放不下由另一边继续；两侧均无可用内容且放得下时末尾写 `额外内容: 无（评论 0 条、弹幕 0 条）`（`extra_status:"none_noted"`），放不下则 `none_no_space`；预算 0 时 `text:""`、`extra_status:"budget_zero"`。
- **热评**：B站 `reply/main`（失败回退 `reply/hot`）取第一页最多 30 条，按点赞降序；`content.pictures` 非空的评论跳过（不记录、不占预算）；每条格式 `评论 @昵称(UID:...): 内容`；取不到时 `comments_note` 说明。
- **画面内弹幕**：按采样帧时间窗匹配——滚动/顶部约 4s（长文本最多 8s）与采样帧相交即候选；用 XML + 采样帧所在 6 分钟分段 protobuf（`seg.so`）合并去重，补齐 XML 仅返回部分池的缺口。优先级：大会员渐变（protobuf `colorful==60001`，五彩渐变特权样式，不是会员标）> 置顶/顶部固定（当前以 `pinned:true` 或 `mode==5` 顶部固定兜底；B站暂无可靠开放“UP 置顶弹幕”字段）> 普通带色（`color != 16777215`）；普通白色剔除（VIP/置顶即使底色白也保留）。同文案去重，按优先级→离采样帧距离→时间排序；每条格式 `弹幕 [mm:ss.s] 文本`。
- `text_stats`：`tags_dropped/desc_truncated/text_over_budget/budget_chars/mandatory_chars/comments_candidates/comments_included/danmaku_candidates/danmaku_included/extra_status/comments_note/chars`。

### Token 估算（v2.13.0 比例，全局生效）

- 文本逐字符权重：汉字/假名/谚文 `0.9`；中文全角标点 `1.0`；空格与换行 `0.25`；英文字母 `0.25`；数字 `0.3`；半角标点/JSON 符号 `0.75`；emoji 及其它非 ASCII `1.5`；合计向上取整（空串记 0，非空至少 1）。不内嵌 tiktoken 词表，保持零依赖；是命令产物估算，不是真实计费。
- 图像：仍按 42px patch 网格 `rows*(cols+1)+2`（每张拼图按整张画布尺寸）；与文本 token 分开估算、分开记账：`tokens_est_image` / `tokens_est_text` / `tokens_est_total`。
- JSON 模式的 `tokens_est_text/total` 按实际打印的 JSON 文本估算（紧凑/`--fields` 后重新计算）；非 JSON 按实际 stdout 文本（含提示行、工作目录等）。
- 固定档文字稿预算按**字符数**（512/1024 字）裁剪；token 数另按上述比例估算用于账本/报告。

### 档位模式输出

- 非 JSON stdout：`summary_text` →（有图时）`拼图:` 列表（`文件 (#起–#止, 起–止, ≈tokens)`；LEAN 下相对 `<out>` 的路径）→ `工作目录: <out>`、`清单: ...` →（有字幕/ASR）`提示: 字幕/ASR 已另存 transcript.txt（N 段；不计入文字稿 X 字预算）` → 各 `提示:`（强制档位/补帧/裁剪/截断等）。
- JSON：`ok/dry_run/mode:"tier"/out/manifest/manifest_json/summary_file/tier/tier_label/requested_tier/custom/text_budget_chars/text_chars/summary_text/text_stats/frames/sheets[]/fill_frames/range{start,end,requested,clamped}/interval_sec/canvas/grid/layout/source_height_cap/duration_sec/tokens_est_image/tokens_est_text/tokens_est_total/token_budget/budget_remaining/ledger/elapsed_sec/notes/transcript_segments/transcript_source/transcript_file/asr/data_cache`（开启视觉或只传视觉调优参数时另有 `vision`，见「视觉描述兜底」），以及 `effective{tier,tier_label,custom,pages,cols,rows,canvas,frames,text_budget,sample_interval,layout}`。`sheets[]` 每项含 `id/file/start/end/cols/rows/canvas_width/canvas_height/tokens_est/fill_count/frame_ids`；`manifest`/`manifest_json` 均指向 `<out>/manifest.json`；`data_cache{source:"api"|"cache",refreshed,path?,api_error?}`。
- 落盘（v2.15.0 精简）：`summary.txt`、`manifest.json`（`mode:"tier"`，含 `config/frames/sheets/text_summary/transcript/notes/data_cache/bilibili?`）、`budget_ledger.json`、`.vlm-watch-owned.json`（非 dry-run）、`sheets/sheet_NNN.png`；有字幕/ASR 时写 `transcript.json/.srt/.txt`。**档位模式不再写 `manifest.txt`、`bili_meta.json`、`danmaku.json/.txt`**（元数据/弹幕/字幕/热评在 `~/.vlm-watch/cache/bili/<BV>_p<分P>/`）；已有旧档位目录（`manifest.json:mode=="tier"`）重跑时顺手清除这四个旧冗余文件。纯文本档（`minimum` 或 `custom --sheets 0`）不下载视频，仅取元数据+热评并存共享原始缓存，跳过抽帧/字幕/ASR，`<out>` 只留 `manifest.json/summary.txt/budget_ledger.json/.vlm-watch-owned.json`。`manifest.json:video.path` 指向共享视频缓存，`bilibili.download.shared_cache/cache_key/height_cap/reused` 记录复用信息。
- `--dry-run`：不抽帧/不写文件/不记账；未解锁或未确认的自定义档在读元数据后即返回（不下载）；已放行的 `bili` 档位 dry-run 为取得尺寸/字幕/弹幕**仍可能下载源视频到共享缓存**（同键已有则复用）；`frames` 本地视频只 probe。

## 视觉描述兜底（v2.16.0，默认关闭，opt-in）

- **定位**：给收不到图片像素的宿主主模型（如只把 MCP 图像块折叠为占位符的本地模型）提供文字兜底。默认 `off`，不开启时行为、输出与耗时与旧版完全一致。显式开启后，在拼图生成完成后**串行**逐张调用视觉模型，把每张拼图转成中文描述，写入 CLI JSON 顶层 `vision`、`manifest.json:vision`、`<out>/vision.txt`（失败也写，写明状态与错误），非 JSON stdout 在末尾追加“画面描述”段落；MCP 文本内容块在 `[raw-json]` 前加 `[vision] ok=...` 摘要并保留原 PNG 图片块。不覆盖 `summary.txt`，不把 base64 落盘。
- **覆盖范围**：仅 `bili` / `frames`（MCP 仅 `vlm_watch_bili` / `vlm_watch_frames`）；`sharecard`、`bili-ro`、`cookie`、`files`、`cleanup` 等首版不接入。纯文本档（`minimum` / `--sheets 0`）无拼图 → `vision.ok=false, error_code:"no_sheets"`；`--dry-run` 不请求模型 → `dry_run_skipped`。旧扫描模式显式传 `--vision-*` 也会追加 `vision`。
- **参数、环境变量与默认值**：

| 配置项 | CLI（`bili`/`frames`） | MCP 工具参数 | 环境变量 | 默认值 |
|---|---|---|---|---|
| 后端 | `--vision-backend` | `vision` | `VLM_WATCH_VISION_BACKEND` | `off` |
| 服务地址 | `--vision-base-url` | `vision_base_url` | `VLM_WATCH_VISION_BASE_URL` | `http://127.0.0.1:1234` |
| 模型 | `--vision-model` | `vision_model` | `VLM_WATCH_VISION_MODEL` | 空（自动探测） |
| 最大生成词元 | `--vision-max-tokens` | `vision_max_tokens` | `VLM_WATCH_VISION_MAX_TOKENS` | `1536` |
| 单张超时（秒） | `--vision-timeout` | `vision_timeout` | `VLM_WATCH_VISION_TIMEOUT` | `120` |
| 最多描述拼图数 | `--vision-max-sheets` | `vision_max_sheets` | `VLM_WATCH_VISION_MAX_SHEETS` | `4` |
| API key（接口密钥） | 不提供 | 不提供 | `VLM_WATCH_VISION_API_KEY` | 空 |

  `--vision-backend` 取值 `off` / `auto` / `lmstudio` / `openai`。`base_url` 末尾带 `/v1` 会自动去掉后再拼接口路径；本机回环地址（`127.0.0.1`/`localhost`/`::1`）绕过系统代理，远程地址走系统代理。**API key 只从环境变量读取**（`Authorization: Bearer`），不进命令行、不进 MCP 参数、不写日志、不回显到任何输出（错误文本会脱敏）。
- **配置文件与优先级**：配置文件为 `<VLM_WATCH_HOME>/config.json`（未设 `VLM_WATCH_HOME` 即 `~/.vlm-watch/config.json`，本机 `C:\Users\XuLingXiang\.vlm-watch\config.json`），也可用 `VLM_WATCH_CONFIG` 指定其他路径；只读取顶层 `vision` 对象：`{"vision":{"backend":"off","base_url":"http://127.0.0.1:1234","model":"","max_tokens":1536,"timeout":120,"max_sheets":4}}`（不含 `api_key`）。优先级从高到低：**单次调用参数（CLI/MCP） > 环境变量 `VLM_WATCH_VISION_*` > `config.json` 的 `vision` 段 > 内置默认值**；逐字段覆盖。空字符串（典型是 `model=""`）视为“未指定/自动”，不覆盖下层非空值。显式传 `off` 必须能覆盖环境变量/配置文件并关闭本次视觉调用（返回无 `vision` 字段、不写 `vision.txt`、不发请求）；只传调优参数（如只传 `--vision-timeout`）但最终后端仍为 `off` 时不静默：返回 `vision.ok=false, error_code:"vision_off"` 提示需显式开启。
- **`lmstudio` 后端**：只认 LM Studio 管理接口 `GET {base_url}/api/v0/models`（探测超时取 `min(timeout,15)` 秒），只筛 `state=="loaded"` 且 `type=="vlm"` 的模型：正好一个已加载 VLM 自动使用（`model_state:"loaded"`）；有多个已加载 VLM 时必须显式 `vision_model` 精确匹配其中一个，否则报 `ambiguous_loaded_vlm` 并列出候选；没有已加载 VLM（或只加载了非视觉模型）报 `no_loaded_vlm`，不选 not-loaded、不自动加载/切换模型；显式 `vision_model` 不在已加载 VLM 候选报 `model_not_loaded_vlm`。不使用 `/v1/models` 猜测视觉能力。管理接口 404/405 报 `management_api_absent`（不静默回退）。
- **`openai` 后端**：必须显式配置 `vision_model`（否则 `model_required`），直接 `POST {base_url}/v1/chat/completions`（`model_state:"configured"`）；默认 `base_url` 仍是 `http://127.0.0.1:1234`，可指向任意 OpenAI 兼容视觉端点。请求使用标准 Chat Completions 的 `messages` + 图片 `data:image/png;base64,...`；`reasoning_effort:"none"` 仅 lmstudio 首调附带，遇 HTTP 400/422 自动去字段重试；空正文会提高 `max_tokens` 到 `min(max(max_tokens*2,3072),4096)` 并追加 `/no_think` 重试一次。
- **`auto` 语义与边界**：先按 `lmstudio` 探测管理接口。可达且接口存在 → 按 `lmstudio` 规则选型（不自动回退到 openai）。**只有管理接口返回 HTTP 404/405**（服务本身可达但无该接口）才回退到 `openai` 后端，此时必须显式 `vision_model`（否则 `model_required`）。**连接被拒绝/超时不算“接口不存在”**，直接报 `connect_failed` / `timeout`（提示确认 LM Studio 本地服务器已开启），不静默回退；其他 HTTP 错误也不回退。
- **图像预处理与隐私**：每张按 `sheet.file` 读取 PNG；若长边 `>1024px` 或文件 `>4MiB`，在内存中按长边 1024px 重采样（约原图 0.53 倍，如 1080×1920 → 576×1024）后再发送；**原 PNG 文件不改**。请求只包含图片与中性拼图元数据（档位、布局、时间范围、每格所在行列/帧号/时间码/补帧标记），**不发送 B 站标题、简介、评论、弹幕、字幕、Cookie**；不读本机图片文件以外的内容，base64 不落盘。若缩放失败则回退发送原图，并在 `image.resized:false` 与 `image.preprocess_error` 记录原因。
- **失败降级与上限**：视觉描述是兜底增强，任何失败都不使 `bili`/`frames` 主流程失败（rc 仍为 0，拼图、文字稿、字幕照常返回），只在 `vision.ok=false` + `error_code`/`error` 中说明。多张拼图**串行、不并发**，最多处理 `max_sheets` 张，超出部分逐张记 `error_code:"skipped_max_sheets"`；出现 `connect_failed` 或 `timeout` 后剩余未处理拼图记 `skipped_after_error`（不反复等超时）。`vision.ok` 为 true 当且仅当所有已处理（未超上限）拼图都有描述且无错误。常见错误码：`invalid_config`、`invalid_vision_backend`、`invalid_vision_base_url`、`vision_off`、`connect_failed`、`timeout`、`management_api_absent`、`model_required`、`no_loaded_vlm`、`model_not_loaded_vlm`、`ambiguous_loaded_vlm`、`invalid_models_response`、`invalid_response`、`http_<状态码>`、`empty_content`、`no_sheets`、`dry_run_skipped`、`all_sheets_failed`、`partial_failure`、`vision_failed`、`image_read_failed`、`response_too_large`、`skipped_after_error`、`skipped_max_sheets`。
- **输出字段**：顶层 `vision{requested,ok,backend,base_url,model,model_state,sheets,summary,elapsed_sec,error,error_code?,total_sheets,processed_sheets,skipped_sheets}`；`summary` 为每张描述按 `[sheet_id] 描述` 拼接（失败/超限写“未描述（原因）”），`elapsed_sec` 只计视觉阶段。`sheets[]` 每项 `id/file/description/elapsed_sec/error/error_code?`；成功项另含 `image{original_width,original_height,original_bytes,sent_width,sent_height,sent_mime,sent_bytes,resized,preprocess_error?}`、`attempts`、`max_tokens_effective`、`usage`（模型返回的 token 用量，如 `prompt_tokens/completion_tokens/total_tokens`）、`backend`、`model_state`。`vision.txt` 是 `format_vision_text(vision)` 的落盘文本（不含 base64）。
- **耗时成本（opt-in）**：默认关闭零额外耗时；开启后每张拼图一次视觉请求，耗时取决于本机 GPU/CPU、模型与思考长度，属于**用户主动开启的额外耗时**。作者本机（RTX 4050 Laptop 6GB、Qwen3.8-9B IQ3_XXS、`mmproj` 多模态投影器在 CPU）实测：512px 约 5–10 秒/张，1024px / 1080×1920 约 24 秒以上/张，3×3 竖屏 9 格（1024px 长边、最终提示词）单张 43.24s（`prompt_tokens=1194, completion_tokens=347`）；LM Studio 聊天内嵌套调用 `vlm_watch_bili(target="BV1GxUjzgELA", tier="low", vision="lmstudio")` 整条工具链 52.77s，其中 `vision.elapsed_sec=48.38`。这些只是本机参考，不是服务承诺。开启视觉后描述文本会进入 JSON 输出并计入 `tokens_est_text/total`，可能使 `--token-budget` 不足（主流程按原规则返回 rc=2）。
- **LM Studio 0.4.28 的 60 秒工具超时**：实测 LM Studio 0.4.28 build 2 的聊天 MCP 工具调用约 60 秒固定超时（超时显示 `MCP error -32001: Request timed out`），即使嵌套 `/v1/chat/completions` 可正常完成也可能被宿主判为失败。当前本机 1024px + 简洁提示词的单张 3×3 拼图（~48s）能在窗口内成功；多张（`medium` 及以上）或较慢模型/机器很可能超时。**在 LM Studio 聊天里建议 `vision="lmstudio"` 且 `vision_max_sheets=1`（低档/单张），并只加载一个 VLM**；需要多张视觉描述时用 CLI 或不受 60s 限制的 MCP 客户端，并注意 `vision_timeout`（默认 120s）与客户端自身的工具超时。视觉调用失败不影响拼图与文字稿结果。

## 默认值（旧版模式）

> 下表与后续「预设与画质」「选帧、去重、拼图」仅适用于显式使用旧参数的 v2.12 兼容路径；档位模式默认值见上节。两种模式共享文本 token 比例、下载默认值、预算/账本、转录/ASR、文件登记与清理。

| 项 | 默认 | 要点 |
|---|---|---|
| LEAN | 开 | 退出：`--no-lean` 或 `VLM_WATCH_LEAN=0`；`--lean` 强制开。 |
| `--profile` | auto | `summary`=calm+overview+预算1200+清单minimal；`qa`=eco≤32帧；`detail`=dense+high≤24帧。 |
| `--preset` | auto | `<5m dense` / `5–15m normal` / `≥15m calm`；`scene` 每张1帧。 |
| `--quality` | auto | LEAN 选 eco/low/standard/overview；`--no-lean` 用 high/low；`--tokens-per-frame` 优先。 |
| `--max-frames` | 按画质 | overview 9 / eco 80 / low 16 / standard 12 / high 12 / ultra 8；scene 按≤1200图像tokens反算。 |
| `--manifest` | minimal | LEAN/summary 默认 minimal；带 danmaku/timeline 或显式 brief 用 brief；`--no-lean` 默认 full。 |
| `--token-budget` | 无 | summary 未显式指定时为 1200；规则见「预算」。 |
| `--compact`/`--fields` | LEAN紧凑 | 任一显式出现自动隐含 `--json`；`--fields` 自动保留非空 `budget_remaining`。 |
| `--max-edge` | 1280/1568 | frame/zoom：无 crop 1280，带 crop 1568；`--no-lean` 源分辨率；0 不限。 |
| `--slim`/`--full` | LEAN=slim | video/sharecard 默认 slim；其余 bili-ro 默认精简字段；`--full`/`--no-lean` 展开。 |
| `--asr` | auto | 无字幕导出 `audio.wav` 并试本地 ASR；模型 `small`；`off` 关闭。 |
| `--resolution`（别名 `--max-height`） | 720 | 视频分辨率上限，按短边算（竖屏 720P=720×1280）；常用 360/480/720/1080，**全局最高 1080P，不下载 4K/8K**；固定档最高 720P，仅自定义档可显式 1080P；旧扫描模式登录+高文本自动升 1080、显式 `<1080` 不升。 |
| `--video-codec` | hevc | 视频编码优先：`hevc`（同分辨率体积小于 `avc`）/`avc`/`av1`；缺失时按 hevc→av1→avc（跳过已选）回退，实际值记 `bili_meta.json:download.video_codec`。 |
| `--audio-quality` | 64 | 音频档位 K：64/132/192（对应 B站流 30216/30232/30280）；缺失时按带宽回退，实际值记 `download.audio_quality/audio_id`。 |
| `--text-style` | none | `qr-start` 默认只返回 PNG 与 `qr_png` 路径。 |
| `--qr-card-style` | plain | `qr-start` 的 `qr_card` 样式：`plain`=PNG 路径（通用）；`markdown`=Markdown 图片；`richmedia`=富媒体卡片（宿主支持时）。 |
| `--dry-run` | 关 | 只预估，不落盘不写账本；`bili` 仍可能下载源视频完成扫描。 |

- 显式参数优先于 profile/auto；`--no-lean` 可整体退出 LEAN，但显式 `--manifest/--comments/--collections/--max-frames/--text-style` 等仍优先。
- 运行时与预设不匹配的显式参数记 `param_warnings`；必冲突组合（`scene`+`--min-gap`、非 scene+`--scene-cut-gap`）在下载/扫描前报 `ERROR`，rc=2。

## 生效配置（口径分模式）

- **旧版模式**：`frames`/`bili` 的 summary JSON（含 LEAN 精简）与 `manifest.json:config.effective` 都带 `effective`；键：`profile`、`budget`、`manifest`、`frames`、`quality`、`preset`、`lean`、`overview`、`include_danmaku`、`include_timeline`。文本在「工作目录」后输出「生效配置」行；该行计入预算估算；`--fields` 可筛 `effective`。
- **档位模式**：没有旧版「生效配置」文本行；JSON 顶层 `effective` 键为 `tier/tier_label/custom/pages/cols/rows/canvas/frames/text_budget/sample_interval/layout`，`manifest.json:config` 直接记录实际配置、`plan` 与确认原因，不另设 `effective`。

## 输入与输出

- 输入：本地路径；B站链接/BV/av（`bili` 另支持 b23.tv、`?p=N`、`?t=`/`?start=` 空降）；其它 `http(s)`（yt-dlp）。
- B站直连顺序：view 元数据 → `player/wbi/v2` 字幕 → 弹幕（`comment.bilibili.com/{cid}.xml`；档位模式另按采样帧所在 6 分钟分段抓 `x/v2/dm/web/seg.so` protobuf 合并去重，并识别大会员渐变 `colorful==60001`）→ `playurl` DASH 下载（`qn=80/fourk=0`，按 `--resolution` 与 `--video-codec` 选 ≤cap 视频流、`--audio-quality` 选音频流）后用 ffmpeg 封装；备用 yt-dlp（同样按高度上限/编码/音频偏好选格式，不选超限流）。
- `--out` 缺省：本地 `./.vlm-watch/<视频名>-<hash>`；B站 `./.vlm-watch/<BV>_p<分P>`。旧扫描模式同目录复用 `downloads/<BV>_p<分P>.mp4`（不因改清晰度/编码/音频重下；需重下换 `--out` 或删 `downloads` 文件）、`danmaku.json`、同名 SRT，并规范化 `bili_meta.json`。**档位模式**源视频/字幕存共享缓存 `~/.vlm-watch/cache/videos/`，元数据/弹幕/字幕/分段/热评原始候选存 `~/.vlm-watch/cache/bili/<BV>_p<分P>/`，不同档位/不同 `--out` 复用同一份；`--refresh-data` 强制刷新。
- 旧版 `range`（仅旧版 manifest）要求该目录已有 `manifest.json`；链接/BV 必须带同一 `--out`。档位模式的时段采样改用 `--range`，见上节。
- 环境变量：`VLM_WATCH_FFMPEG`/`FFPROBE`/`YTDLP`/`FONT`；`VLM_WATCH_MAX_HEIGHT`（默认 720；自动截到 ≤1080）；`VLM_WATCH_HOME`（默认 `~/.vlm-watch`）；`VLM_WATCH_CONFIG`（覆盖视觉配置文件路径）；`VLM_WATCH_BILI_COOKIE`；`VLM_WATCH_LEAN`；`VLM_WATCH_LEDGER_DIR`；`VLM_WATCH_IMAGE_ESTIMATE_SCALE`；ASR 用 `VLM_WATCH_ASR_LANG`(zh)/`MODEL`(small)/`CMD`；视觉描述见 `VLM_WATCH_VISION_*`（「视觉描述兜底」）。

## 预设与画质

| preset | cut_abs | floor_sec | 用途 |
|---|---|---|---|
| `auto` | — | — | 按时长选 dense/normal/calm |
| `calm` | 20 | 30s | 长视频省 token |
| `normal` | 12 | 15s | 5–15 分钟通用 |
| `dense` | 7 | 8s | 短视频/录屏/幻灯片 |
| `scene` | 12 | 20s（<20s 取 `max(1.0,duration/3)`） | 每张拼图 1 帧，不做同页去重 |

| quality | 画布 | 网格（帧/张） | tokens | LEAN 帧上限 |
|---|---|---|---|---|
| `overview` | 798×450 | 3×3=9 | 222 | 9 |
| `eco` | 798×450 | 4×4=16 | 222 | 80 |
| `low` | 798×450 | 2×2=4 | 222 | 16 |
| `standard` | 1050×600 | 3×2=6 | 392 | 12 |
| `high` | 1260×720 | 3×2=6 | 560 | 12 |
| `ultra` | 1596×900 | 4×2=8 | 860 | 8 |

- **扫描信号**：约每 1 秒取 64×36 缩略图（去底部字幕带）判断文字型（heavy≥20%，高文本≥0.15）；同时记 `motion{mean,active_ratio,threshold:8.0,sampled}`。
- **`--quality auto`**：高文本→`eco`；LEAN 高运动低文本（active_ratio≥0.55 或 mean≥28）→`standard`，中等（≥0.22 或 ≥10）→`low`，低运动→`eco`；`--no-lean`：高文本→`high`，否则 `low`。
- **长视频总览**：时长≥900s 且 LEAN、preset/quality=auto、未显式 max-frames/budget/profile 时自动启用（`--no-lean` 关闭）：`calm`+overview 9 帧，信息量优先覆盖抽样（切点/高分/字幕更新/文字页优先，保留 start）。
- **`--tokens-per-frame N`**：按目标单帧 token 自动选画质/网格，不能与显式 `--quality` 同用。
- `--overview` 与显式 `--preset scene` 同用时保留 scene，quality 可为 overview；要单帧大图需显式 `--quality high` 等。

## 选帧、去重、拼图

- **扫描**：`--scan-fps` 默认 12；逐帧算全画面差 `score`、去底部 20% 的 `main_score`、底部约 28% 的 `sub_score`、中央 84B `page_sig`、字幕带 128B `band_sig`。
- **候选**：`cut`/`integral`/`floor`/`start`（首个有效帧）。非 scene 加最小间隔 `--min-gap`（默认 0.8s，0 关；12fps 实际 0.833s，start 也作基准）；scene 用 `--scene-cut-gap`（默认 0.4s，0 关）且不加全局 min-gap。拦截数记 `gap_suppressed`/`scene_cut_suppressed`。
- **闪光/无效帧**：≤`--flash-max-sec`（默认 0.4s，0 关）的纯白/纯色 run 不作候选/不计积分/不推进基准；黑场与过曝/白闪无论时长均剔除；计数见 `flash_frames_filtered`/`invalid_frames_filtered`/`invalid_black_filtered`/`invalid_white_filtered`。
- **空降点**：`?t=`/`?start=` 支持 `211`、`211.5`、`1h2m3s`、`90s`（0 视为无），写 `start_sec`；距已有候选≤0.6s 则复用并标注，否则插入 `kind="jump"`（超上限时替换最近的非 start 候选）。
- **同页去重**：最近 120s 内 `page_sig` MAD<12 视为同页，不重复占帧，时间点记 `merged`，清单标 `[同页合并 N 帧]`。
- **字幕带通道**：`sub_score≥5.5` 且 `main_score<6.0` 且距上次≥0.6s 记事件；`band_sig` MAD≥3.0 确认换字。同页挂到 `subtitle_updates`；全部事件写 `manifest.json:subtitle_timeline` 与清单 30s 分组（未挂帧>60 时清单压缩，JSON 全量）。无台词时只输出「底部画面变化带」，`band_semantics="bottom_change_band"`。
- **拼图**：精确 seek、等比缩放补边、左上角烧 `#帧号 时间码`；`balanced_groups` 均分避免 1 帧尾页；每组按 n 重排 `rows=ceil(n/基准列)`，单行未满收紧高度到 16:9（竖屏 9:16）。竖屏源（h>w×1.05）自动切竖版画布与网格，写 `portrait`/`config.layout="portrait"`。
- **token 估算**：图像按 42px patch 网格 `rows*(cols+1)+2`（拼图按整张画布；单帧同式）；文本按 v2.13.0 比例逐字符加权向上取整（见「Token 估算（v2.13.0 比例，全局生效）」，旧版模式同样生效）。`VLM_WATCH_IMAGE_ESTIMATE_SCALE` 为手动倍率，账本 `calibrated=false`。

## 单帧、补看与 transcript

- `frame <视频> <时间点>`：时间支持秒/`mm:ss(.s)`/`hh:mm:ss(.s)`；输出 `<out>/frames/<视频名>_<mm>m<ss.s>s.png`。`--out` 缺省 `./.vlm-watch`；已有 manifest 且记录本地视频时 B站输入直接复用。
- `zoom <视频> <帧号>`：读 `<out>/manifest.json` 的 `idx`，输出 `<out>/frames/frame_<idx:03d>_<mm>m<ss.s>s.png`；`--out` 默认同 frames/bili。
- `frame`/`zoom` JSON：`width/height`、裁剪、`tokens_est_image/text/total`、`budget_remaining`、`budget_downgraded`、`estimate_scale`、`resolution_note`、`scope`、`estimated`。`--crop X,Y,W,H` 支持像素或 0–1 比例；预算不足按 1280→1024→768→512→384→256→160 降档。
- `range`（仅旧版 manifest）：`--density dense|normal|calm`（默认 dense）；`--quality auto` 继承清单（overview 改 eco，预算受限可再降 eco）；`--max-frames` 默认 12；`--max-sheets` 按画质换算；超限时整段均匀抽样；只对新增帧分组，不改已有 sheet；按最坏未去重帧数预留预算，实际去重后记账。**档位模式产物请改用 `bili/frames --tier custom --range START-END --out <新目录>`**；对档位目录运行旧 `range` 会返回明确错误 rc=2，不修改文件。
- `transcript`：B站 AI 字幕 → 同名 `.srt/.vtt` → 内嵌轨 → `audio.wav`+本地 ASR。`--grep` 不区分大小写（已有 manifest 读缓存）；`--around TS --window 30`；`--range A-B`；`--max-chars` 默认 1200（0 不限）。全文始终写 `transcript.txt`；预算不足自动缩切片，最小仍超才报错。

## 字幕与本地 ASR

| `subtitle.state` | 含义 |
|---|---|
| `ok` | 取到可用字幕 |
| `not_logged_in` | 未登录/失效，只有此状态提示填 Cookie |
| `none` | 已登录但该视频确实没有 AI 字幕 |
| `music_only` | 只有纯音乐/音效标记，不写 transcript |
| `error` | 字幕接口失败 |

- **清洗**：剔除 `♪ 音乐 ♪`/`[音乐]`/`（音乐）`/`BGM`/`Music`/音效等；按 `[0,时长]` 裁剪；合并间隔≤1.5s 的相同文本；统计写入 `subtitle.cleaning{input,music_removed,out_of_range,merged,output,music_only}`。
- **ASR 触发**：无任何字幕、`--asr auto`、视频有音轨时导出 `audio.wav`（16kHz 单声道，复用已有），引擎顺序：`VLM_WATCH_ASR_CMD` → Python `faster_whisper` → `whisper-ctranslate2`/`faster-whisper-xxl`/`whisper` CLI → Python `whisper`。
- 成功写 `transcript.json/.srt`，`transcript_source="asr:<引擎>"`；无引擎不报错不编台词，提示安装 `faster-whisper` 并给 `audio.wav`。
- 自定义 ASR：读 `VLM_WATCH_AUDIO`/`ASR_OUT`/`ASR_MODEL`/`ASR_LANG`；输出 JSON 支持 `[{"start","end","text"}]`、`{"segments":[...]}` 或 `from/to/content`。

## 预算

- **口径（非端到端）**：只算图像 + 清单/摘要/实际 stdout 文本，`scope="command-output"`、`estimated=true`、`calibrated=false`；不含 SKILL/文档读取、重复读图、真实模型计费。`--dry-run`/`--estimate` 不落盘不记账。
- **共享范围**：视频类默认 `<out>/budget_ledger.json`，同目录共享；`bili-ro`/`sharecard`/`files`/`cleanup` 默认 `VLM_WATCH_LEDGER_DIR` 或 `~/.vlm-watch`，单次预算用完即弃不残留；仅显式 `--ledger-dir`、环境变量，或 `sharecard --out` 才跨命令共享。
- **周期**：2 小时滑动 TTL（记账/保存顺延）。共享账本仅首命令传预算，追问共用剩余；再传 `--token-budget` 时更大值提高上限并保留已花，较小或相同值报错 rc=2；`--reset-budget` 开新周期（`frames/bili` 重跑显式预算必须加）。过期清空预算并输出 `budget_expired=true` 与提示行，写 `last_budget_expired_at`。
- **预检/降档**：规划阶段按当前帧数校验；ASR 成功后超预算自动降帧重规划并重建拼图，1 帧仍超才报错；`range` 按未去重最坏帧数；`transcript` 缩 `--max-chars`；`frame/zoom` 降 `max-edge`；`cleanup` 删除前用计划输出 `commit=False` 预检，不足直接报错且不删文件/不改登记。
- **输出**：JSON 追加 `tokens_est_text`（独立命令）或 `tokens_est_total`（视频类）、`budget_remaining`、`scope`、`estimated`；过期加 `budget_expired=true`。文本有预算时末尾加 `文本≈N tokens；预算剩余 R`；超预算 `ERROR` 不输出大 JSON。`--fields` 自动保留非空 `budget_remaining`。
- **账本**：`schema="vlm-watch-budget/1"`，含 `scope/estimated/calibrated/budget/budget_set_at/budget_expires_at/spent_image/spent_text/spent_total/remaining/operations(≤50)/estimate_scale/updated_at/last_budget_expired_at`。`frame/zoom` 无预算也记账。

## B站只读查询（`bili-ro`）

- 18 个子命令按 7 类：**账号** `profile, upstat, followings, followers`；**投稿** `posts`；**收藏追番** `favorites, bangumi`；**互动** `coins, likes`；**消息** `messages`；**搜索推荐** `hot, search, recommend, related`；**视频图文** `video, opus, article, comment-replies`（与 `bili-ro --help` 一致）。
- 子命令参数、字段、定位、错误码与局限见 `references/biliro.md`；只读安全模型与 `--compact/--fields`/预算见本文「默认值」「预算」。
- v2.9.0 新增：`search` 日期/总时长筛选（`--from/--to/--min-duration/--max-duration`，可与排序叠加）；`hot` 热搜；`recommend/related` 首页与相关推荐（支持 AI 刷视频）；`video` 标签与封面下载（`--cover-out/--no-cover`）；`opus` 动态图文与 `article` 专栏浏览（默认看前 3 张图、`--images` 单选/多选）。
- v2.10.0 新增：`video`/`comment-replies`/`opus`/`article` 评论图片与 GIF 支持——有图评论返回 `pictures` 元数据，默认下载到 `~/.vlm-watch/cache/media/comments/<内容ID>/<rpid>/` 并写 `path`（v2.15.0 起统一到 `cache/media`）；`--comment-media-out DIR` 存为产物、`--no-comment-media` 只取元数据；GIF 自动用 ffmpeg 抽帧拼图生成 `sheet_path`（PNG），`--gif-frames N` 默认 6（1–12）。

## 图片分享卡（`sharecard`）

`sharecard <图片> [--out DIR] [--title 标题] [--up UP主] [--comments N] [--collections auto|all|ugc|creator|off] [--slim|--full] [--compact] [--fields] [预算参数]`；模块 `scripts/bili_share.py`。

- **流程**：ffprobe+ffmpeg 取灰度 → 纯 Python QR 解码 → 提取链接/BV/av、短链跟随、分类 → 视频调 `bili-ro video`（collections 默认 off，slim 不取评论）并下载封面。
- **QR**：Otsu+备选阈值、普通/反色、定位图案聚类/几何筛选、中心+四方向采样、版本 1–40、格式 BCH、反掩码、反交织、RS 纠错、数字/字母数字/字节/ECI 分段。支持短链 `b23.tv/bili2233.cn/bili22.cn/bili33.cn`。
- **低置信过滤**：RS 任一块失败即判失败；拒绝过短/控制字符/可打印率<98%/`format_dist≥3` 且 `rs_blocks_corrected=0`；写入 `data.qr_rejected[]`（`payload_preview/reason/format_dist/rs_blocks_corrected/rs_blocks_failed`）与 `qr_rejected_count`，非零给 warning，不入 `qr_payloads`。
- **标题兜底**：读图得 `--title "标题" [--up "UP主"]` → `search --type video --limit 10`；标题归一化相似度 + UP 命中 0.35。高置信（`title_sim≥0.86` 或 `up_match 且≥0.55`）自动锁定（`resolved_by="title_search"`）；否则 `ambiguous=true`、前 5 个 `search_candidates`。
- **输出**：`schema="ai-bilibili-sharecard/1"`，顶层 `ok/data/missing/warnings/fallback/error`。`data` 含 `image/image_size/qr_payloads/qr/qr_rejected*/is_bilibili_share_card/url/resolved_url/url_type/target`；视频加 `bvid/aid/page/resolved_by/out_dir/cover_path/title/owner/video_ok/video`。`resolved_by` 仅锁定时为 `qr`/`title_search`；`warnings/missing` 在顶层。
- **错误码**：`file_not_found/image_decode_failed/ffmpeg_missing/qr_not_found/not_bilibili_share_card/url_resolve_failed/search_no_result/internal_error`；视频失败沿用 bili_ro error。非视频 B站链接 `ok=true` 仅解析 `url_type/target/url`+warning。
- **产物**：`--out` 默认 `./.vlm-watch/sharecards/<BV号>/`，写 `sharecard.json`+`cover.<ext>`。LEAN 默认 slim+compact；预算默认单次生效（`~/.vlm-watch`），仅显式 `--out`/`--ledger-dir`/`VLM_WATCH_LEDGER_DIR` 共享。

## Cookie 与扫码

- Cookie 存 `~/.vlm-watch/cookies.json`（0600，`VLM_WATCH_HOME` 可改）；所有接口自动使用；输出只显示项数/登录状态，不含 Cookie 值/片段/账号名。不读 `cookies.json`/`qr_login.json`，不让用户贴 Cookie。
- `cookie status` 查状态+`nav` 校验；`cookie set "<cookie>"|@文件|-` 保存（支持 Cookie 头、Cookie-Editor/Playwright JSON、Netscape）；`cookie clear` 删除。
- `cookie from-browser --browser auto|chrome|edge|quark|brave|chromium|firefox [--profile 名称]`：读 Chromium `Network/Cookies` 临时副本；**Chromium 系（Chrome/Edge/夸克/Brave/Chromium）自动读取仅 Windows**：Windows 经 DPAPI 解 AES-256-GCM `v10`（剥 32B SHA256 前缀），auto 顺序 Edge/Chrome/夸克/Brave/Chromium/Firefox；Chrome/Edge 127+ `v20` App-bound 与运行中锁库无法读，不要关闭/重启浏览器或挂载非默认配置。**macOS/Linux 自动读取仅支持 Firefox**（明文 `cookies.sqlite`）：`--browser auto` 只尝试 Firefox，显式选 Chromium 系会返回平台限制说明；可改用 Firefox、`cookie qr-start` 扫码登录或 `cookie set`。
- `cookie qr-start [--out 路径|目录] [--text-style unicode|ascii|none] [--qr-card-style plain|markdown|richmedia] [--json]`：生成 PNG（`qr_png` 绝对路径）；`qr_card` 按 `--qr-card-style` 生成（默认 `plain`=路径；`markdown`=Markdown 图片；`richmedia`=富媒体卡片（宿主支持时）；unicode/ascii 额外返回 `qr_text/qr_text_block/qr_text_path`。启动分离守护 `_qr-daemon`（约 1.5s 轮询），状态写 `qr_login.json`（0600：`status/qr_id/qr_png/qr_txt/qr_text/qr_text_style/qr_card_style/expires_at/daemon_pid/last_poll_at/cookie_count/login_ok/login_brief/message`）。
- 向用户展示二维码（`qr_png` 路径，或按客户端能力展示 `qr_card`/文本二维码）后立即 `cookie qr-wait [--timeout 175]`（工具超时≥190s）：rc=0 已确认；rc=1 超时/过期/取消/错误/无进行中扫码。过期重跑 `qr-start`；中断后 `qr-status`；取消用 `qr-cancel`（同步写 cancelled 并清密钥/二维码文件）。终态与状态文件不含 Cookie 值/账号名。
- 编码器 `bili_qr.py` 纯标准库：byte mode、ECC Medium、版本 1–40 自动最小、PNG 白底黑码 8 倍像素+4 模块静区。

## 落盘与清理（`files` / `cleanup`）

- **登记（v2.15.0 目录级）**：视频输出、单帧、分享卡目录、profile 头像写入 `~/.vlm-watch/artifacts.json`（`schema="vlm-watch-files/2"`）；并发用 `artifacts.lock`（30s 过期，等 20s），临时文件+重试 `os.replace`；损坏备份 `artifacts.json.corrupt-<时间>` 后按空表继续。条目含 `id/path/kind/category/managed/created_at/updated_at/last_used_at/last_command/root?`，`cwd_roots[]` 记最近 100 个目录。**缓存路径（`cache/videos`、`cache/bili`、`cache/media` 及旧顶层缓存目录）登记时折叠为目录级条目**，加载旧登记表时逐文件 cache 条目自动折叠；`<home>/mcp-runs` 下 MCP 默认输出自动归为 `cache`。
- **统一目录树（v2.15.0）**：`~/.vlm-watch/` 顶层只留 `cookies.json`、`qr_login.*`、`artifacts.json`、`artifacts.lock`、`budget_ledger.json`；`cache/videos/` 源视频+侧车；`cache/bili/<BV>_p<分P>/` 共享原始数据；`cache/media/{avatars,covers,comments,opus,article}/` 媒体缓存；`mcp-runs/<BV>_p<分P>/` MCP 默认输出；`tmp/ytdlp_*` 为临时目录（用完即清，超龄残留由 `files` 扫描）。旧顶层 `avatars/covers/comments/opus/article/` 仍可读取兼容、参与配额与清理。
- **缓存配额**：`VLM_WATCH_CACHE_MAX_MB`（默认 1024，0=关闭）限制 `cache/videos`、`cache/bili`、`cache/media` 与旧顶层缓存总大小；超限按文件 mtime 从旧到新淘汰（保护当前写入文件与 Cookie），删除后清理空目录并从登记表移除失效缓存条目；在 `ensure_bili` 与 `bili-ro` 结束时触发。`enforce_cache_quota()` 返回 `{enabled,max_bytes,used_bytes,removed_files,removed_bytes,skipped?/error?}`。
- 自定义 `--out` 用 `.vlm-watch-owned.json`（`schema="vlm-watch-owned/1"`）记录插件新建/改写的文件；用户既有文件即使被同名覆写也不纳管。
- **`files`**：列登记并实时算 `exists/files/bytes/tracked`；父子去重（子项标 `covered_by`，不重复计总）；不存在的登记项移除并列 `pruned_missing`。另扫未登记遗留：当前 cwd、历史 `cwd_roots`、`--scan-dir` 下的 `.vlm-watch/`；旧头像与旧顶层缓存；`cache/{videos,bili,media}` 未登记项；`mcp-runs` 未登记项；非活跃 `qr_login*`、过期 `qr_login.lock`（>15s）；`<home>/tmp/vlm_cookie_*` 与超龄 `ytdlp_*`、系统 Temp 中 >600s 的 `vlm_watch_*`/`vlm_cookie_*`。`protected[]` 不含 Cookie 值。
- **`cleanup`**（别名 `clean`）：默认清 output+cache+temp；`--outputs-only` 仅 output，`--caches-only` 仅 cache+temp。筛选：`--id` 精确；`--path` 精确或前缀；`--command` 最近命令精确或 `命令+空格` 前缀（`bili` 不匹配 `bili-ro`）；`--older-than` 支持 s/m/h/d/w（默认秒，按 last_used→updated→created→mtime）；`--keep N` 从新到旧保留 N 组（先父子归组）。
- **保护**：`cookies.json` 永不删（v2.15.0 改为临时文件 + `os.replace` 原子替换并保持 0600）；活跃扫码文件保留；仅当前 `./.vlm-watch` 与缓存根（`cache/videos`、`cache/bili`、`cache/media` 及旧顶层缓存目录）可整目录删；`VLM_WATCH_HOME` 为普通目录时不整目录删自定义 `--out`；空目录修剪不越输出根。
- **自定义 `--out`**：只按归属清单删，无关文件保留并记 `partial=true/left_unrelated=N`；清单缺失/损坏 `ownership_missing=true` 不删不注销；部分失败写 `errors[].failed_files[]` 并保留登记与剩余清单。
- **输出**：`cleanup --json` 含 `schema/plugin/version/command/ok/dry_run/removed_or_would_remove[]/missing[]/errors[]/removed_entries/removed_files/freed_bytes/partial_entries/protected/filters`；有 `errors` rc=1，否则 0。`files --json` 含 `schema/plugin/version/command/ok/home/registry/total_entries/total_files/total_bytes/entries/protected/pruned_missing`。缓存：yt-dlp Cookie 临时文件 `<home>/tmp/vlm_cookie_<随机>.txt`（0600，600s 后清）；头像 TTL 7 天、50 文件/20MB。

## 产物（`--out` 目录）

| 文件 | 内容 |
|---|---|
| `summary.txt` | **档位模式**：确定性结构化文字稿（预算内完整输出，见「结构化文字稿与裁剪」）。 |
| `manifest.json` | 唯一事实来源；档位模式 `mode:"tier"`，含 `config`、`frames`、`sheets`、`text_summary`、`transcript`、`notes`、`data_cache`、`bilibili?`。 |
| `manifest.txt` | 仅旧扫描模式（minimal / brief / full）；**档位模式 v2.15.0 起不再写**。 |
| `transcript.txt` | 台词原文（时间码+来源标题）；有字幕/ASR 时写，并告知路径；不计入档位文字稿字数预算。 |
| `transcript.json`/`.srt` | 字幕或 ASR 成功时生成。 |
| `sheets/sheet_NNN.png` | 档位模式固定档按 2×2（横）/3×3（竖）画布 1080P，补帧左上角带 `补`；旧版模式见「选帧、去重、拼图」。视觉描述发送时若长边 >1024px 只在内存缩放，不改此文件。 |
| `vision.txt` | 仅显式开启视觉描述（或只传视觉调优参数）时生成；`vision` 对象渲染文本（含后端/模型/耗时/摘要或失败原因），不覆盖 `summary.txt`。 |
| `frames/*.png` | `frame`/`zoom` 单帧。 |
| `audio.wav` | 无字幕时导出的 16kHz 单声道音轨。 |
| `budget_ledger.json` | 命令产物预算账本。 |
| `.vlm-watch-owned.json` | 自定义 `--out` 的插件归属清单（非 dry-run）。 |
| `bili_meta.json` | **仅旧扫描模式**；档位模式元数据在 `~/.vlm-watch/cache/bili/<BV>_p<分P>/meta.json`。 |
| `danmaku.json`/`.txt` | **仅旧扫描模式**；档位模式弹幕与采样分段缓存在 `cache/bili/<BV>_p<分P>/danmaku.json`、`seg_<n>.json`。 |
| `downloads/<BV>_p<分P>.mp4`/`.srt` | 仅旧扫描模式；档位模式源视频/字幕在 `~/.vlm-watch/cache/videos/`（`manifest.json:video.path` 指向缓存文件）。 |
| 共享原始缓存 | `~/.vlm-watch/cache/bili/<BV>_p<分P>/`：`meta.json`（含 `data_cache`）、`danmaku.json`、`seg_<n>.json`、`subtitle.srt`、`comments_raw.json`（原始热评候选，含带图标记）；档位模式跨 out 复用，`--refresh-data` 强制刷新，干跑不落盘。 |

- **档位模式 `manifest.json`**：顶层 `schema/version/mode:"tier"/generated_at/video/config/frames/sheets/text_summary/transcript/transcript_source/audio_path/asr/notes/data_cache/bilibili?`（显式开启视觉或只传视觉调优参数时另有 `vision`，见「视觉描述兜底」）；`config` 含 `tier/tier_label/requested_tier/custom/text_budget/sample_interval_sec/range_start/range_end/range_requested/range_clamped/pages_requested/pages_actual/cols/rows/canvas_size/layout/source_height_cap/source_policy/shared_video_cache/shared_data_cache/confirm_tier/confirm_advanced/advanced_reasons/token_budget/estimate_scale/plan{base_count,fill_count,reduced,max_slots}`；`data_cache` 记录 `source/refreshed/path?/api_error?`；`frames[]` 含 `idx/t/fill/supplement/sheet/row/col`（及 `kind`）；`sheets[]` 含 `id/file/start/end/frame_ids/cols/rows/portrait/canvas_width/canvas_height/fill_count/tokens_est`；`text_summary` 见 `text_stats`。
- 旧版 `manifest.json`：顶层 `schema/version/video/config/frames/sheets/subtitle_timeline/transcript/transcript_source/audio_path/asr`；旧版 `config` 含实际 preset/quality、`effective`、`text_density`、`motion`、`max_frames`、`manifest_mode`、`overview`、`token_budget`、`lean`、`profile`、去重/过滤/间隔/空降点统计、`band_semantics`。
- `manifest.txt`：minimal=视频行+台词范围+每帧 `#idx ts`；brief=加 B站信息/自适应/去重字幕统计/拼图/压缩帧/台词摘要或 ASR；full=内联台词与时间线/弹幕；B站简介截断 160 字并指向 `bili_meta.json`。
- `transcript_source`：`bilibili-ai` / `sidecar:<文件名>` / `embedded` / `asr:<引擎>`（本地语音识别，非官方字幕）。
- **弹幕**：解析 `comment.bilibili.com/{cid}.xml`；窗口 `max(30,round(时长/20/5)*5)` 秒（约 20 窗），每窗列总数、完整文字条数与至多 8 条文字 top；纯数字 `numeric`、单字符 `single` 不占 top，统计写 `spam{numeric,single,total,highfreq前6,summary}`；页面统计不一致写 `danmaku_stat.note`；旧缓存 `version<2` 重跑时重取。弹幕只作观众关注点，引用标「弹幕」。

## 已知局限

- 档位模式：① 弹幕来源除 XML 外只抓采样帧所在 6 分钟分段的 `seg.so`，因此“弹幕候选”只覆盖采样帧时间窗附近，不是全片每一条弹幕；XML 本身也可能只返回部分弹幕池。② B站公开接口未提供可靠的“UP 置顶弹幕”字段，优先级第二档目前以 `mode==5` 顶部固定弹幕兜底（`pinned` 字段预留），文档不把它等同于官方置顶；大会员渐变按 protobuf 字段 24 `colorful==60001` 判定，若 B站改字段会退回按普通颜色处理并记 `notes`。③ 文字稿预算是**字符数**，不是 token；极端标题/统计本身超预算时保留必填并标 `text_over_budget`，输出可超字数。④ 固定档解锁按全片时长估算，与 `--range` 所选区间无关。⑤ 自定义/固定档确认必须由用户明确要求后再加 `--confirm-tier`/`--confirm-advanced`，插件不自动加；进阶参数无硬拒绝上限。⑥ 旧 `range` 不支持档位产物（会 rc=2 提示），用 `--range` 新目录或 `frame`/`zoom`。⑦ 档位 `--dry-run` 对已放行的 `bili` 仍可能下载源视频到共享缓存以取尺寸/字幕/弹幕，纯文本档与未放行/未确认档不下载；dry-run 不写 `comments_raw.json`。⑧ 档位模式源清晰度硬上限 1080P，固定档最高 720P，仅自定义档可显式 1080P；无 ≤cap 的流时报错而不抓 4K/8K；共享缓存键按 cap/编码/音频区分，720P 与 1080P 不共用同一文件；v2.15.0 缓存默认 1GB 配额按 mtime 淘汰旧文件（`VLM_WATCH_CACHE_MAX_MB` 可调/关闭），被清理后下次按需重下；旧顶层缓存目录只读兼容并参与清理/配额，新写入统一到 `cache/`。
- **视觉描述兜底（v2.16.0）**：默认 `off`，是主动开启的额外耗时；详见「视觉描述兜底」。作者本机 LM Studio 0.4.28 聊天内嵌套 MCP 工具调用有约 60 秒固定超时，目前 1024px 单张 3×3 实测约 48 秒视觉得以通过（整条 52.77s）；多张或更慢机器可能被宿主报 `MCP error -32001: Request timed out`，建议 LM Studio 内 `vision_max_sheets=1`，其他场景用 CLI/无 60s 限制的 MCP 客户端。`openai` 后端的协议路径用 LM Studio 的 `http://127.0.0.1:1234/v1/chat/completions` 显式指定模型做过冒烟（`frames samples/demo.mp4 --tier low`：`vision.ok=true`、`model_state=configured`、1920×1080 内存缩放为 1024×576、耗时 114.46s、`usage prompt_tokens=1057 / completion_tokens=1215`）并有 mock 覆盖，**尚未在独立 llama-server / vLLM 等第三方 OpenAI 兼容端点实测**；`openai` 后端不发送 `reasoning_effort:"none"`，思考型模型在兼容端点上可能明显更慢/更耗词元（该次 114s、1215 completion tokens）；接入新端点请先用小图与 `--vision-backend openai --vision-model <id>` 试跑。
- `sharecard` QR 仅支持标准 QR（不支持 Micro QR、极低分辨率/严重模糊/大透视畸变）；码被裁切/遮挡/过小返回 `qr_not_found`，用 `--title/--up` 兜底；不做 OCR；非视频 B站链接只解析链接与目标。
- 选帧用 RGB 平均绝对差，无 HSV/运动补偿/黑边归一；主画面持续剧烈运动时字幕带事件变少且可能混转场。闪光仅识别 ≤0.4s 纯白/纯色；无效帧仅去整帧近黑/近白。`--min-gap` 仅非 scene；`--scene-cut-gap` 不约束 floor 帧。同页去重遇同页大动画/弹层偏保守。
- 本地 ASR 需本机 whisper/faster-whisper 或自定义命令；未装只导出音轨；不做 OCR。B站 AI 字幕依赖 Cookie；清晰度受登录态与片源限制（无 720P 流时落到 ≤720 的最高档；无 ≤cap 流时报错，不抓 4K/8K）。旧扫描模式登录+高文本自动升 1080p；档位模式固定档不自动升级，自定义档需显式 `--resolution 1080`。
- `--token-budget` 只覆盖命令产物估算（`estimated=true/calibrated=false`），不是真实计费；可用 `estimate_scale`/`VLM_WATCH_IMAGE_ESTIMATE_SCALE` 手动校准。
- 默认 LEAN 只改默认与详略；显式参数优先。video/sharecard 默认 slim，要 `qualities/collection/comments/pages` 用 `--full` 或 `--no-lean`。文本二维码默认不生成；聊天反色时用 PNG 或 `--text-style ascii`。
- `bili-ro` 端点/旧接口/仅本人/消息定位等局限见 `references/biliro.md`「局限」。

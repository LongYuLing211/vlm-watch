# AI看B站 · B站只读查询与分享卡工作流（bili-ro / sharecard）

> 唯一权威：`bili-ro` 子命令参数、字段与错误码查 `references/biliro.md`；分享卡查 `references/cli.md`「图片分享卡」；通用默认值/预算查 `references/cli.md`。`bili-ro --help` 按 7 类分组，单命令参数用 `bili-ro <子命令> --help`。

## 通用规则
- 只读白名单 GET、剥离 CSRF、不回显 Cookie；失败或 `status=empty/error/unavailable` 按「无法获取或为空」并引 `missing[].reason`/`error.message`，不把失败当 0。
- `--uid` 省略=当前登录账号；数字 UID 查公开账号。他人隐藏关注/粉丝、非本人分组等返回明确错误（`privacy_restricted`/`login_only`），不绕过。
- 默认 LEAN 下 JSON 紧凑、列表精简字段；`--full` 或 `--no-lean` 展开。需要裁剪用 `--fields`（自动 `--json`，非空 `budget_remaining` 自动保留）。
- 消息中心仅当前登录账号、只读不标已读；翻页把上次 `data.next_cursor` 原样传给 `--cursor`。

## 按意图选择
- 账号：`profile`（资料/头像）；`upstat`（播放数/专栏阅读/获赞）；`followings`（全部关注/特别关注/悄悄关注/默认分组，本人全部关注支持 `--sort recent|frequent`=最近关注/最常访问）；`followers`（我的粉丝/公开粉丝）。
- 收藏与追番：`favorites`（收藏夹列表或 `--folder` 内容）；`bangumi`（追番/追剧）。
- 互动：`coins`/`likes`（最近投币/最近点赞的视频，固定列表仅本地截断）。
- 消息：`messages my`（会话列表；带 `--talker-id` 读聊天记录）；`messages reply|at|like`（回复我的/@我的/收到的赞）；`messages system`（系统通知）；`messages unread`（未读统计）。
- 搜索与发现：`search`（账号/视频等，可加 `--from/--to` 日期范围、`--min-duration/--max-duration` 总时长范围并与 `--order` 排序叠加；`total_results=NA` 时看 `total_results_unfiltered/matched_in_pool/pool_truncated`）；`hot`（热搜榜）；`recommend`（首页个性化推荐，`--fresh-idx` 翻下一批）；`related`（指定视频的相关推荐）。
- 视频与图文：`video`（默认 slim 摘要，含 `tags/tags_count` 与默认缓存封面 `cover_path`，`--full` 取清晰度/合集/分P/评论）；`opus <id>`（动态图文）；`article cv<id>`（专栏长文）；`comment-replies`（指定 `--rpid` 的全部回复）。
- 评论图片/GIF：`video`/`comment-replies`/`opus`/`article` 的评论带图时返回 `pictures[]`（`index/url/width/height/is_gif/size`），默认下载并追加 `path`；GIF 另有 `sheet_path`（PNG 抽帧拼图）及 `sheet_frames/sheet_layout/gif_total_frames/gif_duration_ms`。看静态图读 `path`，看 GIF 读 `sheet_path`；`--comment-media-out DIR` 存产物，`--no-comment-media` 只看元数据，`--gif-frames N` 控抽帧数（默认 6，1–12）。
- 图文浏览：`opus`/`article` 默认只下载前 3 张图并返回 `images_total/images_selected/images_omitted`；要看指定图用 `--images 2`（单张）、`--images 1,3,5` 或 `2-4`、`--images all`；正文过长用 `--max-chars` 控制；`--comments` 默认 10（`--comment-sort hot|time`）。
- 定位使用：`reply`/`at`/`like` 每条读 `target`（视频/图文/音频等目标）+ `location.url`（评论 `#reply<rpid>` 或弹幕 `dm_progress` 时间点）+ `snippet`（正文片段）；`rpid` 可继续传 `comment-replies`。定位字段缺失时只转述已有 `url/snippet`，不编造。
- 头像/封面：需要展示时读取本地绝对路径（`avatar_path`/`cover_path`/`path`/`sheet_path`），按当前客户端支持的方式展示（图片附件/Markdown/路径），不要假设宿主专用富媒体标记。

## 刷视频流程（AI 自己刷）
1. **取候选**：`recommend --limit 8 --fresh-idx 1`（登录后个性化；下一批改 `--fresh-idx 2`）或对当前视频 `related <BV> --limit 10`；也可用 `hot` 找热点再 `search --type video --from ...` 选片。
2. **去重与限额**：维护已看 `bvid` 列表，优先没看过的；每轮只挑 1–3 个视频，设总轮数上限（如 3–5 轮），不要把候选全刷一遍。
3. **观看**：选中的 `bvid` 走 `bili "<BV>" --out "<目录>"` 看图+清单（需要先看标题/标签/封面可先 `bili-ro video "<BV>" --slim`）；结论只依据实际看到的画面/台词/弹幕。
4. **继续**：对看完的视频取 `related "<BV>" --limit 10` 选下一条；首页流用递增 `--fresh-idx` 刷新；每轮记一行「已看 bvid + 主题/一句观感」避免绕圈。
5. **收尾**：给出刷到的主题分布、最值得看的 1–3 条及原因；图文内容可 `opus`/`article` 默认看 3 张图，需要更多再 `--images` 补看。

## 分享卡流程
1. `sharecard "<图片路径>" [--out "<目录>"]` 自动解 QR→短链→`bili-ro video`→下封面→写 `sharecard.json`；先看 `ok/data.resolved_by/url_type/video`。
2. 二维码不可用（`qr_not_found`/非 B站目标/短链失败）：由你读图取标题与 UP，再 `--title "<标题>" --up "<UP主>"` 搜索兜底；高置信自动取详情，否则 `ambiguous=true` 返回 `search_candidates`，挑正确 BV 后走 `bili-ro video` 或 `bili`。
3. 以 `data.video/title/owner` 转述；截图统计可能是旧快照，以 `data.video.stat` 为准；二维码指向与截图文字不一致时以二维码为准。
4. 非视频 B站链接 `ok=true` 仅返回 `url_type/target`；非 B站或找不到码按错误码提示兜底，不瞎猜。预算默认单次生效，仅显式 `--out/--ledger-dir` 共享（见 `cli.md`）。
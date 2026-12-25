# B站只读查询（bili-ro）参数与字段（v2.16.0）

> 本文是 `bili-ro` 子命令/字段/错误码的唯一权威。通用参数/默认值/预算/输出修饰见 `cli.md`；步骤见 `workflows-biliro-sharecard.md` 与 `workflows-video.md`。`vlm_watch.py bili-ro --help` 按 7 类分组，单命令用 `bili-ro <子命令> --help`。

## 分组总览

`bili-ro --help` 按 7 类分组：**账号** `profile, upstat, followings, followers`；**投稿** `posts`；**收藏追番** `favorites, bangumi`；**互动** `coins, likes`；**消息** `messages`；**搜索推荐** `hot, search, recommend, related`；**视频图文** `video, opus, article, comment-replies`。

### 安全与输出

- **只读**：56 个白名单 GET（api 51 + vc 4 + message 1）+ `account.bilibili.com/site/getCoin`；白名单外 `readonly_violation`。无通用透传、无写命令、无标已读/改游标。
- **凭证**：读取 Cookie 后先 `sanitize_cookie()` 去 `bili_jct`；输出/错误/警告不回显 Cookie/CSRF。
- **envelope**：`schema="ai-bilibili-ro/1"`、`plugin/version/command/ok/variant_requested/variants_used/fetched_at/data/missing/warnings/fallback="无法获取或为空"/error`。`ok=true` rc=0，`false` rc=1。部分失败仍可 `ok=true`，失败项标 `status=empty|error|unavailable`、`value="无法获取或为空"`、`reason` 并进 `missing`。
- **账号**：`--uid` 省略/`me`/`self`=本人；数字 UID 查公开账号。`--variant` 系默认 auto（主失败自动试备用）。
- **输出修饰**：18 个子命令均支持 `--compact`/`--fields`/预算参数；LEAN 默认 compact；`--fields` 支持列表下标与多层合并，可筛顶层 `warnings/missing/error`。
- **错误码**：`not_logged_in`(-101/-111)、`risk_control`(-412/-352)、`rate_limited`(-509/-799，自动重试一次)、`permission_denied`(-403)、`not_found`(-404/62002；video 的 BV/av 两种 view 均 -400 时也细化并保留 `bili_code=-400`)、`comments_closed`(12002)、`privacy_restricted`(53013；关注/粉丝 22115/22118)、`login_only`、`bad_request`(-400)、`invalid_parameter`、`network_error`、`invalid_response`、`readonly_violation`。

### 账号

**1) `profile [--uid UID] [--variant auto|nav|space|card] [--out PATH|DIR]`**
- 字段：`uid/name/avatar_path(avatar)/avatar_url/sign/sex/vip/exp/level/coins/is_self/fans/following/archive_count/article_count/like_num/sources`。
- `vip` 含 `is_vip/label/status/type/due_date/due_date_text`；`exp` 含 `current_level/current_exp/current_min/next_exp/remaining/progress_percent/text`。
- `auto`：本人 nav+space+card；他人 space+card。`following` 取 `card.attention`，`fans` 取 `card.follower`；硬币优先 `nav.money`→`getCoin`→`space.coins`。
- 头像默认 `~/.vlm-watch/cache/media/avatars/<uid>_<hash>.<ext>`（v2.15.0 统一到 `cache/media`），`--out` 可改；失败保留 `avatar_url`+`download_failed`。他人硬币不公开 `not_public`；未登录查本人 `not_logged_in`。

**2) `upstat [--uid UID] [--full]`**
- GET `/x/space/upstat?mid=`；默认 `uid/is_self/status/play_count/article_view/likes`（来源 `archive.view/article.view/likes`）；`--full` 加 `archive/article/sources`。
- 必须登录：匿名返回 `code=0,data={}` 时按 `not_logged_in`；登录后仍空为 `permission_denied`；单字段缺失 `NA`+`missing`，不拿 0 冒充。

**3) `followings [--uid UID] [--group all|special|whisper|default] [--sort recent|frequent] [--page 1] [--page-size 20] [--limit 20] [--max-pages 10] [--full]`**
- 端点：`all`=`/x/relation/followings`；`special/default`=`/x/relation/tags`+`/x/relation/tag?tagid=-10|0`；`whisper`=`/x/relation/stat`+`/x/relation/whispers`。
- 本人 `all` 自动分类：`recent`（默认）=最近关注；`frequent`（`order_type=attention`）=最常访问。本人 `available_sorts=["recent","frequent"]`；他人仅 `["recent"]`，传 frequent 报 `login_only`。`--sort` 与分组同用报 `invalid_parameter`。
- `special/whisper/default` 仅本人，传他人 `--uid` 报 `login_only`；未登录本人 `not_logged_in`；隐藏关注 `privacy_restricted`(22115)；空分组 `ok=true,status="empty"`。
- 分页 1-based：`page-size` 1–50、`limit` 1–500、`max-pages` 1–50。他人最多取前 100 条，遇提前空页停止并保留 `has_more/truncated`+warning。
- 返回 `uid/is_self/group/group_label/sort/sort_label/available_sorts/total/count/pages_fetched/has_more/truncated/status/items`（非 all 无 sort）。
- 条目默认 `uid/name/sign`（空签名 `NA`）；`--full` 加 `face/attribute/relation/special/tag/mtime/mtime_text/follow_time/live/official_verify/vip`。`relation`：0 未关注/1 悄悄/2 已关注/6 互关/128 拉黑。

**4) `followers [--uid UID] [--page N --page-size N --limit N --max-pages N] [--full]`**
- GET `/x/relation/followers`，需登录；省略 `--uid`=我的粉丝。分页上限/返回结构/条目字段同 `followings`（无 group/sort）；隐藏粉丝 `privacy_restricted`(22118)；空结果 `status="empty"`。

### 投稿

**5) `posts [--uid UID] [--from/--to YYYY-MM-DD] [--types video,opus,audio,dynamic] [--limit 100] [--max-pages 10] [变体参数]`**
- 日期 UTC+8 闭区间，客户端过滤；`limit` 1–500、`max-pages` 1–50。变体：`--video-variant auto|wbi|legacy`、`--dynamic-variant auto|web|desktop`、`--opus-variant auto|dynamic|opus`、`--audio-variant auto|legacy|dynamic|none`。
- **video**：`/x/space/wbi/arc/search` 主、legacy 备；条目 `bvid/aid/title/cover/url/pubdate/date/duration/play/danmaku/comment/description`。
- **dynamic**：`/x/polymer/web-dynamic/v1/feed/space` 主、desktop 备；归一化类型/置顶/作者/正文/图片/附带视频·专栏·音频/统计。显式 desktop 异常（非 dict/`err_msg`/缺或空 `items`）标 `not_supported` 并提示用 web。同时查 video+dynamic 时排除自动视频投稿动态（`DYNAMIC_TYPE_AV` 或 `type_label=视频投稿` 且 `attached.video`），记 `filtered_video_submissions/note`；只查 dynamic 不过滤。
- **opus**：`dynamic` 从动态流筛 `DRAW/ARTICLE/WORD/OPUS`；`opus` 走 `/x/polymer/web-dynamic/v1/opus/feed/space` 并逐条 `opus/detail` 补发布时间（每批最多 30 条，可能 warning）。
- **audio**：`navnum.audio.total_count_hint`；`legacy` 旧接口可能无数据，`dynamic` 从动态 `MUSIC/AUDIO` 提取，`auto` 先 legacy 再 dynamic；`hint>0` 但两路均无 → `status="unavailable",reason="not_supported"`。

### 收藏追番

**6) `favorites [--uid UID] [--folder ID] [--variant auto|created|collected|both] [--content-variant auto|list|ids] [--limit 50] [--max-pages 3]`**
- 列表：`created`（默认）=`/x/v3/fav/folder/created/list-all?up_mid=&type=0`；`collected`=`/x/v3/fav/folder/collected/list`；`both` 返回两段+总 `count`。条目 `id/fid/mid/title/media_count/intro/attr/fav_state/type/cover/upper`。他人无公开收藏夹：`ok=false,status="empty",value="无法获取或为空"`+message。
- `--folder media_id`：`/x/v3/fav/folder/info`（失败降级 resource/list 的 info）+ 内容；`data.folder`、`data.contents`（`id/type/type_label/bvid/title/intro/cover/duration/url/upper/fav_time` 等）。`contents.total` 优先 `folder.media_count`→`ids.total_ids`→本次 `count`。
- 内容变体：`list`=`/x/v3/fav/resource/list` 翻页；`ids`=`/x/v3/fav/resource/ids` 后每 20 条 `/x/v3/fav/resource/infos` 补详情；`auto` 先 list 异常回退 ids。

**7) `bangumi [--uid UID] [--type bangumi|cinema|1|2] [--status all|want|watching|watched|0|1|2|3] [--page 1] [--page-size 20] [--limit 20] [--max-pages 10] [--full]`**
- GET `/x/space/bangumi/follow/list`。`bangumi/anime/1/番剧/追番`→type=1（含国创 season_type=4）；`cinema/movie/film/2/影视/追剧`→type=2；type=0 返回 -400。
- 服务端分页：`page-size` 1–30（>30 返回 -400）、`limit` 1–200、`max-pages` 1–20。返回 `uid/is_self/type/follow_status/status/total/count/pages_fetched/has_more/truncated/items`。
- 默认条目：`season_id/media_id/title/subtitle/season_type/season_type_name/cover/url/follow_status/follow_status_label/progress/badge/is_finish/total_count/rating_score/rating_count/latest_ep/latest_ep_title/latest_ep_pub_time/release_date`。
- `--full` 加：`badge_type/season_status/season_title/is_started/is_play/can_watch/areas/styles/evaluate/stat/series/both_follow/is_new/first_ep`。
- 空筛选 `ok=true,status="empty"`；他人未公开 `privacy_restricted`(53013)。

### 互动

**8) `coins [--uid UID] [--limit 20] [--full]`**
- GET `/x/space/coin/video?vmid=`，`data` 直接为数组；固定最近列表、忽略 `pn/ps`，一次 GET，`--limit` 1–100 仅本地截断。
- 返回 `uid/is_self/status/available/count/has_more/truncated/items`。条目默认 `bvid/aid/title/url/cover/duration/duration_text/upper{mid,name}/pub_time/stat{view,like,coin,favorite,danmaku,reply}/coins_given/coined_at`。
- `--full` 加 `tname/desc/video_ctime/cid/resource_type/short_link/owner_face/stat_full`。空结果 `status="empty"`；他人未公开 `privacy_restricted`；未登录本人 `not_logged_in`。

**9) `likes [--uid UID] [--limit 20] [--full]`**
- GET `/x/space/like/video?vmid=` 取 `data.list`；固定最近最多 20 条、忽略分页，`--limit` 仅本地截断。
- 字段同 `coins` 但无 `coins_given/coined_at`；接口不返回点赞时间，items 保持接口顺序，warnings 始终说明。空/隐私/未登录同 `coins`。

### 消息

**10) `messages my|reply|at|like|system|unread [--limit 20] [--max-pages 3] [--cursor C] [--talker-id UID] [--dialog-type 1|2] [--full]`**
- 仅当前登录账号、只读不标已读；`limit` 1–100、`max-pages` 1–20；`--cursor` 原样传上次 `data.next_cursor`；空结果 `ok=true,status="empty"`+message。数组返回 `uid/section/section_label/status/count/has_more/truncated/next_cursor/pages_fetched/items`。
- **my（会话）**：GET `api.vc.bilibili.com/.../session_svr/get_sessions`；用户会话用 `/x/polymer/pc-electron/v1/user/cards?uids=` 批量补昵称/头像，系统会话取 `account_info.name`，粉丝团取 `group_name`；`next_cursor=end_ts`。
- my 默认字段：`talker_id/name/session_type/session_type_label/is_system/system_msg_type/unread_count/biz_msg_unread_count/last_msg_preview/last_msg_type/last_msg_type_label/last_msg_time/last_msg_time_text/session_ts/session_time_text`。
- my `--full` 加：`face/group_*/is_follow/is_dnd/is_pinned/ack_seqno/max_seqno/ack_ts/at_seqno/setting/live_status/last_msg/raw`。
- **my `--talker-id UID [--dialog-type 1|2]`**：读私信记录（`svr_sync/v1/svr_sync/fetch_session_msgs`；1 单聊/2 粉丝团；`next_cursor`=最旧 `msg_seqno`）。接口新→旧，命令反转为时间升序，`data.order="asc"`，`data.talker={uid,name,dialog_type,dialog_type_label}`。
- 私信默认字段：`msg_seqno/sender_uid/sender_name/is_self/sender_role/time/time_text/msg_type/type_label/text/links?`；`type_label` 覆盖 1 文本/2 图片/10 通知卡片/11–13 卡片分享/18 富文本；`--full` 附 `raw`。
- **reply / at**：GET `/x/msgfeed/reply`、`/x/msgfeed/at`；游标 `id:时间戳`。条目 `id/feed_type/time/time_text/actor{uid,name}/title/target/location/snippet`（@ 可带 `at_users`，`--full` 加 `raw`）。
- `target`：`kind=video|opus|article|audio|bangumi|live|other`、`kind_label/id/url`，可选 `bvid/aid/cid/page/subject_id/title`；`t.bilibili.com/<id>` 归一为 `https://www.bilibili.com/opus/<id>`；`page` 取 URI `p` 或 native_uri 0-based page+1；`--full` 加 `business/business_id/uri/native_uri`。
- `location`：`{type:"comment",type_label:"评论",rpid,root_id?,target_id?,subject_id?,anchor:"#reply<rpid>",url}`；`url`=目标地址（视频补 `?p=N`）+`#reply<rpid>`；`--full` 加 `source_id/native_uri`。`snippet` 含 `reply`/`mention`，按存在带 `my_comment`/`root_comment`。
- **like**：GET `/x/msgfeed/like`；合并 `latest`（`is_new=true`）与 `total`，按 `(id,like_time)` 去重，翻页用 `total.cursor`。条目 `id/feed_type="like"/liked_type(comment|danmu)/time/time_text/like_count/users[{uid,name}]/is_new/target/location/snippet`；`--full` 加 `notice_state/raw`。
- 评论赞：`location={type:"comment",rpid(=item_id),root_id?,anchor:"#reply<rpid>",url}`，`snippet.liked_comment`=被赞评论正文。弹幕赞：`location={type:"danmu",dmid(字符串),progress_ms,time_sec,time_text:"mm:ss.S",cid?,page?,url,text}`，`url` 优先接口 `uri`（含 `dm_progress&p&dmid`），`target` 含 `bvid/aid/cid/page`，`snippet.danmu`=弹幕文本。
- 定位依赖接口 `source_id/item_id/uri/native_uri`；缺失时只给可用 `url/snippet`，不编造 `rpid/dmid`。
- **system**：GET `message.bilibili.com/x/sys-msg/query_notify_list?page_size=20&cursor=&build=0&mobi_app=web&web_location=333.40164`；游标用 `cursor_str`（字符串）；单页条数不固定，循环取到 limit 再多取一页判 `has_more`。
- system 默认字段：`id/title/content/time/time_text/type/links`（`links` 恒为数组，无链接 `[]`）；`content` 兼容纯文本与 JSON `{"web":"..."}`，清理 `#{显示文本}{"url"}` 模板并抽 URL 到 `links`（含 `card_link`）；`--full` 附 `raw`（含 `cursor_str/cursor`）。
- **unread**：汇总 `/x/msgfeed/unread`（`reply/at/like/recv_like/recv_reply/sys_msg/chat/coin/danmu/favorite/up`）+ `single_unread`（`follow_unread/unfollow_unread/biz_msg_*` 等）+ `my_group_unread`（`group_unread`）。主接口失败整命令失败；两个私信辅助失败仅 `NA`+warning/missing；`--full` 附 `raw`。无 `--uid`；查询 `like` 前后未读变化疑似上游副作用，以 `unread` 实时结果为准。

### 搜索推荐

**11) `search "<关键词>" [--type all|user|video|article|live|bangumi] [--page 1] [--limit 20] [--variant auto|wbi|plain] [--order totalrank|click|pubdate|dm|stow|scores] [--from DATE] [--to DATE] [--min-duration D] [--max-duration D]`**
- 返回结构：`keyword/page/types/results[...]/filters?`；`all`=user+video 两个分段，`user`=`uid/name/avatar/sign/sex/level/fans/videos/official_verify/url`，`video` 含 `bvid/aid/title/author/mid/cover/url/play/danmaku/comment/favorite/like/duration/duration_sec/duration_text/pub_ts/pubdate/date/description/tag`（去 `<em>`，url 优先规范 BV），`article` 含 `id/title/author/mid/cover/url/desc/view/like/pub_ts/pubdate/date`（`url` 取接口 `arcurl`，可能为 `NA`），`live/bangumi` 同前。`limit` 1–50。
- **日期/总时长筛选**：`--from/--to` 为 UTC+8 闭区间 `YYYY-MM-DD`（`--from` 早于 `--to` 否则 `invalid_parameter`）；`--min-duration/--max-duration` 支持秒 / `mm:ss` / `hh:mm:ss` / `1h2m3s`（如 `60`、`1:30`、`10:00`），下限不得大于上限。仅支持 `--type video|all`（`all` 仅作用于 video 分段），其他类型的筛选报 `invalid_parameter`。
- 筛选实现：视频请求同时传 B站 `pubtime_begin_s/pubtime_end_s`（UTC+8 日界转 Unix 秒），并在候选池（最多 8 页 × 50 条）本地用 `pub_ts` 与 `duration_sec` 精确过滤；结果按当前 `--page/--limit` 稳定切片。筛选模式 `total_results=NA`，另给 `total_results_unfiltered`（B站筛选前估算，常为 1000，不可当筛选后总数）、`matched_in_pool/pool_size pool_pages_fetched/pool_exhausted/pool_truncated`、`filters_applied`；顶层 `data.filters` 回显 `applies_to/date_from/date_to/from_ts/to_ts/min_duration_sec/max_duration_sec`。精确总数受候选池上限限制，可能 `pool_truncated=true`。
- 排序：`totalrank/pubdate/stow` 走原生；`click/dm/scores` 防原生关键词漂移，改用 totalrank 相关候选池（无筛选最多 5 页×50，有筛选最多 8 页×50，按 bvid 去重）本地按 `play/danmaku/comment` 稳定降序后切片；可与日期/时长筛选叠加（先过滤、再重排、再分页）。附 `order_requested/order_used/rank_field/rank_scope/note`+warning。
- 变体：`wbi`=`/x/web-interface/wbi/search/type`，`plain`=`/x/web-interface/search/type`；auto 先 wbi 后 plain。
- 全部成功但无匹配：`ok=true,status="empty",reason="empty",message="未找到匹配结果"`（rc=0）。有真实错误且无成功分段：`ok=false`，顶层 `error.code` 透传该分段 `reason`，`error.message` 透传其 `error_message`。

**12) `hot [--limit 10]`**
- GET `/x/web-interface/search/square?limit=`；`limit` 1–50（默认 10）。返回 `status/count/limit/title/items`，条目 `rank/keyword/show_name/heat_score/icon/url`（`url` 为 `https://search.bilibili.com/all?keyword=...`）。接口成功但无条目 `status="empty"`；不需登录。

**13) `recommend [--limit 12] [--fresh-idx 1]`**
- 首页推荐视频流（登录后个性化）：主 `/x/web-interface/wbi/index/top/feed/rcmd`（WBI，`fresh_type=4, version=1, ps=limit, fresh_idx, fresh_idx_1h, feed_version=V8, homepage_ver=1, web_location=1430650`），备 `/x/web-interface/index/top/rcmd`（`fresh_type=3`）。
- `limit` 1–20（默认 12）；`fresh_idx` ≥1（从 1 开始，每次刷下一批递增同一 `--fresh-idx`）。自动过滤 `goto!="av"` 的广告/直播等非视频卡片。
- 返回 `status/count/items/fresh_idx/requested_limit/raw_count/filtered_non_video/variant_requested/variant_used/note`；条目同相关推荐（`source="home_rcmd"`）。接口成功但无可播视频 `status="empty"`。

**14) `related "<链接|BV|av>" [--limit 20]`**
- GET `/x/web-interface/archive/related?bvid=|aid=`；`limit` 1–40（默认 20，接口最多约 40 条）。返回 `status/count/items/source_bvid/source_aid/limit/total_available/note`；条目 `type/bvid/aid/cid/title/author/mid/owner{mid,name,face}/cover/url/duration/duration_text/pub_ts/pubdate/date/play/like/danmaku/comment/favorite/coin/share/stat/tname/desc/source="related"`；接口未给的统计写 `NA`。

### 视频图文

**15) `video "<链接|BV|av>" [--page P] [--comments N] [--comment-sort hot|time|replies] [--view-variant auto|view|view_wbi] [--playurl-variant auto|plain|wbi] [--comment-variant auto|legacy|main|wbi_main] [--collections auto|all|ugc|creator|off] [--collection-variant auto|seasons_series|home_seasons_series] [--slim|--full] [--cover-out PATH|DIR] [--no-cover] [--comment-media-out DIR] [--no-comment-media] [--gif-frames N]`**
- `--page` 优先链接 `p=`，否则 1；超范围 `invalid_parameter`。不存在/下架 BV/av（两种 view 均 -400）→ `not_found`，保留 `bili_code=-400`。
- **标签**：`/x/tag/archive/tags` 只读（slim/full 均尝试）；返回 `tags`（名称数组）、`tags_count`；full 加 `tags_detail[{tag_id,name,count}]`；接口失败 `tags=NA`+warning/missing，不阻塞主结果。
- **封面**：`cover` 为 URL；默认下载到缓存 `~/.vlm-watch/cache/media/covers/<bvid>.<ext>` 并写 `cover_path`（缓存登记）；`--cover-out <文件路径>`（按扩展名识别）或 `<目录>` 存为产物（非缓存）；`--no-cover` 跳过下载并标 `cover_skipped=true`；下载失败保留 `cover`+warning，不阻塞主结果。
- **slim（LEAN 默认/`--slim`）**：仅 view+标签+封面，返回 `bvid/aid/cid/page/pages_count/part/title/duration/duration_text/pubdate/pubdate_text/pubdate_date/cover/cover_path/tags/tags_count/desc/owner/is_collaboration/creator_team/stat/comment_count/variants_used`；标 `data.slim=true`、`omitted=["pages","qualities","collection","comments"]`、顶层 `slim=true`。不请求清晰度/合集/评论/分P；`--comments/--collections` 在 slim 下无效。
- **full（`--full`/`--no-lean`）**：加 `staff/pages/tags_detail/comment_count_api/qualities/collection/comments`。`qualities` 仅元数据（`current_quality/qualities[{quality,label}]/accept_quality/accept_description/formats/timelength_ms`），无 dash URL。
- 合集：`collection.ugc_season` + `collection.creator`（`seasons[]/series[]`）；`--collections` 控制范围，默认 auto；缺失写 `missing`。
- 评论：`comments` 含一级 `rpid/rpid_str/oid/root/parent/author{mid,name,face,level}/content/ctime/ctime_text/like/reply_count/pictures?/replies_preview[]/replies_preview_count`、`top_comments`、`total_count/count/requested/pages_fetched/truncated`；full 默认 `--comments 20`，0 跳过。
- **评论图片/GIF（v2.10.0）**：`pictures` 仅在有图评论上出现，每项 `index/url/width/height/is_gif/size?`。默认下载到 `~/.vlm-watch/cache/media/comments/<内容ID>/<rpid>/`（v2.15.0 统一到 `cache/media`）并追加 `path`（缓存登记）；`--comment-media-out DIR` 存为产物（`<DIR>/<rpid>/`）；`--no-comment-media` 只保留元数据不下载。
- **GIF 抽帧拼图**：GIF（URL 或下载扩展名为 `.gif`）额外生成 PNG 拼图 `sheet_path`，并给 `sheet_frames`（实际抽帧数）、`sheet_layout`（如 `2x2`）、`gif_total_frames`、`gif_duration_ms`；`--gif-frames N` 默认 6（限制 1–12）。网格：1 帧 1×1、2–4 帧 2 列、5+ 帧 3 列；按均匀帧索引抽帧，不足整格用末帧补齐。看静态图读 `path`，看 GIF 读 `sheet_path`。
- 媒体失败不阻塞主结果：单图失败写 `pictures[].error`+warning；GIF 拼图失败保留 GIF `path` 并写 `sheet_error`+warning。拼图依赖 ffmpeg/ffprobe（`VLM_WATCH_FFMPEG/VLM_WATCH_FFPROBE` → PATH → 常见安装目录）。同规则覆盖 `video` 评论/top_comments/replies_preview、`comment-replies` root/replies、`opus` 与 `article` 评论。
- 变体：评论 `main=/x/v2/reply/main`（auto 首选，mode 3 热点/2 时间）、`wbi_main=/x/v2/reply/wbi/main`、`legacy=/x/v2/reply`（sort 2/0/1）；清晰度 `plain/wbi`；合集 `seasons_series/home_seasons_series`。

**16) `opus "<opus链接|t.bilibili.com/ID|纯数字ID>" [--images 2|1,3,5|2-4|all] [--out DIR] [--comments 10] [--comment-sort hot|time] [--max-chars 4000] [--comment-media-out DIR] [--no-comment-media] [--gif-frames N]`**
- 浏览动态图文（opus）：GET `/x/polymer/web-dynamic/v1/opus/detail`。正文解析新版 `paragraphs[]`（文本节点拼接、按段换行；图片节点提取 `url/width/height`）；标题取 `basic.title`（剥离 ` - 哔哩哔哩`，泛化标题用正文首行前 80 字）。
- 返回 `opus_id/dynamic_id/url/title/author{mid,name,face}/pubdate/pubdate_text/pubdate_date/date/text/text_total_chars/text_truncated/stat{like,comment,forward}/comment_count/images_total/images_selected/images_shown_count/images_failed/images_omitted/images_shown/[{index,url,path,width,height,error?}]/image_dir/out_is_cache/images_hint?/comments`。
- **图片**：`--images` 不传默认看前 3 张（不足则全部）；单张 `2`、多选 `1,3,5`、范围 `2-4`、`all`；越界/倒置/非法/0 张图指定时报 `invalid_parameter`，错误消息带总图数。`images_total`/`images_selected`/`images_omitted` 让 agent 知道还有多少图可补看。默认缓存到 `~/.vlm-watch/cache/media/opus/<id>/`（v2.15.0 统一到 `cache/media`；缓存登记）；`--out` 视为目录，存为产物（`out_is_cache=false`）。单张下载失败进 `images_shown[].error`+warning，不阻塞其余图。
- **正文**：默认 `--max-chars 4000`（0=不限）；`text_total_chars` 为原文字符数、`text_truncated` 标记截断。无正文写 `NA`。
- **评论**：默认 10 条（0–100）；`hot`=最热（默认）/`time`=最新；评论 `type/oid` 取 `basic.comment_type`（通常 11）与 `basic.comment_id_str`，不用 opus_id 充当 oid；缺失 oid 写 warning/missing。
- 失效/不存在 opus 按接口错误映射（常见 `not_found`/`invalid_parameter`）。

**17) `article "<read/cv链接|cvID|纯数字ID>" [--images 2|1,3,5|2-4|all] [--out DIR] [--comments 10] [--comment-sort hot|time] [--max-chars 4000] [--comment-media-out DIR] [--no-comment-media] [--gif-frames N]`**
- 浏览专栏长文（article，即 B站「专栏」/ `read/cv` 长图文，区别于 opus 动态图文）：GET `/x/article/view?id=`。正文由 HTML 转文本保留分段换行（取 `content`，空则回退 `summary`）。
- 返回 `article_id/url/title/author{mid,name,face}/pubdate/pubdate_text/pubdate_date/date/words/text/text_total_chars/text_truncated/stat{view,favorite,like,coin,share,reply,dislike,dynamic}/comment_count/tags/tags_count/tags_detail[{tid,name}]/banner`，并合并与 opus 相同结构的图片字段 `images_total/images_selected/images_shown_count/images_failed/images_omitted/images_shown/image_dir/out_is_cache/images_hint?` 与 `comments`。
- **图片**：解析 `origin_image_urls`（无则 `image_urls`）去重；接口不提供宽高时 `width/height=NA`（不补 0）；选择/默认前 3 张/`--images` 语法/`--out` 与缓存位置 `~/.vlm-watch/cache/media/article/<id>/`（v2.15.0 统一到 `cache/media`）同 opus。
- **评论**：`--comments` 默认 10（0–100），`--comment-sort hot|time`；评论 `type=12` + `oid=<article_id>`。无效专栏 ID 常见 `not_found`（如「啥都木有」）。

**18) `comment-replies "<链接|BV|av>" --rpid RPID [--max-pages 50] [--limit 1000] [--variant auto|legacy] [--comment-media-out DIR] [--no-comment-media] [--gif-frames N]`**
- view 解析 aid 后翻 `/x/v2/reply/reply?type=1&oid=<aid>&root=<rpid>&pn=&ps=20`；返回 `root/replies[]/count/total_count/pages_fetched/truncated`（`rcount` 为总数参考）。仅 legacy 稳定可用。`rpid` 取自 `video` 的 `comments.items[].rpid`/`top_comments[].rpid`。`root` 与 `replies[]` 均按规则附带评论图片/GIF 媒体字段（`pictures`、`path`、GIF `sheet_path` 等）。

## 局限

- `bili-ro` 仅 56 白名单端点；`posts.audio` 旧接口可能无数据；`opus` 的 `pub_time` 需 detail 补（每批≤30）；legacy 视频投稿可能 -799 限流；`comment-replies` 仅 legacy；`bangumi` 每页≤30；`coins/likes` 固定列表且忽略分页（likes 无时间、最多 20）；`upstat` 匿名按 `not_logged_in`；分组/悄悄关注/最常访问仅本人（`login_only`）；他人关注最多前 100 条；隐藏关注/粉丝 22115/22118；悄悄关注可能为空。
- 搜索的日期/时长筛选只在候选池（最多 8 页×50）内精确过滤，筛选后精确总数不可完全枚举（`total_results=NA`，`pool_truncated` 提示池未耗尽）；仅视频/`all` 的视频段支持，其他类型报 `invalid_parameter`。`article` 搜索结果的 `url` 依赖 `arcurl`，可能为 `NA`。
- `recommend` 为登录后个性化流，匿名/未登录可能内容弱相关或失败；一次 `limit` 1–20，翻新批次用 `fresh_idx`；`related` 最多约 40 条；推荐/相关接口未返回的统计字段写 `NA`。
- 图文 `opus` 仅覆盖新版动态图文详情；旧版纯动态（非 opus id）可能 `not_found`；`article` 仅专栏长文，不含动态图文；搜索专栏结果可能 `arcurl=null`。默认只下载前 3 张图，更多图需 `--images` 补看；接口无宽高的图片不伪造尺寸。
- 消息中心仅本人登录且不标已读；游标来自接口 `cursor`；`system` 单页条数不固定；定位字段缺失时只给可用 `url/snippet`；未知私信卡片显示 `[卡片消息]` 或 `--full` 看原文；`messages like` 前后未读变化疑似上游副作用。
- 评论图片/GIF 依赖接口 `content.pictures`；无图评论不返回 `pictures`。GIF 抽帧拼图需要 ffmpeg/ffprobe，缺失时仍下载 GIF 并返回 `sheet_error`；`--no-comment-media` 不下载任何评论媒体；评论媒体下载/拼图失败只进 `warnings`/单图 `error`，不影响评论文字主结果。
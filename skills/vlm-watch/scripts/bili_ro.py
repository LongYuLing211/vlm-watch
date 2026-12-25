#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bili_ro.py — 「AI看B站」B站只读查询层（纯 Python 标准库）。

设计原则：
- 只读：仅允许白名单内的 GET 端点，不提供任何写接口 / 万能接口透传；
- 只读请求不携带 CSRF token（bili_jct），且任何输出都不回显 Cookie / CSRF；
- 所有无法获取的字段按约定回退为「无法获取或为空」并附原因；
- 同一能力存在多个接口实现时，通过 --variant 显式并存，便于对比选择。
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

PLUGIN_NAME = "AI看B站"
RO_SCHEMA = "ai-bilibili-ro/1"
NA = "无法获取或为空"
CST = timezone(timedelta(hours=8))


def _watch_home() -> Path:
    """统一的插件数据根（尊重 VLM_WATCH_HOME）。"""
    return Path(os.environ.get("VLM_WATCH_HOME") or (Path.home() / ".vlm-watch")).expanduser()


def _media_cache_dir(kind: str) -> Path:
    """媒体缓存统一到 <home>/cache/media/{avatars,covers,comments,opus,article}。"""
    return _watch_home() / "cache" / "media" / kind

API_HOST = "https://api.bilibili.com"
VC_HOST = "https://api.vc.bilibili.com"
MSG_HOST = "https://message.bilibili.com"
ALLOWED_FULL_URLS = frozenset({
    "https://account.bilibili.com/site/getCoin",
})
# 只读端点白名单（全部使用 GET）
ALLOWED_ENDPOINTS = frozenset({
    "/x/web-interface/nav",
    "/x/web-interface/card",
    "/x/space/wbi/acc/info",
    "/x/space/navnum",
    "/x/space/wbi/arc/search",
    "/x/space/arc/search",
    "/x/polymer/web-dynamic/v1/feed/space",
    "/x/polymer/web-dynamic/desktop/v1/feed/space",
    "/x/polymer/web-dynamic/v1/opus/feed/space",
    "/x/polymer/web-dynamic/v1/opus/detail",
    "/x/v3/fav/folder/created/list-all",
    "/x/v3/fav/folder/collected/list",
    "/x/v3/fav/folder/info",
    "/x/v3/fav/resource/list",
    "/x/v3/fav/resource/ids",
    "/x/v3/fav/resource/infos",
    "/x/web-interface/wbi/search/type",
    "/x/web-interface/search/type",
    # 热搜 / 推荐 / 相关推荐 / 视频标签 / 专栏详情
    "/x/web-interface/search/square",
    "/x/web-interface/wbi/index/top/feed/rcmd",
    "/x/web-interface/index/top/rcmd",
    "/x/web-interface/archive/related",
    "/x/tag/archive/tags",
    "/x/article/view",
    "/x/web-interface/view",
    "/x/web-interface/wbi/view",
    "/x/player/playurl",
    "/x/player/wbi/playurl",
    "/x/polymer/web-space/seasons_series_list",
    "/x/polymer/web-space/home/seasons_series",
    "/x/v2/reply",
    "/x/v2/reply/main",
    "/x/v2/reply/wbi/main",
    "/x/v2/reply/reply",
    "/x/v2/reply/count",
    "/audio/music-service-c/web/song/upper",
    # 登录账号只读视图（订阅追番 / 最近投币 / 最近点赞）
    "/x/space/bangumi/follow/list",
    "/x/space/coin/video",
    "/x/space/like/video",
    # 播放数与关注/粉丝关系只读视图
    "/x/space/upstat",
    "/x/relation/stat",
    "/x/relation/tags",
    "/x/relation/tag",
    "/x/relation/followings",
    "/x/relation/followers",
    "/x/relation/whispers",
    # 消息中心（回复/@/收到的赞/未读/名片解析）
    "/x/msgfeed/unread",
    "/x/msgfeed/reply",
    "/x/msgfeed/at",
    "/x/msgfeed/like",
    "/x/polymer/pc-electron/v1/user/cards",
})
# 消息中心跨域只读端点（全部 GET；不调用任何已读/游标更新写接口）
ALLOWED_VC_ENDPOINTS = frozenset({
    "/session_svr/v1/session_svr/get_sessions",
    "/svr_sync/v1/svr_sync/fetch_session_msgs",
    "/session_svr/v1/session_svr/single_unread",
    "/session_svr/v1/session_svr/my_group_unread",
})
ALLOWED_MESSAGE_ENDPOINTS = frozenset({
    "/x/sys-msg/query_notify_list",
})
_WBI_TAB = [46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49, 33, 9,
            42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1,
            60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52]
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

_DYNAMIC_TYPE_LABELS = {
    "DYNAMIC_TYPE_AV": "视频投稿",
    "DYNAMIC_TYPE_DRAW": "图文",
    "DYNAMIC_TYPE_ARTICLE": "专栏/图文",
    "DYNAMIC_TYPE_WORD": "纯文字",
    "DYNAMIC_TYPE_FORWARD": "转发",
    "DYNAMIC_TYPE_MUSIC": "音乐/音频",
    "DYNAMIC_TYPE_AUDIO": "音频投稿",
    "DYNAMIC_TYPE_LIVE": "直播",
    "DYNAMIC_TYPE_LIVE_RCMD": "直播",
    "DYNAMIC_TYPE_PGC": "番剧",
    "DYNAMIC_TYPE_UGC_SEASON": "合集更新",
    "DYNAMIC_TYPE_MEDIALIST": "收藏夹",
    "DYNAMIC_TYPE_COURSES": "课程",
    "DYNAMIC_TYPE_COMMON_VERTICAL": "通用",
    "DYNAMIC_TYPE_COMMON_SQUARE": "通用",
    "DYNAMIC_TYPE_NONE": "无",
}
_FAV_TYPE_LABELS = {2: "视频", 5: "专栏?", 12: "专栏", 21: "音频", 24: "OPUS/图文"}
_FOLLOW_STATUS_LABELS = {1: "想看", 2: "在看", 3: "看过"}
_BANGUMI_TYPE_LABELS = {1: "bangumi", 2: "cinema"}
_ACTIVITY_KIND_LABELS = {"coins": "最近投币的视频", "likes": "最近点赞的视频"}
_RELATION_GROUP_LABELS = {"all": "全部关注", "special": "特别关注", "whisper": "悄悄关注", "default": "默认分组"}
_RELATION_SORT_LABELS = {"recent": "最近关注", "frequent": "最常访问"}
_RELATION_ATTRIBUTE_LABELS = {0: "未关注", 1: "悄悄关注", 2: "已关注", 6: "已互关", 128: "已拉黑"}
_RELATION_TAG_IDS = {"special": -10, "default": 0}
_RELATION_GROUP_ALIASES = {
    "all": "all", "following": "all", "followings": "all", "全部关注": "all",
    "special": "special", "-10": "special", "特别关注": "special",
    "whisper": "whisper", "whispers": "whisper", "悄悄关注": "whisper",
    "default": "default", "0": "default", "默认分组": "default",
}
_RELATION_SORT_ALIASES = {
    "recent": "recent", "recent_follow": "recent", "最近关注": "recent",
    "frequent": "frequent", "attention": "frequent", "most_visited": "frequent", "最常访问": "frequent",
}
# 消息中心
_MSG_SECTION_LABELS = {
    "my": "我的消息", "reply": "回复我的", "at": "@我的", "like": "收到的赞",
    "system": "系统通知", "unread": "未读统计",
}
_MSG_TYPE_LABELS = {
    1: "文本", 2: "图片", 3: "语音/表情", 4: "视频", 5: "撤回", 6: "表情", 7: "语音",
    10: "通知卡片", 11: "视频分享", 12: "专栏分享", 13: "音频分享", 18: "富文本",
}
_CHAT_SESSION_TYPE_LABELS = {1: "单聊", 2: "粉丝团"}
_FEED_KEYS = {"reply": "reply_time", "at": "at_time", "like": "like_time"}


class ReadOnlyError(Exception):
    """只读请求错误（reason 为稳定枚举，message 可展示）。"""

    def __init__(self, reason: str, message: str = "", code: int | None = None):
        super().__init__(message or reason)
        self.reason = reason
        self.message = message or reason
        self.code = code

    def as_dict(self) -> dict:
        d = {"code": self.reason, "message": self.message}
        if self.code is not None:
            d["bili_code"] = self.code
        return d


class ReadOnlyViolation(ReadOnlyError):
    def __init__(self, message: str):
        super().__init__("readonly_violation", message)


def _now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def _fix_url(u) -> str:
    s = str(u or "").strip()
    if not s:
        return ""
    if s.startswith("//"):
        return "https:" + s
    if s.startswith("http://"):
        return "https://" + s[7:]
    return s


def _int_or_none(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else None
    try:
        s = str(v).strip()
        if not s or s in ("--", "-"):
            return None
        f = float(s)
        return int(f) if f.is_integer() else None
    except Exception:
        return None


def _num_or_none(v):
    """数值解析（保留小数，如 B站硬币 1069.5）；整数尽量返回 int。"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else v
    try:
        s = str(v).strip()
        if not s or s in ("--", "-"):
            return None
        f = float(s)
        return int(f) if f.is_integer() else f
    except Exception:
        return None


def _count_or_none(v):
    """计数解析：兼容数字、字符串、{count: N} 结构，以及 B站“1.2万 / 3.4亿”缩写。"""
    if isinstance(v, dict):
        v = v.get("count", v.get("num"))
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(round(v)) if v == v else None
    try:
        s = str(v).strip().replace(",", "").rstrip("+")
        if not s or s in ("--", "-"):
            return None
        mult = 1
        if s.endswith("万"):
            mult = 10000
            s = s[:-1].strip()
        elif s.endswith("亿"):
            mult = 100000000
            s = s[:-1].strip()
        f = float(s)
        return int(round(f * mult)) if f == f else None
    except Exception:
        return None


def _digits_uid(v) -> int:
    if isinstance(v, bool) or v is None:
        raise ReadOnlyError("invalid_parameter", "UID 必须是正整数")
    s = str(v).strip()
    if s.startswith("uid:"):
        s = s[4:].strip()
    if not re.fullmatch(r"\d+", s) or int(s) <= 0:
        raise ReadOnlyError("invalid_parameter", f"UID 无效: {v}")
    return int(s)


def parse_date_arg(s: str | None, end: bool = False) -> int | None:
    """YYYY-MM-DD -> CST 当天起止时间戳（闭区间）。"""
    if not s:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(s).strip())
    if not m:
        raise ReadOnlyError("invalid_parameter", f"日期格式需为 YYYY-MM-DD：{s}")
    y, mo, d = map(int, m.groups())
    try:
        dt = datetime(y, mo, d, tzinfo=CST)
    except ValueError as e:
        raise ReadOnlyError("invalid_parameter", f"无效日期：{s}") from e
    if end:
        dt = dt + timedelta(days=1) - timedelta(seconds=1)
    return int(dt.timestamp())


def _norm_epoch(n) -> int | None:
    """B站时间戳兼容秒/毫秒（如大会员 due_date=1820505600000 为毫秒）。"""
    v = _int_or_none(n)
    if v is None or v <= 0:
        return None
    if v > 10 ** 11:
        v //= 1000
    return v


def _ts_text(ts) -> str:
    n = _norm_epoch(ts)
    if n is None:
        return NA
    try:
        return datetime.fromtimestamp(n, CST).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return NA


def _ts_date(ts) -> str:
    n = _norm_epoch(ts)
    if n is None:
        return NA
    try:
        return datetime.fromtimestamp(n, CST).strftime("%Y-%m-%d")
    except Exception:
        return NA


def fmt_duration(sec) -> str:
    n = _int_or_none(sec)
    if n is None or n < 0:
        return NA
    h, r = divmod(n, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _html_text(s) -> str:
    t = _html.unescape(str(s or ""))
    t = re.sub(r"<[^>]+>", "", t)
    return " ".join(t.split())


def _html_block_text(s) -> str:
    """专栏/长文 HTML 转多行纯文本：保留段落与换行，避免整篇挤成一行。"""
    t = str(s or "")
    t = re.sub(r"(?i)<br\s*/?>", "\n", t)
    t = re.sub(r"(?i)</(?:p|div|li|h[1-6]|blockquote|tr|pre)>", "\n", t)
    t = re.sub(r"(?i)<li[^>]*>", "• ", t)
    t = _html.unescape(re.sub(r"<[^>]+>", "", t))
    lines = [ln.strip() for ln in t.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def parse_duration_arg(s: str | None) -> int | None:
    """时长参数 -> 秒。支持纯秒数、mm:ss、hh:mm:ss、1h2m3s。空值返回 None。"""
    if s is None:
        return None
    raw = str(s).strip()
    if not raw:
        return None
    try:
        if re.fullmatch(r"\d+(?:\.\d+)?", raw):
            sec = float(raw)
        elif ":" in raw:
            parts = raw.split(":")
            if len(parts) not in (2, 3) or not all(re.fullmatch(r"\d+(?:\.\d+)?", p) for p in parts):
                raise ValueError
            nums = [float(p) for p in parts]
            if len(nums) == 2:
                sec = nums[0] * 60 + nums[1]
                if nums[1] >= 60:
                    raise ValueError
            else:
                sec = nums[0] * 3600 + nums[1] * 60 + nums[2]
                if nums[1] >= 60 or nums[2] >= 60:
                    raise ValueError
        elif re.fullmatch(r"(?:\d+(?:\.\d+)?[hms])+", raw, re.I):
            sec = 0.0
            for num, unit in re.findall(r"(\d+(?:\.\d+)?)([hms])", raw, re.I):
                u = unit.lower()
                sec += float(num) * (3600.0 if u == "h" else 60.0 if u == "m" else 1.0)
        else:
            raise ValueError
    except Exception as e:
        raise ReadOnlyError("invalid_parameter",
                            f"时长格式无效：{s}（支持秒数、mm:ss、hh:mm:ss 或 1h2m3s）") from e
    if sec < 0 or sec != sec or sec > 10 ** 9:
        raise ReadOnlyError("invalid_parameter", f"时长超出范围：{s}")
    return int(round(sec))


def _search_duration_sec(v) -> int | None:
    """把搜索结果的 duration（mm:ss / h:mm:ss / 秒数）转成秒数。"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v) if v >= 0 else None
    s = str(v).strip()
    if not s or s in ("--", "-"):
        return None
    try:
        if ":" in s:
            parts = [int(p) for p in s.split(":")]
            if len(parts) == 2:
                return parts[0] * 60 + parts[1]
            if len(parts) == 3:
                return parts[0] * 3600 + parts[1] * 60 + parts[2]
            return None
        return int(float(s))
    except Exception:
        return None


def _parse_images_spec(spec: str | None, total: int) -> list[int]:
    """解析图文图片选择：默认前 3 张；支持单序号、多选逗号、区间、all。返回 1-based 序号。"""
    total = max(0, int(total))
    raw = "" if spec is None else str(spec).strip()
    if not raw:
        return list(range(1, min(3, total) + 1))
    if total <= 0:
        raise ReadOnlyError("invalid_parameter", f"该图文没有图片，无法使用 --images {spec}")
    raw = raw.replace("，", ",").replace(" ", "")
    tokens = [t for t in raw.split(",") if t]
    if not tokens:
        raise ReadOnlyError("invalid_parameter", "--images 需要图片序号（如 2 或 1,3,5）或 all")
    if any(t.lower() == "all" for t in tokens):
        if len(tokens) > 1:
            raise ReadOnlyError("invalid_parameter", "--images all 不能与其他序号混用")
        return list(range(1, total + 1))
    out: list[int] = []
    for tok in tokens:
        m = re.fullmatch(r"(\d+)(?:[-~](\d+))?", tok)
        if not m:
            raise ReadOnlyError("invalid_parameter",
                                f"--images 序号格式无效：{tok}（示例：2 或 1,3,5 或 2-4 或 all）")
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) is not None else a
        if a < 1 or b < 1 or a > total or b > total:
            raise ReadOnlyError("invalid_parameter", f"--images 序号超出范围：{tok}（这篇图文共 {total} 张图）")
        if a > b:
            raise ReadOnlyError("invalid_parameter", f"--images 区间倒置：{tok}")
        for i in range(a, b + 1):
            if i not in out:
                out.append(i)
    return out


def _truncate_output_text(text: str, max_chars) -> tuple[str, bool]:
    """按 max_chars 截断输出文本；max_chars=0/None 不截断。"""
    s = str(text or "")
    try:
        n = int(max_chars) if max_chars is not None else 0
    except Exception as e:
        raise ReadOnlyError("invalid_parameter", f"--max-chars 需为非负整数：{max_chars}") from e
    if n < 0:
        raise ReadOnlyError("invalid_parameter", "--max-chars 不能为负数（0=不限制）")
    if n == 0 or len(s) <= n:
        return s, False
    return s[:n].rstrip() + "…", True


def _num_or_none(v):
    """保留整数/小数的可选数值（评论图片 img_size 等）。"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return int(f) if f.is_integer() else round(f, 2)
    try:
        f = float(str(v).strip())
        return int(f) if f.is_integer() else round(f, 2)
    except Exception:
        return None


def _comment_pictures_from_content(content) -> list[dict]:
    """解析评论 content.pictures（静态图片与 GIF 共用）。"""
    if not isinstance(content, dict):
        return []
    raw = content.get("pictures")
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for p in raw:
        if not isinstance(p, dict):
            continue
        url = _fix_url(p.get("img_src") or p.get("url") or p.get("src") or "")
        if not url or url in seen:
            continue
        seen.add(url)
        path_l = urllib.parse.urlparse(url).path.lower()
        is_gif = path_l.endswith(".gif") or str(p.get("img_type") or "").lower() == "gif"
        w = _int_or_none(p.get("img_width") if p.get("img_width") is not None else p.get("width"))
        h = _int_or_none(p.get("img_height") if p.get("img_height") is not None else p.get("height"))
        size = _num_or_none(p.get("img_size") if p.get("img_size") is not None else p.get("size"))
        item = {
            "index": len(out) + 1,
            "url": url,
            "width": w if w is not None else NA,
            "height": h if h is not None else NA,
            "is_gif": bool(is_gif),
        }
        if size is not None:
            item["size"] = size
        out.append(item)
    return out


def _gif_frame_indices(total_frames: int, max_frames: int = 6) -> list[int]:
    """从 0..total-1 均匀选不超过 max_frames 帧（含首尾）。"""
    total = max(0, int(total_frames))
    cap = max(1, min(int(max_frames), 12))
    if total <= 0:
        return []
    if total <= cap:
        return list(range(total))
    if cap == 1:
        return [0]
    out: list[int] = []
    for i in range(cap):
        idx = int(round(i * (total - 1) / (cap - 1)))
        if not out or idx != out[-1]:
            out.append(idx)
    return out


def _gif_tile_layout(n_frames: int) -> tuple[int, int]:
    """GIF 拼图网格（1→1x1，2–4→2列，5+→3列）。"""
    n = max(1, int(n_frames))
    if n == 1:
        return 1, 1
    cols = 2 if n <= 4 else 3
    rows = (n + cols - 1) // cols
    return cols, rows


def _media_tool_path(name: str) -> str:
    """定位 ffmpeg/ffprobe（与 vlm_watch._tool 同规则：环境变量→PATH→常见 Windows 目录）。"""
    env = os.environ.get("VLM_WATCH_" + name.upper())
    if env and Path(env).exists():
        return env
    found = shutil.which(name)
    if found:
        return found
    for cand in (
        rf"C:\ffmpeg\bin\{name}.exe",
        rf"C:\Program Files\ffmpeg\bin\{name}.exe",
        rf"C:\Program Files (x86)\ffmpeg\bin\{name}.exe",
    ):
        if Path(cand).exists():
            return cand
    return name


FFMPEG_MISSING_HINT = (
    "未找到 ffmpeg/ffprobe。请先安装 FFmpeg 并确保 ffmpeg、ffprobe 在 PATH 中"
    "（Windows: winget install Gyan.FFmpeg；macOS: brew install ffmpeg；"
    "Ubuntu/Debian: sudo apt install ffmpeg），或设置 VLM_WATCH_FFMPEG / "
    "VLM_WATCH_FFPROBE 指向可执行文件。"
)


def _json_maybe(v):
    """JSON 字符串按需解析；解析失败原样返回。"""
    if not isinstance(v, str):
        return v
    t = v.strip()
    if not t or t[0] not in "{[":
        return v
    try:
        return json.loads(t)
    except Exception:
        return v


def _bili_ts_sec(v):
    """B站私信/会话时间戳兼容秒/毫秒/微秒。"""
    n = _int_or_none(v)
    if n is None or n <= 0:
        return None
    if n > 10 ** 14:
        n //= 1000000
    elif n > 10 ** 11:
        n //= 1000
    return n


def _fmt_ms_clock(ms) -> str:
    """毫秒 -> mm:ss.S（四舍五入到 0.1 秒；超过 1 小时为 h:mm:ss.S）。"""
    n = _int_or_none(ms)
    if n is None or n < 0:
        return NA
    total_tenths = (n + 50) // 100
    s_total, tenth = divmod(total_tenths, 10)
    h, rem = divmod(s_total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}.{tenth}" if h else f"{m:02d}:{s:02d}.{tenth}"


def _truncate_text(s, n: int = 120) -> str:
    t = str(s or "")
    return t if len(t) <= n else t[:n] + "…"


_URL_RE = re.compile(r'https?://[^\s"\'<>）)]+')


def _urls_in_text(s) -> list[str]:
    out: list[str] = []
    for m in _URL_RE.finditer(str(s or "")):
        u = m.group(0).rstrip(".,;:!?，。；：")
        if u and u not in out:
            out.append(u)
    return out


def _clean_sys_content(raw) -> tuple[str, list[str]]:
    """系统通知 content 可能是文本或 {"web": "..."}；抽取链接并清理 #{文本}{"url"} 标记。"""
    parsed = _json_maybe(raw)
    if isinstance(parsed, dict):
        text = parsed.get("web") or parsed.get("text") or parsed.get("content") or ""
        if isinstance(text, (dict, list)):
            text = json.dumps(text, ensure_ascii=False)
    else:
        text = parsed if isinstance(parsed, str) else str(parsed or "")
    links = _urls_in_text(text)
    cleaned = re.sub(r'#\{([^{}]*)\}\{[^{}]*\}', r"\1", text)
    cleaned = re.sub(r'#\{([^{}]*)\}', r"\1", cleaned)
    cleaned = _html_text(cleaned)
    return cleaned, links


def _url_query_map(urls) -> dict:
    q: dict = {}
    for u in urls:
        if not u:
            continue
        try:
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(str(u)).query)
        except Exception:
            continue
        for k, vals in qs.items():
            if k not in q and vals:
                q[k] = vals[0]
    return q


def _qint(q: dict, *names):
    for n in names:
        v = q.get(n)
        iv = _int_or_none(v)
        if iv is not None:
            return iv
        if isinstance(v, str) and re.fullmatch(r"\d+", v.strip()):
            try:
                return int(v.strip())
            except Exception:
                pass
    return None


def _classify_target(uri="", native_uri="", business="", typ="", subject_id=None) -> dict:
    """把消息条目中的目标 URI / native_uri 归一化为 视频/图文/专栏/音频/番剧/直播 等。"""
    raw_uri = _fix_url(uri or "")
    raw_native = str(native_uri or "").strip()
    both = " ".join([raw_uri, raw_native])
    q = _url_query_map([raw_uri, raw_native])
    page = _qint(q, "p")
    if page is None:
        pv = _qint(q, "page")
        if pv is not None and pv >= 0:
            page = pv + 1  # native_uri 的 page 从 0 开始
    cid = _qint(q, "cid")
    info = {
        "kind": "other", "kind_label": str(business or "其他"), "id": None,
        "url": raw_uri if raw_uri.startswith("http") else (raw_native or NA),
        "native_uri": raw_native, "raw_uri": raw_uri, "page": page, "cid": cid,
        "bvid": None, "aid": None, "query": q, "subject_id": subject_id,
    }
    m_bv = re.search(r"(BV[0-9A-Za-z]{10})", both)
    m_av = re.search(r"bilibili\.com/video/av(\d+)", both, re.I)
    m_nav = re.search(r"bilibili://video/(?:av)?(\d+)", raw_native, re.I)
    if m_bv or m_av or m_nav or re.search(r"bilibili\.com/video/|bilibili://video/", both):
        bvid = m_bv.group(1) if m_bv else None
        aid = int(m_av.group(1)) if m_av else (int(m_nav.group(1)) if m_nav else None)
        info.update({"kind": "video", "kind_label": "视频", "bvid": bvid, "aid": aid,
                     "id": bvid or (f"av{aid}" if aid else None),
                     "url": (f"https://www.bilibili.com/video/{bvid}" if bvid else
                             (f"https://www.bilibili.com/video/av{aid}" if aid else
                              (raw_uri if raw_uri.startswith("http") else raw_native))) if (bvid or aid) else (raw_uri or raw_native)})
        return info
    m_audio = re.search(r"(?:bilibili\.com/audio/(?:au)?|bilibili://(?:audio|music)/(?:au)?)(\d+)", both, re.I)
    if m_audio:
        n = m_audio.group(1)
        info.update({"kind": "audio", "kind_label": "音频", "id": f"au{n}",
                     "url": f"https://www.bilibili.com/audio/au{n}"})
        return info
    m_art = re.search(r"bilibili\.com/read/(?:cv|mobile\?id=|mobile/)(\d+)", both, re.I)
    if not m_art:
        m_art = re.search(r"bilibili://article/(\d+)", raw_native, re.I)
    if m_art:
        n = m_art.group(1)
        info.update({"kind": "article", "kind_label": "专栏/图文", "id": f"cv{n}",
                     "url": f"https://www.bilibili.com/read/cv{n}"})
        return info
    m_opus = re.search(r"(?:bilibili\.com/opus/|opus/detail/|/dynamic/|t\.bilibili\.com/)(\d+)", both, re.I)
    if m_opus:
        n = m_opus.group(1)
        info.update({"kind": "opus", "kind_label": "图文/动态", "id": n,
                     "url": f"https://www.bilibili.com/opus/{n}"})
        return info
    m_bg = re.search(r"/bangumi/play/((?:ep|ss)\d+)", both, re.I)
    if m_bg:
        sid = m_bg.group(1).lower()
        info.update({"kind": "bangumi", "kind_label": "番剧", "id": sid,
                     "url": f"https://www.bilibili.com/bangumi/play/{sid}"})
        return info
    m_live = re.search(r"(?:live\.bilibili\.com/|bilibili://live/)(\d+)", both, re.I)
    if m_live:
        n = m_live.group(1)
        info.update({"kind": "live", "kind_label": "直播", "id": n,
                     "url": f"https://live.bilibili.com/{n}"})
        return info
    return info


def _norm_actor(u, full: bool = False) -> dict:
    u = u if isinstance(u, dict) else {}
    uid = _int_or_none(u.get("mid") if u.get("mid") is not None else
                       (u.get("uid") if u.get("uid") is not None else u.get("id")))
    name = _html_text(u.get("nickname") or u.get("name") or u.get("uname") or "")
    d = {"uid": uid if uid is not None else NA, "name": name or NA}
    if full:
        face = _fix_url(u.get("face") or u.get("avatar") or "")
        if face:
            d["face"] = face
        if u.get("official") is not None:
            d["official"] = u.get("official")
        if u.get("vip") is not None:
            d["vip"] = u.get("vip")
    return d


def _target_public(cls: dict, *, title=None, subject_id=None, business=None,
                   business_id=None, full: bool = False) -> dict:
    t = {"kind": cls.get("kind") or "other", "kind_label": cls.get("kind_label") or "其他",
         "id": cls.get("id") if cls.get("id") is not None else NA,
         "url": cls.get("url") if cls.get("url") else NA}
    if title is not None:
        t["title"] = title or NA
    if cls.get("bvid"):
        t["bvid"] = cls["bvid"]
    if cls.get("aid") is not None:
        t["aid"] = cls["aid"]
    if cls.get("cid") is not None:
        t["cid"] = cls["cid"]
    if cls.get("page") is not None:
        t["page"] = cls["page"]
    sid = subject_id if subject_id is not None else cls.get("subject_id")
    if sid is not None:
        t["subject_id"] = sid
    if full:
        if business:
            t["business"] = business
        if business_id is not None:
            t["business_id"] = business_id
        if cls.get("native_uri"):
            t["native_uri"] = cls["native_uri"]
        if cls.get("raw_uri"):
            t["uri"] = cls["raw_uri"]
    return t


def _comment_anchor_url(cls: dict, rpid) -> str:
    base = cls.get("url") if isinstance(cls.get("url"), str) else ""
    if not base.startswith("http"):
        return ""
    if cls.get("kind") == "video" and cls.get("page") is not None and "p=" not in base:
        base += ("&" if "?" in base else "?") + f"p={cls['page']}"
    if rpid is None or str(rpid) == "":
        return base
    return f"{base}#reply{rpid}"


def _norm_feed_item(raw: dict, kind: str, full: bool = False) -> dict:
    """回复我的 / @我的 条目归一化：目标 + 评论锚点 + 片段。"""
    item = raw.get("item") if isinstance(raw.get("item"), dict) else {}
    is_at = kind == "at"
    time_key = _FEED_KEYS[kind]
    ts = raw.get(time_key)
    actor = _norm_actor(raw.get("user") or {}, full=full)
    uri = item.get("uri") or raw.get("uri") or ""
    native = item.get("native_uri") or raw.get("native_uri") or ""
    subject_id = item.get("subject_id") if item.get("subject_id") is not None else raw.get("subject_id")
    business = str(item.get("business") or raw.get("business") or "")
    business_id = _int_or_none(item.get("business_id") if item.get("business_id") is not None
                               else raw.get("business_id"))
    typ = str(item.get("type") or "")
    title = _html_text(item.get("title") or "")
    cls = _classify_target(uri, native, business, typ, subject_id=subject_id)
    source_id = _int_or_none(item.get("source_id"))
    target_id = _int_or_none(item.get("target_id"))
    root_id = _int_or_none(item.get("root_id"))
    source_content = _html_text(item.get("source_content") or "")
    target_content = _html_text(item.get("target_reply_content") or "")
    root_content = _html_text(item.get("root_reply_content") or "")
    snippet: dict = {}
    main_key = "mention" if is_at else "reply"
    if source_content:
        snippet[main_key] = source_content
    if target_content:
        snippet["my_comment"] = target_content
    if root_content:
        snippet["root_comment"] = root_content
    if not snippet:
        snippet[main_key] = NA
    loc: dict = {"type": "comment", "type_label": "评论"}
    rpid = source_id if source_id is not None else _qint(cls.get("query") or {}, "comment_secondary_id")
    if rpid is not None:
        loc["rpid"] = rpid
        loc["anchor"] = f"#reply{rpid}"
    if root_id:
        loc["root_id"] = root_id
    if target_id:
        loc["target_id"] = target_id
    if subject_id is not None:
        loc["subject_id"] = subject_id
    anchor_url = _comment_anchor_url(cls, rpid)
    if anchor_url:
        loc["url"] = anchor_url
    if full:
        if source_id is not None:
            loc["source_id"] = source_id
        if native:
            loc["native_uri"] = native
    target = _target_public(cls, title=title or NA, subject_id=subject_id,
                            business=business, business_id=business_id, full=full)
    out = {
        "id": _int_or_none(raw.get("id")) if _int_or_none(raw.get("id")) is not None else str(raw.get("id") or ""),
        "feed_type": kind, "time": _int_or_none(ts) if _int_or_none(ts) is not None else NA,
        "time_text": _ts_text(ts), "actor": actor, "title": title or NA,
        "target": target, "location": loc, "snippet": snippet,
    }
    at_list = raw.get("at_details") if isinstance(raw.get("at_details"), list) else raw.get("at_users")
    if isinstance(at_list, list) and at_list:
        out["at_users"] = [_norm_actor(x, full=full) for x in at_list if isinstance(x, dict)]
    if full:
        out["raw"] = raw
    return out


def _norm_like_item(raw: dict, full: bool = False, is_new: bool = False) -> dict:
    """收到的赞条目：评论赞（rpid + 锚点）/ 弹幕赞（dmid + 时间点 + 分P/cid）。"""
    item = raw.get("item") if isinstance(raw.get("item"), dict) else {}
    ts = raw.get("like_time")
    business = str(item.get("business") or raw.get("business") or "")
    typ = str(item.get("type") or raw.get("type") or "")
    title = _html_text(item.get("title") or "")
    uri = item.get("uri") or raw.get("uri") or ""
    native = item.get("native_uri") or raw.get("native_uri") or ""
    cls = _classify_target(uri, native, business, typ)
    q = cls.get("query") or {}
    item_id = item.get("item_id")
    is_danmu = ("弹幕" in business) or (typ.lower() == "danmu") or ("dm_progress" in q) or ("dmid" in q)
    loc: dict
    snippet: dict
    if is_danmu:
        dmid = str(item_id) if item_id not in (None, "") else str(q.get("dmid") or "")
        progress_ms = _qint(q, "dm_progress")
        cid = _qint(q, "cid") or cls.get("cid")
        page = cls.get("page")
        loc = {"type": "danmu", "type_label": "弹幕"}
        if dmid:
            loc["dmid"] = dmid
        if progress_ms is not None:
            loc["progress_ms"] = progress_ms
            loc["time_sec"] = round(progress_ms / 1000.0, 3)
            loc["time_text"] = _fmt_ms_clock(progress_ms)
        if cid is not None:
            loc["cid"] = cid
            cls["cid"] = cid
        if page is not None:
            loc["page"] = page
            cls["page"] = page
        anchor_url = cls.get("raw_uri") if str(cls.get("raw_uri") or "").startswith("http") else ""
        if not anchor_url and cls.get("kind") == "video" and progress_ms is not None:
            bid = cls.get("bvid") or (f"av{cls['aid']}" if cls.get("aid") else None)
            if bid:
                qq = {"dm_progress": progress_ms}
                if page is not None:
                    qq["p"] = page
                if dmid:
                    qq["dmid"] = dmid
                anchor_url = f"https://www.bilibili.com/video/{bid}?{urllib.parse.urlencode(qq)}"
        if anchor_url:
            loc["url"] = anchor_url
        if title:
            loc["text"] = title
            snippet = {"danmu": title}
        else:
            snippet = {"danmu": NA}
        liked_type = "danmu"
    else:
        rpid = _int_or_none(item_id)
        if rpid is None:
            rpid = _qint(q, "comment_secondary_id")
        root_id = _qint(q, "comment_root_id")
        loc = {"type": "comment", "type_label": "评论"}
        if rpid is not None:
            loc["rpid"] = rpid
            loc["anchor"] = f"#reply{rpid}"
        if root_id:
            loc["root_id"] = root_id
        anchor_url = _comment_anchor_url(cls, rpid)
        if anchor_url:
            loc["url"] = anchor_url
        snippet = {"liked_comment": title or NA}
        liked_type = "comment"
    target = _target_public(cls, title=None, business=business, full=full)
    users_raw = raw.get("users")
    users = [_norm_actor(u, full=full) for u in users_raw if isinstance(u, dict)] if isinstance(users_raw, list) else []
    out = {
        "id": _int_or_none(raw.get("id")) if _int_or_none(raw.get("id")) is not None else str(raw.get("id") or ""),
        "feed_type": "like", "liked_type": liked_type,
        "time": _int_or_none(ts) if _int_or_none(ts) is not None else NA,
        "time_text": _ts_text(ts), "like_count": _count_or_none(raw.get("counts")),
        "users": users, "is_new": bool(is_new),
        "target": target, "location": loc, "snippet": snippet,
    }
    if full:
        out["notice_state"] = _int_or_none(raw.get("notice_state"))
        out["raw"] = raw
    return out


def _norm_system_item(raw: dict, full: bool = False) -> dict:
    content, links = _clean_sys_content(raw.get("content"))
    ts = raw.get("time_at")
    title = _html_text(raw.get("title") or "")
    out = {
        "id": raw.get("id") if isinstance(raw.get("id"), (int, str)) and raw.get("id") not in (None, "") else NA,
        "title": title or NA, "content": content or NA,
        "time": _int_or_none(ts) if _int_or_none(ts) is not None else NA,
        "time_text": _ts_text(ts),
        "type": raw.get("type") if raw.get("type") is not None else NA,
    }
    card_link = _fix_url(raw.get("card_link") or "")
    if card_link.startswith("http") and card_link not in links:
        links.append(card_link)
    out["links"] = links
    if full:
        out["raw"] = raw
    return out


def _chat_content_info(msg_type, content) -> tuple[str, list[str]]:
    """私信/会话最后一条消息的预览文本与链接抽取。"""
    mt = _int_or_none(msg_type)
    parsed = _json_maybe(content)
    links: list[str] = []
    if isinstance(parsed, dict):
        for k in ("jump_uri", "jump_uri_2", "jump_uri_3", "url", "link"):
            v = parsed.get(k)
            if isinstance(v, str) and v.startswith("http") and v not in links:
                links.append(v)
        mods = parsed.get("modules")
        if isinstance(mods, list):
            for mod in mods:
                if isinstance(mod, dict):
                    for vv in mod.values():
                        if isinstance(vv, dict):
                            for k2 in ("jump_uri", "url", "link"):
                                v = vv.get(k2)
                                if isinstance(v, str) and v.startswith("http") and v not in links:
                                    links.append(v)
        bvid = parsed.get("bvid")
        if isinstance(bvid, str) and re.fullmatch(r"BV[0-9A-Za-z]{10}", bvid):
            u = f"https://www.bilibili.com/video/{bvid}"
            if u not in links:
                links.append(u)
        if mt == 2 or ("url" in parsed and "width" in parsed and "height" in parsed and not parsed.get("content")):
            text = "[图片]"
        elif mt == 10 or ("title" in parsed and ("text" in parsed or "modules" in parsed or "jump_text" in parsed)):
            title = _html_text(parsed.get("title") or "")
            body = _html_text(parsed.get("text") or parsed.get("content") or "")
            if title and body:
                text = f"[通知] {title}：{body}"
            elif title:
                text = f"[通知] {title}"
            elif body:
                text = f"[通知] {body}"
            else:
                text = "[通知]"
        elif isinstance(parsed.get("content"), str) and parsed.get("content").strip():
            inner = _json_maybe(parsed.get("content"))
            segs: list[str] = []
            if isinstance(inner, list):
                for seg in inner:
                    if isinstance(seg, dict):
                        t = seg.get("text") if isinstance(seg.get("text"), str) else seg.get("content")
                        if isinstance(t, str):
                            segs.append(t)
                    elif isinstance(seg, str):
                        segs.append(seg)
            elif isinstance(inner, dict) and isinstance(inner.get("text"), str):
                segs.append(inner["text"])
            text = _html_text("".join(segs)) if segs else _html_text(parsed.get("content"))
        elif isinstance(parsed.get("text"), str) and parsed.get("text").strip():
            text = _html_text(parsed.get("text"))
        elif isinstance(parsed.get("title"), str) and parsed.get("title").strip():
            title = _html_text(parsed.get("title"))
            desc = _html_text(parsed.get("desc") or parsed.get("summary") or "")
            text = f"{title}：{desc}" if desc else title
        elif mt in (11, 12, 13) or parsed.get("bvid") or parsed.get("jump_uri"):
            text = "[卡片消息]"
        else:
            brief = {k: parsed.get(k) for k in ("content", "text", "title", "desc", "summary")
                     if isinstance(parsed.get(k), str) and parsed.get(k)}
            text = "：".join(_html_text(v) for v in brief.values()) if brief else "[卡片消息]"
    elif isinstance(parsed, list):
        text = "[卡片消息]"
    elif isinstance(parsed, str):
        text = _html_text(parsed)
    else:
        text = NA
    return (text or NA), links


def _norm_chat_message(m: dict, my_uid, talker_id, talker_name, full: bool = False) -> dict:
    mt = _int_or_none(m.get("msg_type"))
    text, links = _chat_content_info(mt, m.get("content"))
    sender = _int_or_none(m.get("sender_uid"))
    if sender is not None and my_uid is not None and sender == my_uid:
        role, sname = "self", "我"
    elif sender is not None and talker_id is not None and sender == talker_id:
        role, sname = "talker", talker_name or NA
    else:
        role, sname = "other", NA
    ts = _bili_ts_sec(m.get("timestamp"))
    seq = _int_or_none(m.get("msg_seqno"))
    out = {
        "msg_seqno": seq if seq is not None else (str(m.get("msg_seqno") or "") or NA),
        "sender_uid": sender if sender is not None else NA,
        "sender_name": sname, "is_self": role == "self", "sender_role": role,
        "time": ts if ts is not None else NA, "time_text": _ts_text(ts),
        "msg_type": mt if mt is not None else NA,
        "type_label": _MSG_TYPE_LABELS.get(mt, f"消息({mt})" if mt is not None else NA),
        "text": text,
    }
    if links:
        out["links"] = links
    if full:
        out["raw"] = m
    return out


def _card_lookup(cards: dict, uid) -> dict:
    if not isinstance(cards, dict):
        return {}
    c = cards.get(str(uid))
    if c is None:
        c = cards.get(uid)
    if not isinstance(c, dict):
        return {}
    if not (c.get("name") or c.get("name_render")) and isinstance(c.get("card"), dict):
        c = c["card"]
    return c


def _norm_session(x: dict, cards: dict, full: bool = False) -> dict:
    """「我的消息」会话列表条目：用户会话用批量名片补昵称，系统/粉丝团用 account_info/group_name。"""
    talker_id = _int_or_none(x.get("talker_id"))
    if talker_id is None:
        talker_id = str(x.get("talker_id") or "")
    stype = _int_or_none(x.get("session_type"))
    stype = stype if stype is not None else 1
    sys_type = _int_or_none(x.get("system_msg_type")) or 0
    acc = x.get("account_info") if isinstance(x.get("account_info"), dict) else {}
    card = _card_lookup(cards, talker_id)
    name = ""
    face = ""
    if card:
        nr = card.get("name_render") if isinstance(card.get("name_render"), str) else ""
        name = str(card.get("name") or nr or "")
        face = _fix_url(card.get("face") or "")
    if not name and acc.get("name"):
        name = str(acc.get("name"))
    if not face and acc.get("pic_url"):
        face = _fix_url(acc.get("pic_url"))
    if not name and x.get("group_name"):
        name = str(x.get("group_name"))
    if not face and x.get("group_cover"):
        face = _fix_url(x.get("group_cover"))
    last = x.get("last_msg") if isinstance(x.get("last_msg"), dict) else {}
    lmt = _int_or_none(last.get("msg_type"))
    ltext, _ = _chat_content_info(lmt, last.get("content"))
    lts = _bili_ts_sec(last.get("timestamp"))
    sts_raw = x.get("session_ts")
    sts = _int_or_none(sts_raw)
    session_ts = sts if sts is not None else (str(sts_raw) if sts_raw not in (None, "") else NA)
    out = {
        "talker_id": talker_id,
        "name": _html_text(name) or NA,
        "session_type": stype,
        "session_type_label": _CHAT_SESSION_TYPE_LABELS.get(stype, f"会话类型{stype}"),
        "is_system": bool(sys_type),
        "system_msg_type": sys_type,
        "unread_count": _int_or_none(x.get("unread_count")) or 0,
        "biz_msg_unread_count": _int_or_none(x.get("biz_msg_unread_count")) or 0,
        "last_msg_preview": _truncate_text(ltext, 120) if ltext and ltext != NA else NA,
        "last_msg_type": lmt if lmt is not None else NA,
        "last_msg_type_label": _MSG_TYPE_LABELS.get(lmt, f"消息({lmt})" if lmt is not None else NA),
        "last_msg_time": _bili_ts_sec(last.get("timestamp")) or NA,
        "last_msg_time_text": _ts_text(_bili_ts_sec(last.get("timestamp"))),
        "session_ts": session_ts,
        "session_time_text": _ts_text(_bili_ts_sec(sts_raw)),
    }
    if full:
        if face:
            out["face"] = face
        for k in ("group_name", "group_type", "group_cover", "is_follow", "is_dnd", "is_guardian",
                  "is_intercept", "is_trust", "can_fold", "ack_seqno", "max_seqno", "ack_ts",
                  "at_seqno", "setting", "live_status", "user_label", "status"):
            if k in x:
                out[k] = x.get(k)
        top_ts = _int_or_none(x.get("top_ts"))
        out["is_pinned"] = bool(top_ts and top_ts > 0)
        if last:
            out["last_msg"] = last
        out["raw"] = x
    return out


def _parse_feed_cursor(cursor, time_key: str) -> dict:
    if cursor is None or str(cursor).strip() == "":
        return {}
    s = str(cursor).strip()
    if ":" in s:
        a, b = s.split(":", 1)
    elif "," in s:
        a, b = s.split(",", 1)
    else:
        raise ReadOnlyError("invalid_parameter", "--cursor 格式应为 id:时间戳（从上一次 next_cursor 原样传入）")
    a, b = a.strip(), b.strip()
    if not re.fullmatch(r"\d+", a) or not re.fullmatch(r"\d+", b):
        raise ReadOnlyError("invalid_parameter", "--cursor 格式应为 id:时间戳（纯数字，从上一次 next_cursor 原样传入）")
    return {"id": int(a), time_key: int(b)}


def _digits_cursor(cursor, label: str = "--cursor") -> str | None:
    if cursor is None or str(cursor).strip() == "":
        return None
    s = str(cursor).strip()
    if not re.fullmatch(r"\d+", s):
        raise ReadOnlyError("invalid_parameter", f"{label} 需为纯数字（从上一次 next_cursor 原样传入）")
    return s


def sanitize_cookie(cookie: str | None) -> str:
    """只读请求不携带 CSRF token bili_jct。"""
    parts = []
    for p in str(cookie or "").split(";"):
        p = p.strip()
        if "=" not in p:
            continue
        name = p.split("=", 1)[0].strip()
        if name.lower() == "bili_jct":
            continue
        parts.append(p)
    return "; ".join(parts)


def _validate_readonly_url(url: str) -> None:
    """只允许白名单内的 HTTPS GET 只读端点；不提供任何写接口入口。"""
    try:
        u = urllib.parse.urlsplit(url)
    except Exception as e:
        raise ReadOnlyViolation(f"无效 URL: {url}") from e
    if u.scheme != "https":
        raise ReadOnlyViolation("只允许 https 只读请求")
    if url in ALLOWED_FULL_URLS:
        return
    if u.netloc == "api.bilibili.com" and u.path in ALLOWED_ENDPOINTS:
        return
    if u.netloc == "api.vc.bilibili.com" and u.path in ALLOWED_VC_ENDPOINTS:
        return
    if u.netloc == "message.bilibili.com" and u.path in ALLOWED_MESSAGE_ENDPOINTS:
        return
    raise ReadOnlyViolation(f"端点不在只读白名单内: {u.netloc}{u.path}")


def _map_code(code, message: str = "") -> ReadOnlyError:
    c = _int_or_none(code)
    msg = str(message or "")
    if c in (-101, -111):
        return ReadOnlyError("not_logged_in", "未登录或登录态失效", c)
    if c in (-412, -352):
        return ReadOnlyError("risk_control", msg or "B站风控拦截", c)
    if c in (-509, -799):
        return ReadOnlyError("rate_limited", msg or "请求过于频繁", c)
    if c == -403:
        return ReadOnlyError("permission_denied", msg or "访问权限不足（可能需要登录或为私密内容）", c)
    if c == 53013:
        return ReadOnlyError("privacy_restricted", msg or "用户隐私设置未公开", c)
    if c == 22115:
        return ReadOnlyError("privacy_restricted", f"{msg}（关注列表不可见）" if msg else "用户已设置隐私，关注列表不可见", c)
    if c == 22118:
        return ReadOnlyError("privacy_restricted", msg or "由于该用户隐私设置，粉丝列表不可见", c)
    if c in (-404, 62002):
        return ReadOnlyError("not_found", msg or "内容不存在或已不可见", c)
    if c == 12002:
        return ReadOnlyError("comments_closed", msg or "评论区已关闭或不可见", c)
    if c == -400:
        return ReadOnlyError("bad_request", msg or "请求参数错误", c)
    return ReadOnlyError("api_error", f"B站接口错误 code={code} {msg}".strip(), c)


def _empty_result(reason: str, message: str | None = None, **extra) -> dict:
    d = {"status": "empty", "value": NA, "message": message or NA, "reason": reason,
         "count": 0, "items": []}
    d.update(extra)
    return d


def _error_result(reason: str, message: str, **extra) -> dict:
    d = {"status": "error", "value": NA, "message": message or NA, "reason": reason,
         "count": 0, "items": []}
    d.update(extra)
    return d


def _missing(field: str, reason: str, label: str = "") -> dict:
    d = {"field": field, "reason": reason}
    if label:
        d["label"] = label
    return d


class BiliRO:
    def __init__(self, cookie: str | None = None, version: str = "2.16.0", timeout: int = 20,
                 record_file=None):
        self.cookie = sanitize_cookie(cookie)
        self.has_cookie = bool(self.cookie)
        self.version = version
        self.timeout = timeout
        self._record_file = record_file
        self._wbi_mixin_key: str | None = None
        self._wbi_mixin_fetched_at = 0.0
        self._nav_raw_cache: dict | None = None
        self._nav_raw_at = 0.0

    # ------------------------------------------------------------------ #
    # HTTP / WBI（仅 GET + 白名单）
    # ------------------------------------------------------------------ #
    def _request_json(self, url: str, params: dict | None = None, *, wbi: bool = False) -> dict:
        _validate_readonly_url(url)
        if wbi:
            params = self._wbi_sign(params or {})
        q = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None})
        full = url + ("?" + q if q else "")
        host = urllib.parse.urlsplit(url).netloc
        if host in ("api.vc.bilibili.com", "message.bilibili.com"):
            hdrs = {
                "User-Agent": _UA,
                "Referer": "https://message.bilibili.com/",
                "Origin": "https://message.bilibili.com",
                "Accept": "application/json, text/plain, */*",
            }
        else:
            hdrs = {
                "User-Agent": _UA,
                "Referer": "https://www.bilibili.com/",
                "Origin": "https://www.bilibili.com",
                "Accept": "application/json, text/plain, */*",
            }
        if self.cookie:
            hdrs["Cookie"] = self.cookie
        req = urllib.request.Request(full, headers=hdrs, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            body = b""
            try:
                body = e.read()
            except Exception:
                pass
            parsed = None
            try:
                parsed = json.loads(body.decode("utf-8", "replace"))
            except Exception:
                pass
            if isinstance(parsed, dict) and parsed.get("code") not in (None, 0):
                raise _map_code(parsed.get("code"), parsed.get("message") or parsed.get("msg") or "") from e
            reason = "risk_control" if e.code in (412, 403) else "rate_limited" if e.code == 429 else "http_error"
            raise ReadOnlyError(reason, f"HTTP {e.code}（只读 GET 请求失败）", e.code) from e
        except Exception as e:
            raise ReadOnlyError("network_error", f"网络请求失败: {type(e).__name__}") from e
        try:
            j = json.loads(raw.decode("utf-8", "replace"))
        except Exception as e:
            raise ReadOnlyError("invalid_response", "接口返回非 JSON") from e
        if not isinstance(j, dict):
            raise ReadOnlyError("invalid_response", "接口返回格式异常")
        return j

    def _get(self, path: str, params: dict | None = None, *, wbi: bool = False):
        url = path if path.startswith("https://") else API_HOST + path
        _validate_readonly_url(url)
        last_err: ReadOnlyError | None = None
        for attempt in range(2):
            try:
                j = self._request_json(url, params or {}, wbi=wbi)
            except ReadOnlyError as e:
                last_err = e
                if attempt == 0 and e.reason in ("rate_limited", "risk_control"):
                    time.sleep(1.0)
                    continue
                raise
            code = j.get("code")
            if code == 0:
                d = j.get("data")
                return {} if d is None else d
            err = _map_code(code, j.get("message") or j.get("msg") or "")
            last_err = err
            if attempt == 0 and err.reason in ("rate_limited", "risk_control"):
                time.sleep(1.0)
                continue
            raise err
        raise last_err or ReadOnlyError("api_error", "请求失败")

    def _get_nav_raw(self, force: bool = False) -> dict:
        now = time.time()
        if not force and self._nav_raw_cache is not None and now - self._nav_raw_at < 30:
            return self._nav_raw_cache
        j = self._request_json(API_HOST + "/x/web-interface/nav", {})
        self._nav_raw_cache = j
        self._nav_raw_at = now
        return j

    def _nav_data(self) -> dict:
        j = self._get_nav_raw()
        d = j.get("data")
        return d if isinstance(d, dict) else {}

    def _wbi_mixin(self) -> str:
        now = time.time()
        if self._wbi_mixin_key and now - self._wbi_mixin_fetched_at < 3600:
            return self._wbi_mixin_key
        d = self._nav_data()
        wbi = d.get("wbi_img") or {}
        key_of = lambda u: str(u or "").rsplit("/", 1)[-1].split(".")[0]
        raw = key_of(wbi.get("img_url")) + key_of(wbi.get("sub_url"))
        if len(raw) < 64:
            raise ReadOnlyError("wbi_unavailable", "无法获取 WBI 签名密钥")
        mixin = "".join(raw[i] for i in _WBI_TAB if i < len(raw))[:32]
        self._wbi_mixin_key = mixin
        self._wbi_mixin_fetched_at = now
        return mixin

    def _wbi_sign(self, params: dict) -> dict:
        pr = dict(params)
        pr["wts"] = str(int(time.time()))
        q = urllib.parse.urlencode(sorted((str(k), str(v)) for k, v in pr.items() if v is not None))
        q = "".join(c for c in q if c not in "!'()*")
        pr["w_rid"] = hashlib.md5((q + self._wbi_mixin()).encode("utf-8")).hexdigest()
        return pr

    # ------------------------------------------------------------------ #
    # 公共解析
    # ------------------------------------------------------------------ #
    def _resolve_uid(self, uid_arg) -> tuple[int, bool, dict]:
        nav = self._nav_data()
        is_login = bool(nav.get("isLogin"))
        my_mid = _int_or_none(nav.get("mid"))
        if uid_arg is None or str(uid_arg).strip().lower() in ("", "me", "self", "我"):
            if not is_login or not my_mid:
                raise ReadOnlyError("not_logged_in", "未登录，无法定位「插件登录账号」；请提供 --uid 或先完成扫码/Cookie 登录")
            return int(my_mid), True, nav
        uid = _digits_uid(uid_arg)
        return uid, bool(is_login and my_mid == uid), nav

    def _fetch_card(self, uid: int) -> dict:
        d = self._get("/x/web-interface/card", {"mid": uid})
        return d if isinstance(d, dict) else {}

    def _fetch_space(self, uid: int) -> dict:
        d = self._get("/x/space/wbi/acc/info", {"mid": uid}, wbi=True)
        return d if isinstance(d, dict) else {}

    @staticmethod
    def _parse_vip(vip_obj, fallback_status=None, fallback_type=None, fallback_label="") -> dict | str:
        if not isinstance(vip_obj, dict) and fallback_status is None and fallback_type is None:
            return NA
        v = vip_obj if isinstance(vip_obj, dict) else {}
        label = v.get("label")
        if isinstance(label, dict):
            label_text = str(label.get("text") or "")
        else:
            label_text = str(label or "")
        label_text = label_text or str(fallback_label or "")
        status = _int_or_none(v.get("status"))
        if status is None:
            status = _int_or_none(v.get("vipStatus"))
        if status is None:
            status = _int_or_none(fallback_status)
        vtype = _int_or_none(v.get("type"))
        if vtype is None:
            vtype = _int_or_none(v.get("vipType"))
        if vtype is None:
            vtype = _int_or_none(fallback_type)
        is_vip = bool((status in (1,)) or (vtype is not None and vtype > 0))
        if not label_text:
            label_text = "大会员" if is_vip else "未开通大会员"
        due = _int_or_none(v.get("due_date"))
        return {
            "is_vip": is_vip,
            "label": label_text,
            "status": status,
            "type": vtype,
            "due_date": due,
            "due_date_text": _ts_text(due) if due else NA,
        }

    @staticmethod
    def _parse_exp(level_info) -> dict | str:
        if not isinstance(level_info, dict):
            return NA
        cur = _int_or_none(level_info.get("current_exp"))
        nxt = _int_or_none(level_info.get("next_exp"))
        lv = _int_or_none(level_info.get("current_level"))
        cmin = _int_or_none(level_info.get("current_min"))
        if cur is None and nxt is None and lv is None:
            return NA
        pct = None
        remaining = None
        if cur is not None and nxt is not None and nxt > 0:
            remaining = max(0, nxt - cur)
            base = cmin if (cmin is not None and nxt > cmin) else 0
            if nxt > base:
                pct = round(max(0.0, min(100.0, (cur - base) / (nxt - base) * 100.0)), 1)
        text = f"Lv{lv if lv is not None else '?'}"
        if cur is not None and nxt is not None:
            text += f" {cur}/{nxt}"
        if pct is not None:
            text += f"（{pct}%）"
        return {
            "current_level": lv,
            "current_exp": cur,
            "current_min": cmin,
            "next_exp": nxt,
            "remaining": remaining,
            "progress_percent": pct,
            "text": text,
        }

    def _fetch_image_bytes(self, url: str, *, max_bytes: int = 20 * 1024 * 1024,
                           label: str = "图片") -> tuple[bytes, str, str]:
        """通用图片下载（封面/图文图片），返回 (bytes, ext, final_url)。"""
        u = _fix_url(url)
        if not u:
            raise ReadOnlyError("not_found", f"没有{label} URL")
        req = urllib.request.Request(u, headers={"User-Agent": _UA, "Referer": "https://www.bilibili.com/"}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = r.read(max_bytes + 1)
                ctype = (r.headers.get("Content-Type") or "").lower()
                final_url = r.geturl() or u
        except Exception as e:
            raise ReadOnlyError("download_failed", f"{label}下载失败: {type(e).__name__}") from e
        if len(data) > max_bytes:
            raise ReadOnlyError("download_failed", f"{label}超过 {max_bytes // (1024 * 1024)}MB 限制")
        if not data:
            raise ReadOnlyError("download_failed", f"{label}内容为空")
        ext = ".jpg"
        if "png" in ctype:
            ext = ".png"
        elif "webp" in ctype:
            ext = ".webp"
        elif "gif" in ctype:
            ext = ".gif"
        else:
            m = re.search(r"\.(png|jpg|jpeg|webp|gif)(?:@[^/?]+)?(?:$|\?)", final_url.lower())
            if m:
                ext = "." + m.group(1)
                if ext == ".jpeg":
                    ext = ".jpg"
        return data, ext, final_url

    @staticmethod
    def _write_bytes_atomic(dest: Path, data: bytes) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp.write_bytes(data)
            last_err: Exception | None = None
            for _attempt in range(6):
                try:
                    os.replace(tmp, dest)
                    last_err = None
                    break
                except PermissionError as e:
                    last_err = e
                    time.sleep(0.02 * (_attempt + 1))
            if last_err is not None:
                raise last_err
        except OSError as e:
            raise ReadOnlyError("download_failed", f"图片写入失败: {type(e).__name__}") from e
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def download_image_to_dir(self, url: str, dest_dir: Path, stem: str, *, is_cache: bool,
                              label: str = "图片", max_bytes: int = 20 * 1024 * 1024) -> str:
        data, ext, _final = self._fetch_image_bytes(url, max_bytes=max_bytes, label=label)
        dest = (Path(dest_dir) / f"{stem}{ext}").resolve()
        self._write_bytes_atomic(dest, data)
        if self._record_file is not None:
            try:
                self._record_file(str(dest), is_cache)
            except Exception:
                pass
        return str(dest)

    def download_image_file(self, url: str, dest: Path, *, is_cache: bool,
                            label: str = "图片", max_bytes: int = 20 * 1024 * 1024) -> str:
        data, ext, _final = self._fetch_image_bytes(url, max_bytes=max_bytes, label=label)
        p = Path(dest).expanduser()
        if not p.suffix:
            p = p.with_suffix(ext)
        p = p.resolve()
        self._write_bytes_atomic(p, data)
        if self._record_file is not None:
            try:
                self._record_file(str(p), is_cache)
            except Exception:
                pass
        return str(p)

    def download_avatar(self, url: str, uid: int, out_dir: str | None = None) -> str:
        u = _fix_url(url)
        if not u:
            raise ReadOnlyError("not_found", "没有头像 URL")
        req = urllib.request.Request(u, headers={"User-Agent": _UA, "Referer": "https://www.bilibili.com/"}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read(5 * 1024 * 1024 + 1)
                ctype = (r.headers.get("Content-Type") or "").lower()
                final_url = r.geturl() or u
        except Exception as e:
            raise ReadOnlyError("download_failed", f"头像下载失败: {type(e).__name__}") from e
        if len(data) > 5 * 1024 * 1024:
            raise ReadOnlyError("download_failed", "头像超过 5MB 限制")
        if not data:
            raise ReadOnlyError("download_failed", "头像内容为空")
        ext = ".jpg"
        if "png" in ctype:
            ext = ".png"
        elif "webp" in ctype:
            ext = ".webp"
        elif "gif" in ctype:
            ext = ".gif"
        else:
            m = re.search(r"\.(png|jpg|jpeg|webp|gif)(?:$|\?)", final_url.lower())
            if m:
                ext = "." + m.group(1)
                if ext == ".jpeg":
                    ext = ".jpg"
        if out_dir:
            p = Path(str(out_dir)).expanduser()
            if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                dest = p.resolve()
            else:
                dest = (p / f"{uid}_{hashlib.md5(u.encode('utf-8')).hexdigest()[:8]}{ext}").resolve()
        else:
            dest = (_media_cache_dir("avatars") /
                    f"{uid}_{hashlib.md5(u.encode('utf-8')).hexdigest()[:8]}{ext}").resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp.write_bytes(data)
            last_err: Exception | None = None
            for _attempt in range(6):
                try:
                    os.replace(tmp, dest)
                    last_err = None
                    break
                except PermissionError as e:  # 并发同头像写同一目标时的短暂占用，退避重试
                    last_err = e
                    time.sleep(0.02 * (_attempt + 1))
            if last_err is not None:
                raise last_err
        except OSError as e:
            raise ReadOnlyError("download_failed", f"头像写入失败: {type(e).__name__}") from e
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        if out_dir is None:
            # 同 UID 头像换 URL 后，旧缓存文件立即清掉，避免只增不减
            try:
                dest_key = str(dest.resolve())
                for old in dest.parent.glob(f"{int(uid)}_*"):
                    try:
                        if old.is_file() and str(old.resolve()) != dest_key:
                            old.unlink()
                    except OSError:
                        pass
            except OSError:
                pass
        if self._record_file is not None:
            try:
                self._record_file(str(dest), out_dir is None)
            except Exception:
                pass
        return str(dest)

    # ------------------------------------------------------------------ #
    # 1) profile
    # ------------------------------------------------------------------ #
    def profile(self, uid_arg=None, out_dir=None, variant: str = "auto") -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "nav", "space", "card"):
            raise ReadOnlyError("invalid_parameter", "profile --variant 支持 auto|nav|space|card")
        missing: list[dict] = []
        warnings: list[str] = []
        sources: dict[str, str] = {}
        try:
            uid, is_me, nav = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            fields = {k: NA for k in ("uid", "name", "avatar_path", "avatar_url", "sign", "sex",
                                      "vip", "level", "exp", "coins")}
            fields["avatar"] = NA
            fields["sources"] = {}
            fields["is_self"] = False
            return self._envelope("bili-ro profile", False, fields, variant_requested=variant,
                                  variants_used={}, error=e.as_dict(),
                                  missing=[_missing(k, e.reason) for k in ("uid", "name", "avatar", "sign", "sex",
                                                                           "vip", "level", "exp", "coins")])
        used: list[str] = []
        space: dict = {}
        card_data: dict = {}
        coin_money = None
        coin_source = None
        nav_ok = bool(is_me and nav.get("isLogin") and _int_or_none(nav.get("mid")) == uid)

        if variant in ("auto", "nav") and nav_ok:
            used.append("nav")
        if variant in ("auto", "space"):
            try:
                space = self._fetch_space(uid)
                if space:
                    used.append("space")
            except ReadOnlyError as e:
                warnings.append(f"space 接口不可用: {e.reason}")
        if variant in ("auto", "card"):
            try:
                card_data = self._fetch_card(uid)
                if card_data:
                    used.append("card")
            except ReadOnlyError as e:
                warnings.append(f"card 接口不可用: {e.reason}")
        if variant in ("auto", "nav") and is_me:
            # 最终硬币余额：nav.money 优先，其次 getCoin 接口，再次 space.coins
            nm = _num_or_none(nav.get("money"))
            if nm is not None:
                coin_money = nm
                coin_source = "nav"
                used.append("coin:nav")
            else:
                try:
                    cj = self._get("https://account.bilibili.com/site/getCoin", {})
                    cm = _num_or_none((cj or {}).get("money")) if isinstance(cj, dict) else None
                    if cm is not None:
                        coin_money = cm
                        coin_source = "getCoin"
                        used.append("coin:getCoin")
                except ReadOnlyError as e:
                    warnings.append(f"coin 接口不可用: {e.reason}")
        card = card_data.get("card") if isinstance(card_data.get("card"), dict) else {}

        def pick(label: str, candidates):
            for src, val in candidates:
                if val is not None and val != "":
                    sources[label] = src
                    return val
            return None

        uid_val = pick("uid", [("nav", nav.get("mid") if nav_ok else None),
                               ("space", space.get("mid")), ("card", card.get("mid"))])
        if uid_val is None:
            uid_val = uid
            sources["uid"] = "input"
        name = pick("name", [("nav", nav.get("uname") if nav_ok else None),
                             ("space", space.get("name")), ("card", card.get("name"))])
        face = pick("avatar_url", [("nav", nav.get("face") if nav_ok else None),
                                   ("space", space.get("face")), ("card", card.get("face"))])
        sign = pick("sign", [("space", space.get("sign")), ("card", card.get("sign"))])
        sex = pick("sex", [("space", space.get("sex")), ("card", card.get("sex"))])

        # VIP：按当前可用来源依次解析
        vip_val = NA
        vip_candidates = []
        if space.get("vip") is not None:
            vip_candidates.append(("space", space.get("vip"), None, None, ""))
        if nav_ok and (nav.get("vip") is not None or nav.get("vipStatus") is not None or nav.get("vipType") is not None):
            vip_candidates.append(("nav", nav.get("vip"), nav.get("vipStatus"), nav.get("vipType"),
                                   nav.get("vip_label") or ""))
        if card.get("vip") is not None:
            vip_candidates.append(("card", card.get("vip"), None, None, ""))
        for src, vo, fs, ft, fl in vip_candidates:
            parsed = self._parse_vip(vo, fs, ft, fl)
            if parsed != NA:
                vip_val = parsed
                sources["vip"] = src
                break

        level_val = None
        exp_val = NA
        if nav_ok:
            li = nav.get("level_info") if isinstance(nav.get("level_info"), dict) else {}
            if _int_or_none(li.get("current_level")) is not None:
                level_val = _int_or_none(li.get("current_level"))
                sources["level"] = "nav"
            exp_val = self._parse_exp(li)
            if exp_val != NA:
                sources["exp"] = "nav"
        if level_val is None and space.get("level") is not None:
            level_val = _int_or_none(space.get("level"))
            sources["level"] = "space"
        cli = card.get("level_info") if isinstance(card.get("level_info"), dict) else {}
        if level_val is None and _int_or_none(cli.get("current_level")) is not None:
            level_val = _int_or_none(cli.get("current_level"))
            sources["level"] = "card"
        if exp_val == NA and cli:
            exp_val = self._parse_exp(cli)
            if exp_val != NA:
                sources["exp"] = "card"

        coins_val = NA
        if is_me:
            if coin_money is not None:
                coins_val = coin_money
                sources["coins"] = coin_source or "coin"
            elif space.get("coins") is not None and variant in ("auto", "space"):
                sc = _num_or_none(space.get("coins"))
                if sc is not None:
                    coins_val = sc
                    sources["coins"] = "space"

        # 额外账号统计（card 最全）
        # following 是关注数，取 card.attention；card_data.following 是布尔值（“我是否关注对方”），不可当数量
        fans = pick("fans", [("card", card_data.get("follower")), ("card.card", card.get("fans"))])
        att_card = card.get("attention")
        att_top = card_data.get("attention")
        following = pick("following", [
            ("card.card.attention", att_card if not isinstance(att_card, bool) else None),
            ("card.attention", att_top if not isinstance(att_top, bool) else None),
        ])
        archive_count = pick("archive_count", [("card", card_data.get("archive_count")),
                                               ("card.card", card.get("archive"))])
        article_count = pick("article_count", [("card", card_data.get("article_count")),
                                               ("card.card", card.get("article"))])
        like_num = pick("like_num", [("card", card_data.get("like_num"))])

        avatar_url_val = _fix_url(face) if face else NA
        avatar_path = NA
        if avatar_url_val != NA:
            try:
                avatar_path = self.download_avatar(avatar_url_val, int(uid_val), out_dir)
            except ReadOnlyError as e:
                warnings.append(f"头像下载失败: {e.reason}: {e.message}")
                missing.append(_missing("avatar", e.reason, "头像图片"))
        else:
            missing.append(_missing("avatar", "not_found", "头像图片"))

        data = {
            "uid": uid_val if uid_val is not None else NA,
            "name": name if name else NA,
            "avatar": avatar_path,
            "avatar_path": avatar_path,
            "avatar_url": avatar_url_val,
            "sign": sign if sign else NA,
            "sex": sex if sex else NA,
            "vip": vip_val,
            "level": level_val if level_val is not None else NA,
            "exp": exp_val,
            "coins": coins_val,
            "is_self": bool(is_me),
            "fans": fans if fans is not None else NA,
            "following": following if following is not None else NA,
            "archive_count": archive_count if archive_count is not None else NA,
            "article_count": article_count if article_count is not None else NA,
            "like_num": like_num if like_num is not None else NA,
            "sources": sources,
        }
        if data["coins"] == NA:
            missing.append(_missing("coins", "not_public" if not is_me else "not_available", "硬币数量"))
        for field, label in (("uid", "UID"), ("name", "名称"), ("sign", "空间签名"), ("sex", "性别"),
                             ("vip", "大会员状态"), ("level", "当前等级"), ("exp", "经验条")):
            if data.get(field) == NA:
                missing.append(_missing(field, "not_public" if not is_me else "not_available", label))
        if avatar_path == NA and not any(m.get("field") == "avatar" for m in missing):
            missing.append(_missing("avatar", "not_available", "头像图片"))
        ok = bool(used) and any(data.get(k) != NA for k in ("name", "uid"))
        err = None if ok else {"code": "unavailable", "message": "所有资料接口均未返回可用数据"}
        return self._envelope("bili-ro profile", ok, data, variant_requested=variant,
                              variants_used={"profile": used}, missing=missing,
                              warnings=warnings, error=err)

    # ------------------------------------------------------------------ #
    # 2) posts（视频 / 图文 / 音频 / 动态，支持日期范围与变体）
    # ------------------------------------------------------------------ #
    def _fetch_user_videos(self, uid: int, from_ts, to_ts, limit: int, max_pages: int,
                           variant: str) -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "wbi", "legacy"):
            raise ReadOnlyError("invalid_parameter", "posts --video-variant 支持 auto|wbi|legacy")
        order = ["wbi", "legacy"] if variant == "auto" else [variant]
        last_err: ReadOnlyError | None = None
        for v in order:
            items: list[dict] = []
            pages_fetched = 0
            truncated = False
            total_hint = None
            variant_used = v
            try:
                for pn in range(1, max_pages + 1):
                    params = {"mid": uid, "pn": pn, "ps": 30, "order": "pubdate"}
                    if v == "wbi":
                        d = self._get("/x/space/wbi/arc/search", params, wbi=True)
                    else:
                        d = self._get("/x/space/arc/search", params)
                    pages_fetched += 1
                    lst = ((d.get("list") or {}).get("vlist") or []) if isinstance(d, dict) else []
                    page = (d.get("page") or {}) if isinstance(d, dict) else {}
                    total_hint = _int_or_none(page.get("count")) if total_hint is None else total_hint
                    if not lst:
                        break
                    older = False
                    for it in lst:
                        ts = _int_or_none(it.get("created") or it.get("pubdate"))
                        if from_ts is not None and ts is not None and ts < from_ts:
                            older = True
                            continue
                        if to_ts is not None and ts is not None and ts > to_ts:
                            continue
                        items.append(self._norm_video_submission(it))
                        if len(items) >= limit:
                            truncated = True
                            break
                    if len(items) >= limit:
                        break
                    if older:
                        break
                    if len(lst) < 30:
                        break
                    if total_hint is not None and pn * 30 >= total_hint:
                        break
                else:
                    truncated = True
                status = "ok" if items else "empty"
                sec = {
                    "status": status,
                    "count": len(items),
                    "items": items,
                    "variant_requested": variant,
                    "variant_used": variant_used,
                    "pages_fetched": pages_fetched,
                    "total_count_hint": total_hint if total_hint is not None else NA,
                    "truncated": bool(truncated),
                }
                if not items:
                    sec.update({"value": NA, "message": NA, "reason": "empty"})
                return sec
            except ReadOnlyError as e:
                last_err = e
                if v == order[-1]:
                    break
        e = last_err or ReadOnlyError("api_error", "视频投稿获取失败")
        return _error_result(e.reason, NA, variant_requested=variant, variant_used=None,
                             pages_fetched=0, total_count_hint=NA, truncated=False,
                             error_message=e.message)

    @staticmethod
    def _norm_video_submission(it: dict) -> dict:
        ts = _int_or_none(it.get("created") or it.get("pubdate"))
        bvid = it.get("bvid") or it.get("bv_id") or ""
        return {
            "type": "video",
            "bvid": bvid or NA,
            "aid": it.get("aid") or NA,
            "title": _html_text(it.get("title")),
            "cover": _fix_url(it.get("pic")) or NA,
            "url": f"https://www.bilibili.com/video/{bvid}" if bvid else NA,
            "pub_ts": ts if ts is not None else None,
            "pubdate": _ts_text(ts),
            "date": _ts_date(ts),
            "duration": it.get("length") if it.get("length") is not None else NA,
            "play": _int_or_none(it.get("play")) if _int_or_none(it.get("play")) is not None else NA,
            "danmaku": _int_or_none(it.get("video_review")) if _int_or_none(it.get("video_review")) is not None else NA,
            "comment": _int_or_none(it.get("comment")) if _int_or_none(it.get("comment")) is not None else NA,
            "description": it.get("description") or "",
        }

    def _fetch_dynamic_raw(self, uid: int, variant: str, max_pages: int,
                           limit: int, from_ts, to_ts) -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "web", "desktop"):
            raise ReadOnlyError("invalid_parameter", "posts --dynamic-variant 支持 auto|web|desktop")
        order = ["web", "desktop"] if variant == "auto" else [variant]
        path_map = {"web": "/x/polymer/web-dynamic/v1/feed/space",
                    "desktop": "/x/polymer/web-dynamic/desktop/v1/feed/space"}
        last_err: ReadOnlyError | None = None
        for v in order:
            raw_items: list[dict] = []
            offset = ""
            pages = 0
            truncated = False
            try:
                seen_ids = set()
                for _ in range(max_pages):
                    d = self._get(path_map[v], {"host_mid": uid, "offset": offset})
                    pages += 1
                    if not isinstance(d, dict):
                        if v == "desktop" and pages == 1:
                            raise ReadOnlyError("not_supported", "desktop 动态接口返回异常响应（可能已下线），请改用 web 变体")
                        break
                    if v == "desktop" and pages == 1 and (d.get("err_msg") or "items" not in d):
                        raise ReadOnlyError("not_supported",
                                            f"desktop 动态接口异常（{d.get('err_msg') or '缺少 items'}），可能已下线，请改用 web 变体")
                    batch = d.get("items") or []
                    if not batch:
                        if v == "desktop" and pages == 1:
                            raise ReadOnlyError("not_supported",
                                                "desktop 动态接口返回空列表（可能已下线或临时不可用），请改用 web 变体")
                        break
                    new_count = 0
                    older_non_top = False
                    for it in batch:
                        did = str(it.get("id_str") or "")
                        if did and did in seen_ids:
                            continue
                        if did:
                            seen_ids.add(did)
                        norm = self._norm_dynamic(it)
                        raw_items.append(norm)
                        new_count += 1
                        ts = norm.get("pub_ts")
                        if not norm.get("is_top") and from_ts is not None and ts is not None and ts < from_ts:
                            older_non_top = True
                    has_more = bool(d.get("has_more"))
                    new_offset = str(d.get("offset") or "")
                    if not has_more or not new_offset or new_offset == offset or new_count == 0:
                        break
                    offset = new_offset
                    if older_non_top:
                        break
                    # 只为动态/图文取够当前 limit 所需的原始条数；置顶旧动态可能导致额外一页
                    if len(raw_items) >= max(limit, 50):
                        truncated = has_more
                        break
                else:
                    truncated = True
                return {"raw_items": raw_items, "variant_requested": variant, "variant_used": v,
                        "pages_fetched": pages, "truncated": truncated}
            except ReadOnlyError as e:
                last_err = e
                if v == order[-1]:
                    break
        e = last_err or ReadOnlyError("api_error", "动态获取失败")
        raise e

    @staticmethod
    def _dynamic_modules(it: dict) -> dict:
        """统一 web（dict）与 desktop（[{module_type, module_xxx}] 列表）两种 modules 结构。"""
        raw = it.get("modules") if isinstance(it, dict) else None
        if isinstance(raw, dict):
            return raw
        mods: dict = {}
        if isinstance(raw, list):
            for m in raw:
                if not isinstance(m, dict):
                    continue
                for k, v in m.items():
                    if k == "module_type":
                        continue
                    if k not in mods:
                        mods[k] = v
        return mods

    @staticmethod
    def _desktop_major(md: dict) -> dict:
        """desktop 的 module_dynamic 用 dyn_archive / dyn_draw / dyn_opus 等平铺字段，转为 web 的 major 结构。"""
        out: dict = {}
        if not isinstance(md, dict):
            return out
        for dk, dv in md.items():
            if not isinstance(dv, dict) or not str(dk).startswith("dyn_"):
                continue
            mk = str(dk)[4:]
            if mk in ("forward", "topic"):
                continue
            out.setdefault(mk, dv)
        if out:
            t = str(md.get("type") or "")
            if t.startswith("MDL_DYN_TYPE_"):
                t = "MAJOR_TYPE_" + t[len("MDL_DYN_TYPE_"):]
            if t:
                out["type"] = t
        return out

    @staticmethod
    def _dynamic_author(author: dict) -> dict:
        """desktop 的 module_author 将 mid/name/face 放在 user 子对象里，兼容两种形态。"""
        if not isinstance(author, dict):
            return {}
        user = author.get("user") if isinstance(author.get("user"), dict) else {}
        if not user:
            return author
        out = dict(author)
        if out.get("mid") is None and user.get("mid") is not None:
            out["mid"] = user.get("mid")
        if not out.get("name") and user.get("name"):
            out["name"] = user.get("name")
        if not out.get("face") and user.get("face"):
            out["face"] = user.get("face")
        return out

    @staticmethod
    def _dynamic_is_top(author: dict) -> bool:
        if isinstance(author, dict) and author.get("is_top"):
            return True
        more = author.get("more") if isinstance(author, dict) and isinstance(author.get("more"), dict) else {}
        for item in more.get("three_point_items") or []:
            if not isinstance(item, dict) or item.get("type") != "THREE_POINT_TOP":
                continue
            params = item.get("params") if isinstance(item.get("params"), dict) else {}
            # desktop 的 more.three_point_items 是操作菜单：普通动态也会出现「置顶」动作，
            # 只有状态为已置顶 / 文案为「取消置顶」时才是真的置顶动态。
            if params.get("status") is True or "取消置顶" in str(item.get("label") or ""):
                return True
        return False

    @staticmethod
    def _collect_dynamic_images(md: dict) -> list[str]:
        out: list[str] = []

        def add(u):
            u = _fix_url(u)
            if u and u not in out:
                out.append(u)

        major = md.get("major") if isinstance(md.get("major"), dict) else {}
        if not major:
            major = BiliRO._desktop_major(md)
        draw = major.get("draw") if isinstance(major.get("draw"), dict) else {}
        for it in draw.get("items") or []:
            if isinstance(it, dict):
                add(it.get("src") or it.get("url"))
        for key in ("article", "opus", "common"):
            obj = major.get(key)
            if isinstance(obj, dict):
                for u in obj.get("covers") or obj.get("pics") or []:
                    if isinstance(u, str):
                        add(u)
                    elif isinstance(u, dict):
                        add(u.get("url") or u.get("src"))
        desc = md.get("desc") if isinstance(md.get("desc"), dict) else {}
        for node in desc.get("rich_text_nodes") or []:
            if isinstance(node, dict) and node.get("type") == "PIC":
                for p in node.get("pics") or []:
                    if isinstance(p, dict):
                        add(p.get("url") or p.get("src"))
        return out

    @staticmethod
    def _norm_dynamic(it: dict) -> dict:
        mods = BiliRO._dynamic_modules(it)
        raw_author = mods.get("module_author") if isinstance(mods.get("module_author"), dict) else {}
        author = BiliRO._dynamic_author(raw_author)
        md = mods.get("module_dynamic") if isinstance(mods.get("module_dynamic"), dict) else {}
        desc = md.get("desc") if isinstance(md.get("desc"), dict) else {}
        if not (desc.get("text") or ""):
            mdesc = mods.get("module_desc") if isinstance(mods.get("module_desc"), dict) else {}
            if mdesc.get("text"):
                desc = mdesc
        major = md.get("major") if isinstance(md.get("major"), dict) else {}
        if not major:
            major = BiliRO._desktop_major(md)
        stat = mods.get("module_stat") if isinstance(mods.get("module_stat"), dict) else {}
        text = str(desc.get("text") or "")
        major_type = str(major.get("type") or "")
        attached: dict = {}
        title = ""
        if isinstance(major.get("archive"), dict):
            a = major["archive"]
            title = _html_text(a.get("title"))
            attached["video"] = {
                "bvid": a.get("bvid") or NA,
                "aid": _int_or_none(a.get("aid")) if _int_or_none(a.get("aid")) is not None else NA,
                "title": title or NA,
                "desc": a.get("desc") or "",
                "cover": _fix_url(a.get("cover")) or NA,
                "duration": a.get("duration_text") or NA,
                "stat": {k: (_count_or_none(v) if _count_or_none(v) is not None else NA)
                         for k, v in (a.get("stat") or {}).items()},
            }
        if isinstance(major.get("article"), dict):
            a = major["article"]
            title = title or _html_text(a.get("title"))
            attached["article"] = {
                "id": a.get("id") or NA,
                "title": _html_text(a.get("title")) or NA,
                "desc": a.get("desc") or "",
                "cover": _fix_url((a.get("covers") or [""])[0]) or NA,
            }
        if isinstance(major.get("music"), dict):
            m = major["music"]
            title = title or _html_text(m.get("title"))
            attached["audio"] = {
                "id": m.get("id") or NA,
                "title": _html_text(m.get("title")) or NA,
                "desc": m.get("desc") or "",
                "cover": _fix_url(m.get("cover")) or NA,
            }
        if isinstance(major.get("common"), dict):
            c = major["common"]
            title = title or _html_text(c.get("title") or c.get("desc"))
        if isinstance(major.get("opus"), dict):
            o = major["opus"]
            title = title or _html_text(o.get("title"))
        if not text:
            text = title or attached.get("article", {}).get("desc", "") or attached.get("video", {}).get("desc", "")
        did = str(it.get("id_str") or "")
        ts = _int_or_none(author.get("pub_ts"))
        md_for_images = dict(md)
        md_for_images["major"] = major
        if desc:
            md_for_images["desc"] = desc
        images = BiliRO._collect_dynamic_images(md_for_images)
        jump = it.get("jump_url") or (f"https://t.bilibili.com/{did}" if did else "")
        stat_out = {}
        for sk in ("like", "comment", "forward", "coin", "favorite"):
            sv = _count_or_none(stat.get(sk))
            stat_out[sk] = sv if sv is not None else NA
        return {
            "type": "dynamic",
            "dynamic_id": did or NA,
            "dynamic_type": it.get("type") or NA,
            "type_label": _DYNAMIC_TYPE_LABELS.get(str(it.get("type") or ""), major_type or str(it.get("type") or NA)),
            "is_top": BiliRO._dynamic_is_top(author),
            "author": {
                "mid": author.get("mid") if author.get("mid") is not None else NA,
                "name": author.get("name") or NA,
                "face": _fix_url(author.get("face")) or NA,
            },
            "title": title or NA,
            "text": text or NA,
            "images": images,
            "attached": attached,
            "jump_url": _fix_url(jump) or NA,
            "pub_ts": ts,
            "pubdate": _ts_text(ts),
            "date": _ts_date(ts),
            "major_type": major_type or NA,
            "stat": stat_out,
        }

    def _opus_from_dynamic(self, d: dict) -> dict:
        images = list(d.get("images") or [])
        title = d.get("title")
        if title in (None, "", NA):
            txt = d.get("text")
            title = str(txt)[:80] if txt not in (None, "", NA) else NA
        return {
            "type": "opus",
            "opus_id": d.get("dynamic_id") or NA,
            "dynamic_id": d.get("dynamic_id") or NA,
            "dynamic_type": d.get("dynamic_type") or NA,
            "title": title,
            "summary": d.get("text") if d.get("text") != NA else NA,
            "cover": images[0] if images else NA,
            "images": images,
            "jump_url": d.get("jump_url") or NA,
            "pub_ts": d.get("pub_ts"),
            "pubdate": d.get("pubdate") or NA,
            "date": d.get("date") or NA,
            "author": d.get("author") or NA,
            "stat": d.get("stat") or NA,
        }

    def _fetch_opus_feed(self, uid: int, from_ts, to_ts, limit: int, max_pages: int,
                         detail_limit: int = 30) -> dict:
        items: list[dict] = []
        seen = set()
        pages = 0
        offset = ""
        truncated = False
        detail_calls = 0
        warnings: list[str] = []
        for page in range(max_pages):
            params = {"host_mid": uid, "page": page, "type": "all", "web_location": "333.1387"}
            if offset:
                params["offset"] = offset
            d = self._get("/x/polymer/web-dynamic/v1/opus/feed/space", params)
            pages += 1
            if not isinstance(d, dict):
                break
            batch = d.get("items") or []
            if not batch:
                break
            added = 0
            for it in batch:
                oid = str(it.get("opus_id") or "")
                if oid and oid in seen:
                    continue
                if oid:
                    seen.add(oid)
                ts = _int_or_none(it.get("pub_time"))
                detail_item = {}
                title = ""
                summary = str(it.get("content") or "")
                stat = {}
                if isinstance(it.get("stat"), dict):
                    stat = it["stat"]
                images = []
                cover = it.get("cover") if isinstance(it.get("cover"), dict) else {}
                if cover.get("url"):
                    images.append(_fix_url(cover.get("url")))
                if (ts is None or not summary or not title) and oid and detail_calls < min(detail_limit, limit):
                    detail_calls += 1
                    try:
                        jd = self._get("/x/polymer/web-dynamic/v1/opus/detail", {"id": oid})
                        detail_item = (jd.get("item") or {}) if isinstance(jd, dict) else {}
                        ts, title, summary2, stat2, images2 = self._parse_opus_detail(detail_item)
                        if summary2:
                            summary = summary2
                        if stat2:
                            stat = stat2
                        if images2:
                            images = images2 or images
                    except ReadOnlyError as e:
                        warnings.append(f"opus detail {oid} 获取失败: {e.reason}")
                if ts is None and (from_ts is not None or to_ts is not None):
                    continue
                if from_ts is not None and ts is not None and ts < from_ts:
                    continue
                if to_ts is not None and ts is not None and ts > to_ts:
                    continue
                if not title:
                    title = (summary[:80] if summary else "图文投稿")
                items.append({
                    "type": "opus",
                    "opus_id": oid or NA,
                    "dynamic_id": detail_item.get("id_str") or oid or NA,
                    "dynamic_type": detail_item.get("type") or NA,
                    "title": title or NA,
                    "summary": summary or NA,
                    "cover": images[0] if images else NA,
                    "images": images,
                    "jump_url": _fix_url(it.get("jump_url")) or NA,
                    "pub_ts": ts,
                    "pubdate": _ts_text(ts),
                    "date": _ts_date(ts),
                    "author": it.get("author") if isinstance(it.get("author"), dict) else NA,
                    "stat": stat or NA,
                })
                added += 1
                if len(items) >= limit:
                    truncated = True
                    break
            if len(items) >= limit:
                break
            has_more = bool(d.get("has_more"))
            new_offset = str(d.get("offset") or "")
            if not has_more or not new_offset or new_offset == offset or added == 0:
                break
            offset = new_offset
        else:
            truncated = True
        if detail_calls >= min(detail_limit, limit):
            warnings.append(f"opus 变体详情补全达到上限 {min(detail_limit, limit)} 条，之后条目可能缺少发布时间")
        status = "ok" if items else "empty"
        sec = {"status": status, "count": len(items), "items": items,
               "variant_requested": "opus", "variant_used": "opus",
               "pages_fetched": pages, "detail_calls": detail_calls, "truncated": bool(truncated)}
        if warnings:
            sec["warnings"] = warnings
        if not items:
            sec.update({"value": NA, "message": NA, "reason": "empty"})
        return sec

    @staticmethod
    def _opus_node_text(node) -> str:
        """提取图文段落文本节点（兼容新版 nodes/word.words 与旧版 text）。"""
        if isinstance(node, str):
            return node
        if not isinstance(node, dict):
            return ""
        if node.get("text") is not None and isinstance(node.get("text"), (str, int, float)):
            return str(node.get("text"))
        w = node.get("word")
        if isinstance(w, dict):
            s = w.get("words") or w.get("text")
            if isinstance(s, str):
                return s
        elif isinstance(w, str):
            return w
        if isinstance(node.get("words"), str):
            return node["words"]
        rich = node.get("rich")
        if isinstance(rich, dict):
            s = rich.get("text") or rich.get("orig_text")
            if isinstance(s, str):
                return s
        formula = node.get("formula")
        if isinstance(formula, dict):
            s = formula.get("latex") or formula.get("content") or formula.get("text")
            if isinstance(s, str):
                return s
        user = node.get("user")
        if isinstance(user, dict):
            name = user.get("name") or user.get("uname") or user.get("mid")
            if name is not None and str(name).strip():
                return "@" + str(name).strip()
        return ""

    @staticmethod
    def _opus_para_text(p: dict) -> str:
        t = p.get("text")
        if isinstance(t, str):
            return t
        if isinstance(t, dict):
            nodes = t.get("nodes") if isinstance(t.get("nodes"), list) else []
            if nodes:
                return "".join(BiliRO._opus_node_text(n) for n in nodes)
            if t.get("word") is not None or t.get("words") or t.get("text"):
                return BiliRO._opus_node_text(t)
            return ""
        if isinstance(t, list):
            return "".join(BiliRO._opus_node_text(n) for n in t)
        return ""

    @staticmethod
    def _opus_para_pics(p: dict) -> list[dict]:
        pic = p.get("pic")
        raw: list = []
        if isinstance(pic, dict):
            raw = pic.get("pics") if isinstance(pic.get("pics"), list) else []
        elif isinstance(pic, list):
            raw = pic
        out: list[dict] = []
        for x in raw:
            if isinstance(x, str):
                u = _fix_url(x)
                if u:
                    out.append({"url": u, "width": None, "height": None, "live_url": ""})
            elif isinstance(x, dict):
                u = _fix_url(x.get("url") or x.get("src"))
                if u:
                    out.append({"url": u,
                                "width": _int_or_none(x.get("width")),
                                "height": _int_or_none(x.get("height")),
                                "live_url": _fix_url(x.get("live_url"))})
        return out

    @staticmethod
    def _opus_detail_info(item: dict) -> dict:
        """解析 opus/detail 的 item（新版 modules 列表）；返回文本、图片、作者、评论 oid 等。"""
        empty = {"pub_ts": None, "title": NA, "text": "", "stat": {}, "images": [], "image_items": [],
                 "author": {}, "basic": {}, "comment_type": 11, "comment_id": None, "dynamic_id": None}
        if not isinstance(item, dict):
            return empty
        mods = item.get("modules") if isinstance(item.get("modules"), list) else []
        ts = None
        author: dict = {}
        text_parts: list[str] = []
        stat: dict = {}
        image_items: list[dict] = []
        images: list[str] = []
        seen_img: set[str] = set()
        title_text = ""
        basic = item.get("basic") if isinstance(item.get("basic"), dict) else {}
        for m in mods:
            if not isinstance(m, dict):
                continue
            au = m.get("module_author") if isinstance(m.get("module_author"), dict) else {}
            if ts is None and au.get("pub_ts") is not None:
                ts = _int_or_none(au.get("pub_ts"))
            if not author and au:
                author = {"mid": au.get("mid") if au.get("mid") is not None else NA,
                          "name": _html_text(au.get("name") or "") or NA,
                          "face": _fix_url(au.get("face") or au.get("avatar")) or NA}
            mt = m.get("module_title") if isinstance(m.get("module_title"), dict) else {}
            if not title_text and mt.get("text"):
                title_text = _html_text(mt.get("text"))
            mc = m.get("module_content") if isinstance(m.get("module_content"), dict) else {}
            for p in mc.get("paragraphs") or []:
                if not isinstance(p, dict):
                    continue
                para_text = BiliRO._opus_para_text(p).strip()
                if para_text:
                    text_parts.append(para_text)
                for img in BiliRO._opus_para_pics(p):
                    if img["url"] not in seen_img:
                        seen_img.add(img["url"])
                        images.append(img["url"])
                        image_items.append(img)
            ms = m.get("module_stat") if isinstance(m.get("module_stat"), dict) else {}
            if ms:
                stat = ms
        text = "\n".join(text_parts).strip()
        raw_title = _html_text(title_text or basic.get("title") or "")
        suffix = " - 哔哩哔哩"
        if raw_title.endswith(suffix):
            raw_title = raw_title[:-len(suffix)].strip()
        author_name = author.get("name") if author.get("name") not in (None, NA) else ""
        generic = (not raw_title or raw_title.endswith("的动态") or raw_title.endswith("的图文")
                   or (author_name and raw_title.startswith(f"{author_name}的动态")))
        if generic:
            first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            title = first_line[:80] if first_line else (f"{author_name}的图文" if author_name else "图文")
        else:
            title = raw_title
        return {
            "pub_ts": ts, "title": title or NA, "text": text, "stat": stat,
            "images": images, "image_items": image_items, "author": author,
            "basic": basic,
            "comment_type": _int_or_none(basic.get("comment_type")) or 11,
            "comment_id": basic.get("comment_id_str") or basic.get("comment_id"),
            "dynamic_id": basic.get("id_str") or item.get("id_str") or None,
        }

    @staticmethod
    def _parse_opus_detail(item: dict):
        info = BiliRO._opus_detail_info(item)
        return (info["pub_ts"], info["title"], info["text"] or info["title"],
                info["stat"], info["images"])

    @staticmethod
    def _parse_opus_target(target) -> dict:
        s = str(target or "").strip()
        if not s:
            raise ReadOnlyError("invalid_parameter", "图文目标不能为空")
        oid = None
        if re.fullmatch(r"\d{5,}", s):
            oid = s
        else:
            m = re.search(r"(?:bilibili\.com/opus/|t\.bilibili\.com/|bilibili\.com/dynamic/"
                          r"|bilibili://opus/detail/|/opus/detail/)(\d+)", s, re.I)
            if m:
                oid = m.group(1)
        if not oid:
            raise ReadOnlyError("invalid_parameter",
                                f"无法识别的 B站图文目标：{s}（支持 bilibili.com/opus/<id>、t.bilibili.com/<id> 或纯数字 ID）")
        return {"id": oid, "url": f"https://www.bilibili.com/opus/{oid}"}

    @staticmethod
    def _parse_article_target(target) -> dict:
        s = str(target or "").strip()
        if not s:
            raise ReadOnlyError("invalid_parameter", "专栏目标不能为空")
        cid = None
        if re.fullmatch(r"\d+", s):
            cid = int(s)
        else:
            m = re.search(r"(?:bilibili\.com/read/(?:cv|mobile/|mobile\?id=)|read\.bilibili\.com/read/"
                          r"|bilibili://article/)(\d+)", s, re.I)
            if not m:
                m = re.search(r"\bcv(\d+)\b", s, re.I)
            if m:
                cid = int(m.group(1))
        if not cid or cid <= 0:
            raise ReadOnlyError("invalid_parameter",
                                f"无法识别的 B站专栏目标：{s}（支持 bilibili.com/read/cv<id>、cv<id> 或纯数字 ID）")
        return {"id": cid, "url": f"https://www.bilibili.com/read/cv{cid}"}

    @staticmethod
    def _is_opus_dynamic(d: dict) -> bool:
        t = str(d.get("dynamic_type") or "").upper()
        mt = str(d.get("major_type") or "").upper()
        return any(k in t for k in ("DRAW", "ARTICLE", "WORD", "OPUS")) or any(k in mt for k in ("DRAW", "ARTICLE", "OPUS"))

    @staticmethod
    def _is_audio_dynamic(d: dict) -> bool:
        t = str(d.get("dynamic_type") or "").upper()
        mt = str(d.get("major_type") or "").upper()
        attached = d.get("attached") or {}
        return ("AUDIO" in t or "MUSIC" in t or "MUSIC" in mt or "AUDIO" in mt
                or isinstance(attached, dict) and bool(attached.get("audio")))

    def _fetch_audio_legacy(self, uid: int, from_ts, to_ts, limit: int, max_pages: int) -> dict:
        items: list[dict] = []
        pages = 0
        truncated = False
        for pn in range(1, max_pages + 1):
            d = self._get("/audio/music-service-c/web/song/upper", {"uid": uid, "pn": pn, "ps": 30})
            pages += 1
            if d is None or d == {} or d == []:
                return {"status": "unavailable", "value": NA, "message": NA, "reason": "not_supported",
                        "count": len(items), "items": items, "variant_requested": "legacy",
                        "variant_used": "legacy", "pages_fetched": pages, "truncated": False}
            raw_list = None
            if isinstance(d, list):
                raw_list = d
            elif isinstance(d, dict):
                for k in ("list", "items", "result", "data", "songs"):
                    if isinstance(d.get(k), list):
                        raw_list = d[k]
                        break
            if not raw_list:
                break
            older = False
            for it in raw_list:
                if not isinstance(it, dict):
                    continue
                ts = _int_or_none(it.get("ctime") or it.get("pubdate") or it.get("pub_time")
                                  or it.get("create_at") or it.get("passtime"))
                if from_ts is not None and ts is not None and ts < from_ts:
                    older = True
                    continue
                if to_ts is not None and ts is not None and ts > to_ts:
                    continue
                items.append({
                    "type": "audio",
                    "audio_id": it.get("id") or it.get("songid") or it.get("aid") or NA,
                    "title": _html_text(it.get("title")) or NA,
                    "author": it.get("author") or it.get("uname") or NA,
                    "cover": _fix_url(it.get("cover") or it.get("pic")) or NA,
                    "duration": _int_or_none(it.get("duration")) if _int_or_none(it.get("duration")) is not None else NA,
                    "pub_ts": ts,
                    "pubdate": _ts_text(ts),
                    "date": _ts_date(ts),
                    "play": _int_or_none(it.get("play")) if _int_or_none(it.get("play")) is not None else NA,
                })
                if len(items) >= limit:
                    truncated = True
                    break
            if len(items) >= limit or older or len(raw_list) < 30:
                break
        else:
            truncated = True
        status = "ok" if items else "empty"
        sec = {"status": status, "count": len(items), "items": items,
               "variant_requested": "legacy", "variant_used": "legacy",
               "pages_fetched": pages, "truncated": bool(truncated)}
        if not items:
            sec.update({"value": NA, "message": NA, "reason": "empty"})
        return sec

    def posts(self, uid_arg=None, date_from: str | None = None, date_to: str | None = None,
              types: str = "video,opus,audio,dynamic", limit: int = 100, max_pages: int = 10,
              video_variant: str = "auto", dynamic_variant: str = "auto",
              opus_variant: str = "auto", audio_variant: str = "auto") -> dict:
        from_ts = parse_date_arg(date_from, end=False)
        to_ts = parse_date_arg(date_to, end=True)
        if from_ts is not None and to_ts is not None and from_ts > to_ts:
            raise ReadOnlyError("invalid_parameter", "--from 不能晚于 --to")
        wanted = [t.strip().lower() for t in str(types or "").split(",") if t.strip()]
        alias = {"图像": "opus", "图文": "opus", "opus": "opus", "video": "video", "视频": "video",
                 "audio": "audio", "音频": "audio", "dynamic": "dynamic", "动态": "dynamic"}
        norm_types = []
        for t in wanted:
            if t not in alias:
                raise ReadOnlyError("invalid_parameter", f"未知投稿类型: {t}（支持 video,opus,audio,dynamic）")
            nt = alias[t]
            if nt not in norm_types:
                norm_types.append(nt)
        if not norm_types:
            norm_types = ["video", "opus", "audio", "dynamic"]
        limit = max(1, min(int(limit), 500))
        max_pages = max(1, min(int(max_pages), 50))
        warnings: list[str] = []
        missing: list[dict] = []
        try:
            uid, is_me, _ = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            data = {"uid": NA, "date_range": {"from": date_from or NA, "to": date_to or NA},
                    "types": norm_types, "total_count": 0}
            for t in norm_types:
                data[t] = _error_result(e.reason, NA, variant_requested="auto", variant_used=None)
                missing.append(_missing(f"posts.{t}", e.reason, t))
            return self._envelope("bili-ro posts", False, data, variant_requested=None,
                                  variants_used={}, missing=missing, error=e.as_dict())
        data: dict = {
            "uid": uid,
            "is_self": is_me,
            "date_range": {"from": date_from or NA, "to": date_to or NA,
                           "from_ts": from_ts, "to_ts": to_ts},
            "types": norm_types,
        }
        variants_used: dict = {}
        total_count = 0

        def in_range(ts):
            if ts is None:
                return from_ts is None and to_ts is None
            if from_ts is not None and ts < from_ts:
                return False
            if to_ts is not None and ts > to_ts:
                return False
            return True

        dyn_cache: dict = {}

        def get_dyn_raw():
            if not dyn_cache:
                dyn_cache.update(self._fetch_dynamic_raw(uid, dynamic_variant, max_pages, limit, from_ts, to_ts))
            return dyn_cache

        if "video" in norm_types:
            sec = self._fetch_user_videos(uid, from_ts, to_ts, limit, max_pages, video_variant)
            data["video"] = sec
            variants_used["video"] = sec.get("variant_used")
            total_count += sec.get("count") or 0
            if sec.get("status") in ("empty", "error") or (sec.get("count") or 0) == 0:
                missing.append(_missing("posts.video", sec.get("reason") or "empty", "视频投稿"))

        if "dynamic" in norm_types:
            try:
                raw = get_dyn_raw()
                items = [d for d in raw["raw_items"] if in_range(d.get("pub_ts"))]
                # 同时请求 video 与 dynamic 时，排除与 video 分区重复的自动视频投稿动态
                # （DYNAMIC_TYPE_AV / type_label=视频投稿）；转发、图文等真实动态保留。
                filtered_video = 0
                if "video" in norm_types:
                    kept_dyn = []
                    for d in items:
                        dt = str(d.get("dynamic_type") or "").upper()
                        att = d.get("attached") if isinstance(d.get("attached"), dict) else {}
                        is_auto_av = (dt == "DYNAMIC_TYPE_AV"
                                      or (str(d.get("type_label") or "") == "视频投稿"
                                          and isinstance(att.get("video"), dict)))
                        if is_auto_av:
                            filtered_video += 1
                            continue
                        kept_dyn.append(d)
                    items = kept_dyn
                # 置顶动态若在日期范围外，不计入；范围内置顶项保留
                items.sort(key=lambda x: x.get("pub_ts") or 0, reverse=True)
                truncated = bool(raw.get("truncated")) or len(items) > limit
                items = items[:limit]
                sec = {"status": "ok" if items else "empty", "count": len(items), "items": items,
                       "variant_requested": dynamic_variant, "variant_used": raw.get("variant_used"),
                       "pages_fetched": raw.get("pages_fetched"), "truncated": truncated}
                if filtered_video:
                    sec["filtered_video_submissions"] = filtered_video
                    sec["note"] = (f"已排除 {filtered_video} 条自动视频投稿动态（与 data.video 分区重复；"
                                   f"转发/图文等真实动态保留）")
                if not items:
                    sec.update({"value": NA, "message": NA, "reason": "empty"})
                    if filtered_video:
                        sec["message"] = (f"已排除 {filtered_video} 条自动视频投稿动态（与 video 分区重复），"
                                          f"没有其他动态")
            except ReadOnlyError as e:
                if e.reason == "not_supported":
                    sec = {"status": "unavailable", "value": NA,
                           "message": e.message or "desktop 动态接口不可用（可能已下线），请改用 web 变体",
                           "reason": "not_supported", "count": 0, "items": [],
                           "variant_requested": dynamic_variant, "variant_used": None,
                           "pages_fetched": 0, "truncated": False}
                else:
                    sec = _error_result(e.reason, NA, variant_requested=dynamic_variant, variant_used=None,
                                        error_message=e.message)
                warnings.append(f"动态获取失败: {e.reason}")
            data["dynamic"] = sec
            variants_used["dynamic"] = sec.get("variant_used")
            total_count += sec.get("count") or 0
            if sec.get("status") in ("empty", "error", "unavailable"):
                missing.append(_missing("posts.dynamic", sec.get("reason") or "empty", "动态"))

        if "opus" in norm_types:
            ov = (opus_variant or "auto").lower()
            if ov not in ("auto", "dynamic", "opus"):
                raise ReadOnlyError("invalid_parameter", "posts --opus-variant 支持 auto|dynamic|opus")
            if ov in ("auto", "dynamic"):
                try:
                    raw = get_dyn_raw()
                    items = [self._opus_from_dynamic(d) for d in raw["raw_items"]
                             if self._is_opus_dynamic(d) and in_range(d.get("pub_ts"))]
                    items.sort(key=lambda x: x.get("pub_ts") or 0, reverse=True)
                    sec = {"status": "ok" if items else "empty", "count": len(items),
                           "items": items[:limit], "variant_requested": opus_variant,
                           "variant_used": "dynamic", "pages_fetched": raw.get("pages_fetched"),
                           "truncated": bool(raw.get("truncated") or len(items) > limit)}
                    if not sec["items"]:
                        sec.update({"value": NA, "message": NA, "reason": "empty"})
                except ReadOnlyError as e:
                    sec = _error_result(e.reason, NA, variant_requested=opus_variant,
                                        variant_used="dynamic", error_message=e.message)
                    warnings.append(f"图文(dynamic 变体)获取失败: {e.reason}")
            else:
                try:
                    sec = self._fetch_opus_feed(uid, from_ts, to_ts, limit, max_pages)
                    for w in sec.get("warnings") or []:
                        warnings.append(w)
                except ReadOnlyError as e:
                    sec = _error_result(e.reason, NA, variant_requested=opus_variant,
                                        variant_used="opus", error_message=e.message)
                    warnings.append(f"图文(opus 变体)获取失败: {e.reason}")
            sec["variant_requested"] = opus_variant
            data["opus"] = sec
            variants_used["opus"] = sec.get("variant_used")
            total_count += sec.get("count") or 0
            if sec.get("status") in ("empty", "error"):
                missing.append(_missing("posts.opus", sec.get("reason") or "empty", "图文投稿"))

        if "audio" in norm_types:
            av = (audio_variant or "auto").lower()
            if av not in ("auto", "legacy", "dynamic", "none"):
                raise ReadOnlyError("invalid_parameter", "posts --audio-variant 支持 auto|legacy|dynamic|none")
            count_hint = NA
            try:
                nd = self._get("/x/space/navnum", {"mid": uid})
                if isinstance(nd, dict) and nd.get("audio") is not None:
                    count_hint = _int_or_none(nd.get("audio")) if _int_or_none(nd.get("audio")) is not None else NA
            except ReadOnlyError as e:
                warnings.append(f"navnum 获取失败: {e.reason}")
            sec = None
            tried = []
            if av in ("auto", "legacy"):
                tried.append("legacy")
                try:
                    sec = self._fetch_audio_legacy(uid, from_ts, to_ts, limit, max_pages)
                except ReadOnlyError as e:
                    sec = _error_result(e.reason, NA, variant_requested=av, variant_used="legacy",
                                        error_message=e.message)
                    warnings.append(f"音频 legacy 接口失败: {e.reason}")
                if sec.get("status") == "ok" and sec.get("items"):
                    pass
                elif av == "auto":
                    sec = None  # 尝试 dynamic 变体
            if sec is None and av in ("auto", "dynamic"):
                tried.append("dynamic")
                try:
                    raw = get_dyn_raw()
                    audio_items = [d for d in raw["raw_items"] if self._is_audio_dynamic(d) and in_range(d.get("pub_ts"))]
                    norm = []
                    for d in audio_items:
                        attached = d.get("attached") or {}
                        a = attached.get("audio") if isinstance(attached, dict) else None
                        norm.append({
                            "type": "audio",
                            "audio_id": (a or {}).get("id") or d.get("dynamic_id") or NA,
                            "dynamic_id": d.get("dynamic_id") or NA,
                            "title": (a or {}).get("title") or d.get("title") or NA,
                            "summary": d.get("text") or NA,
                            "cover": (a or {}).get("cover") or (d.get("images") or [NA])[0],
                            "duration": (a or {}).get("duration") or NA,
                            "pub_ts": d.get("pub_ts"),
                            "pubdate": d.get("pubdate") or NA,
                            "date": d.get("date") or NA,
                            "jump_url": d.get("jump_url") or NA,
                            "stat": d.get("stat") or NA,
                            "variant_used": "dynamic",
                        })
                    norm.sort(key=lambda x: x.get("pub_ts") or 0, reverse=True)
                    sec = {"status": "ok" if norm else "empty", "count": len(norm), "items": norm[:limit],
                           "variant_requested": av, "variant_used": "dynamic",
                           "pages_fetched": raw.get("pages_fetched"), "truncated": bool(len(norm) > limit or raw.get("truncated"))}
                    if not norm:
                        sec.update({"value": NA, "message": NA, "reason": "empty"})
                except ReadOnlyError as e:
                    sec = _error_result(e.reason, NA, variant_requested=av, variant_used="dynamic",
                                        error_message=e.message)
                    warnings.append(f"音频 dynamic 变体失败: {e.reason}")
            if (sec is not None and sec.get("status") != "ok" and sec.get("status") != "error"
                    and av in ("auto", "legacy") and count_hint != NA and isinstance(count_hint, int) and count_hint > 0):
                sec = {"status": "unavailable", "value": NA, "message": NA, "reason": "not_supported",
                       "count": 0, "items": [], "variant_requested": av, "variant_used": None,
                       "pages_fetched": 0, "truncated": False}
            if sec is None:
                sec = _empty_result("not_supported" if av == "none" else "empty",
                                    variant_requested=av, variant_used=None, pages_fetched=0, truncated=False)
            sec["total_count_hint"] = count_hint
            sec["variant_requested"] = av
            data["audio"] = sec
            variants_used["audio"] = sec.get("variant_used")
            total_count += sec.get("count") or 0
            if sec.get("status") != "ok":
                missing.append(_missing("posts.audio", sec.get("reason") or "empty", "音频投稿"))

        data["total_count"] = total_count
        return self._envelope("bili-ro posts", True, data, variant_requested=video_variant,
                              variants_used=variants_used, missing=missing, warnings=warnings)

    # ------------------------------------------------------------------ #
    # 3) favorites
    # ------------------------------------------------------------------ #
    @staticmethod
    def _norm_folder(f: dict) -> dict:
        if not isinstance(f, dict):
            return {"id": NA, "title": NA, "media_count": NA, "value": NA}
        fid = f.get("id") if f.get("id") is not None else f.get("fid")
        if fid is None:
            fid = f.get("media_id")
        mid = f.get("mid")
        up = f.get("upper") if isinstance(f.get("upper"), dict) else {}
        return {
            "id": fid if fid is not None else NA,
            "fid": f.get("fid") if f.get("fid") is not None else fid,
            "mid": mid if mid is not None else NA,
            "title": f.get("title") or f.get("name") or NA,
            "media_count": _int_or_none(f.get("media_count")) if _int_or_none(f.get("media_count")) is not None else NA,
            "intro": f.get("intro") or f.get("description") or "",
            "attr": f.get("attr") if f.get("attr") is not None else NA,
            "fav_state": f.get("fav_state") if f.get("fav_state") is not None else NA,
            "type": f.get("type") if f.get("type") is not None else NA,
            "cover": _fix_url(f.get("cover")) or NA,
            "upper": {"mid": up.get("mid") or mid or NA,
                      "name": up.get("name") or f.get("uname") or NA,
                      "face": _fix_url(up.get("face")) or NA} if (up or mid) else NA,
        }

    @staticmethod
    def _norm_fav_media(m: dict) -> dict:
        if not isinstance(m, dict):
            return {"id": NA, "title": NA, "value": NA}
        mt = _int_or_none(m.get("type")) if _int_or_none(m.get("type")) is not None else NA
        up = m.get("upper") if isinstance(m.get("upper"), dict) else {}
        return {
            "id": m.get("id") if m.get("id") is not None else NA,
            "type": mt,
            "type_label": _FAV_TYPE_LABELS.get(mt, "其他" if mt != NA else NA),
            "bvid": m.get("bvid") or m.get("bv_id") or NA,
            "title": m.get("title") or NA,
            "intro": m.get("intro") or "",
            "cover": _fix_url(m.get("cover")) or NA,
            "duration": _int_or_none(m.get("duration")) if _int_or_none(m.get("duration")) is not None else NA,
            "duration_text": fmt_duration(m.get("duration")),
            "pubtime": _ts_text(m.get("pubtime")) if m.get("pubtime") else NA,
            "ctime": _ts_text(m.get("ctime")) if m.get("ctime") else NA,
            "fav_time": _ts_text(m.get("fav_time")) if m.get("fav_time") else NA,
            "upper": {"mid": up.get("mid") or NA, "name": up.get("name") or NA,
                      "face": _fix_url(up.get("face")) or NA} if up else NA,
            "url": (m.get("link") or (f"https://www.bilibili.com/video/{m.get('bvid')}" if m.get("bvid") else "")) or NA,
            "stat": m.get("cnt_info") if isinstance(m.get("cnt_info"), dict) else NA,
        }

    @staticmethod
    def _fav_empty_message(scope: str, is_me: bool) -> str:
        if scope == "created":
            return "你还没有创建收藏夹" if is_me else "对方没有创建公开收藏夹（未公开或确实没有）"
        return "你还没有收藏任何收藏夹" if is_me else "对方未公开收藏的收藏夹（未公开或没有收藏）"

    def _fav_list_folders(self, uid: int, scope: str, is_me: bool = True) -> dict:
        if scope == "created":
            try:
                d = self._get("/x/v3/fav/folder/created/list-all", {"up_mid": uid, "type": 0})
            except ReadOnlyError as e:
                return _error_result(e.reason, NA, variant_used="created", error_message=e.message)
            data = d if isinstance(d, dict) else {}
            raw = data.get("list") if isinstance(data.get("list"), list) else []
            count = _int_or_none(data.get("count"))
            if count is None:
                count = len(raw)
            folders = [self._norm_folder(x) for x in raw if isinstance(x, dict)]
            sec = {"status": "ok" if folders else "empty", "count": len(folders),
                   "total": count if count is not None else len(folders),
                   "folders": folders, "variant_used": "created"}
            if not folders:
                sec.update({"value": NA, "message": self._fav_empty_message("created", is_me), "reason": "empty"})
            return sec
        # collected
        try:
            d = self._get("/x/v3/fav/folder/collected/list",
                          {"up_mid": uid, "pn": 1, "ps": 50, "platform": "web"})
        except ReadOnlyError as e:
            return _error_result(e.reason, NA, variant_used="collected", error_message=e.message)
        data = d if isinstance(d, dict) else {}
        raw = data.get("list") if isinstance(data.get("list"), list) else []
        folders = []
        for x in raw:
            if isinstance(x, dict):
                inner = x.get("folder") if isinstance(x.get("folder"), dict) else x
                folders.append(self._norm_folder(inner))
        count = _int_or_none(data.get("count"))
        if count is None:
            count = len(folders)
        sec = {"status": "ok" if folders else "empty", "count": len(folders),
               "total": count if count is not None else len(folders),
               "folders": folders, "has_more": bool(data.get("has_more")),
               "variant_used": "collected"}
        if not folders:
            sec.update({"value": NA, "message": self._fav_empty_message("collected", is_me), "reason": "empty"})
        return sec

    def favorites(self, uid_arg=None, folder=None, variant: str = "auto",
                  content_variant: str = "auto", limit: int = 50, max_pages: int = 3) -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "created", "collected", "both"):
            raise ReadOnlyError("invalid_parameter", "favorites --variant 支持 auto|created|collected|both")
        content_variant = (content_variant or "auto").lower()
        if content_variant not in ("auto", "list", "ids"):
            raise ReadOnlyError("invalid_parameter", "favorites --content-variant 支持 auto|list|ids")
        limit = max(1, min(int(limit), 500))
        max_pages = max(1, min(int(max_pages), 50))
        warnings: list[str] = []
        missing: list[dict] = []
        try:
            uid, is_me, _ = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            data = {"uid": NA, "count": 0, "folders": [], "value": NA, "reason": e.reason}
            return self._envelope("bili-ro favorites", False, data, variant_requested=variant,
                                  variants_used={}, missing=[_missing("favorites", e.reason, "收藏夹")],
                                  error=e.as_dict())
        if folder is not None:
            fid = _int_or_none(folder)
            if fid is None or fid <= 0:
                raise ReadOnlyError("invalid_parameter", f"收藏夹 ID 无效: {folder}")
            # 收藏夹详情
            info_sec: dict | str = NA
            info_reason = None
            try:
                di = self._get("/x/v3/fav/folder/info", {"media_id": fid})
                if isinstance(di, dict) and di:
                    info_sec = self._norm_folder(di)
                else:
                    info_sec = NA
                    info_reason = "empty"
            except ReadOnlyError as e:
                info_reason = e.reason
                warnings.append(f"folder/info 不可用: {e.reason}")
            # 内容：list 或 ids 两个变体
            cv_order = ["list", "ids"] if content_variant == "auto" else [content_variant]
            last_err = None
            contents = None
            used_cv = None
            for cv in cv_order:
                try:
                    if cv == "list":
                        items: list[dict] = []
                        pages = 0
                        truncated = False
                        info_from_list = None
                        has_more = False
                        for pn in range(1, max_pages + 1):
                            d = self._get("/x/v3/fav/resource/list",
                                          {"media_id": fid, "pn": pn, "ps": 20, "platform": "web"})
                            pages += 1
                            if not isinstance(d, dict):
                                break
                            if isinstance(d.get("info"), dict) and info_from_list is None:
                                info_from_list = d["info"]
                            batch = d.get("medias") or []
                            if not batch:
                                has_more = False
                                break
                            for m in batch:
                                if isinstance(m, dict):
                                    items.append(self._norm_fav_media(m))
                                    if len(items) >= limit:
                                        truncated = True
                                        break
                            has_more = bool(d.get("has_more"))
                            if len(items) >= limit or not has_more:
                                break
                        else:
                            truncated = True
                        if info_sec == NA and isinstance(info_from_list, dict):
                            info_sec = self._norm_folder(info_from_list)
                            info_reason = None
                        contents = {"status": "ok" if items else "empty", "count": len(items),
                                    "items": items, "variant_requested": content_variant,
                                    "variant_used": "list", "pages_fetched": pages,
                                    "has_more": has_more or truncated, "truncated": truncated}
                        if not items:
                            contents.update({"value": NA, "message": NA, "reason": "empty"})
                        used_cv = "list"
                        break
                    else:  # ids -> infos
                        d = self._get("/x/v3/fav/resource/ids", {"media_id": fid, "platform": "web"})
                        ids = d if isinstance(d, list) else []
                        sliced = ids[:limit]
                        truncated = len(ids) > limit
                        infos: list[dict] = []
                        chunks = 0
                        for i in range(0, len(sliced), 20):
                            chunk = sliced[i:i + 20]
                            res_parts = []
                            for x in chunk:
                                if isinstance(x, dict) and x.get("id") is not None:
                                    res_parts.append(f"{x.get('id')}:{x.get('type', 2)}")
                            if not res_parts:
                                continue
                            di = self._get("/x/v3/fav/resource/infos",
                                           {"resources": ",".join(res_parts), "platform": "web"})
                            chunks += 1
                            if isinstance(di, list):
                                for m in di:
                                    if isinstance(m, dict):
                                        infos.append(self._norm_fav_media(m))
                        contents = {"status": "ok" if infos else "empty", "count": len(infos),
                                    "items": infos, "variant_requested": content_variant,
                                    "variant_used": "ids", "pages_fetched": chunks,
                                    "total_ids": len(ids), "has_more": truncated, "truncated": truncated}
                        if not infos:
                            contents.update({"value": NA, "message": NA, "reason": "empty"})
                        used_cv = "ids"
                        break
                except ReadOnlyError as e:
                    last_err = e
                    if cv == cv_order[-1]:
                        contents = _error_result(e.reason, NA, variant_requested=content_variant,
                                                 variant_used=cv, error_message=e.message)
                        used_cv = cv
            if contents is None:
                contents = _error_result(last_err.reason if last_err else "api_error", NA,
                                         variant_requested=content_variant, variant_used=used_cv)
            # contents 补 total（优先收藏夹 media_count，其次 ids 总数/当前条数），区分“本页条数”与“收藏夹总量”
            if isinstance(contents, dict):
                total_val = None
                if isinstance(info_sec, dict):
                    total_val = _int_or_none(info_sec.get("media_count"))
                if total_val is None:
                    total_val = _int_or_none(contents.get("total_ids"))
                if total_val is None:
                    total_val = _int_or_none(contents.get("count"))
                contents["total"] = total_val if total_val is not None else NA
            if not contents.get("items"):
                missing.append(_missing("favorites.contents", contents.get("reason") or "empty", "收藏夹内容"))
            if info_sec == NA:
                missing.append(_missing("favorites.folder", info_reason or "not_found", "收藏夹信息"))
            data = {
                "uid": uid,
                "is_self": is_me,
                "folder_id": fid,
                "folder": info_sec,
                "contents": contents,
            }
            ok = bool(contents.get("status") == "ok" or info_sec != NA)
            err = None
            if not ok:
                r = (contents.get("reason") if isinstance(contents, dict) else None) or info_reason or "unavailable"
                err = {"code": r, "message": "收藏夹不可获取或为空"}
                if contents.get("reason") == "not_logged_in" or info_reason == "not_logged_in":
                    err["code"] = "not_logged_in"
            return self._envelope("bili-ro favorites", ok, data, variant_requested=variant,
                                  variants_used={"contents": used_cv}, missing=missing,
                                  warnings=warnings, error=err)
        # 收藏夹列表模式
        scope = "created" if variant in ("auto", "created") else variant
        if scope == "both":
            created = self._fav_list_folders(uid, "created", is_me)
            collected = self._fav_list_folders(uid, "collected", is_me)
            data = {"uid": uid, "is_self": is_me, "scope": "both",
                    "created": created, "collected": collected,
                    "count": int(created.get("count") or 0) + int(collected.get("count") or 0)}
            for k, sec in (("created", created), ("collected", collected)):
                if sec.get("status") != "ok":
                    missing.append(_missing(f"favorites.{k}", sec.get("reason") or "empty", k))
            ok = any(s.get("status") == "ok" for s in (created, collected))
            return self._envelope("bili-ro favorites", ok, data, variant_requested=variant,
                                  variants_used={"list": "created+collected"}, missing=missing,
                                  warnings=warnings,
                                  error=None if ok else {"code": created.get("reason") or "empty",
                                                         "message": NA})
        sec = self._fav_list_folders(uid, scope, is_me)
        data = {"uid": uid, "is_self": is_me, "scope": scope}
        data.update(sec)
        if sec.get("status") != "ok":
            missing.append(_missing("favorites", sec.get("reason") or "empty", "收藏夹"))
        return self._envelope("bili-ro favorites", sec.get("status") == "ok", data,
                              variant_requested=variant, variants_used={"list": scope},
                              missing=missing, warnings=warnings,
                              error=None if sec.get("status") == "ok" else
                              {"code": sec.get("reason") or "empty", "message": sec.get("message") or NA})

    # ------------------------------------------------------------------ #
    # 3.5) 登录账号只读视图：订阅追番 / 最近投币 / 最近点赞
    # ------------------------------------------------------------------ #
    @staticmethod
    def _norm_follow_bangumi(it: dict, full: bool = False) -> dict:
        """归一化 /x/space/bangumi/follow/list 的单个订阅条目（默认精简，--full 补充说明字段）。"""
        if not isinstance(it, dict):
            return {"season_id": NA, "title": NA, "value": NA}
        fs = _int_or_none(it.get("follow_status"))
        rating = it.get("rating") if isinstance(it.get("rating"), dict) else {}
        ne = it.get("new_ep") if isinstance(it.get("new_ep"), dict) else {}
        pub = it.get("publish") if isinstance(it.get("publish"), dict) else {}
        sid = it.get("season_id")
        mid = it.get("media_id")
        st = _int_or_none(it.get("season_type"))
        score = _num_or_none(rating.get("score"))
        rcount = _int_or_none(rating.get("count"))
        total_count = _int_or_none(it.get("total_count"))
        progress = it.get("progress")
        page_url = _fix_url(it.get("url") or it.get("short_url"))
        if not page_url and sid is not None:
            page_url = f"https://www.bilibili.com/bangumi/play/ss{sid}"
        out = {
            "season_id": sid if sid is not None else NA,
            "media_id": mid if mid is not None else NA,
            "title": _html_text(it.get("title")) or NA,
            "subtitle": _html_text(it.get("subtitle")) or NA,
            "season_type": st if st is not None else NA,
            "season_type_name": it.get("season_type_name") or NA,
            "cover": _fix_url(it.get("cover")) or NA,
            "url": page_url or NA,
            "follow_status": fs if fs is not None else NA,
            "follow_status_label": _FOLLOW_STATUS_LABELS.get(fs, NA) if fs is not None else NA,
            "progress": str(progress) if progress not in (None, "") else NA,
            "badge": it.get("badge") or NA,
            "is_finish": bool(_int_or_none(it.get("is_finish")) or 0),
            "total_count": total_count if total_count is not None else NA,
            "rating_score": score if score is not None else NA,
            "rating_count": rcount if rcount is not None else NA,
            "latest_ep": ne.get("index_show") or NA,
            "latest_ep_title": ne.get("long_title") or ne.get("title") or NA,
            "latest_ep_pub_time": ne.get("pub_time") or NA,
            "release_date": pub.get("release_date") or pub.get("pub_time") or NA,
        }
        if full:
            areas = []
            for a in (it.get("areas") or []) if isinstance(it.get("areas"), list) else []:
                if isinstance(a, dict) and a.get("name"):
                    areas.append(a.get("name"))
            st_raw = it.get("stat") if isinstance(it.get("stat"), dict) else {}
            series = it.get("series") if isinstance(it.get("series"), dict) else {}
            out.update({
                "badge_type": _int_or_none(it.get("badge_type")) if _int_or_none(it.get("badge_type")) is not None else NA,
                "season_status": _int_or_none(it.get("season_status")) if _int_or_none(it.get("season_status")) is not None else NA,
                "season_title": it.get("season_title") or NA,
                "is_started": bool(_int_or_none(it.get("is_started")) or 0),
                "is_play": bool(_int_or_none(it.get("is_play")) or 0),
                "can_watch": _int_or_none(it.get("can_watch")) if _int_or_none(it.get("can_watch")) is not None else NA,
                "areas": areas,
                "styles": it.get("styles") if isinstance(it.get("styles"), list) else [],
                "evaluate": _html_text(it.get("evaluate")) or NA,
                "stat": {k: (_int_or_none(st_raw.get(k)) if _int_or_none(st_raw.get(k)) is not None else NA)
                         for k in ("follow", "view", "danmaku", "reply", "coin", "favorite", "likes")} if st_raw else NA,
                "series": {"series_id": series.get("series_id") if series.get("series_id") is not None else NA,
                           "title": series.get("title") or NA,
                           "season_count": _int_or_none(series.get("season_count")) if _int_or_none(series.get("season_count")) is not None else NA}
                          if series else NA,
                "both_follow": bool(it.get("both_follow")),
                "is_new": _int_or_none(it.get("is_new")) if _int_or_none(it.get("is_new")) is not None else NA,
                "first_ep": _int_or_none(it.get("first_ep")) if _int_or_none(it.get("first_ep")) is not None else NA,
            })
        return out

    def bangumi(self, uid_arg=None, kind: str = "bangumi", status: str = "all",
                page: int = 1, page_size: int = 20, limit: int = 20,
                max_pages: int = 10, full: bool = False) -> dict:
        """查询用户订阅追番（type=1）/追剧（type=2）；缺省当前登录账号，可分页/状态筛选。"""
        kind_raw = str(kind if kind is not None else "bangumi").strip().lower()
        kind_map = {"bangumi": 1, "anime": 1, "1": 1, "番剧": 1, "追番": 1,
                    "cinema": 2, "movie": 2, "film": 2, "2": 2, "影视": 2, "追剧": 2}
        if kind_raw not in kind_map:
            raise ReadOnlyError("invalid_parameter", "bangumi --type 支持 bangumi(追番) | cinema(追剧/影视)")
        kind_id = kind_map[kind_raw]
        kind_name = _BANGUMI_TYPE_LABELS[kind_id]
        status_raw = str(status if status is not None else "all").strip().lower()
        status_map = {"all": 0, "0": 0, "want": 1, "1": 1, "watching": 2, "2": 2,
                      "watched": 3, "3": 3, "想看": 1, "在看": 2, "看过": 3}
        if status_raw not in status_map:
            raise ReadOnlyError("invalid_parameter", "bangumi --status 支持 all(0)|want(1)|watching(2)|watched(3)")
        status_id = status_map[status_raw]
        status_name = {0: "all", 1: "want", 2: "watching", 3: "watched"}[status_id]
        try:
            page = max(1, int(page))
            page_size = max(1, min(int(page_size), 30))
            limit = max(1, min(int(limit), 200))
            max_pages = max(1, min(int(max_pages), 20))
        except (TypeError, ValueError) as e:
            raise ReadOnlyError("invalid_parameter", "分页/条数参数必须为整数") from e
        try:
            uid, is_me, _ = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            data = {"uid": NA, "is_self": False, "type": kind_name, "type_id": kind_id,
                    "follow_status": status_name, "follow_status_id": status_id,
                    "status": "error", "value": NA, "reason": e.reason, "message": e.message,
                    "page": page, "page_size": page_size, "pages_fetched": 0,
                    "total": NA, "count": 0, "has_more": False, "truncated": False, "items": []}
            return self._envelope("bili-ro bangumi", False, data, variant_requested=None,
                                  variants_used={}, missing=[_missing("bangumi", e.reason, "订阅追番")],
                                  warnings=[], error=e.as_dict())
        items: list[dict] = []
        total = None
        pages_fetched = 0
        pn = page
        has_more = False
        warnings: list[str] = []
        while pages_fetched < max_pages:
            try:
                d = self._get("/x/space/bangumi/follow/list", {
                    "vmid": uid, "type": kind_id, "follow_status": status_id,
                    "pn": pn, "ps": page_size,
                })
            except ReadOnlyError as e:
                if pages_fetched == 0:
                    data = {"uid": uid, "is_self": is_me, "type": kind_name, "type_id": kind_id,
                            "follow_status": status_name, "follow_status_id": status_id,
                            "status": "error", "value": NA, "reason": e.reason, "message": e.message,
                            "page": page, "page_size": page_size, "pages_fetched": 0,
                            "total": NA, "count": 0, "has_more": False, "truncated": False, "items": []}
                    return self._envelope("bili-ro bangumi", False, data, variant_requested=None,
                                          variants_used={"list": "follow_list"},
                                          missing=[_missing("bangumi", e.reason, "订阅追番")],
                                          warnings=warnings, error=e.as_dict())
                warnings.append(f"第 {pn} 页获取失败: {e.reason}")
                has_more = True
                break
            pages_fetched += 1
            if not isinstance(d, dict):
                warnings.append("订阅接口返回格式异常")
                has_more = True
                break
            t = _int_or_none(d.get("total"))
            if t is not None:
                total = t
            batch = d.get("list") if isinstance(d.get("list"), list) else []
            if not batch:
                break
            stopped_mid = False
            for it in batch:
                if len(items) >= limit:
                    stopped_mid = True
                    break
                if isinstance(it, dict):
                    items.append(self._norm_follow_bangumi(it, full))
            if stopped_mid:
                has_more = True
                break
            if len(batch) < page_size:
                break
            if total is not None and pn * page_size >= total:
                break
            if len(items) >= limit:
                has_more = True
                break
            pn += 1
        else:
            # 到达 --max-pages 上限：若已知 total 且已取到末尾则不算截断
            if not (total is not None and pn * page_size >= total):
                has_more = True
        if has_more:
            warnings.append(f"结果未取完：已取 {len(items)} 条（页 {page} 起，共翻 {pages_fetched} 页）；"
                            "可提高 --limit/--max-pages 继续获取")
        data = {"uid": uid, "is_self": is_me, "type": kind_name, "type_id": kind_id,
                "follow_status": status_name, "follow_status_id": status_id,
                "page": page, "page_size": page_size, "pages_fetched": pages_fetched,
                "total": total if total is not None else NA, "count": len(items),
                "has_more": bool(has_more), "truncated": bool(has_more), "items": items}
        if not items:
            msg = "当前筛选条件下没有订阅记录" if is_me else "对方没有符合条件的公开订阅记录（未公开或没有）"
            data.update({"status": "empty", "value": NA, "reason": "empty", "message": msg})
        else:
            data["status"] = "ok"
        return self._envelope("bili-ro bangumi", True, data, variant_requested=None,
                              variants_used={"list": "follow_list"}, missing=[],
                              warnings=warnings, error=None)

    @staticmethod
    def _norm_recent_video(it: dict, kind: str, full: bool = False) -> dict:
        """归一化最近投币/最近点赞视频条目；kind=coins|likes。"""
        if not isinstance(it, dict):
            return {"bvid": NA, "title": NA, "value": NA}
        up = it.get("owner") if isinstance(it.get("owner"), dict) else {}
        st = it.get("stat") if isinstance(it.get("stat"), dict) else {}
        bvid = it.get("bvid") or NA
        aid = _int_or_none(it.get("aid"))
        dur = _int_or_none(it.get("duration"))
        if bvid != NA:
            url = f"https://www.bilibili.com/video/{bvid}"
        elif aid is not None:
            url = f"https://www.bilibili.com/video/av{aid}"
        else:
            url = NA
        stat = NA
        if st:
            stat = {k: (_int_or_none(st.get(k)) if _int_or_none(st.get(k)) is not None else NA)
                    for k in ("view", "like", "coin", "favorite", "danmaku", "reply")}
        out = {
            "bvid": bvid,
            "aid": aid if aid is not None else NA,
            "title": _html_text(it.get("title")) or NA,
            "url": url,
            "cover": _fix_url(it.get("pic")) or NA,
            "duration": dur if dur is not None else NA,
            "duration_text": fmt_duration(dur),
            "upper": {"mid": _int_or_none(up.get("mid")) if _int_or_none(up.get("mid")) is not None else NA,
                      "name": up.get("name") or NA} if up else NA,
            "pub_time": _ts_text(it.get("pubdate")),
            "stat": stat,
        }
        if kind == "coins":
            cg = _int_or_none(it.get("coins"))
            out["coins_given"] = cg if cg is not None else NA
            out["coined_at"] = _ts_text(it.get("time"))
        if full:
            out.update({
                "tname": it.get("tname") or NA,
                "desc": _html_text(it.get("desc")) or "",
                "video_ctime": _ts_text(it.get("ctime")),
                "cid": _int_or_none(it.get("cid")) if _int_or_none(it.get("cid")) is not None else NA,
                "resource_type": it.get("resource_type") or NA,
                "short_link": it.get("short_link_v2") or NA,
            })
            if up:
                out["owner_face"] = _fix_url(up.get("face")) or NA
            if st:
                out["stat_full"] = dict(st)
        return out

    def _recent_activity(self, kind: str, uid_arg=None, limit: int = 20, full: bool = False) -> dict:
        if kind not in ("coins", "likes"):
            raise ReadOnlyError("invalid_parameter", f"未知动态列表类型: {kind}")
        endpoint = "/x/space/coin/video" if kind == "coins" else "/x/space/like/video"
        source_label = "coin_video" if kind == "coins" else "like_video"
        label = _ACTIVITY_KIND_LABELS[kind]
        try:
            limit = max(1, min(int(limit), 100))
        except (TypeError, ValueError) as e:
            raise ReadOnlyError("invalid_parameter", "--limit 必须为整数") from e
        try:
            uid, is_me, _ = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            data = {"uid": NA, "is_self": False, "status": "error", "value": NA,
                    "reason": e.reason, "message": e.message, "count": 0, "available": NA,
                    "has_more": False, "truncated": False, "items": []}
            return self._envelope(f"bili-ro {kind}", False, data, variant_requested=None,
                                  variants_used={}, missing=[_missing(kind, e.reason, label)],
                                  warnings=[], error=e.as_dict())
        try:
            d = self._get(endpoint, {"vmid": uid})
        except ReadOnlyError as e:
            data = {"uid": uid, "is_self": is_me, "status": "error", "value": NA,
                    "reason": e.reason, "message": e.message, "count": 0, "available": NA,
                    "has_more": False, "truncated": False, "items": []}
            return self._envelope(f"bili-ro {kind}", False, data, variant_requested=None,
                                  variants_used={}, missing=[_missing(kind, e.reason, label)],
                                  warnings=[], error=e.as_dict())
        raw: list = []
        warnings: list[str] = []
        if isinstance(d, list):
            raw = [x for x in d if isinstance(x, dict)]
        elif isinstance(d, dict) and isinstance(d.get("list"), list):
            raw = [x for x in d.get("list") if isinstance(x, dict)]
        elif isinstance(d, dict) and d:
            warnings.append("接口返回格式异常（未找到列表字段）")
        available = len(raw)
        items = [self._norm_recent_video(x, kind, full) for x in raw[:limit]]
        has_more = available > len(items)
        if kind == "likes":
            warnings.append("B站点赞接口不返回点赞时间；items 保持接口返回顺序")
        if has_more:
            warnings.append(f"该接口固定返回最近列表、不支持翻页；已本地截断到前 {len(items)} 条（可用 --limit 调整）")
        data = {"uid": uid, "is_self": is_me, "status": "ok" if items else "empty",
                "count": len(items), "available": available, "has_more": has_more,
                "truncated": has_more, "items": items}
        if not items:
            if is_me:
                msg = "你还没有投币记录" if kind == "coins" else "你还没有点赞记录"
            else:
                what = "最近投币的视频" if kind == "coins" else "最近点赞的视频"
                msg = f"对方没有公开{what}（未公开或没有）"
            data.update({"value": NA, "message": msg, "reason": "empty"})
        return self._envelope(f"bili-ro {kind}", True, data, variant_requested=None,
                              variants_used={"list": source_label}, missing=[],
                              warnings=warnings, error=None)

    def coins(self, uid_arg=None, limit: int = 20, full: bool = False) -> dict:
        """登录账号（或指定公开用户）最近投币的视频；接口固定最近列表。"""
        return self._recent_activity("coins", uid_arg, limit, full)

    def likes(self, uid_arg=None, limit: int = 20, full: bool = False) -> dict:
        """登录账号（或指定公开用户）最近点赞的视频；接口固定最近列表且无点赞时间。"""
        return self._recent_activity("likes", uid_arg, limit, full)

    # ------------------------------------------------------------------ #
    # 3b) 播放数与关注/粉丝视图
    # ------------------------------------------------------------------ #
    @staticmethod
    def _norm_relation_user(it: dict, full: bool = False) -> dict:
        """关系列表用户条目：默认只保留昵称/UID/签名（控制 token），--full 展开。"""
        if not isinstance(it, dict):
            return {"uid": NA, "name": NA, "sign": NA}
        uid = _int_or_none(it.get("mid"))
        if uid is None:
            uid = _int_or_none(it.get("uid"))
        name = _html_text(it.get("uname") or it.get("name")) or NA
        sign = _html_text(it.get("sign")) or NA
        out = {"uid": uid if uid is not None else NA, "name": name, "sign": sign}
        if not full:
            return out
        attr = _int_or_none(it.get("attribute"))
        sp = _int_or_none(it.get("special"))
        mtime = _norm_epoch(it.get("mtime"))
        follow_time = it.get("follow_time")
        out.update({
            "face": _fix_url(it.get("face")) or NA,
            "attribute": attr if attr is not None else NA,
            "relation": _RELATION_ATTRIBUTE_LABELS.get(attr, NA) if attr is not None else NA,
            "special": bool(sp) if sp is not None else False,
            "tag": [str(x) for x in it.get("tag")] if isinstance(it.get("tag"), list) else [],
            "mtime": mtime if mtime is not None else NA,
            "mtime_text": _ts_text(mtime) if mtime is not None else NA,
            "follow_time": follow_time if follow_time not in (None, "") else NA,
            "live": bool(_int_or_none(it.get("live")) or 0),
        })
        ov = it.get("official_verify")
        if isinstance(ov, dict):
            ov_type = _int_or_none(ov.get("type"))
            out["official_verify"] = {
                "type": ov_type if ov_type is not None else NA,
                "desc": str(ov.get("desc") or "") or NA,
            }
        else:
            out["official_verify"] = NA
        out["vip"] = BiliRO._parse_vip(it.get("vip")) if it.get("vip") is not None else NA
        return out

    @staticmethod
    def _relation_paging_args(page, page_size, limit, max_pages) -> tuple[int, int, int, int]:
        try:
            return (max(1, int(page)), max(1, min(int(page_size), 50)),
                    max(1, min(int(limit), 500)), max(1, min(int(max_pages), 50)))
        except (TypeError, ValueError) as e:
            raise ReadOnlyError("invalid_parameter", "分页参数必须为整数") from e

    @staticmethod
    def _relation_error_data(e: ReadOnlyError, uid, is_self: bool, meta: dict | None = None) -> dict:
        data = {"uid": uid, "is_self": bool(is_self), "status": "error", "value": NA,
                "reason": e.reason, "message": e.message, "count": 0,
                "has_more": False, "truncated": False, "items": []}
        if meta:
            data.update(meta)
        return data

    def _collect_relation_pages(self, fetch, *, page: int, page_size: int, limit: int,
                                max_pages: int, total: int | None = None,
                                full: bool = False) -> dict:
        """按页读取关系列表；兼容 data=list（tag）与 data={list,total}（其他）。

        不信任“空页=到底”：若接口提前返回空页但 total 尚未取完（他人关注
        列表常见），停止翻页并标记 early_empty/has_more，由调用方给 warning。
        """
        items: list[dict] = []
        warnings: list[str] = []
        pages_fetched = 0
        pn = page
        has_more = False
        early_empty = False
        while pages_fetched < max_pages:
            try:
                d = fetch(pn)
            except ReadOnlyError as e:
                if pages_fetched == 0:
                    raise
                warnings.append(f"第 {pn} 页获取失败（{e.reason}），保留已取 {len(items)} 条")
                has_more = True
                break
            pages_fetched += 1
            if isinstance(d, list):
                batch = d
                t = None
            elif isinstance(d, dict):
                raw = d.get("list")
                batch = raw if isinstance(raw, list) else []
                t = _int_or_none(d.get("total"))
            else:
                if pages_fetched == 1:
                    raise ReadOnlyError("invalid_response", "关系列表接口返回格式异常")
                warnings.append("接口返回格式异常，保留已取条目")
                has_more = True
                break
            if t is not None:
                total = t
            if not batch:
                if total is not None and len(items) < total:
                    early_empty = True
                    has_more = True
                break
            stopped_mid = False
            for it in batch:
                if len(items) >= limit:
                    stopped_mid = True
                    break
                if isinstance(it, dict):
                    items.append(self._norm_relation_user(it, full))
            if stopped_mid:
                has_more = True
                break
            if total is not None and pn * page_size >= total:
                break
            if len(batch) < page_size:
                if total is not None and len(items) < total:
                    early_empty = True
                    has_more = True
                break
            if len(items) >= limit:
                has_more = True
                break
            pn += 1
        else:
            if not (total is not None and pn * page_size >= total):
                has_more = True
        return {"items": items, "total": total, "pages_fetched": pages_fetched,
                "has_more": has_more, "early_empty": early_empty, "warnings": warnings}

    def upstat(self, uid_arg=None, full: bool = False) -> dict:
        """指定账号空间播放数（archive.view）/专栏阅读（article.view）/获赞数（likes）。"""
        cmd = "bili-ro upstat"
        base = {"play_count": NA, "article_view": NA, "likes": NA}

        def _fail(e: ReadOnlyError, uid_val=NA, is_self_val=False):
            data = self._relation_error_data(e, uid_val, is_self_val, base)
            return self._envelope(cmd, False, data, variants_used={"stats": "upstat"},
                                  missing=[_missing("upstat", e.reason, "播放数")],
                                  warnings=[], error=e.as_dict())
        try:
            uid, is_me, nav = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            return _fail(e)
        try:
            d = self._get("/x/space/upstat", {"mid": uid})
        except ReadOnlyError as e:
            return _fail(e, uid, is_me)
        if not isinstance(d, dict) or not d:
            logged = bool(nav.get("isLogin"))
            e = ReadOnlyError(
                "not_logged_in" if not logged else "permission_denied",
                "播放数接口需要登录 Cookie（未登录时返回空数据）" if not logged
                else "播放数接口返回空数据（可能登录态失效或权限不足）",
            )
            return _fail(e, uid, is_me)
        archive = d.get("archive") if isinstance(d.get("archive"), dict) else {}
        article = d.get("article") if isinstance(d.get("article"), dict) else {}
        view = _int_or_none(archive.get("view"))
        article_view = _int_or_none(article.get("view"))
        likes = _int_or_none(d.get("likes"))
        data = {"uid": uid, "is_self": is_me, "status": "ok",
                "play_count": view if view is not None else NA,
                "article_view": article_view if article_view is not None else NA,
                "likes": likes if likes is not None else NA}
        if full:
            data["archive"] = archive
            data["article"] = article
            data["sources"] = {"play_count": "archive.view", "article_view": "article.view",
                               "likes": "likes"}
        missing = []
        for key, val, label in (("play_count", view, "播放数"),
                                ("article_view", article_view, "专栏阅读"),
                                ("likes", likes, "获赞数")):
            if val is None:
                missing.append(_missing(key, "empty", label))
        return self._envelope(cmd, True, data, variants_used={"stats": "upstat"},
                              missing=missing, warnings=[], error=None)

    def followings(self, uid_arg=None, group: str = "all", sort: str | None = None,
                   page: int = 1, page_size: int = 20, limit: int = 20,
                   max_pages: int = 10, full: bool = False) -> dict:
        """关注列表：全部关注/特别关注/悄悄关注/默认分组；本人全部关注支持最近/最常访问。"""
        cmd = "bili-ro followings"
        g = _RELATION_GROUP_ALIASES.get(str(group or "all").strip().lower())
        if not g:
            raise ReadOnlyError("invalid_parameter", "--group 支持 all|special|whisper|default")
        if g == "all":
            s = _RELATION_SORT_ALIASES.get(str(sort or "recent").strip().lower())
            if not s:
                raise ReadOnlyError("invalid_parameter", "--sort 支持 recent（最近关注）|frequent（最常访问）")
        else:
            if sort not in (None, ""):
                raise ReadOnlyError("invalid_parameter", "--sort 仅用于 --group all（最近关注/最常访问）")
            s = None
        page, page_size, limit, max_pages = self._relation_paging_args(page, page_size, limit, max_pages)
        label = _RELATION_GROUP_LABELS[g]
        base_meta: dict = {"group": g, "group_label": label, "page": page, "page_size": page_size}
        if s:
            base_meta["sort"] = s
            base_meta["sort_label"] = _RELATION_SORT_LABELS[s]
        try:
            uid, is_me, nav = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            data = self._relation_error_data(e, NA, False, {**base_meta, "pages_fetched": 0, "total": NA})
            return self._envelope(cmd, False, data, variants_used={},
                                  missing=[_missing(g, e.reason, label)], warnings=[], error=e.as_dict())
        if g != "all" and not is_me:
            logged = bool(nav.get("isLogin"))
            e = ReadOnlyError(
                "not_logged_in" if not logged else "login_only",
                f"未登录；{label}仅当前登录账号可查看" if not logged
                else f"{label}仅当前登录账号可查看（B站不提供他人分组列表）",
            )
            data = self._relation_error_data(e, uid, False, {**base_meta, "pages_fetched": 0, "total": NA})
            return self._envelope(cmd, False, data, variants_used={},
                                  missing=[_missing(g, e.reason, label)], warnings=[], error=e.as_dict())
        if g == "all" and s == "frequent" and not is_me:
            e = ReadOnlyError("login_only", "最常访问分类仅当前登录账号可查看；查看他人关注请用 --sort recent")
            data = self._relation_error_data(e, uid, False, {**base_meta, "pages_fetched": 0, "total": NA})
            return self._envelope(cmd, False, data, variants_used={},
                                  missing=[_missing("sort", e.reason, "最常访问")], warnings=[], error=e.as_dict())
        variants = {"list": "followings"}

        def _fail(e: ReadOnlyError):
            data = self._relation_error_data(e, uid, is_me, {**base_meta, "pages_fetched": 0, "total": NA})
            return self._envelope(cmd, False, data, variants_used=variants,
                                  missing=[_missing(g, e.reason, label)], warnings=[], error=e.as_dict())
        pre_warnings: list[str] = []
        total: int | None = None
        if g == "all":
            base_meta["available_sorts"] = ["recent", "frequent"] if is_me else ["recent"]
            params_base = {"vmid": uid, "ps": page_size, "order": "desc"}
            if s == "frequent":
                params_base["order_type"] = "attention"
            try:
                res = self._collect_relation_pages(
                    lambda pn: self._get("/x/relation/followings", {**params_base, "pn": pn}),
                    page=page, page_size=page_size, limit=limit, max_pages=max_pages, full=full)
            except ReadOnlyError as e:
                return _fail(e)
        elif g in _RELATION_TAG_IDS:
            variants = {"list": "tag"}
            tag_id = _RELATION_TAG_IDS[g]
            try:
                tags_raw = self._get("/x/relation/tags", {})
            except ReadOnlyError as e:
                return _fail(e)
            tag_list = (tags_raw if isinstance(tags_raw, list) else
                        tags_raw.get("list") if isinstance(tags_raw, dict) and isinstance(tags_raw.get("list"), list)
                        else [])
            tag_meta = next((x for x in tag_list if isinstance(x, dict)
                             and _int_or_none(x.get("tagid")) == tag_id), None)
            total = _int_or_none(tag_meta.get("count")) if tag_meta else 0
            if not tag_meta or total == 0:
                data = {"uid": uid, "is_self": is_me, **base_meta,
                        "pages_fetched": 0, "total": 0, "count": 0,
                        "has_more": False, "truncated": False, "status": "empty",
                        "value": NA, "reason": "empty",
                        "message": "特别关注分组暂无成员" if g == "special" else "默认分组暂无成员",
                        "items": []}
                return self._envelope(cmd, True, data, variants_used=variants,
                                      missing=[], warnings=[], error=None)
            try:
                res = self._collect_relation_pages(
                    lambda pn: self._get("/x/relation/tag", {"tagid": tag_id, "pn": pn, "ps": page_size}),
                    page=page, page_size=page_size, limit=limit, max_pages=max_pages,
                    total=total, full=full)
            except ReadOnlyError as e:
                return _fail(e)
        else:
            variants = {"list": "whispers"}
            try:
                st = self._get("/x/relation/stat", {"vmid": uid})
                if isinstance(st, dict):
                    total = _int_or_none(st.get("whisper"))
            except ReadOnlyError as e:
                pre_warnings.append(f"悄悄关注数获取失败（{e.reason}），总量可能不准确")
            try:
                res = self._collect_relation_pages(
                    lambda pn: self._get("/x/relation/whispers",
                                         {"pn": pn, "ps": page_size, "order": "desc",
                                          "order_type": "attention"}),
                    page=page, page_size=page_size, limit=limit, max_pages=max_pages,
                    total=total, full=full)
            except ReadOnlyError as e:
                return _fail(e)
        items = res["items"]
        total = res["total"]
        has_more = bool(res["has_more"])
        warnings = pre_warnings + list(res["warnings"])
        if has_more:
            if res["early_empty"]:
                total_txt = total if total is not None else NA
                warnings.append(f"接口提前返回空页：已取 {len(items)} 条 / 总数 {total_txt}"
                                "（B站可能限制查看他人列表或当前页超出可见范围）；无法继续翻页")
            else:
                warnings.append(f"结果未取完：已取 {len(items)} 条；可提高 --limit/--max-pages 继续获取")
        data = {"uid": uid, "is_self": is_me, **base_meta,
                "pages_fetched": res["pages_fetched"],
                "total": total if total is not None else NA,
                "count": len(items), "has_more": has_more, "truncated": has_more,
                "status": "ok" if items else "empty", "items": items}
        if not items:
            if g == "all":
                msg = ("当前登录账号没有关注记录" if is_me
                       else "对方没有公开关注记录（未公开或没有）")
            elif g == "special":
                msg = "特别关注分组暂无成员"
            elif g == "default":
                msg = "默认分组暂无成员"
            else:
                msg = "当前登录账号没有悄悄关注记录（B站该功能可能已下线或确实为空）"
            if res["early_empty"]:
                total_txt = total if total is not None else NA
                msg = f"当前页未返回{label}条目（共 {total_txt} 条，可能超出 B站可见范围）；可改用 --page 1 重试"
            data.update({"value": NA, "message": msg, "reason": "empty"})
        return self._envelope(cmd, True, data, variants_used=variants,
                              missing=[], warnings=warnings, error=None)

    def followers(self, uid_arg=None, page: int = 1, page_size: int = 20,
                  limit: int = 20, max_pages: int = 10, full: bool = False) -> dict:
        """粉丝列表：支持本人/公开账号，隐私隐藏返回隐私错误（22118）。"""
        cmd = "bili-ro followers"
        page, page_size, limit, max_pages = self._relation_paging_args(page, page_size, limit, max_pages)
        meta = {"page": page, "page_size": page_size, "pages_fetched": 0, "total": NA}
        try:
            uid, is_me, _ = self._resolve_uid(uid_arg)
        except ReadOnlyError as e:
            data = self._relation_error_data(e, NA, False, meta)
            return self._envelope(cmd, False, data, variants_used={"list": "followers"},
                                  missing=[_missing("followers", e.reason, "粉丝列表")],
                                  warnings=[], error=e.as_dict())
        try:
            res = self._collect_relation_pages(
                lambda pn: self._get("/x/relation/followers",
                                     {"vmid": uid, "pn": pn, "ps": page_size, "order": "desc"}),
                page=page, page_size=page_size, limit=limit, max_pages=max_pages, full=full)
        except ReadOnlyError as e:
            data = self._relation_error_data(e, uid, is_me, meta)
            return self._envelope(cmd, False, data, variants_used={"list": "followers"},
                                  missing=[_missing("followers", e.reason, "粉丝列表")],
                                  warnings=[], error=e.as_dict())
        items = res["items"]
        total = res["total"]
        has_more = bool(res["has_more"])
        warnings = list(res["warnings"])
        if has_more:
            if res["early_empty"]:
                total_txt = total if total is not None else NA
                warnings.append(f"接口提前返回空页：已取 {len(items)} 条 / 总数 {total_txt}"
                                "（B站可能限制查看他人列表或当前页超出可见范围）；无法继续翻页")
            else:
                warnings.append(f"结果未取完：已取 {len(items)} 条；可提高 --limit/--max-pages 继续获取")
        data = {"uid": uid, "is_self": is_me, "page": page, "page_size": page_size,
                "pages_fetched": res["pages_fetched"],
                "total": total if total is not None else NA,
                "count": len(items), "has_more": has_more, "truncated": has_more,
                "status": "ok" if items else "empty", "items": items}
        if not items:
            msg = ("当前登录账号还没有粉丝" if is_me
                   else "对方没有公开粉丝记录（未公开或没有）")
            if res["early_empty"]:
                total_txt = total if total is not None else NA
                msg = f"当前页未返回粉丝条目（共 {total_txt} 条，可能超出 B站可见范围）；可改用 --page 1 重试"
            data.update({"value": NA, "message": msg, "reason": "empty"})
        return self._envelope(cmd, True, data, variants_used={"list": "followers"},
                              missing=[], warnings=warnings, error=None)

    # ------------------------------------------------------------------ #
    # 3.5) messages（消息中心：只读，不标记已读 / 不更新游标）
    # ------------------------------------------------------------------ #
    @staticmethod
    def _msg_paging_args(limit, max_pages) -> tuple[int, int]:
        lim = _int_or_none(limit)
        mp = _int_or_none(max_pages)
        if lim is None or lim < 1:
            raise ReadOnlyError("invalid_parameter", "--limit 必须为正整数")
        if lim > 100:
            raise ReadOnlyError("invalid_parameter", "--limit 上限 100")
        if mp is None or mp < 1:
            raise ReadOnlyError("invalid_parameter", "--max-pages 必须为正整数")
        if mp > 20:
            raise ReadOnlyError("invalid_parameter", "--max-pages 上限 20")
        return lim, mp

    def _require_login(self) -> tuple[int, dict]:
        try:
            uid, _, nav = self._resolve_uid(None)
            return uid, nav
        except ReadOnlyError as e:
            if e.reason == "not_logged_in":
                raise ReadOnlyError("not_logged_in",
                                    "消息中心仅当前登录账号可查看；未登录或登录态失效，请先完成 Cookie/扫码登录") from e
            raise

    def _fetch_user_cards(self, uids) -> tuple[dict, str | None]:
        uniq: list[int] = []
        seen = set()
        for u in uids:
            iu = _int_or_none(u)
            if iu is not None and iu not in seen:
                seen.add(iu)
                uniq.append(iu)
        if not uniq:
            return {}, None
        try:
            d = self._get("/x/polymer/pc-electron/v1/user/cards",
                          {"uids": ",".join(str(x) for x in uniq), "build": 0, "mobi_app": "web"})
        except ReadOnlyError as e:
            return {}, f"用户名片批量解析失败（{e.reason}），部分会话昵称可能缺失"
        except Exception as e:
            return {}, f"用户名片批量解析失败（{type(e).__name__}），部分会话昵称可能缺失"
        cards: dict = {}
        if isinstance(d, dict):
            inner = d.get("cards")
            if isinstance(inner, dict):
                cards = inner
            elif isinstance(inner, list):
                for c in inner:
                    if isinstance(c, dict) and c.get("mid") is not None:
                        cards[str(c.get("mid"))] = c
            else:
                cards = {str(k): v for k, v in d.items() if isinstance(v, dict)}
        return cards, None

    def _messages_unread(self, my_uid: int, full: bool = False) -> dict:
        cmd = "bili-ro messages unread"
        label = _MSG_SECTION_LABELS["unread"]
        feed = self._get("/x/msgfeed/unread", {"build": 0, "mobi_app": "web"})
        feed = feed if isinstance(feed, dict) else {}
        warnings: list[str] = []
        missing: list[dict] = []
        chat_raw: dict = {}
        group_raw: dict = {}
        try:
            d = self._get(VC_HOST + "/session_svr/v1/session_svr/single_unread",
                          {"unread_type": 0, "show_unfollow_list": 1, "show_dustbin": 1,
                           "build": 0, "mobi_app": "web"})
            chat_raw = d if isinstance(d, dict) else {}
        except ReadOnlyError as e:
            warnings.append(f"私信未读数获取失败（{e.reason}）")
            missing.append(_missing("chat_unread", e.reason, "私信未读"))
        try:
            d2 = self._get(VC_HOST + "/session_svr/v1/session_svr/my_group_unread",
                           {"build": 0, "mobi_app": "web"})
            group_raw = d2 if isinstance(d2, dict) else {}
        except ReadOnlyError as e:
            warnings.append(f"粉丝团未读数获取失败（{e.reason}）")
            missing.append(_missing("group_unread", e.reason, "粉丝团未读"))
        data = {"uid": my_uid, "section": "unread", "section_label": label, "status": "ok"}
        for k in ("reply", "at", "like", "recv_like", "recv_reply", "sys_msg", "chat",
                  "coin", "danmu", "favorite", "up"):
            v = _int_or_none(feed.get(k))
            data[k] = v if v is not None else 0
        for k in ("follow_unread", "unfollow_unread", "biz_msg_follow_unread", "biz_msg_unfollow_unread",
                  "unfollow_push_msg", "dustbin_unread", "dustbin_push_msg", "custom_unread"):
            if k in chat_raw:
                v = _int_or_none(chat_raw.get(k))
                data[k] = v if v is not None else NA
            else:
                data[k] = NA
        v = _int_or_none(group_raw.get("unread_count"))
        data["group_unread"] = v if v is not None else NA
        if full:
            data["raw"] = {"feed": feed, "chat": chat_raw, "group": group_raw}
        return self._envelope(cmd, True, data,
                              variants_used={"feed": "msgfeed_unread", "chat": "single_unread",
                                             "group": "my_group_unread"},
                              missing=missing, warnings=warnings, error=None)

    def _messages_my_sessions(self, my_uid: int, limit: int, max_pages: int,
                              cursor, full: bool = False) -> dict:
        cmd = "bili-ro messages my"
        label = _MSG_SECTION_LABELS["my"]
        cp = _digits_cursor(cursor)
        raw: list = []
        pages = 0
        exhausted = False
        has_more_api = False
        while pages < max_pages and len(raw) < limit:
            remaining = limit - len(raw)
            size = min(100, max(1, remaining))
            params = {"session_type": 1, "group_fold": 1, "unfollow_fold": 0, "sort_rule": 2,
                      "size": size, "build": 0, "mobi_app": "web"}
            if cp is not None:
                params["end_ts"] = cp
            d = self._get(VC_HOST + "/session_svr/v1/session_svr/get_sessions", params)
            d = d if isinstance(d, dict) else {}
            pages += 1
            page = d.get("session_list")
            page = page if isinstance(page, list) else []
            if not page:
                exhausted = True
                break
            raw.extend([x for x in page if isinstance(x, dict)])
            has_more_api = bool(d.get("has_more"))
            last = page[-1] if isinstance(page[-1], dict) else {}
            last_ts = last.get("session_ts")
            if not has_more_api or last_ts is None:
                exhausted = True
                break
            cp = str(last_ts)
        items_raw = raw[:limit]
        has_more = bool(items_raw) and (len(raw) > limit or (not exhausted and (has_more_api or len(raw) >= limit)))
        next_cursor = None
        if has_more:
            lts = items_raw[-1].get("session_ts") if isinstance(items_raw[-1], dict) else None
            if lts is not None:
                next_cursor = str(lts)
            else:
                has_more = False
        uids = []
        for x in items_raw:
            if not isinstance(x, dict):
                continue
            st = _int_or_none(x.get("session_type"))
            st = st if st is not None else 1
            sys_t = _int_or_none(x.get("system_msg_type")) or 0
            acc = x.get("account_info") if isinstance(x.get("account_info"), dict) else {}
            if st == 1 and not sys_t and not acc.get("name"):
                uids.append(x.get("talker_id"))
        cards, card_warn = self._fetch_user_cards(uids)
        warnings = [card_warn] if card_warn else []
        items = [_norm_session(x, cards, full) for x in items_raw if isinstance(x, dict)]
        data = {"uid": my_uid, "section": "my", "section_label": label, "mode": "sessions",
                "status": "ok" if items else "empty", "count": len(items),
                "has_more": has_more, "truncated": has_more, "next_cursor": next_cursor,
                "pages_fetched": pages, "items": items}
        missing = []
        if not items:
            data.update({"value": NA, "reason": "empty", "message": "当前登录账号暂无消息会话"})
            missing.append(_missing("my", "empty", "我的消息"))
        elif has_more:
            warnings.append(f"结果未取完：已取 {len(items)} 条；可传 --cursor {next_cursor} 或提高 --limit/--max-pages 继续获取")
        names_used = "user_cards" if cards else ("unavailable" if uids else "none")
        return self._envelope(cmd, True, data,
                              variants_used={"list": "get_sessions", "names": names_used},
                              missing=missing, warnings=warnings, error=None)

    def _lookup_session_name(self, tid: int) -> tuple[str, str]:
        """按 talker_id 在最近会话列表里补查系统会话名称（用户名片接口不覆盖系统账号）。"""
        cp = None
        for _ in range(2):
            params = {"session_type": 1, "group_fold": 1, "unfollow_fold": 0, "sort_rule": 2,
                      "size": 100, "build": 0, "mobi_app": "web"}
            if cp is not None:
                params["end_ts"] = cp
            try:
                d = self._get(VC_HOST + "/session_svr/v1/session_svr/get_sessions", params)
            except ReadOnlyError:
                break
            d = d if isinstance(d, dict) else {}
            page = d.get("session_list")
            page = page if isinstance(page, list) else []
            for x in page:
                if isinstance(x, dict) and _int_or_none(x.get("talker_id")) == tid:
                    acc = x.get("account_info") if isinstance(x.get("account_info"), dict) else {}
                    nm = _html_text(acc.get("name") or x.get("group_name") or "")
                    face = _fix_url(acc.get("pic_url") or x.get("group_cover") or "")
                    if nm:
                        return nm, face
            last = page[-1] if page and isinstance(page[-1], dict) else {}
            last_ts = last.get("session_ts")
            if not d.get("has_more") or last_ts is None:
                break
            cp = str(last_ts)
        return "", ""

    def _messages_my_chat(self, my_uid: int, talker_id, dialog_type, limit: int, max_pages: int,
                          cursor, full: bool = False) -> dict:
        cmd = "bili-ro messages my"
        label = _MSG_SECTION_LABELS["my"]
        tid = _digits_uid(talker_id)
        dt = _int_or_none(dialog_type)
        if dt is None:
            dt = 1
        if dt not in (1, 2):
            raise ReadOnlyError("invalid_parameter", "--dialog-type 仅支持 1（单聊）或 2（粉丝团）")
        cp = _digits_cursor(cursor, "--cursor（end_seqno）")
        cards, card_warn = self._fetch_user_cards([tid] if dt == 1 else [])
        card = _card_lookup(cards, tid) if dt == 1 else {}
        nr = card.get("name_render") if isinstance(card.get("name_render"), str) else ""
        tname = _html_text(card.get("name") or nr or "") or NA
        tface = _fix_url(card.get("face") or "") if card else ""
        warnings: list[str] = [card_warn] if card_warn else []
        if dt == 1 and tname == NA and not card:
            fb_name, fb_face = self._lookup_session_name(tid)
            if fb_name:
                tname, tface = fb_name, fb_face or tface
        if dt == 1 and tname == NA and not card_warn:
            warnings.append("未能解析该会话昵称（可能是粉丝团或不在最近会话；可先用 messages my 查看会话列表）")
        raw: list = []
        pages = 0
        exhausted = False
        has_more_api = False
        while pages < max_pages and len(raw) < limit:
            remaining = limit - len(raw)
            size = min(20, max(1, remaining))
            params = {"talker_id": tid, "session_type": dt, "size": size, "sender_device_id": 1,
                      "build": 0, "mobi_app": "web"}
            if cp is not None:
                params["end_seqno"] = cp
            d = self._get(VC_HOST + "/svr_sync/v1/svr_sync/fetch_session_msgs", params)
            d = d if isinstance(d, dict) else {}
            pages += 1
            msgs = d.get("messages")
            msgs = msgs if isinstance(msgs, list) else []
            has_more_api = bool(d.get("has_more"))
            if not msgs:
                exhausted = True
                break
            raw.extend([m for m in msgs if isinstance(m, dict)])
            min_seq = _int_or_none(d.get("min_seqno"))
            if min_seq is None:
                lastm = msgs[-1] if isinstance(msgs[-1], dict) else {}
                min_seq = _int_or_none(lastm.get("msg_seqno"))
            if not has_more_api or min_seq is None:
                exhausted = True
                break
            cp = str(min_seq)
        raw_newest = raw[:limit]
        has_more = bool(raw_newest) and (not exhausted and (has_more_api or len(raw) >= limit or pages >= max_pages))
        next_cursor = None
        if has_more:
            lastm = raw_newest[-1] if isinstance(raw_newest[-1], dict) else {}
            seq = _int_or_none(lastm.get("msg_seqno"))
            if seq is not None:
                next_cursor = str(seq)
            else:
                next_cursor = cp
            if next_cursor is None:
                has_more = False
        if has_more and next_cursor:
            warnings.append(f"结果未取完：已取 {len(raw_newest)} 条较早消息；可传 --cursor {next_cursor} 继续取更早消息")
        items = [_norm_chat_message(m, my_uid, tid, tname, full) for m in reversed(raw_newest)]
        talker = {"uid": tid, "name": tname, "dialog_type": dt,
                  "dialog_type_label": "单聊" if dt == 1 else "粉丝团"}
        if full and tface:
            talker["face"] = tface
        data = {"uid": my_uid, "section": "my", "section_label": label, "mode": "messages",
                "talker": talker, "order": "asc", "status": "ok" if items else "empty",
                "count": len(items), "has_more": has_more, "truncated": has_more,
                "next_cursor": next_cursor, "pages_fetched": pages, "items": items}
        missing = []
        if not items:
            data.update({"value": NA, "reason": "empty", "message": "当前会话暂无消息（或该会话无权查看）"})
            missing.append(_missing("my", "empty", "我的消息"))
        names_used = "user_cards" if card else ("unavailable" if card_warn else "none")
        return self._envelope(cmd, True, data,
                              variants_used={"list": "fetch_session_msgs", "names": names_used},
                              missing=missing, warnings=warnings, error=None)

    def _messages_feed(self, kind: str, my_uid: int, limit: int, max_pages: int,
                       cursor, full: bool = False) -> dict:
        cmd = f"bili-ro messages {kind}"
        label = _MSG_SECTION_LABELS[kind]
        time_key = _FEED_KEYS[kind]
        endpoint = "/x/msgfeed/at" if kind == "at" else "/x/msgfeed/reply"
        base = {"platform": "web", "build": 0, "mobi_app": "web", "web_location": "333.40164"}
        cur_params = _parse_feed_cursor(cursor, time_key)
        raw: list = []
        pages = 0
        is_end = False
        while pages < max_pages and len(raw) < limit:
            params = dict(base)
            params.update(cur_params)
            d = self._get(endpoint, params)
            d = d if isinstance(d, dict) else {}
            pages += 1
            page = d.get("items")
            page = page if isinstance(page, list) else []
            if not page:
                is_end = True
                break
            raw.extend([x for x in page if isinstance(x, dict)])
            cur = d.get("cursor") if isinstance(d.get("cursor"), dict) else {}
            is_end = bool(cur.get("is_end"))
            if is_end:
                break
            last = page[-1] if isinstance(page[-1], dict) else {}
            nid = cur.get("id") if cur.get("id") is not None else last.get("id")
            nt = cur.get(time_key) if cur.get(time_key) is not None else (
                cur.get("time") if cur.get("time") is not None else last.get(time_key))
            if nid is None or nt is None:
                is_end = True
                break
            cur_params = {"id": nid, time_key: nt}
        items_raw = raw[:limit]
        seen = set()
        uniq: list = []
        for r in items_raw:
            rid = r.get("id")
            if rid in seen:
                continue
            seen.add(rid)
            uniq.append(r)
        has_more = bool(uniq) and (len(raw) > limit or not is_end)
        next_cursor = None
        if has_more:
            last = uniq[-1]
            lid = last.get("id")
            lt = last.get(time_key)
            if lid is not None and lt is not None:
                next_cursor = f"{lid}:{lt}"
            else:
                has_more = False
        items = [_norm_feed_item(r, kind, full) for r in uniq]
        data = {"uid": my_uid, "section": kind, "section_label": label,
                "status": "ok" if items else "empty", "count": len(items),
                "has_more": has_more, "truncated": has_more, "next_cursor": next_cursor,
                "pages_fetched": pages, "items": items}
        missing = []
        warnings: list[str] = []
        if not items:
            data.update({"value": NA, "reason": "empty", "message": f"暂无{label}消息"})
            missing.append(_missing(kind, "empty", label))
        elif has_more:
            warnings.append(f"结果未取完：已取 {len(items)} 条；可传 --cursor {next_cursor} 或提高 --limit/--max-pages 继续获取")
        return self._envelope(cmd, True, data,
                              variants_used={"list": "msgfeed_at" if kind == "at" else "msgfeed_reply"},
                              missing=missing, warnings=warnings, error=None)

    def _messages_like(self, my_uid: int, limit: int, max_pages: int, cursor,
                       full: bool = False) -> dict:
        cmd = "bili-ro messages like"
        label = _MSG_SECTION_LABELS["like"]
        base = {"platform": "web", "build": 0, "mobi_app": "web", "web_location": "333.40164"}
        cur_params = _parse_feed_cursor(cursor, "like_time")
        raw: list = []
        latest_raw: list = []
        pages = 0
        is_end = False
        while pages < max_pages and len(raw) < limit:
            params = dict(base)
            params.update(cur_params)
            d = self._get("/x/msgfeed/like", params)
            d = d if isinstance(d, dict) else {}
            pages += 1
            total = d.get("total") if isinstance(d.get("total"), dict) else {}
            latest = d.get("latest") if isinstance(d.get("latest"), dict) else {}
            if pages == 1 and not cur_params:
                li = latest.get("items")
                latest_raw = [x for x in li if isinstance(x, dict)] if isinstance(li, list) else []
            tpage = total.get("items")
            tpage = [x for x in tpage if isinstance(x, dict)] if isinstance(tpage, list) else []
            if not tpage:
                is_end = True
                break
            raw.extend(tpage)
            cur = total.get("cursor") if isinstance(total.get("cursor"), dict) else {}
            is_end = bool(cur.get("is_end"))
            if is_end:
                break
            last = tpage[-1]
            nid = cur.get("id") if cur.get("id") is not None else last.get("id")
            nt = cur.get("like_time") if cur.get("like_time") is not None else last.get("like_time")
            if nid is None or nt is None:
                is_end = True
                break
            cur_params = {"id": nid, "like_time": nt}

        def _lkey(r: dict):
            lt = r.get("like_time")
            return (str(r.get("id")), str(lt))

        merged: list[tuple[dict, bool]] = []
        seen = set()
        for r in latest_raw:
            k = _lkey(r)
            if k in seen:
                continue
            seen.add(k)
            merged.append((r, True))
        for r in raw:
            k = _lkey(r)
            if k in seen:
                continue
            seen.add(k)
            merged.append((r, False))
        items_pairs = merged[:limit]
        has_more = bool(items_pairs) and (len(merged) > limit or not is_end)
        next_cursor = None
        if has_more:
            last = items_pairs[-1][0]
            lid = last.get("id")
            lt = last.get("like_time")
            if lid is not None and lt is not None:
                next_cursor = f"{lid}:{lt}"
            else:
                has_more = False
        items = [_norm_like_item(r, full, is_new=flag) for r, flag in items_pairs]
        data = {"uid": my_uid, "section": "like", "section_label": label,
                "status": "ok" if items else "empty", "count": len(items),
                "has_more": has_more, "truncated": has_more, "next_cursor": next_cursor,
                "pages_fetched": pages, "items": items}
        missing = []
        warnings: list[str] = []
        if not items:
            data.update({"value": NA, "reason": "empty", "message": "暂无收到的赞消息"})
            missing.append(_missing("like", "empty", label))
        elif has_more:
            warnings.append(f"结果未取完：已取 {len(items)} 条；可传 --cursor {next_cursor} 或提高 --limit/--max-pages 继续获取")
        return self._envelope(cmd, True, data,
                              variants_used={"list": "msgfeed_like"},
                              missing=missing, warnings=warnings, error=None)

    def _messages_system(self, my_uid: int, limit: int, max_pages: int, cursor,
                         full: bool = False) -> dict:
        cmd = "bili-ro messages system"
        label = _MSG_SECTION_LABELS["system"]
        cp = _digits_cursor(cursor)
        raw: list = []
        pages = 0
        exhausted = False
        while pages < max_pages:
            params = {"page_size": 20, "build": 0, "mobi_app": "web", "web_location": "333.40164"}
            if cp is not None:
                params["cursor"] = cp
            d = self._get(MSG_HOST + "/x/sys-msg/query_notify_list", params)
            pages += 1
            if isinstance(d, list):
                page = [x for x in d if isinstance(x, dict)]
            elif isinstance(d, dict) and isinstance(d.get("items"), list):
                page = [x for x in d.get("items") if isinstance(x, dict)]
            else:
                page = []
            if not page:
                exhausted = True
                break
            raw.extend(page)
            last = page[-1]
            last_cur = str(last.get("cursor_str") or last.get("cursor") or "")
            if not last_cur or last_cur == cp:
                exhausted = True
                break
            cp = last_cur
            if len(raw) > limit:
                break
            if len(raw) == limit and pages >= max_pages:
                break
        items_raw = raw[:limit]
        has_more = bool(items_raw) and (len(raw) > limit or not exhausted)
        next_cursor = None
        if has_more:
            last = items_raw[-1]
            nc = str(last.get("cursor_str") or last.get("cursor") or "")
            if nc:
                next_cursor = nc
            else:
                has_more = False
        items = [_norm_system_item(r, full) for r in items_raw]
        data = {"uid": my_uid, "section": "system", "section_label": label,
                "status": "ok" if items else "empty", "count": len(items),
                "has_more": has_more, "truncated": has_more, "next_cursor": next_cursor,
                "pages_fetched": pages, "items": items}
        missing = []
        warnings: list[str] = []
        if not items:
            data.update({"value": NA, "reason": "empty", "message": "暂无系统通知"})
            missing.append(_missing("system", "empty", label))
        elif has_more:
            warnings.append(f"结果未取完：已取 {len(items)} 条；可传 --cursor {next_cursor} 或提高 --limit/--max-pages 继续获取")
        return self._envelope(cmd, True, data, variants_used={"list": "query_notify_list"},
                              missing=missing, warnings=warnings, error=None)

    def messages(self, section: str = "my", limit: int = 20, full: bool = False,
                 cursor: str | None = None, max_pages: int = 3, talker_id=None,
                 dialog_type=1) -> dict:
        """消息中心只读视图：我的消息（会话/聊天记录）/回复我的/@我的/收到的赞/系统通知/未读统计。"""
        raw_sec = str(section or "my").strip().lower()
        aliases = {"我的消息": "my", "回复我的": "reply", "回复": "reply", "@我的": "at",
                   "收到的赞": "like", "赞": "like", "系统通知": "system", "未读": "unread"}
        sec = aliases.get(raw_sec, raw_sec)
        if sec not in _MSG_SECTION_LABELS:
            raise ReadOnlyError("invalid_parameter", "section 支持 my|reply|at|like|system|unread")
        cmd = f"bili-ro messages {sec}"
        label = _MSG_SECTION_LABELS[sec]

        def _fail(e: ReadOnlyError, extra: dict | None = None) -> dict:
            data = {"section": sec, "section_label": label, "status": "error",
                    "value": NA, "message": NA, "reason": e.reason, "count": 0, "items": []}
            if extra:
                data.update(extra)
            return self._envelope(cmd, False, data, variants_used={},
                                  missing=[_missing(sec, e.reason, label)], warnings=[],
                                  error=e.as_dict())

        try:
            my_uid, _nav = self._require_login()
        except ReadOnlyError as e:
            return _fail(e)
        if sec == "unread":
            try:
                return self._messages_unread(my_uid, full)
            except ReadOnlyError as e:
                return _fail(e)
        if talker_id not in (None, "") and sec != "my":
            return _fail(ReadOnlyError("invalid_parameter", "--talker-id 仅 messages my 支持"))
        try:
            lim, mp = self._msg_paging_args(limit, max_pages)
        except ReadOnlyError as e:
            return _fail(e)
        try:
            if sec == "my":
                if talker_id not in (None, ""):
                    return self._messages_my_chat(my_uid, talker_id, dialog_type, lim, mp, cursor, full)
                return self._messages_my_sessions(my_uid, lim, mp, cursor, full)
            if sec in ("reply", "at"):
                return self._messages_feed(sec, my_uid, lim, mp, cursor, full)
            if sec == "like":
                return self._messages_like(my_uid, lim, mp, cursor, full)
            return self._messages_system(my_uid, lim, mp, cursor, full)
        except ReadOnlyError as e:
            return _fail(e)

    # ------------------------------------------------------------------ #
    # 4) search
    # ------------------------------------------------------------------ #
    _SEARCH_TYPE_MAP = {
        "user": "bili_user", "account": "bili_user", "uid": "bili_user", "bili_user": "bili_user",
        "video": "video", "article": "article", "live": "live_room", "bangumi": "media_bangumi",
    }
    _SEARCH_ORDER_CHOICES = ("totalrank", "click", "pubdate", "dm", "stow", "scores")
    # B站原生 order=click/dm/scores 会按标签宽泛匹配全站热稿（如搜某关键词返回无关热门内容），
    # 关键词相关性漂移严重 -> 这三个排序改为在 totalrank 相关结果池上本地重排。
    SEARCH_LOCAL_RERANK = {"click": "play", "dm": "danmaku", "scores": "comment"}

    @staticmethod
    def _rerank_search_items(items: list[dict], order: str, page: int = 1,
                             limit: int = 20) -> tuple[list[dict], list[dict]]:
        field = BiliRO.SEARCH_LOCAL_RERANK.get((order or "").lower())
        ranked = list(items or [])
        if field:
            def metric(it: dict) -> float:
                v = it.get(field)
                if isinstance(v, (int, float)):
                    return float(v)
                s = str(v if v is not None else "").replace(",", "").strip()
                try:
                    return float(s)
                except Exception:
                    return -1.0
            ranked.sort(key=metric, reverse=True)
        limit = max(1, int(limit))
        start = (max(1, int(page)) - 1) * limit
        return ranked[start:start + limit], ranked

    def _search_video_page(self, v: str, keyword: str, page: int, page_size: int,
                           order: str | None = None, from_ts: int | None = None,
                           to_ts: int | None = None) -> tuple[dict, list[dict]]:
        params = {"search_type": "video", "keyword": keyword, "page": page,
                  "page_size": max(1, min(int(page_size), 50))}
        if order:
            params["order"] = order
        if from_ts is not None:
            params["pubtime_begin_s"] = int(from_ts)
        if to_ts is not None:
            params["pubtime_end_s"] = int(to_ts)
        if v == "wbi":
            d = self._get("/x/web-interface/wbi/search/type", params, wbi=True)
        else:
            d = self._get("/x/web-interface/search/type", params)
        data = d if isinstance(d, dict) else {}
        raw = data.get("result")
        if isinstance(raw, dict):
            raw = [raw]
        if not isinstance(raw, list):
            raw = []
        items = [self._norm_search_video(it) for it in raw if isinstance(it, dict)]
        return data, items

    @staticmethod
    def _search_video_matches(it: dict, from_ts=None, to_ts=None,
                              min_sec=None, max_sec=None) -> bool:
        """视频搜索的日期/总时长精确过滤（UTC+8 含边界；无法解析时间的条目视为不匹配）。"""
        if from_ts is not None or to_ts is not None:
            ts = _int_or_none(it.get("pub_ts"))
            if ts is None:
                return False
            if from_ts is not None and ts < from_ts:
                return False
            if to_ts is not None and ts > to_ts:
                return False
        if min_sec is not None or max_sec is not None:
            dur = _int_or_none(it.get("duration_sec"))
            if dur is None:
                dur = _search_duration_sec(it.get("duration"))
            if dur is None:
                return False
            if min_sec is not None and dur < min_sec:
                return False
            if max_sec is not None and dur > max_sec:
                return False
        return True

    def _search_video_pooled(self, keyword: str, page: int, limit: int,
                             variant: str, order: str, filters: dict | None = None) -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "wbi", "plain"):
            raise ReadOnlyError("invalid_parameter", "search --variant 支持 auto|wbi|plain")
        order = (order or "totalrank").strip().lower()
        if order not in self._SEARCH_ORDER_CHOICES:
            raise ReadOnlyError("invalid_parameter",
                                f"search --order 支持 {'|'.join(self._SEARCH_ORDER_CHOICES)}")
        filters = filters if isinstance(filters, dict) else {}
        active = bool(filters.get("active"))
        from_ts = filters.get("from_ts") if active else None
        to_ts = filters.get("to_ts") if active else None
        min_sec = filters.get("min_sec") if active else None
        max_sec = filters.get("max_sec") if active else None
        is_local = order in self.SEARCH_LOCAL_RERANK
        field = self.SEARCH_LOCAL_RERANK.get(order)
        order_list = ["wbi", "plain"] if variant == "auto" else [variant]
        need = max(1, int(page)) * max(1, int(limit))
        if active:
            # 带筛选时分页按过滤后的结果切片，必须多取候选；最多 8 页 x 50 条
            max_pool_pages = 8
        else:
            # 拉取足够的 totalrank 相关候选（最多 5 页 x 50 条），再按播放/弹幕/评论降序重排
            max_pool_pages = max(3, min(5, ((need + 49) // 50) + 1))
        last_err: ReadOnlyError | None = None
        for v in order_list:
            pool: list[dict] = []
            seen = set()
            first_data: dict = {}
            pages_fetched = 0
            exhausted = False
            raw_num: int | None = None
            try:
                for pn in range(1, max_pool_pages + 1):
                    data, items = self._search_video_page(
                        v, keyword, pn, 50,
                        order=(None if is_local else order),
                        from_ts=from_ts, to_ts=to_ts)
                    pages_fetched += 1
                    if pn == 1:
                        first_data = data
                        raw_num = _int_or_none(data.get("numResults"))
                    if not items:
                        exhausted = True
                        break
                    for it in items:
                        key = it.get("bvid") or it.get("aid")
                        if key in seen:
                            continue
                        seen.add(key)
                        pool.append(it)
                    tp = _int_or_none(data.get("numPages"))
                    if tp is not None and pn >= tp:
                        exhausted = True
                        break
                    if active:
                        matched_now = [x for x in pool if self._search_video_matches(
                            x, from_ts, to_ts, min_sec, max_sec)]
                        # 已够填满当前页再多 1 条（用于确认还有更多）时提前停止
                        if len(matched_now) >= need + 1:
                            break
                matched = ([x for x in pool if self._search_video_matches(x, from_ts, to_ts, min_sec, max_sec)]
                           if active else list(pool))
                if is_local:
                    sliced, ranked = self._rerank_search_items(matched, order, page, limit)
                else:
                    ranked = list(matched)
                    start = (max(1, int(page)) - 1) * max(1, int(limit))
                    sliced = ranked[start:start + max(1, int(limit))]
                if is_local and active:
                    used = v + "+rerank+filter"
                elif is_local:
                    used = v + "+rerank"
                elif active:
                    used = v + "+filter"
                else:
                    used = v
                sec = {
                    "status": "ok" if sliced else "empty", "count": len(sliced),
                    "total_results": (NA if active else (raw_num if raw_num is not None else NA)),
                    "total_pages": NA, "page": page, "items": sliced,
                    "variant_requested": variant, "variant_used": used,
                    "order_requested": order, "order_used": order if (is_local or active) else order,
                    "pool_size": len(pool), "pool_pages_fetched": pages_fetched,
                    "pool_exhausted": bool(exhausted),
                    "filters_applied": bool(active),
                }
                if active:
                    sec["total_results_unfiltered"] = raw_num if raw_num is not None else NA
                    sec["matched_in_pool"] = len(matched)
                    sec["pool_truncated"] = bool(not exhausted)
                if is_local:
                    sec["rank_field"] = field
                    sec["rank_scope"] = "totalrank_pool"
                if active or is_local:
                    notes = []
                    if is_local:
                        notes.append(f"B站原生 order={order} 会按标签宽泛匹配全站热稿导致关键词漂移；"
                                     f"已改用 totalrank 相关结果池（{len(ranked)} 条候选）本地按 {field} 降序重排")
                    if active:
                        notes.append(f"日期/总时长已在候选池（最多 {max_pool_pages} 页 x 50 条）本地精确过滤后再分页；"
                                     f"total_results_unfiltered 为 B站筛选前估算，total_results 在筛选模式下为 NA")
                    sec["note"] = "；".join(notes)
                if not sliced:
                    sec.update({"value": NA, "message": NA, "reason": "empty"})
                return sec
            except ReadOnlyError as e:
                last_err = e
                if v == order_list[-1]:
                    break
        e = last_err or ReadOnlyError("api_error", "搜索失败")
        return _error_result(e.reason, NA, variant_requested=variant, variant_used=None,
                             error_message=e.message)

    def _search_video_reranked(self, keyword: str, page: int, limit: int,
                               variant: str, order: str) -> dict:
        return self._search_video_pooled(keyword, page, limit, variant, order, filters=None)

    def _search_one(self, keyword: str, typ: str, page: int, limit: int,
                    variant: str, order: str | None, filters: dict | None = None) -> dict:
        stype = self._SEARCH_TYPE_MAP.get(typ)
        if not stype:
            raise ReadOnlyError("invalid_parameter", f"未知搜索类型: {typ}")
        variant = (variant or "auto").lower()
        if variant not in ("auto", "wbi", "plain"):
            raise ReadOnlyError("invalid_parameter", "search --variant 支持 auto|wbi|plain")
        order = (order or "").strip().lower() or None
        if order and order not in self._SEARCH_ORDER_CHOICES:
            raise ReadOnlyError("invalid_parameter",
                                f"search --order 支持 {'|'.join(self._SEARCH_ORDER_CHOICES)}")
        if stype != "video":
            order = None
        if stype == "video" and (order in self.SEARCH_LOCAL_RERANK
                                 or (isinstance(filters, dict) and filters.get("active"))):
            return self._search_video_pooled(keyword, page, limit, variant,
                                             order or "totalrank", filters=filters)
        order_list = ["wbi", "plain"] if variant == "auto" else [variant]
        last_err: ReadOnlyError | None = None
        for v in order_list:
            params = {"search_type": stype, "keyword": keyword, "page": page,
                      "page_size": max(1, min(limit, 50))}
            if order and stype == "video":
                params["order"] = order
            try:
                if v == "wbi":
                    d = self._get("/x/web-interface/wbi/search/type", params, wbi=True)
                else:
                    d = self._get("/x/web-interface/search/type", params)
                data = d if isinstance(d, dict) else {}
                raw = data.get("result")
                if isinstance(raw, dict):
                    raw = [raw]
                if not isinstance(raw, list):
                    raw = []
                items = []
                for it in raw:
                    if not isinstance(it, dict):
                        continue
                    if stype == "bili_user":
                        items.append(self._norm_search_user(it))
                    elif stype == "video":
                        items.append(self._norm_search_video(it))
                    elif stype == "article":
                        items.append(self._norm_search_article(it))
                    elif stype == "live_room":
                        items.append(self._norm_search_live(it))
                    else:
                        items.append(self._norm_search_bangumi(it))
                items = items[:limit]
                sec = {"status": "ok" if items else "empty", "count": len(items),
                       "total_results": _int_or_none(data.get("numResults")) if _int_or_none(data.get("numResults")) is not None else NA,
                       "total_pages": _int_or_none(data.get("numPages")) if _int_or_none(data.get("numPages")) is not None else NA,
                       "page": page, "items": items, "variant_requested": variant,
                       "variant_used": v}
                if not items:
                    sec.update({"value": NA, "message": NA, "reason": "empty"})
                return sec
            except ReadOnlyError as e:
                last_err = e
                if v == order_list[-1]:
                    break
        e = last_err or ReadOnlyError("api_error", "搜索失败")
        return _error_result(e.reason, NA, variant_requested=variant, variant_used=None,
                             error_message=e.message)

    @staticmethod
    def _norm_search_user(it: dict) -> dict:
        ov = it.get("official_verify") if isinstance(it.get("official_verify"), dict) else {}
        return {
            "type": "user", "uid": it.get("mid") if it.get("mid") is not None else NA,
            "name": _html_text(it.get("uname")) or NA,
            "avatar": _fix_url(it.get("upic") or it.get("face")) or NA,
            "sign": it.get("usign") or NA,
            "sex": it.get("gender") if it.get("gender") is not None else NA,
            "level": it.get("level") if it.get("level") is not None else NA,
            "fans": it.get("fans") if it.get("fans") is not None else NA,
            "videos": it.get("videos") if it.get("videos") is not None else NA,
            "official_verify": {"type": ov.get("type"), "desc": ov.get("desc") or ""} if ov else NA,
            "is_live": bool(it.get("is_live")),
            "room_id": it.get("room_id") if it.get("room_id") is not None else NA,
            "url": f"https://space.bilibili.com/{it.get('mid')}" if it.get("mid") else NA,
        }

    @staticmethod
    def _norm_search_video(it: dict) -> dict:
        ts = _int_or_none(it.get("pubdate"))
        bvid = it.get("bvid") or ""
        dur_raw = it.get("duration")
        dur_sec = _search_duration_sec(dur_raw)
        return {
            "type": "video", "bvid": bvid or NA,
            "aid": it.get("aid") if it.get("aid") is not None else NA,
            "title": _html_text(it.get("title")) or NA,
            "author": it.get("author") or NA,
            "mid": it.get("mid") if it.get("mid") is not None else NA,
            "cover": _fix_url(it.get("pic")) or NA,
            # 优先用 bvid 组规范 https 链接（arcurl 返回 http://...av...）；其余补 _fix_url
            "url": (f"https://www.bilibili.com/video/{bvid}" if bvid
                    else (_fix_url(it.get("arcurl")) or NA)),
            "play": it.get("play") if it.get("play") is not None else NA,
            "danmaku": it.get("video_review") if it.get("video_review") is not None else NA,
            "comment": it.get("review") if it.get("review") is not None else NA,
            "favorite": it.get("favorites") if it.get("favorites") is not None else NA,
            "like": it.get("like") if it.get("like") is not None else NA,
            "duration": dur_raw if dur_raw not in (None, "") else NA,
            "duration_sec": dur_sec if dur_sec is not None else NA,
            "duration_text": fmt_duration(dur_sec) if dur_sec is not None else NA,
            "pub_ts": ts,
            "pubdate": _ts_text(ts),
            "date": _ts_date(ts),
            "description": _html_text(it.get("description") or it.get("desc") or ""),
            "tag": it.get("tag") or NA,
        }

    @staticmethod
    def _norm_search_article(it: dict) -> dict:
        ts = _int_or_none(it.get("pub_time") or it.get("pubdate"))
        return {
            "type": "article", "id": it.get("id") if it.get("id") is not None else NA,
            "title": _html_text(it.get("title")) or NA,
            "author": it.get("author") or NA,
            "mid": it.get("mid") if it.get("mid") is not None else NA,
            "cover": _fix_url(it.get("cover") or (it.get("covers") or [""])[0]) or NA,
            "url": _fix_url(it.get("arcurl")) or NA,
            "desc": _html_text(it.get("desc") or ""),
            "view": it.get("view") if it.get("view") is not None else NA,
            "like": it.get("like") if it.get("like") is not None else NA,
            "pub_ts": ts,
            "pubdate": _ts_text(ts),
            "date": _ts_date(ts),
        }

    @staticmethod
    def _norm_search_live(it: dict) -> dict:
        return {
            "type": "live", "room_id": it.get("roomid") if it.get("roomid") is not None else NA,
            "uid": it.get("uid") if it.get("uid") is not None else NA,
            "name": it.get("uname") or NA,
            "title": _html_text(it.get("title")) or NA,
            "cover": _fix_url(it.get("user_cover") or it.get("cover")) or NA,
            "online": it.get("online") if it.get("online") is not None else NA,
            "area_name": it.get("area_name") or NA,
            "url": _fix_url(it.get("url")) or (f"https://live.bilibili.com/{it.get('roomid')}" if it.get("roomid") else NA),
        }

    @staticmethod
    def _norm_search_bangumi(it: dict) -> dict:
        return {
            "type": "bangumi", "season_id": it.get("season_id") if it.get("season_id") is not None else NA,
            "media_id": it.get("media_id") if it.get("media_id") is not None else NA,
            "title": _html_text(it.get("title")) or NA,
            "cover": _fix_url(it.get("cover")) or NA,
            "index_show": it.get("index_show") or NA,
            "area": it.get("areas") or it.get("area") or NA,
            "score": it.get("pts") or it.get("score") or NA,
            "url": _fix_url(it.get("goto_url") or it.get("url")) or NA,
        }

    def search(self, keyword: str, search_type: str = "all", page: int = 1,
               limit: int = 20, variant: str = "auto", order: str | None = None,
               date_from: str | None = None, date_to: str | None = None,
               min_duration=None, max_duration=None) -> dict:
        kw = str(keyword or "").strip()
        if not kw:
            raise ReadOnlyError("invalid_parameter", "搜索关键词不能为空")
        page = max(1, int(page))
        limit = max(1, min(int(limit), 50))
        st = (search_type or "all").lower()
        if st == "all":
            wanted = ["user", "video"]
        elif st in ("account", "uid", "bili_user"):
            wanted = ["user"]
        elif st in ("user", "video", "article", "live", "bangumi"):
            wanted = [st]
        else:
            raise ReadOnlyError("invalid_parameter", "search --type 支持 user|video|article|live|bangumi|all")
        from_ts = parse_date_arg(date_from, end=False)
        to_ts = parse_date_arg(date_to, end=True)
        if from_ts is not None and to_ts is not None and from_ts > to_ts:
            raise ReadOnlyError("invalid_parameter", "搜索日期范围无效：--from 晚于 --to")
        min_sec = parse_duration_arg(min_duration)
        max_sec = parse_duration_arg(max_duration)
        if min_sec is not None and max_sec is not None and min_sec > max_sec:
            raise ReadOnlyError("invalid_parameter", "总时长范围无效：--min-duration 大于 --max-duration")
        filters = {"active": any(x is not None for x in (from_ts, to_ts, min_sec, max_sec)),
                   "from_ts": from_ts, "to_ts": to_ts, "min_sec": min_sec, "max_sec": max_sec}
        if filters["active"] and "video" not in wanted:
            raise ReadOnlyError("invalid_parameter",
                                "日期范围 / 总时长筛选仅支持 --type video 或 all 的视频部分")
        results = {}
        missing = []
        variants_used = {}
        warnings: list[str] = []
        order_n = (order or "").strip().lower() or None
        if order_n and order_n not in self._SEARCH_ORDER_CHOICES:
            raise ReadOnlyError("invalid_parameter",
                                f"search --order 支持 {'|'.join(self._SEARCH_ORDER_CHOICES)}")
        if order_n in self.SEARCH_LOCAL_RERANK and "video" in wanted:
            pool_pages = "8" if filters["active"] else "5"
            warnings.append(
                f"--order {order_n}: B站原生视频排序在 click/dm/scores 下按标签宽泛匹配全站热稿（关键词漂移）；"
                f"已改用 totalrank 相关结果池本地按 {self.SEARCH_LOCAL_RERANK[order_n]} 降序重排（最多约 {pool_pages} 页候选）")
        if filters["active"]:
            warnings.append("日期 / 总时长筛选仅作用于 video 分段；候选池本地精确过滤后再分页，"
                            "筛选模式下 total_results 为 NA（total_results_unfiltered 为 B站筛选前估算）")
        for t in wanted:
            sec = self._search_one(kw, t, page, limit, variant, order_n,
                                   filters=filters if t == "video" else None)
            results[t] = sec
            variants_used[t] = sec.get("variant_used")
            if sec.get("status") != "ok":
                missing.append(_missing(f"search.{t}", sec.get("reason") or "empty", t))
        data = {"keyword": kw, "page": page, "types": wanted, "results": results}
        if filters["active"]:
            data["filters"] = {
                "applies_to": "video",
                "date_from": date_from,
                "date_to": date_to,
                "from_ts": from_ts,
                "to_ts": to_ts,
                "min_duration_sec": min_sec,
                "max_duration_sec": max_sec,
            }
        statuses = [str(results[t].get("status") or "") for t in wanted]
        ok_any = any(s == "ok" for s in statuses)
        all_empty = bool(statuses) and all(s == "empty" for s in statuses)
        err_sec = next((results[t] for t in wanted if results[t].get("status") == "error"), None)
        if ok_any:
            ok, error = True, None
        elif all_empty:
            # 搜索接口成功但无匹配 → 与其他只读命令一致的软空结果（ok=true,status=empty）
            ok, error = True, None
            data.update({"status": "empty", "value": NA, "reason": "empty", "message": "未找到匹配结果"})
        else:
            ok = False
            code = (err_sec.get("reason") if isinstance(err_sec, dict) else None) or "empty"
            msg = (err_sec.get("error_message") or err_sec.get("message")) if isinstance(err_sec, dict) else NA
            error = {"code": code, "message": msg if msg not in (None, "") else NA}
        return self._envelope("bili-ro search", ok, data, variant_requested=variant,
                              variants_used=variants_used, missing=missing, warnings=warnings,
                              error=error)

    # ------------------------------------------------------------------ #
    # 4b) 热搜 / 首页推荐 / 相关推荐
    # ------------------------------------------------------------------ #
    @staticmethod
    def _norm_discover_video(it: dict, source: str = "related") -> dict:
        stat_raw = it.get("stat") if isinstance(it.get("stat"), dict) else {}
        owner_raw = it.get("owner") if isinstance(it.get("owner"), dict) else {}
        bvid = it.get("bvid") or ""
        aid = _int_or_none(it.get("aid") if it.get("aid") is not None else it.get("id"))
        cid = _int_or_none(it.get("cid"))
        dur = _int_or_none(it.get("duration"))
        if dur is None:
            dur = _search_duration_sec(it.get("duration"))
        ts = _int_or_none(it.get("pubdate"))
        def sn(k):
            v = _int_or_none(stat_raw.get(k))
            return v if v is not None else NA
        play = sn("view")
        like = sn("like")
        danmaku = sn("danmaku")
        comment = sn("reply")
        favorite = sn("favorite")
        coin = sn("coin")
        share = sn("share")
        owner = {"mid": owner_raw.get("mid") if owner_raw.get("mid") is not None else NA,
                 "name": _html_text(owner_raw.get("name") or "") or NA,
                 "face": _fix_url(owner_raw.get("face")) or NA}
        return {
            "type": "video",
            "bvid": bvid or NA,
            "aid": aid if aid is not None else NA,
            "cid": cid if cid is not None else NA,
            "title": _html_text(it.get("title")) or NA,
            "author": owner["name"],
            "mid": owner["mid"],
            "owner": owner,
            "cover": _fix_url(it.get("pic") or it.get("cover")) or NA,
            "url": (f"https://www.bilibili.com/video/{bvid}" if bvid
                    else (_fix_url(it.get("uri")) or NA)),
            "duration": dur if dur is not None else NA,
            "duration_text": fmt_duration(dur) if dur is not None else NA,
            "pub_ts": ts,
            "pubdate": _ts_text(ts),
            "date": _ts_date(ts),
            "play": play, "like": like, "danmaku": danmaku, "comment": comment,
            "favorite": favorite, "coin": coin, "share": share,
            "stat": {"view": play, "like": like, "danmaku": danmaku, "reply": comment,
                     "favorite": favorite, "coin": coin, "share": share},
            "tname": it.get("tname") or NA,
            "desc": _html_text(it.get("desc") or ""),
            "source": source,
        }

    def hot(self, limit: int = 10) -> dict:
        limit = max(1, min(int(limit), 50))
        try:
            d = self._get("/x/web-interface/search/square", {"limit": limit})
        except ReadOnlyError as e:
            data = {"status": "error", "count": 0, "items": [], "limit": limit,
                    "value": NA, "reason": e.reason}
            return self._envelope("bili-ro hot", False, data, variant_requested=None,
                                  variants_used={}, missing=[_missing("hot", e.reason, "热搜榜")],
                                  error=e.as_dict())
        data = d if isinstance(d, dict) else {}
        tr = data.get("trending") if isinstance(data.get("trending"), dict) else {}
        raw = tr.get("list") if isinstance(tr.get("list"), list) else []
        items: list[dict] = []
        for it in raw:
            if not isinstance(it, dict):
                continue
            kw = _html_text(it.get("keyword") or it.get("show_name") or "")
            if not kw:
                continue
            rank = len(items) + 1
            items.append({
                "rank": rank,
                "keyword": kw,
                "show_name": _html_text(it.get("show_name") or kw) or kw,
                "heat_score": (_int_or_none(it.get("heat_score"))
                               if _int_or_none(it.get("heat_score")) is not None else NA),
                "icon": _fix_url(it.get("icon")) or NA,
                "url": "https://search.bilibili.com/all?keyword=" + urllib.parse.quote(kw),
            })
            if len(items) >= limit:
                break
        sec = {"status": "ok" if items else "empty", "count": len(items), "items": items,
               "limit": limit, "title": tr.get("title") or NA,
               "source": "search/square"}
        if not items:
            sec.update({"value": NA, "message": NA, "reason": "empty"})
        return self._envelope("bili-ro hot", True, sec, variant_requested=None,
                              variants_used={"hot": "search_square"})

    def recommend(self, limit: int = 12, fresh_idx: int = 1) -> dict:
        limit = max(1, min(int(limit), 20))
        fresh_idx = max(1, int(fresh_idx))
        base_params = {"fresh_type": 4, "version": 1, "ps": limit,
                       "fresh_idx": fresh_idx, "fresh_idx_1h": fresh_idx,
                       "feed_version": "V8", "homepage_ver": 1, "web_location": 1430650}
        plain_params = {"fresh_type": 3, "version": 1, "ps": limit,
                        "fresh_idx": fresh_idx, "fresh_idx_1h": fresh_idx}
        attempts = [("wbi", "/x/web-interface/wbi/index/top/feed/rcmd", base_params, True),
                    ("plain", "/x/web-interface/index/top/rcmd", plain_params, False)]
        last_err: ReadOnlyError | None = None
        used = None
        raw_items: list = []
        for label, path, params, wbi in attempts:
            try:
                d = self._get(path, params, wbi=wbi)
                used = label
                raw_items = d.get("item") if isinstance(d, dict) and isinstance(d.get("item"), list) else []
                break
            except ReadOnlyError as e:
                last_err = e
                if label == attempts[-1][0]:
                    break
        if used is None:
            e = last_err or ReadOnlyError("api_error", "首页推荐获取失败")
            data = {"status": "error", "count": 0, "items": [], "fresh_idx": fresh_idx,
                    "value": NA, "reason": e.reason}
            return self._envelope("bili-ro recommend", False, data, variant_requested="auto",
                                  variants_used={}, missing=[_missing("recommend", e.reason, "首页推荐")],
                                  error=e.as_dict())
        items: list[dict] = []
        non_video = 0
        for it in raw_items:
            if not isinstance(it, dict):
                continue
            if str(it.get("goto") or "") != "av" or not it.get("bvid"):
                non_video += 1
                continue
            items.append(self._norm_discover_video(it, source="home_rcmd"))
            if len(items) >= limit:
                break
        sec = {"status": "ok" if items else "empty", "count": len(items), "items": items,
               "fresh_idx": fresh_idx, "requested_limit": limit,
               "raw_count": len(raw_items), "filtered_non_video": non_video,
               "variant_requested": "auto", "variant_used": used,
               "note": "首页推荐为个性化流（登录后更准）；每次刷下一批递增 --fresh-idx；已过滤广告/直播等非视频卡片"}
        if not items:
            sec.update({"value": NA, "message": NA, "reason": "empty"})
        return self._envelope("bili-ro recommend", True, sec, variant_requested="auto",
                              variants_used={"recommend": used}, warnings=(
                                  ["已过滤广告/直播等非视频卡片"] if non_video else []))

    def related(self, target, limit: int = 20) -> dict:
        parsed = target if isinstance(target, dict) else {}
        bvid = parsed.get("bvid") or None
        aid = _int_or_none(parsed.get("aid"))
        if not bvid and aid is None:
            raise ReadOnlyError("invalid_parameter", "无法识别的 B站视频目标（需要 BV/av 号）")
        limit = max(1, min(int(limit), 40))
        params = {"bvid": bvid} if bvid else {"aid": aid}
        d = self._get("/x/web-interface/archive/related", params)
        raw = d if isinstance(d, list) else []
        items = [self._norm_discover_video(it, source="related")
                 for it in raw if isinstance(it, dict) and it.get("bvid")][:limit]
        sec = {"status": "ok" if items else "empty", "count": len(items), "items": items,
               "source_bvid": bvid if bvid else NA, "source_aid": aid if aid is not None else NA,
               "limit": limit, "total_available": len(raw),
               "note": "B站视频相关推荐最多约 40 条；可挑 1 个 bvid 用 bili 命令观看，再继续 related 形成刷视频链路"}
        if not items:
            sec.update({"value": NA, "message": NA, "reason": "empty"})
        return self._envelope("bili-ro related", True, sec, variant_requested=None,
                              variants_used={"related": "archive/related"})

    # ------------------------------------------------------------------ #
    # 5) video（详情 + 清晰度 + 合集 + 评论）
    # ------------------------------------------------------------------ #
    def _fetch_view(self, bvid: str | None, aid: int | None, variant: str) -> tuple[dict, str]:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "view", "view_wbi"):
            raise ReadOnlyError("invalid_parameter", "video --view-variant 支持 auto|view|view_wbi")
        order = ["view", "view_wbi"] if variant == "auto" else [variant]
        params = {"bvid": bvid} if bvid else {"aid": aid}
        last_err: ReadOnlyError | None = None
        for v in order:
            try:
                if v == "view":
                    d = self._get("/x/web-interface/view", params)
                else:
                    d = self._get("/x/web-interface/wbi/view", params, wbi=True)
                if isinstance(d, dict) and d.get("bvid"):
                    return d, v
                last_err = ReadOnlyError("invalid_response", "视频详情返回异常")
            except ReadOnlyError as e:
                last_err = e
                if v == order[-1]:
                    break
        if last_err is not None and last_err.reason == "bad_request" and (bvid or aid is not None):
            # B站对不存在/已下架/格式无效的视频详情返回 -400 请求错误；细化为 not_found
            rid = bvid or f"av{aid}"
            raise ReadOnlyError("not_found", f"视频不存在、已下架或编号无效（{rid}）", last_err.code)
        raise last_err or ReadOnlyError("api_error", "视频详情获取失败")

    def _fetch_tags(self, bvid: str | None, aid: int | None) -> list[dict]:
        """视频标签（/x/tag/archive/tags，GET 只读）。"""
        params = {"bvid": bvid} if bvid else {"aid": aid}
        d = self._get("/x/tag/archive/tags", params)
        raw = d if isinstance(d, list) else (d.get("tags") if isinstance(d, dict) and isinstance(d.get("tags"), list) else [])
        out: list[dict] = []
        for t in raw:
            if not isinstance(t, dict):
                continue
            name = _html_text(t.get("tag_name") or t.get("name") or "")
            if not name:
                continue
            out.append({
                "tag_id": t.get("tag_id") if t.get("tag_id") is not None else NA,
                "name": name,
                "count": _int_or_none(t.get("count")) if _int_or_none(t.get("count")) is not None else NA,
            })
        return out

    def _fetch_qualities(self, view: dict, cid: int, variant: str) -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "plain", "wbi"):
            raise ReadOnlyError("invalid_parameter", "video --playurl-variant 支持 auto|plain|wbi")
        order = ["plain", "wbi"] if variant == "auto" else [variant]
        params = {"bvid": view.get("bvid"), "cid": cid, "qn": 127, "fnval": 4048, "fnver": 0, "fourk": 1}
        if view.get("aid"):
            params["aid"] = view.get("aid")
        last_err: ReadOnlyError | None = None
        for v in order:
            try:
                if v == "plain":
                    d = self._get("/x/player/playurl", params)
                else:
                    d = self._get("/x/player/wbi/playurl", params, wbi=True)
                if not isinstance(d, dict):
                    continue
                aq = d.get("accept_quality") or []
                ad = d.get("accept_description") or []
                formats = []
                for f in d.get("support_formats") or []:
                    if not isinstance(f, dict):
                        continue
                    formats.append({
                        "quality": f.get("quality"),
                        "new_description": f.get("new_description"),
                        "display_desc": f.get("display_desc"),
                        "format": f.get("format"),
                        "codecs": f.get("codecs"),
                        "need_login": f.get("need_login"),
                        "need_vip": f.get("need_vip"),
                    })
                qualities = []
                for i, q in enumerate(aq):
                    qualities.append({
                        "quality": q,
                        "label": ad[i] if i < len(ad) else next(
                            (f.get("new_description") or f.get("display_desc") for f in formats if f.get("quality") == q), NA),
                    })
                return {"status": "ok", "current_quality": d.get("quality"),
                        "qualities": qualities, "accept_quality": aq,
                        "accept_description": ad, "formats": formats,
                        "timelength_ms": d.get("timelength"),
                        "variant_requested": variant, "variant_used": v}
            except ReadOnlyError as e:
                last_err = e
                if v == order[-1]:
                    break
        e = last_err or ReadOnlyError("api_error", "清晰度获取失败")
        return _error_result(e.reason, NA, variant_requested=variant, variant_used=None,
                             error_message=e.message)

    @staticmethod
    def _norm_ugc_season(ug: dict) -> dict | str:
        if not isinstance(ug, dict) or not ug:
            return NA
        sections = []
        for sec in ug.get("sections") or []:
            if not isinstance(sec, dict):
                continue
            eps = []
            for ep in sec.get("episodes") or []:
                if not isinstance(ep, dict):
                    continue
                arc = ep.get("arc") if isinstance(ep.get("arc"), dict) else {}
                eps.append({
                    "id": ep.get("id") if ep.get("id") is not None else NA,
                    "aid": ep.get("aid") or arc.get("aid") or NA,
                    "bvid": ep.get("bvid") or arc.get("bvid") or NA,
                    "cid": ep.get("cid") if ep.get("cid") is not None else NA,
                    "title": _html_text(ep.get("title") or arc.get("title")) or NA,
                    "page": ep.get("page") if ep.get("page") is not None else NA,
                    "duration": arc.get("duration") if arc.get("duration") is not None else NA,
                    "duration_text": fmt_duration(arc.get("duration")),
                    "pubdate": _ts_text(arc.get("pubdate")) if arc.get("pubdate") else NA,
                    "stat": arc.get("stat") if isinstance(arc.get("stat"), dict) else NA,
                })
            sections.append({"id": sec.get("id") if sec.get("id") is not None else NA,
                             "title": sec.get("title") or NA, "episodes": eps})
        return {
            "id": ug.get("id") if ug.get("id") is not None else NA,
            "title": ug.get("title") or NA,
            "intro": ug.get("intro") or "",
            "cover": _fix_url(ug.get("cover")) or NA,
            "mid": ug.get("mid") if ug.get("mid") is not None else NA,
            "ep_count": ug.get("ep_count") if ug.get("ep_count") is not None else NA,
            "season_type": ug.get("season_type") if ug.get("season_type") is not None else NA,
            "stat": ug.get("stat") if isinstance(ug.get("stat"), dict) else NA,
            "sections": sections,
        }

    def _fetch_creator_collections(self, mid: int, variant: str) -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "seasons_series", "home_seasons_series"):
            raise ReadOnlyError("invalid_parameter", "video --collection-variant 支持 auto|seasons_series|home_seasons_series")
        order = ["seasons_series", "home_seasons_series"] if variant == "auto" else [variant]
        path_map = {"seasons_series": "/x/polymer/web-space/seasons_series_list",
                    "home_seasons_series": "/x/polymer/web-space/home/seasons_series"}
        last_err: ReadOnlyError | None = None
        for v in order:
            try:
                d = self._get(path_map[v], {"mid": mid, "page_num": 1, "page_size": 20})
                data = d if isinstance(d, dict) else {}
                il = data.get("items_lists") if isinstance(data.get("items_lists"), dict) else {}
                seasons = []
                for s in il.get("seasons_list") or []:
                    if not isinstance(s, dict):
                        continue
                    meta = s.get("meta") if isinstance(s.get("meta"), dict) else {}
                    seasons.append({
                        "season_id": meta.get("season_id") if meta.get("season_id") is not None else NA,
                        "title": meta.get("title") or meta.get("name") or NA,
                        "description": meta.get("description") or "",
                        "total": meta.get("total") if meta.get("total") is not None else NA,
                        "cover": _fix_url(meta.get("cover")) or NA,
                        "ptime": _ts_text(meta.get("ptime")) if meta.get("ptime") else NA,
                        "mid": meta.get("mid") if meta.get("mid") is not None else mid,
                        "archives": [
                            {"bvid": a.get("bvid") or NA, "aid": a.get("aid") or NA,
                             "title": _html_text(a.get("title")) or NA,
                             "cover": _fix_url(a.get("pic")) or NA,
                             "pubdate": _ts_text(a.get("pubdate")) if a.get("pubdate") else NA,
                             "duration": a.get("duration") or NA,
                             "duration_text": fmt_duration(a.get("duration")),
                             "view": _int_or_none((a.get("stat") or {}).get("view")) if isinstance(a.get("stat"), dict) else NA}
                            for a in (s.get("archives") or []) if isinstance(a, dict)
                        ],
                    })
                series = []
                for s in il.get("series_list") or []:
                    if not isinstance(s, dict):
                        continue
                    meta = s.get("meta") if isinstance(s.get("meta"), dict) else {}
                    series.append({
                        "series_id": meta.get("series_id") if meta.get("series_id") is not None else NA,
                        "title": meta.get("name") or meta.get("title") or NA,
                        "description": meta.get("description") or "",
                        "total": meta.get("total") if meta.get("total") is not None else NA,
                        "cover": _fix_url(meta.get("cover")) or NA,
                        "ptime": _ts_text(meta.get("ctime")) if meta.get("ctime") else NA,
                        "last_update": _ts_text(meta.get("last_update_ts")) if meta.get("last_update_ts") else NA,
                        "mid": meta.get("mid") if meta.get("mid") is not None else mid,
                        "archives": [
                            {"bvid": a.get("bvid") or NA, "aid": a.get("aid") or NA,
                             "title": _html_text(a.get("title")) or NA,
                             "cover": _fix_url(a.get("pic")) or NA,
                             "pubdate": _ts_text(a.get("pubdate")) if a.get("pubdate") else NA,
                             "duration": a.get("duration") or NA,
                             "duration_text": fmt_duration(a.get("duration")),
                             "view": _int_or_none((a.get("stat") or {}).get("view")) if isinstance(a.get("stat"), dict) else NA}
                            for a in (s.get("archives") or []) if isinstance(a, dict)
                        ],
                    })
                sec = {"status": "ok" if (seasons or series) else "empty", "seasons": seasons,
                       "series": series, "seasons_count": len(seasons), "series_count": len(series),
                       "page": il.get("page") or NA,
                       "variant_requested": variant, "variant_used": v}
                if not seasons and not series:
                    sec.update({"value": NA, "message": NA, "reason": "empty"})
                return sec
            except ReadOnlyError as e:
                last_err = e
                if v == order[-1]:
                    break
        e = last_err or ReadOnlyError("api_error", "合集信息获取失败")
        return _error_result(e.reason, NA, variant_requested=variant, variant_used=None,
                             error_message=e.message)

    def _make_gif_sheet(self, gif_path: Path, sheet_path: Path, *, max_frames: int = 6,
                        is_cache: bool = True) -> dict:
        """ffprobe 取总帧数，ffmpeg select+tile 生成 GIF 抽帧拼图 PNG。"""
        cap = max(1, min(int(max_frames), 12))
        info = {"ok": False, "frames": 0, "layout": NA, "total_frames": NA, "duration_ms": NA}
        ffprobe = _media_tool_path("ffprobe")
        ffmpeg = _media_tool_path("ffmpeg")
        run_kw = {"capture_output": True, "text": True}
        if os.name == "nt":
            run_kw["creationflags"] = 0x08000000
        total = None
        duration_ms = NA
        try:
            pr = subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=nb_frames,duration,width,height:format=duration",
                 "-of", "json", str(gif_path)],
                timeout=20, **run_kw)
            pdata = {}
            if pr.returncode == 0:
                try:
                    pdata = json.loads(pr.stdout or "{}")
                except Exception:
                    pdata = {}
            streams = pdata.get("streams") if isinstance(pdata, dict) else None
            if isinstance(streams, list) and streams and isinstance(streams[0], dict):
                total = _int_or_none(streams[0].get("nb_frames"))
                try:
                    sd = float(streams[0].get("duration"))
                    if sd > 0:
                        duration_ms = int(round(sd * 1000))
                except Exception:
                    pass
            if (duration_ms == NA) and isinstance(pdata, dict):
                fmt = pdata.get("format") if isinstance(pdata.get("format"), dict) else {}
                try:
                    fd = float(fmt.get("duration"))
                    if fd > 0:
                        duration_ms = int(round(fd * 1000))
                except Exception:
                    pass
            if not total or total <= 0:
                pr2 = subprocess.run(
                    [ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
                     "-show_entries", "stream=nb_read_frames", "-of", "json", str(gif_path)],
                    timeout=30, **run_kw)
                if pr2.returncode == 0:
                    try:
                        st2 = (json.loads(pr2.stdout or "{}").get("streams") or [])
                        if st2 and isinstance(st2[0], dict):
                            total = _int_or_none(st2[0].get("nb_read_frames"))
                    except Exception:
                        pass
        except FileNotFoundError:
            info["error"] = FFMPEG_MISSING_HINT
            return info
        except Exception as e:
            info["error"] = f"ffprobe 失败: {type(e).__name__}: {str(e)[:180]}"
            return info
        indices = _gif_frame_indices(total, cap) if total else [0]
        if not indices:
            info["error"] = "GIF 无可用帧"
            return info
        cols, rows = _gif_tile_layout(len(indices))
        padded = list(indices)
        if len(padded) < cols * rows:
            padded.extend([padded[-1]] * (cols * rows - len(padded)))
        expr = "+".join(f"eq(n,{i})" for i in padded)
        vf = (f"select='{expr}',setpts=N/FRAME_RATE/TB,"
              f"scale=w='min(360,iw)':h='min(360,ih)':force_original_aspect_ratio=decrease,"
              f"tile={cols}x{rows}")
        tmp = sheet_path.with_name(f".{sheet_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp.png")
        try:
            sheet_path.parent.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-nostdin", "-i", str(gif_path),
                 "-vf", vf, "-frames:v", "1", "-update", "1", str(tmp)],
                timeout=60, **run_kw)
            if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size <= 0:
                err = (r.stderr or r.stdout or "").strip().splitlines()
                info["error"] = "ffmpeg 拼图失败" + (f": {err[-1][:220]}" if err else f" (exit {r.returncode})")
                return info
            os.replace(tmp, sheet_path)
            if self._record_file is not None:
                try:
                    self._record_file(str(sheet_path), is_cache)
                except Exception:
                    pass
            info.update({
                "ok": True,
                "frames": len(indices),
                "layout": f"{cols}x{rows}",
                "total_frames": total if total and total > 0 else NA,
                "duration_ms": duration_ms,
            })
            return info
        except FileNotFoundError:
            info["error"] = FFMPEG_MISSING_HINT
            return info
        except Exception as e:
            info["error"] = f"ffmpeg 失败: {type(e).__name__}: {str(e)[:180]}"
            return info
        finally:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def _attach_comment_media(self, comments, *, context: str, no_media: bool = False,
                              out_dir: str | None = None, gif_frames: int = 6,
                              warnings: list[str] | None = None) -> None:
        """为评论 pictures 下载静态图/GIF；GIF 追加抽帧拼图路径。"""
        if no_media:
            return
        if isinstance(comments, dict):
            items = [comments]
        else:
            items = [c for c in (comments or []) if isinstance(c, dict)]
        if not items:
            return
        try:
            cap = max(1, min(int(gif_frames if gif_frames is not None else 6), 12))
        except Exception:
            cap = 6
        if out_dir:
            root = Path(str(out_dir)).expanduser().resolve()
            is_cache = False
        else:
            ctx = re.sub(r"[^0-9A-Za-z_.-]+", "_", str(context or "unknown")).strip("._") or "unknown"
            root = (_media_cache_dir("comments") / ctx).resolve()
            is_cache = True

        def warn(msg: str) -> None:
            if warnings is not None:
                warnings.append(msg)

        def proc(c: dict) -> None:
            pics = c.get("pictures")
            if isinstance(pics, list) and pics:
                rpid_raw = c.get("rpid_str") if c.get("rpid_str") not in (None, NA) else c.get("rpid")
                safe_rpid = re.sub(r"[^0-9A-Za-z_-]+", "_", str(rpid_raw or "na")) or "na"
                for pos, p in enumerate(pics, 1):
                    if not isinstance(p, dict):
                        continue
                    url = p.get("url")
                    if not isinstance(url, str) or not url or url == NA:
                        continue
                    idx = _int_or_none(p.get("index")) or pos
                    label = f"评论 {safe_rpid} 第{idx}张图"
                    try:
                        data, ext, _final = self._fetch_image_bytes(url, max_bytes=30 * 1024 * 1024, label=label)
                        dest = (root / safe_rpid / f"{idx:02d}{ext}").resolve()
                        self._write_bytes_atomic(dest, data)
                        if self._record_file is not None:
                            try:
                                self._record_file(str(dest), is_cache)
                            except Exception:
                                pass
                        p["path"] = str(dest)
                        p["is_gif"] = (ext == ".gif")
                        if p["is_gif"]:
                            sheet = (root / safe_rpid / f"{idx:02d}_sheet.png").resolve()
                            gi = self._make_gif_sheet(dest, sheet, max_frames=cap, is_cache=is_cache)
                            if gi.get("ok"):
                                p["sheet_path"] = str(sheet)
                                p["sheet_frames"] = gi.get("frames")
                                p["sheet_layout"] = gi.get("layout")
                                if gi.get("total_frames") not in (None, NA):
                                    p["gif_total_frames"] = gi.get("total_frames")
                                if gi.get("duration_ms") not in (None, NA):
                                    p["gif_duration_ms"] = gi.get("duration_ms")
                            else:
                                p["sheet_error"] = gi.get("error") or "gif_sheet_failed"
                                warn(f"{label} 的 GIF 抽帧拼图失败: {p['sheet_error']}")
                    except ReadOnlyError as e:
                        p["error"] = f"{e.reason}: {e.message}"
                        warn(f"{label}: {e.message}")
                    except Exception as e:
                        p["error"] = f"media_error: {type(e).__name__}"
                        warn(f"{label}: {type(e).__name__}")
            for r in c.get("replies_preview") or []:
                if isinstance(r, dict):
                    proc(r)

        for c in items:
            proc(c)

    @staticmethod
    def _norm_comment(c: dict, include_preview: bool = True) -> dict:
        if not isinstance(c, dict):
            return {"rpid": NA, "content": NA, "value": NA}
        member = c.get("member") if isinstance(c.get("member"), dict) else {}
        content = c.get("content")
        if isinstance(content, dict):
            text = str(content.get("message") or "")
        else:
            text = str(content or "")
        li = member.get("level_info") if isinstance(member.get("level_info"), dict) else {}
        rpid = c.get("rpid")
        out = {
            "rpid": rpid if rpid is not None else NA,
            "rpid_str": c.get("rpid_str") or (str(rpid) if rpid is not None else NA),
            "oid": c.get("oid") if c.get("oid") is not None else NA,
            "root": c.get("root") if c.get("root") is not None else NA,
            "parent": c.get("parent") if c.get("parent") is not None else NA,
            "author": {
                "mid": member.get("mid") if member.get("mid") is not None else c.get("mid", NA),
                "name": member.get("uname") or member.get("name") or NA,
                "face": _fix_url(member.get("avatar") or member.get("face")) or NA,
                "level": _int_or_none(li.get("current_level")) if _int_or_none(li.get("current_level")) is not None else (member.get("level") if member.get("level") is not None else NA),
            },
            "content": text,
            "ctime": c.get("ctime") if c.get("ctime") is not None else NA,
            "ctime_text": _ts_text(c.get("ctime")),
            "like": c.get("like") if c.get("like") is not None else NA,
            "reply_count": c.get("rcount") if c.get("rcount") is not None else (c.get("count") if c.get("count") is not None else 0),
            "is_top": bool(c.get("is_top")),
        }
        pics = _comment_pictures_from_content(content if isinstance(content, dict) else None)
        if pics:
            out["pictures"] = pics
        if include_preview:
            preview = []
            for r in c.get("replies") or []:
                if isinstance(r, dict):
                    preview.append(BiliRO._norm_comment(r, include_preview=False))
            out["replies_preview"] = preview
            out["replies_preview_count"] = len(preview)
        return out

    def _fetch_comments(self, aid: int, count: int, variant: str, sort: str,
                        comment_type: int = 1, oid=None, *,
                        media_ctx: str | None = None, no_comment_media: bool = False,
                        comment_media_out: str | None = None, gif_frames: int = 6,
                        warnings: list[str] | None = None) -> dict:
        count = max(0, int(count))
        if count == 0:
            return {"status": "disabled", "requested": 0, "count": 0, "items": [],
                    "variant_requested": variant, "variant_used": None}
        target_oid = oid if oid is not None else aid
        comment_type = int(comment_type or 1)
        variant = (variant or "auto").lower()
        if variant not in ("auto", "legacy", "main", "wbi_main"):
            raise ReadOnlyError("invalid_parameter", "video --comment-variant 支持 auto|legacy|main|wbi_main")
        sort = (sort or "hot").lower()
        if sort not in ("hot", "time", "replies"):
            raise ReadOnlyError("invalid_parameter", "video --comment-sort 支持 hot|time|replies")
        order = ["main", "wbi_main", "legacy"] if variant == "auto" else [variant]
        last_err: ReadOnlyError | None = None
        for v in order:
            try:
                items: list[dict] = []
                top_comments: list[dict] = []
                pages = 0
                truncated = False
                total_count = NA
                seen = set()
                if v in ("main", "wbi_main"):
                    mode = {"hot": 3, "time": 2, "replies": 2}.get(sort, 3)
                    nxt = 0
                    for _ in range(max(1, (count + 19) // 20 + 5)):
                        params = {"type": comment_type, "oid": target_oid, "mode": mode, "ps": 20}
                        if nxt:
                            params["next"] = nxt
                        d = self._get("/x/v2/reply/wbi/main" if v == "wbi_main" else "/x/v2/reply/main",
                                      params, wbi=(v == "wbi_main"))
                        pages += 1
                        data = d if isinstance(d, dict) else {}
                        cur = data.get("cursor") if isinstance(data.get("cursor"), dict) else {}
                        if cur.get("all_count") is not None:
                            total_count = _int_or_none(cur.get("all_count")) if _int_or_none(cur.get("all_count")) is not None else NA
                        if pages == 1:
                            for tc in data.get("top_replies") or []:
                                if isinstance(tc, dict):
                                    top_comments.append(self._norm_comment(tc))
                        batch = data.get("replies") or []
                        if not batch:
                            break
                        for c in batch:
                            if not isinstance(c, dict):
                                continue
                            rp = c.get("rpid")
                            if rp in seen:
                                continue
                            if rp is not None:
                                seen.add(rp)
                            items.append(self._norm_comment(c))
                            if len(items) >= count:
                                truncated = not bool(cur.get("is_end"))
                                break
                        if len(items) >= count:
                            truncated = truncated or not bool(cur.get("is_end"))
                            break
                        if cur.get("is_end"):
                            break
                        new_next = _int_or_none(cur.get("next"))
                        if not new_next or new_next == nxt:
                            break
                        nxt = new_next
                else:
                    sort_param = {"hot": 2, "time": 0, "replies": 1}.get(sort, 2)
                    for pn in range(1, max(1, (count + 19) // 20 + 5)):
                        d = self._get("/x/v2/reply", {"type": comment_type, "oid": target_oid, "pn": pn, "ps": 20,
                                                      "sort": sort_param})
                        pages += 1
                        data = d if isinstance(d, dict) else {}
                        page_info = data.get("page") if isinstance(data.get("page"), dict) else {}
                        if page_info.get("count") is not None:
                            total_count = _int_or_none(page_info.get("count")) if _int_or_none(page_info.get("count")) is not None else NA
                        if pages == 1:
                            top = data.get("top")
                            if isinstance(top, list):
                                for tc in top:
                                    if isinstance(tc, dict):
                                        top_comments.append(self._norm_comment(tc))
                        batch = data.get("replies") or []
                        if not batch:
                            break
                        for c in batch:
                            if not isinstance(c, dict):
                                continue
                            rp = c.get("rpid")
                            if rp in seen:
                                continue
                            if rp is not None:
                                seen.add(rp)
                            items.append(self._norm_comment(c))
                            if len(items) >= count:
                                truncated = True
                                break
                        if len(items) >= count:
                            break
                        if len(batch) < 20:
                            break
                        if total_count != NA and pn * 20 >= total_count:
                            break
                sec = {"status": "ok" if items else "empty", "count": len(items),
                       "requested": count, "total_count": total_count,
                       "items": items, "top_comments": top_comments,
                       "pages_fetched": pages, "truncated": bool(truncated),
                       "variant_requested": variant, "variant_used": v}
                if not items:
                    sec.update({"value": NA, "message": NA, "reason": "empty"})
                ctx = media_ctx or (f"av{target_oid}" if target_oid else "unknown")
                self._attach_comment_media(items + top_comments, context=ctx,
                                           no_media=no_comment_media, out_dir=comment_media_out,
                                           gif_frames=gif_frames, warnings=warnings)
                return sec
            except ReadOnlyError as e:
                last_err = e
                if v == order[-1]:
                    break
        e = last_err or ReadOnlyError("api_error", "评论获取失败")
        return _error_result(e.reason, NA, variant_requested=variant, variant_used=None,
                             error_message=e.message, requested=count, total_count=NA,
                             top_comments=[], pages_fetched=0, truncated=False)

    def video(self, target: dict, page_no: int | None = None, comments: int = 20,
              comment_variant: str = "auto", comment_sort: str = "hot",
              view_variant: str = "auto", playurl_variant: str = "auto",
              collections: str = "auto", collection_variant: str = "auto",
              slim: bool = False, cover_out: str | None = None,
              no_cover: bool = False, no_comment_media: bool = False,
              comment_media_out: str | None = None, gif_frames: int = 6) -> dict:
        parsed = target if isinstance(target, dict) else {}
        bvid = parsed.get("bvid")
        aid = parsed.get("aid")
        parsed_page = parsed.get("page")
        missing: list[dict] = []
        warnings: list[str] = []
        variants_used: dict = {}
        try:
            view, view_used = self._fetch_view(bvid, aid, view_variant)
        except ReadOnlyError as e:
            data = {"bvid": bvid or NA, "aid": aid if aid is not None else NA,
                    "title": NA, "duration": NA, "stat": NA, "owner": NA,
                    "creator_team": NA, "desc": NA, "qualities": NA, "collection": NA,
                    "comments": NA}
            return self._envelope("bili-ro video", False, data, variant_requested=view_variant,
                                  variants_used={}, missing=[_missing("video", e.reason, "视频详情")],
                                  error=e.as_dict())
        variants_used["view"] = view_used
        pages = view.get("pages") or []
        page_want = page_no if page_no is not None else parsed_page
        if page_want is None:
            page_want = 1
        try:
            page_want = int(page_want)
        except Exception as e:
            raise ReadOnlyError("invalid_parameter", f"分P无效: {page_want}") from e
        page_obj = next((p for p in pages if _int_or_none(p.get("page")) == page_want), None)
        if page_obj is None:
            if pages:
                raise ReadOnlyError("invalid_parameter", f"该视频共 {len(pages)} P，找不到 p={page_want}")
            page_obj = {}
        cid = _int_or_none(page_obj.get("cid")) or _int_or_none(view.get("cid"))
        stat_raw = view.get("stat") if isinstance(view.get("stat"), dict) else {}
        stat = {k: (_int_or_none(v) if _int_or_none(v) is not None else NA) for k, v in stat_raw.items()}
        owner_raw = view.get("owner") if isinstance(view.get("owner"), dict) else {}
        owner = {"mid": owner_raw.get("mid") if owner_raw.get("mid") is not None else NA,
                 "name": owner_raw.get("name") or NA,
                 "face": _fix_url(owner_raw.get("face")) or NA}
        staff_raw = view.get("staff") if isinstance(view.get("staff"), list) else []
        staff = []
        for s in staff_raw:
            if isinstance(s, dict):
                staff.append({"mid": s.get("mid") if s.get("mid") is not None else NA,
                              "name": s.get("name") or NA,
                              "face": _fix_url(s.get("face")) or NA,
                              "title": s.get("title") or s.get("role") or NA})
        team = ([{"mid": s.get("mid"), "name": s.get("name"), "role": s.get("title") or "合作创作者"}
                 for s in staff] if staff else
                [{"mid": owner["mid"], "name": owner["name"], "role": "UP主"}])
        dur = _int_or_none(view.get("duration"))
        ts = _int_or_none(view.get("pubdate"))
        data: dict = {
            "bvid": view.get("bvid") or bvid or NA,
            "aid": view.get("aid") or aid or NA,
            "cid": cid if cid is not None else NA,
            "page": page_want,
            "pages_count": len(pages) if pages else 1,
            "part": page_obj.get("part") or view.get("title") or NA,
            "title": view.get("title") or NA,
            "duration": dur if dur is not None else NA,
            "duration_text": fmt_duration(dur),
            "pubdate": ts if ts is not None else NA,
            "pubdate_text": _ts_text(ts),
            "pubdate_date": _ts_date(ts),
            "cover": _fix_url(view.get("pic")) or NA,
            "cover_path": NA,
            "desc": view.get("desc") or "",
            "owner": owner,
            "staff": staff,
            "is_collaboration": bool(staff),
            "creator_team": team,
            "stat": stat,
            "comment_count": stat.get("reply", NA),
            "pages": [{"page": p.get("page"), "cid": p.get("cid"), "part": p.get("part") or "",
                       "duration": p.get("duration"),
                       "duration_text": fmt_duration(p.get("duration"))}
                      for p in pages if isinstance(p, dict)],
            "variants_used": variants_used,
        }
        # 视频标签（slim/full 都返回；标签接口失败不阻塞主结果）
        tag_items = None
        try:
            tag_items = self._fetch_tags(
                data["bvid"] if data.get("bvid") not in (None, NA) else None,
                int(data["aid"]) if data.get("aid") not in (None, NA) else None)
            data["tags"] = [t["name"] for t in tag_items]
            data["tags_count"] = len(tag_items)
            variants_used["tags"] = "tag_archive"
        except ReadOnlyError as e:
            data["tags"] = NA
            data["tags_count"] = NA
            warnings.append(f"视频标签获取失败: {e.reason}")
            missing.append(_missing("video.tags", e.reason, "视频标签"))
        # 封面下载（默认缓存到 ~/.vlm-watch/cache/media/covers；--cover-out 可自定路径；--no-cover 跳过）
        if not no_cover and data.get("cover") not in (None, NA):
            cover_stem = str(data.get("bvid") or data.get("aid") or "cover")
            try:
                if cover_out:
                    p = Path(str(cover_out)).expanduser()
                    if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                        data["cover_path"] = self.download_image_file(
                            data["cover"], p, is_cache=False, label="视频封面")
                    else:
                        data["cover_path"] = self.download_image_to_dir(
                            data["cover"], p, cover_stem, is_cache=False, label="视频封面")
                else:
                    data["cover_path"] = self.download_image_to_dir(
                        data["cover"], _media_cache_dir("covers"), cover_stem, is_cache=True, label="视频封面")
                variants_used["cover"] = "download"
            except ReadOnlyError as e:
                warnings.append(f"封面下载失败: {e.reason}: {e.message}")
        elif no_cover:
            data["cover_skipped"] = True
        col_mode = (collections or "auto").lower()
        if col_mode not in ("auto", "all", "ugc", "creator", "off"):
            raise ReadOnlyError("invalid_parameter", "video --collections 支持 auto|all|ugc|creator|off")
        if slim:
            # --slim 只保留标题/UP/简介/统计等摘要，跳过清晰度、合集、评论与分P列表请求
            data.pop("staff", None)
            data.pop("pages", None)
            data["omitted"] = ["pages", "qualities", "collection", "comments"]
            data["slim"] = True
            variants_used["slim"] = True
            data["variants_used"] = variants_used
            env = self._envelope("bili-ro video", True, data, variant_requested=view_variant,
                                 variants_used=variants_used, missing=missing, warnings=warnings)
            env["slim"] = True
            return env
        if tag_items is not None:
            data["tags_detail"] = tag_items
        # 评论总数接口（额外校验）
        try:
            rc = self._get("/x/v2/reply/count", {"type": 1, "oid": data["aid"]})
            data["comment_count_api"] = _int_or_none((rc or {}).get("count")) if isinstance(rc, dict) and _int_or_none((rc or {}).get("count")) is not None else NA
        except ReadOnlyError as e:
            data["comment_count_api"] = NA
            warnings.append(f"reply/count 获取失败: {e.reason}")

        # 清晰度
        if cid is not None:
            q = self._fetch_qualities(view, cid, playurl_variant)
            data["qualities"] = q
            variants_used["playurl"] = q.get("variant_used")
            if q.get("status") != "ok":
                missing.append(_missing("video.qualities", q.get("reason") or "unavailable", "清晰度"))
        else:
            data["qualities"] = _error_result("not_found", NA, variant_requested=playurl_variant, variant_used=None)
            missing.append(_missing("video.qualities", "not_found", "清晰度"))

        # 合集
        if col_mode == "off":
            data["collection"] = {"status": "disabled"}
        else:
            ug = self._norm_ugc_season(view.get("ugc_season"))
            creator = None
            if col_mode in ("auto", "all", "creator"):
                if owner.get("mid") != NA:
                    creator = self._fetch_creator_collections(int(owner["mid"]), collection_variant)
                    variants_used["creator_collections"] = creator.get("variant_used")
                else:
                    creator = _error_result("not_found", NA, variant_requested=collection_variant, variant_used=None)
            col_obj = {}
            if col_mode in ("auto", "all", "ugc"):
                col_obj["ugc_season"] = ug
                if ug == NA:
                    missing.append(_missing("video.collection.ugc_season", "empty", "视频所属合集"))
            if col_mode in ("auto", "all", "creator"):
                col_obj["creator"] = creator
                if creator and creator.get("status") != "ok":
                    missing.append(_missing("video.collection.creator", creator.get("reason") or "empty", "创作者合集列表"))
            col_obj["mode"] = col_mode
            data["collection"] = col_obj

        # 评论
        cm = self._fetch_comments(int(data["aid"]) if data["aid"] != NA else 0, comments,
                                  comment_variant, comment_sort,
                                  media_ctx=str(data.get("bvid") or f"av{data.get('aid')}"),
                                  no_comment_media=no_comment_media,
                                  comment_media_out=comment_media_out,
                                  gif_frames=gif_frames, warnings=warnings)
        data["comments"] = cm
        variants_used["comments"] = cm.get("variant_used")
        if cm.get("status") in ("empty", "error"):
            missing.append(_missing("video.comments", cm.get("reason") or "empty", "评论"))
        data["variants_used"] = variants_used
        return self._envelope("bili-ro video", True, data, variant_requested=view_variant,
                              variants_used=variants_used, missing=missing, warnings=warnings)

    # ------------------------------------------------------------------ #
    # 5b) 图文浏览：opus（动态图文） / article（专栏长文）
    # ------------------------------------------------------------------ #
    def _prepare_content_images(self, images: list[dict], spec, out_dir,
                                default_dir: Path, label: str = "图文") -> tuple[dict, list[str]]:
        norm = []
        for x in images or []:
            if isinstance(x, str):
                u = _fix_url(x)
                if u:
                    norm.append({"url": u, "width": None, "height": None})
            elif isinstance(x, dict):
                u = _fix_url(x.get("url") or x.get("src"))
                if u:
                    norm.append({"url": u, "width": _int_or_none(x.get("width")),
                                 "height": _int_or_none(x.get("height"))})
        total = len(norm)
        selected = _parse_images_spec(spec, total)
        custom_out = bool(out_dir is not None and str(out_dir).strip())
        dest_dir = (Path(str(out_dir)).expanduser().resolve() if custom_out
                    else Path(default_dir).expanduser().resolve())
        shown: list[dict] = []
        warnings: list[str] = []
        if selected:
            dest_dir.mkdir(parents=True, exist_ok=True)
            for idx in selected:
                img = norm[idx - 1]
                entry = {"index": idx, "url": img["url"], "path": NA,
                         "width": img["width"] if img["width"] is not None else NA,
                         "height": img["height"] if img["height"] is not None else NA}
                try:
                    entry["path"] = self.download_image_to_dir(
                        img["url"], dest_dir, f"{idx:02d}",
                        is_cache=not custom_out, label=f"{label}第 {idx} 张图")
                except ReadOnlyError as e:
                    entry["error"] = f"{e.reason}: {e.message}"
                    warnings.append(f"{label}第 {idx} 张图下载失败: {e.reason}")
                shown.append(entry)
        meta = {
            "images_total": total,
            "images_selected": selected,
            "images_shown_count": len(shown),
            "images_failed": sum(1 for x in shown if x.get("path") == NA),
            "images_omitted": max(0, total - len(selected)),
            "images_shown": shown,
            "image_dir": str(dest_dir) if selected else NA,
            "out_is_cache": not custom_out,
        }
        if total > len(selected):
            meta["images_hint"] = (f"共 {total} 张，未选 {total - len(selected)} 张；"
                                   f"用 --images 2,4 或 --images all 查看指定图")
        return meta, warnings

    def opus(self, target, images_spec=None, out_dir=None, comments: int = 10,
             comment_sort: str = "hot", comment_variant: str = "auto",
             max_chars: int = 4000, no_comment_media: bool = False,
             comment_media_out: str | None = None, gif_frames: int = 6) -> dict:
        parsed = self._parse_opus_target(target)
        oid = parsed["id"]
        comments_n = max(0, min(int(comments), 100))
        sort = (comment_sort or "hot").lower()
        if sort not in ("hot", "time", "replies"):
            raise ReadOnlyError("invalid_parameter", "opus --comment-sort 支持 hot|time")
        missing: list[dict] = []
        warnings: list[str] = []
        try:
            d = self._get("/x/polymer/web-dynamic/v1/opus/detail", {"id": oid})
        except ReadOnlyError as e:
            data = {"opus_id": oid, "url": parsed["url"], "title": NA, "text": NA,
                    "images_total": NA, "comments": NA, "value": NA, "reason": e.reason}
            return self._envelope("bili-ro opus", False, data, variant_requested=comment_variant,
                                  variants_used={}, missing=[_missing("opus", e.reason, "图文详情")],
                                  error=e.as_dict())
        item = d.get("item") if isinstance(d, dict) and isinstance(d.get("item"), dict) else {}
        info = self._opus_detail_info(item)
        text = info.get("text") or ""
        text_out, text_truncated = _truncate_output_text(text, max_chars)
        ts = _int_or_none(info.get("pub_ts"))
        stat_raw = info.get("stat") if isinstance(info.get("stat"), dict) else {}
        stat_norm = {k: (_int_or_none(v) if _int_or_none(v) is not None else NA)
                     for k, v in stat_raw.items()} if stat_raw else NA
        comment_count = (stat_norm.get("comment") if isinstance(stat_norm, dict) else NA)
        meta, img_warnings = self._prepare_content_images(
            info.get("image_items") or [], images_spec, out_dir,
            _media_cache_dir("opus") / str(oid), label="图文")
        warnings.extend(img_warnings)
        author = info.get("author") if isinstance(info.get("author"), dict) and info.get("author") else NA
        data = {
            "opus_id": oid,
            "dynamic_id": info.get("dynamic_id") or oid,
            "url": parsed["url"],
            "title": info.get("title") or NA,
            "author": author,
            "pubdate": ts if ts is not None else NA,
            "pubdate_text": _ts_text(ts),
            "pubdate_date": _ts_date(ts),
            "date": _ts_date(ts),
            "text": text_out if text_out else NA,
            "text_total_chars": len(text),
            "text_truncated": bool(text_truncated),
            "stat": stat_norm,
            "comment_count": comment_count,
        }
        data.update(meta)
        # 评论：opus 的 comment_type / oid 来自 basic（通常 type=11，oid 与 opus_id 不同）
        cid = info.get("comment_id")
        ctype = info.get("comment_type") or 11
        if comments_n > 0 and cid:
            cm = self._fetch_comments(0, comments_n, comment_variant, sort,
                                      comment_type=ctype, oid=cid, media_ctx=f"opus_{oid}",
                                      no_comment_media=no_comment_media,
                                      comment_media_out=comment_media_out,
                                      gif_frames=gif_frames, warnings=warnings)
        elif comments_n > 0:
            cm = _error_result("not_found", NA, variant_requested=comment_variant, variant_used=None,
                               error_message="图文缺少评论 oid", requested=comments_n,
                               total_count=NA, top_comments=[], pages_fetched=0, truncated=False)
            warnings.append("图文缺少评论 oid，无法获取评论")
        else:
            cm = {"status": "disabled", "requested": 0, "count": 0, "items": [],
                  "variant_requested": comment_variant, "variant_used": None}
        data["comments"] = cm
        if comment_count == NA and isinstance(cm.get("total_count"), int):
            data["comment_count"] = cm.get("total_count")
        if cm.get("status") in ("empty", "error"):
            missing.append(_missing("opus.comments", cm.get("reason") or "empty", "评论"))
        variants_used = {"opus_detail": "opus/detail", "comments": cm.get("variant_used")}
        return self._envelope("bili-ro opus", True, data, variant_requested=comment_variant,
                              variants_used=variants_used, missing=missing, warnings=warnings)

    def article(self, target, images_spec=None, out_dir=None, comments: int = 10,
                comment_sort: str = "hot", comment_variant: str = "auto",
                max_chars: int = 4000, no_comment_media: bool = False,
                comment_media_out: str | None = None, gif_frames: int = 6) -> dict:
        parsed = self._parse_article_target(target)
        aid = parsed["id"]
        comments_n = max(0, min(int(comments), 100))
        sort = (comment_sort or "hot").lower()
        if sort not in ("hot", "time", "replies"):
            raise ReadOnlyError("invalid_parameter", "article --comment-sort 支持 hot|time")
        missing: list[dict] = []
        warnings: list[str] = []
        try:
            d = self._get("/x/article/view", {"id": aid})
        except ReadOnlyError as e:
            data = {"article_id": aid, "url": parsed["url"], "title": NA, "text": NA,
                    "images_total": NA, "comments": NA, "value": NA, "reason": e.reason}
            return self._envelope("bili-ro article", False, data, variant_requested=comment_variant,
                                  variants_used={}, missing=[_missing("article", e.reason, "专栏详情")],
                                  error=e.as_dict())
        raw = d if isinstance(d, dict) else {}
        text = _html_block_text(raw.get("content") or "")
        if not text:
            text = _html_text(raw.get("summary") or "")
        text_out, text_truncated = _truncate_output_text(text, max_chars)
        ts = _int_or_none(raw.get("publish_time") or raw.get("ctime"))
        ar = raw.get("author") if isinstance(raw.get("author"), dict) else {}
        author = {
            "mid": ar.get("mid") if ar.get("mid") is not None else NA,
            "name": _html_text(ar.get("name") or "") or NA,
            "face": _fix_url(ar.get("face")) or NA,
        }
        stats_raw = raw.get("stats") if isinstance(raw.get("stats"), dict) else {}
        stat = {}
        for k in ("view", "favorite", "like", "coin", "share", "reply", "dislike", "dynamic"):
            v = _int_or_none(stats_raw.get(k))
            stat[k] = v if v is not None else NA
        comment_count = stat.get("reply", NA)
        img_urls = raw.get("origin_image_urls") if isinstance(raw.get("origin_image_urls"), list) and raw.get("origin_image_urls") else raw.get("image_urls")
        img_items: list[dict] = []
        seen_img: set[str] = set()
        for u in img_urls or []:
            if isinstance(u, dict):
                u = u.get("url") or u.get("src")
            u = _fix_url(u)
            if u and u not in seen_img:
                seen_img.add(u)
                img_items.append({"url": u, "width": None, "height": None})
        tags_detail = []
        for t in raw.get("tags") or []:
            if isinstance(t, dict):
                name = _html_text(t.get("name") or "")
                if name:
                    tags_detail.append({"tid": t.get("tid") if t.get("tid") is not None else NA, "name": name})
        meta, img_warnings = self._prepare_content_images(
            img_items, images_spec, out_dir, _media_cache_dir("article") / str(aid), label="专栏")
        warnings.extend(img_warnings)
        data = {
            "article_id": aid,
            "url": parsed["url"],
            "title": _html_text(raw.get("title") or "") or NA,
            "author": author,
            "pubdate": ts if ts is not None else NA,
            "pubdate_text": _ts_text(ts),
            "pubdate_date": _ts_date(ts),
            "date": _ts_date(ts),
            "words": _int_or_none(raw.get("words")) if _int_or_none(raw.get("words")) is not None else NA,
            "text": text_out if text_out else NA,
            "text_total_chars": len(text),
            "text_truncated": bool(text_truncated),
            "stat": stat,
            "comment_count": comment_count,
            "tags": [t["name"] for t in tags_detail],
            "tags_count": len(tags_detail),
            "tags_detail": tags_detail,
            "banner": _fix_url(raw.get("banner_url")) or NA,
        }
        data.update(meta)
        if comments_n > 0:
            cm = self._fetch_comments(0, comments_n, comment_variant, sort,
                                      comment_type=12, oid=aid, media_ctx=f"article_{aid}",
                                      no_comment_media=no_comment_media,
                                      comment_media_out=comment_media_out,
                                      gif_frames=gif_frames, warnings=warnings)
        else:
            cm = {"status": "disabled", "requested": 0, "count": 0, "items": [],
                  "variant_requested": comment_variant, "variant_used": None}
        data["comments"] = cm
        if comment_count == NA and isinstance(cm.get("total_count"), int):
            data["comment_count"] = cm.get("total_count")
        if cm.get("status") in ("empty", "error"):
            missing.append(_missing("article.comments", cm.get("reason") or "empty", "评论"))
        variants_used = {"article": "article/view", "comments": cm.get("variant_used")}
        return self._envelope("bili-ro article", True, data, variant_requested=comment_variant,
                              variants_used=variants_used, missing=missing, warnings=warnings)

    # ------------------------------------------------------------------ #
    # 6) comment-replies
    # ------------------------------------------------------------------ #
    def comment_replies(self, target: dict, rpid, max_pages: int = 50, limit: int = 1000,
                        variant: str = "auto", no_comment_media: bool = False,
                        comment_media_out: str | None = None, gif_frames: int = 6) -> dict:
        variant = (variant or "auto").lower()
        if variant not in ("auto", "legacy"):
            raise ReadOnlyError("invalid_parameter", "comment-replies --variant 支持 auto|legacy（B站仅有该稳定只读端点）")
        rpid_str = str(rpid or "").strip()
        if not rpid_str or _int_or_none(rpid_str) is None:
            raise ReadOnlyError("invalid_parameter", "--rpid 必须是评论 ID（rpid）")
        max_pages = max(1, min(int(max_pages), 50))
        limit = max(1, min(int(limit), 1000))
        parsed = target if isinstance(target, dict) else {}
        missing: list[dict] = []
        warnings: list[str] = []
        try:
            view, view_used = self._fetch_view(parsed.get("bvid"), parsed.get("aid"), "auto")
        except ReadOnlyError as e:
            data = {"bvid": parsed.get("bvid") or NA, "aid": parsed.get("aid") or NA,
                    "rpid": rpid_str, "root": NA, "replies": [], "value": NA,
                    "reason": e.reason}
            return self._envelope("bili-ro comment-replies", False, data, variant_requested=variant,
                                  variants_used={}, missing=[_missing("comment-replies", e.reason, "评论")],
                                  error=e.as_dict())
        aid = view.get("aid")
        bvid = view.get("bvid")
        root_raw = {}
        replies: list[dict] = []
        seen = set()
        pages_fetched = 0
        truncated = False
        total_count = NA
        ok_fetch = False
        last_err: ReadOnlyError | None = None
        for pn in range(1, max_pages + 1):
            try:
                d = self._get("/x/v2/reply/reply",
                              {"type": 1, "oid": aid, "root": int(rpid_str), "pn": pn, "ps": 20})
                ok_fetch = True
            except ReadOnlyError as e:
                last_err = e
                break
            pages_fetched += 1
            data = d if isinstance(d, dict) else {}
            if not root_raw and isinstance(data.get("root"), dict):
                root_raw = data["root"]
            page_info = data.get("page") if isinstance(data.get("page"), dict) else {}
            if page_info.get("count") is not None:
                total_count = _int_or_none(page_info.get("count")) if _int_or_none(page_info.get("count")) is not None else NA
            batch = data.get("replies") or []
            if not batch:
                break
            for r in batch:
                if not isinstance(r, dict):
                    continue
                rp = r.get("rpid")
                if rp in seen:
                    continue
                if rp is not None:
                    seen.add(rp)
                replies.append(self._norm_comment(r, include_preview=False))
                if len(replies) >= limit:
                    truncated = True
                    break
            if len(replies) >= limit:
                break
            if len(batch) < 20:
                break
            if total_count != NA and pn * 20 >= total_count:
                break
        else:
            truncated = True
        root_norm = self._norm_comment(root_raw, include_preview=False) if root_raw else NA
        if root_raw.get("rcount") is not None and total_count == NA:
            total_count = _int_or_none(root_raw.get("rcount")) if _int_or_none(root_raw.get("rcount")) is not None else NA
        status = "ok" if (root_norm != NA or replies) else ("error" if not ok_fetch else "empty")
        data = {
            "bvid": bvid or NA, "aid": aid if aid is not None else NA,
            "rpid": rpid_str, "root": root_norm, "replies": replies,
            "count": len(replies), "total_count": total_count,
            "pages_fetched": pages_fetched, "truncated": bool(truncated),
            "variant_requested": variant, "variant_used": "legacy" if ok_fetch else None,
            "view_variant_used": view_used,
        }
        ok = ok_fetch and status in ("ok", "empty")
        err = None
        if not ok_fetch:
            e = last_err or ReadOnlyError("api_error", "评论回复获取失败")
            data.update({"status": "error", "value": NA, "message": NA, "reason": e.reason})
            missing.append(_missing("comment-replies", e.reason, "指定评论及回复"))
            err = e.as_dict()
        elif status == "empty":
            data.update({"status": "empty", "value": NA, "message": NA, "reason": "empty"})
            missing.append(_missing("comment-replies", "empty", "指定评论及回复"))
        else:
            data["status"] = "ok"
        media_nodes = ([root_norm] if isinstance(root_norm, dict) else []) + replies
        self._attach_comment_media(media_nodes, context=str(bvid or f"av{aid}"),
                                   no_media=no_comment_media, out_dir=comment_media_out,
                                   gif_frames=gif_frames, warnings=warnings)
        return self._envelope("bili-ro comment-replies", ok, data, variant_requested=variant,
                              variants_used={"replies": "legacy"}, missing=missing,
                              warnings=warnings, error=err)

    # ------------------------------------------------------------------ #
    # 统一输出
    # ------------------------------------------------------------------ #
    def _envelope(self, cmd: str, ok: bool, data, *, variant_requested=None,
                  variants_used=None, missing=None, warnings=None, error=None) -> dict:
        out = {
            "schema": RO_SCHEMA,
            "plugin": PLUGIN_NAME,
            "version": self.version,
            "command": cmd,
            "ok": bool(ok),
            "variant_requested": variant_requested,
            "variants_used": variants_used or {},
            "fetched_at": _now_iso(),
            "data": data,
            "missing": missing or [],
            "warnings": warnings or [],
            "fallback": NA,
            "error": error,
        }
        return out


def error_envelope(cmd: str, version: str, exc: Exception) -> dict:
    if isinstance(exc, ReadOnlyError):
        err = exc.as_dict()
    elif isinstance(exc, ValueError):
        err = {"code": "invalid_parameter", "message": str(exc)}
    else:
        err = {"code": "internal_error", "message": f"{type(exc).__name__}: {exc}"}
    return {
        "schema": RO_SCHEMA, "plugin": PLUGIN_NAME, "version": version,
        "command": cmd, "ok": False, "variant_requested": None, "variants_used": {},
        "fetched_at": _now_iso(), "data": {"value": NA, "reason": err["code"]},
        "missing": [{"field": cmd, "reason": err["code"]}], "warnings": [],
        "fallback": NA, "error": err,
    }


def resolve_video_options(args) -> tuple[int, str, bool]:
    """解析 video 的 comments/collections/slim 默认值；slim 时默认不取评论/合集。"""
    slim = bool(getattr(args, "slim", False))
    comments = getattr(args, "comments", None)
    if comments is None:
        comments = 0 if slim else 20
    collections = getattr(args, "collections", None)
    if collections is None:
        collections = "off" if slim else "auto"
    return int(comments), str(collections), slim


def run_command(args, *, cookie: str | None, version: str, parse_video_ref=None,
                record_file=None) -> dict:
    cmd = str(getattr(args, "ro_cmd", "") or "")
    client = BiliRO(cookie=cookie, version=version, record_file=record_file)
    try:
        if cmd == "profile":
            return client.profile(args.uid, getattr(args, "out", None), getattr(args, "variant", "auto"))
        if cmd == "posts":
            return client.posts(args.uid, getattr(args, "date_from", None), getattr(args, "date_to", None),
                                getattr(args, "types", "video,opus,audio,dynamic"),
                                getattr(args, "limit", 100), getattr(args, "max_pages", 10),
                                getattr(args, "video_variant", "auto"),
                                getattr(args, "dynamic_variant", "auto"),
                                getattr(args, "opus_variant", "auto"),
                                getattr(args, "audio_variant", "auto"))
        if cmd == "favorites":
            return client.favorites(args.uid, getattr(args, "folder", None),
                                    getattr(args, "variant", "auto"),
                                    getattr(args, "content_variant", "auto"),
                                    getattr(args, "limit", 50), getattr(args, "max_pages", 3))
        if cmd == "bangumi":
            return client.bangumi(args.uid, getattr(args, "type", "bangumi"),
                                  getattr(args, "status", "all"),
                                  getattr(args, "page", 1), getattr(args, "page_size", 20),
                                  getattr(args, "limit", 20), getattr(args, "max_pages", 10),
                                  bool(getattr(args, "full", False)))
        if cmd == "coins":
            return client.coins(args.uid, getattr(args, "limit", 20),
                                bool(getattr(args, "full", False)))
        if cmd == "likes":
            return client.likes(args.uid, getattr(args, "limit", 20),
                                bool(getattr(args, "full", False)))
        if cmd == "upstat":
            return client.upstat(args.uid, bool(getattr(args, "full", False)))
        if cmd == "followings":
            return client.followings(args.uid, getattr(args, "group", "all"),
                                     getattr(args, "sort", None),
                                     getattr(args, "page", 1), getattr(args, "page_size", 20),
                                     getattr(args, "limit", 20), getattr(args, "max_pages", 10),
                                     bool(getattr(args, "full", False)))
        if cmd == "followers":
            return client.followers(args.uid, getattr(args, "page", 1),
                                    getattr(args, "page_size", 20), getattr(args, "limit", 20),
                                    getattr(args, "max_pages", 10),
                                    bool(getattr(args, "full", False)))
        if cmd == "messages":
            return client.messages(getattr(args, "section", "my"), getattr(args, "limit", 20),
                                   bool(getattr(args, "full", False)), getattr(args, "cursor", None),
                                   getattr(args, "max_pages", 3), getattr(args, "talker_id", None),
                                   getattr(args, "dialog_type", 1))
        if cmd == "search":
            return client.search(args.keyword, getattr(args, "type", "all"),
                                 getattr(args, "page", 1), getattr(args, "limit", 20),
                                 getattr(args, "variant", "auto"), getattr(args, "order", None),
                                 getattr(args, "date_from", None), getattr(args, "date_to", None),
                                 getattr(args, "min_duration", None), getattr(args, "max_duration", None))
        if cmd == "hot":
            return client.hot(getattr(args, "limit", 10))
        if cmd == "recommend":
            return client.recommend(getattr(args, "limit", 12), getattr(args, "fresh_idx", 1))
        if cmd == "related":
            target = parse_video_ref(args.target) if parse_video_ref else _fallback_parse_ref(args.target)
            return client.related(target, getattr(args, "limit", 20))
        if cmd == "video":
            target = parse_video_ref(args.target) if parse_video_ref else _fallback_parse_ref(args.target)
            comments_n, collections_mode, slim = resolve_video_options(args)
            return client.video(target, getattr(args, "page", None), comments_n,
                                getattr(args, "comment_variant", "auto"),
                                getattr(args, "comment_sort", "hot"),
                                getattr(args, "view_variant", "auto"),
                                getattr(args, "playurl_variant", "auto"),
                                collections_mode,
                                getattr(args, "collection_variant", "auto"),
                                slim=slim,
                                cover_out=getattr(args, "cover_out", None),
                                no_cover=bool(getattr(args, "no_cover", False)),
                                no_comment_media=bool(getattr(args, "no_comment_media", False)),
                                comment_media_out=getattr(args, "comment_media_out", None),
                                gif_frames=getattr(args, "gif_frames", 6))
        if cmd == "opus":
            return client.opus(args.target, getattr(args, "images", None), getattr(args, "out", None),
                               getattr(args, "comments", 10), getattr(args, "comment_sort", "hot"),
                               "auto", getattr(args, "max_chars", 4000),
                               no_comment_media=bool(getattr(args, "no_comment_media", False)),
                               comment_media_out=getattr(args, "comment_media_out", None),
                               gif_frames=getattr(args, "gif_frames", 6))
        if cmd == "article":
            return client.article(args.target, getattr(args, "images", None), getattr(args, "out", None),
                                  getattr(args, "comments", 10), getattr(args, "comment_sort", "hot"),
                                  "auto", getattr(args, "max_chars", 4000),
                                  no_comment_media=bool(getattr(args, "no_comment_media", False)),
                                  comment_media_out=getattr(args, "comment_media_out", None),
                                  gif_frames=getattr(args, "gif_frames", 6))
        if cmd == "comment-replies":
            target = parse_video_ref(args.target) if parse_video_ref else _fallback_parse_ref(args.target)
            return client.comment_replies(target, args.rpid, getattr(args, "max_pages", 50),
                                          getattr(args, "limit", 1000), getattr(args, "variant", "auto"),
                                          no_comment_media=bool(getattr(args, "no_comment_media", False)),
                                          comment_media_out=getattr(args, "comment_media_out", None),
                                          gif_frames=getattr(args, "gif_frames", 6))
        raise ReadOnlyError("invalid_parameter", f"未知子命令: {cmd}")
    except ReadOnlyError as e:
        return error_envelope(f"bili-ro {cmd}", version, e)
    except Exception as e:
        return error_envelope(f"bili-ro {cmd}", version, e)


def _fallback_parse_ref(src: str) -> dict:
    s = str(src or "").strip()
    m = re.search(r"[?&]p=(\d+)", s)
    page = int(m.group(1)) if m else None
    mb = re.search(r"(BV[0-9A-Za-z]{10})", s)
    if mb:
        return {"bvid": mb.group(1), "aid": None, "page": page}
    ma = re.search(r"(?:av|/av)(\d+)", s, re.I)
    if ma:
        return {"bvid": None, "aid": int(ma.group(1)), "page": page}
    raise ReadOnlyError("invalid_parameter", f"无法识别的 B站视频: {src}")


# --------------------------------------------------------------------------- #
# 自检（纯函数，不联网）
# --------------------------------------------------------------------------- #
def selftest() -> None:
    # 1) CSRF token 绝不进入只读请求 Cookie
    sc = sanitize_cookie("SESSDATA=secret; bili_jct=csrf_secret; DedeUserID=1")
    assert "bili_jct" not in sc and "csrf_secret" not in sc and "SESSDATA=secret" in sc, sc
    # 2) 只读端点白名单
    _validate_readonly_url("https://api.bilibili.com/x/web-interface/view")
    _validate_readonly_url("https://account.bilibili.com/site/getCoin")
    for ep in ("/x/space/bangumi/follow/list", "/x/space/coin/video", "/x/space/like/video"):
        _validate_readonly_url("https://api.bilibili.com" + ep)
    for bad in ("https://api.bilibili.com/x/v2/reply/add",
                "https://api.bilibili.com/x/v3/fav/folder/add",
                "https://api.bilibili.com/x/player/playurl",
                "http://api.bilibili.com/x/web-interface/view",
                "https://evil.example.com/x/web-interface/view"):
        try:
            if bad == "https://api.bilibili.com/x/player/playurl":
                # playurl 是只读接口，确实在白名单里；跳过此条
                continue
            _validate_readonly_url(bad)
            raise AssertionError("应拒绝非白名单端点: " + bad)
        except ReadOnlyViolation:
            pass
    # 3) 日期解析与闭区间（UTC+8）
    a = parse_date_arg("2026-12-01")
    b = parse_date_arg("2026-12-01", end=True)
    assert b - a == 86399, (a, b)
    assert _ts_date(a) == "2026-12-01"
    try:
        parse_date_arg("2026/12/01")
        raise AssertionError("应拒绝非法日期")
    except ReadOnlyError:
        pass
    # 4) 经验条 / 大会员 / 时长 / HTML 清洗 / 回退短语
    exp = BiliRO._parse_exp({"current_level": 5, "current_exp": 12000, "current_min": 10000, "next_exp": 20000})
    assert exp["progress_percent"] == 20.0 and exp["remaining"] == 8000, exp
    assert BiliRO._parse_exp(None) == NA
    vip = BiliRO._parse_vip({"type": 2, "status": 1, "label": {"text": "年度大会员"}, "due_date": 1893456000})
    assert vip["is_vip"] and vip["label"] == "年度大会员", vip
    # 大会员到期时间毫秒时间戳兼容；他人收藏夹空结果可读提示；click/dm/scores 本地重排
    vip_ms = BiliRO._parse_vip({"type": 2, "status": 1, "label": {"text": "年度大会员"},
                                "due_date": 1820505600000})
    assert vip_ms["due_date_text"] == _ts_text(1820505600) and vip_ms["due_date_text"] != NA, vip_ms
    assert _ts_date(1820505600000) == _ts_date(1820505600) == "2027-09-10", _ts_date(1820505600000)
    assert BiliRO._fav_empty_message("created", False) != NA and "对方" in BiliRO._fav_empty_message("created", False)
    assert BiliRO._fav_empty_message("collected", False) != NA and "未公开" in BiliRO._fav_empty_message("collected", False)
    assert "还没有" in BiliRO._fav_empty_message("created", True)
    rk_items = [{"bvid": "a", "play": 10, "danmaku": 300},
                {"bvid": "b", "play": 50, "danmaku": 20},
                {"bvid": "c", "play": 30, "danmaku": 100}]
    sl1, all1 = BiliRO._rerank_search_items(rk_items, "click", 1, 2)
    assert [x["bvid"] for x in sl1] == ["b", "c"] and [x["bvid"] for x in all1] == ["b", "c", "a"], all1
    sl2, _ = BiliRO._rerank_search_items(rk_items, "dm", 1, 3)
    assert [x["bvid"] for x in sl2] == ["a", "c", "b"], sl2
    assert [x["bvid"] for x in BiliRO._rerank_search_items(rk_items, "click", 2, 2)[0]] == ["a"]
    assert fmt_duration(144) == "02:24" and fmt_duration(3723) == "1:02:03"
    assert _html_text('<em class="keyword">科技</em>&amp;生活') == "科技&生活"
    assert NA == "无法获取或为空"
    assert _num_or_none(1069.5) == 1069.5 and _int_or_none("--") is None
    # 5) 评论归一化与系统预览二级评论
    c = {"rpid": 123, "rpid_str": "123", "oid": 1, "root": 0, "parent": 0, "ctime": 1700000000,
         "like": 9, "rcount": 2, "member": {"mid": 7, "name": "u", "avatar": "//i0.hdslb.com/a.jpg",
                                           "level_info": {"current_level": 4}},
         "content": {"message": "一级评论"},
         "replies": [{"rpid": 124, "member": {"mid": 8, "name": "v"}, "content": {"message": "二级"}}]}
    nc = BiliRO._norm_comment(c)
    assert nc["content"] == "一级评论" and nc["author"]["level"] == 4 and nc["replies_preview_count"] == 1, nc
    assert nc["replies_preview"][0]["content"] == "二级" and nc["author"]["face"].startswith("https://"), nc
    # 6) 动态归一化 + 图文从动态提取 + 音频识别
    dyn = {"id_str": "999", "type": "DYNAMIC_TYPE_DRAW", "modules": {
        "module_author": {"mid": 2, "name": "UP", "face": "//face", "pub_ts": 1766361600},
        "module_dynamic": {"desc": {"text": "图文内容"}, "major": {"type": "MAJOR_TYPE_DRAW",
                                                               "draw": {"items": [{"src": "//img/1.jpg"}]}}},
        "module_stat": {"like": 1, "comment": 2, "forward": 3, "coin": 4, "favorite": 5}}}
    nd = BiliRO._norm_dynamic(dyn)
    assert nd["images"] == ["https://img/1.jpg"] and nd["pub_ts"] == 1766361600, nd
    assert nd["stat"]["like"] == 1 and nd["stat"]["comment"] == 2 and nd["stat"]["forward"] == 3, nd
    assert BiliRO._is_opus_dynamic(nd)
    # desktop 动态 modules 为列表结构（module_author.user / dyn_archive / module_desc / 嵌套 count）
    dyn_desktop = {"id_str": "1001", "type": "DYNAMIC_TYPE_AV", "modules": [
        {"module_type": "MODULE_TYPE_AUTHOR", "module_author": {
            "pub_ts": 1766361600, "pub_text": "10月07日 · 投稿了视频",
            "user": {"mid": 2, "name": "UP", "face": "//face"},
            "more": {"three_point_items": [{"type": "THREE_POINT_TOP", "label": "取消置顶",
                                            "params": {"status": True}}]}}},
        {"module_type": "MODULE_TYPE_DYNAMIC", "module_dynamic": {
            "type": "MDL_DYN_TYPE_ARCHIVE",
            "dyn_archive": {"aid": "100000000000001", "bvid": "BV1TEST00001", "title": "示例视频",
                            "desc": "简介", "cover": "//cover.jpg", "duration_text": "01:01",
                            "stat": {"play": "1.5万", "danmaku": "17", "like": "100"}}}},
        {"module_type": "MODULE_TYPE_STAT", "module_stat": {
            "like": {"count": 10}, "comment": {"count": 2}, "forward": {"count": 3}}},
    ]}
    nd2 = BiliRO._norm_dynamic(dyn_desktop)
    assert nd2["pub_ts"] == 1766361600 and nd2["date"] == _ts_date(1766361600), nd2
    assert nd2["author"]["mid"] == 2 and nd2["author"]["name"] == "UP", nd2
    assert nd2["title"] == "示例视频" and nd2["text"] == "示例视频", nd2
    assert nd2["attached"]["video"]["bvid"] == "BV1TEST00001", nd2
    assert nd2["attached"]["video"]["stat"]["play"] == 15000, nd2
    assert nd2["stat"]["like"] == 10 and nd2["stat"]["comment"] == 2 and nd2["stat"]["forward"] == 3, nd2
    assert nd2["is_top"] is True and nd2["major_type"] == "MAJOR_TYPE_ARCHIVE", nd2
    dyn_desktop_draw = {"id_str": "1002", "type": "DYNAMIC_TYPE_DRAW", "modules": [
        {"module_type": "MODULE_TYPE_AUTHOR", "module_author": {"pub_ts": 1766403146, "user": {"mid": 2, "name": "UP"}}},
        {"module_type": "MODULE_TYPE_DESC", "module_desc": {"text": "分享图片"}},
        {"module_type": "MODULE_TYPE_DYNAMIC", "module_dynamic": {
            "type": "MDL_DYN_TYPE_DRAW", "dyn_draw": {"id": 1, "items": [{"src": "//img/2.png"}]}}},
    ]}
    nd3 = BiliRO._norm_dynamic(dyn_desktop_draw)
    assert nd3["text"] == "分享图片" and nd3["images"] == ["https://img/2.png"], nd3
    assert nd3["major_type"] == "MAJOR_TYPE_DRAW" and nd3["is_top"] is False, nd3
    audio_dyn = {"dynamic_type": "DYNAMIC_TYPE_MUSIC", "major_type": "MAJOR_TYPE_MUSIC", "attached": {}}
    assert BiliRO._is_audio_dynamic(audio_dyn)
    assert _count_or_none("1.2万") == 12000 and _count_or_none({"count": 7}) == 7 and _count_or_none(None) is None
    # 7) 错误映射与空白回退结构
    assert _map_code(-101).reason == "not_logged_in" and _map_code(-799).reason == "rate_limited"
    assert _map_code(53013).reason == "privacy_restricted"
    er = _empty_result("empty")
    assert er["value"] == NA and er["count"] == 0 and er["status"] == "empty"
    # 8) 只读端点白名单不含明显写路径词
    bad_words = ("/add", "/del/", "/delete", "/edit", "/upload", "/action", "/report",
                 "/create/", "/move", "/copy", "/clean", "/batch", "/hate", "/set_top", "/rm_top")
    for ep in ALLOWED_ENDPOINTS:
        assert not any(w in ep for w in bad_words), ep
    # 搜索 URL 规范为 https + 优先 bvid（arcurl 实际可能返回 http://...av...）
    sv = BiliRO._norm_search_video({"bvid": "BV1TEST00002", "title": "<em>t</em>",
                                    "arcurl": "http://www.bilibili.com/video/av100000000000002"})
    assert sv["url"] == "https://www.bilibili.com/video/BV1TEST00002", sv
    sv2 = BiliRO._norm_search_video({"title": "t", "arcurl": "http://www.bilibili.com/video/av123"})
    assert sv2["url"] == "https://www.bilibili.com/video/av123", sv2
    sa = BiliRO._norm_search_article({"title": "a", "arcurl": "http://www.bilibili.com/read/cv1"})
    assert sa["url"] == "https://www.bilibili.com/read/cv1", sa
    sb = BiliRO._norm_search_bangumi({"title": "b", "goto_url": "http://www.bilibili.com/bangumi/play/ep1"})
    assert sb["url"].startswith("https://"), sb
    # 订阅追番 / 最近投币 / 最近点赞归一化与错误语义
    nb = BiliRO._norm_follow_bangumi({
        "season_id": 28747, "media_id": 28223043, "season_type": 4, "season_type_name": "国创",
        "title": "示例番", "cover": "http://i0.hdslb.com/x.jpg", "total_count": -1,
        "is_finish": 0, "follow_status": 2, "progress": "看到第19话 3:40", "badge": "出品",
        "rating": {"score": 9.7, "count": 502434},
        "new_ep": {"index_show": "更新至第205话", "long_title": "慕兰之战29", "pub_time": "2026-12-19 11:00:01"},
        "publish": {"release_date": "2020-07-25"},
    })
    assert nb["title"] == "示例番" and nb["follow_status_label"] == "在看" and nb["progress"].startswith("看到"), nb
    assert nb["cover"].startswith("https://") and nb["url"] == "https://www.bilibili.com/bangumi/play/ss28747", nb
    assert nb["rating_score"] == 9.7 and nb["latest_ep"] == "更新至第205话" and nb["release_date"] == "2020-07-25", nb
    nb_full = BiliRO._norm_follow_bangumi({
        "season_id": 1, "title": "T", "areas": [{"name": "日本"}], "styles": ["原创"],
        "stat": {"follow": 10, "view": 20}, "series": {"series_id": 7, "title": "S", "season_count": 2},
    }, full=True)
    assert nb_full["areas"] == ["日本"] and nb_full["styles"] == ["原创"] and nb_full["stat"]["follow"] == 10, nb_full
    nc = BiliRO._norm_recent_video({
        "bvid": "BV1TEST00003", "aid": 100000000000003, "title": "示例视频",
        "pic": "http://i2.hdslb.com/a.jpg", "duration": 125, "pubdate": 1700000000,
        "owner": {"mid": 10001, "name": "UP", "face": "http://i1.hdslb.com/f.jpg"},
        "stat": {"view": 1000, "like": 100, "coin": 10, "favorite": 5, "danmaku": 20, "reply": 3},
        "coins": 1, "time": 1700000100,
    }, "coins")
    assert nc["bvid"] == "BV1TEST00003" and nc["url"] == "https://www.bilibili.com/video/BV1TEST00003", nc
    assert nc["duration_text"] == "02:05" and nc["coins_given"] == 1 and nc["coined_at"] != NA, nc
    assert nc["cover"].startswith("https://") and nc["stat"]["view"] == 1000 and "coins_given" in nc, nc
    nl = BiliRO._norm_recent_video({"bvid": "BV1x", "title": "L", "owner": {"mid": 1, "name": "U"}}, "likes")
    assert nl["bvid"] == "BV1x" and "coins_given" not in nl and nl["duration_text"] == NA, nl
    # 播放数 / 关注 / 粉丝视图
    assert len(ALLOWED_ENDPOINTS) == 51, len(ALLOWED_ENDPOINTS)
    assert len(ALLOWED_VC_ENDPOINTS) == 4 and len(ALLOWED_MESSAGE_ENDPOINTS) == 1
    for ep in ("/x/space/upstat", "/x/relation/stat", "/x/relation/tags", "/x/relation/tag",
               "/x/relation/followings", "/x/relation/followers", "/x/relation/whispers",
               "/x/web-interface/search/square", "/x/web-interface/wbi/index/top/feed/rcmd",
               "/x/web-interface/index/top/rcmd", "/x/web-interface/archive/related",
               "/x/tag/archive/tags", "/x/article/view"):
        _validate_readonly_url("https://api.bilibili.com" + ep)
    assert _map_code(22115).reason == "privacy_restricted"
    assert _map_code(22118).reason == "privacy_restricted"
    ru = BiliRO._norm_relation_user({"mid": 9, "uname": "<em>A</em>&amp;B", "sign": "", "attribute": 6})
    assert ru == {"uid": 9, "name": "A&B", "sign": NA}, ru
    ruf = BiliRO._norm_relation_user({
        "mid": 9, "uname": "N", "sign": "签名", "attribute": 6, "special": 1,
        "tag": [1, 2], "mtime": 1700000000, "follow_time": "1700000000",
        "official_verify": {"type": 0, "desc": "认证"}, "vip": {"status": 1, "type": 2, "label": {"text": "年度大会员"}},
    }, full=True)
    assert ruf["relation"] == "已互关" and ruf["special"] is True and ruf["tag"] == ["1", "2"], ruf
    assert ruf["mtime_text"] != NA and ruf["official_verify"]["desc"] == "认证" and ruf["vip"]["is_vip"], ruf
    ro_t = BiliRO()
    # 按页收集：接口提前空页（total 未取完）须停止并标 early_empty/has_more
    seq = iter([{"list": [{"mid": 1, "uname": "a"}, {"mid": 2, "uname": "b"}], "total": 5}, {"list": [], "total": 5}])
    pr = ro_t._collect_relation_pages(lambda pn: next(seq), page=1, page_size=2, limit=10, max_pages=5)
    assert len(pr["items"]) == 2 and pr["early_empty"] and pr["has_more"] and pr["total"] == 5, pr
    # 本地 limit 截断 + tag 纯 list 响应
    pr2 = ro_t._collect_relation_pages(lambda pn: {"list": [{"mid": i} for i in range(4)], "total": 9},
                                       page=1, page_size=4, limit=2, max_pages=3)
    assert len(pr2["items"]) == 2 and pr2["has_more"] and not pr2["early_empty"], pr2
    pr3 = ro_t._collect_relation_pages(lambda pn: [{"mid": 7}] if pn == 1 else [],
                                       page=1, page_size=2, limit=10, max_pages=3)
    assert len(pr3["items"]) == 1 and not pr3["has_more"], pr3
    # upstat：匿名空 data -> not_logged_in；登录解析成功
    ro_t._nav_data = lambda: {"isLogin": False}
    ro_t._get = lambda *a, **k: {}
    eu = ro_t.upstat("2")
    assert eu["ok"] is False and eu["error"]["code"] == "not_logged_in", eu
    ro_t._nav_data = lambda: {"isLogin": True, "mid": 7}
    ro_t._get = lambda *a, **k: {"archive": {"view": 10}, "article": {"view": 2}, "likes": 3}
    eu2 = ro_t.upstat(None, full=True)
    assert eu2["ok"] and eu2["data"]["uid"] == 7 and eu2["data"]["is_self"] is True, eu2
    assert eu2["data"]["play_count"] == 10 and eu2["data"]["article_view"] == 2 and eu2["data"]["likes"] == 3, eu2
    assert eu2["data"]["sources"]["play_count"] == "archive.view", eu2
    # 分组仅本人：查他人特关 / 他人最常访问须显式拒绝，不误读本人数据
    et = ro_t.followings("2", group="special")
    assert et["ok"] is False and et["error"]["code"] == "login_only", et
    ef = ro_t.followings("2", group="all", sort="frequent")
    assert ef["ok"] is False and ef["error"]["code"] == "login_only", ef
    # 消息中心只读白名单与目标/片段定位
    for u in ("https://api.bilibili.com/x/msgfeed/reply", "https://api.bilibili.com/x/msgfeed/at",
              "https://api.bilibili.com/x/msgfeed/like", "https://api.bilibili.com/x/msgfeed/unread",
              "https://api.bilibili.com/x/polymer/pc-electron/v1/user/cards",
              "https://api.vc.bilibili.com/session_svr/v1/session_svr/get_sessions",
              "https://api.vc.bilibili.com/svr_sync/v1/svr_sync/fetch_session_msgs",
              "https://message.bilibili.com/x/sys-msg/query_notify_list"):
        _validate_readonly_url(u)
    for bad_msg in ("https://message.bilibili.com/x/sys-msg/update_cursor",
                    "https://api.vc.bilibili.com/session_svr/v1/session_svr/update_ack",
                    "https://api.bilibili.com/x/msgfeed/update_ack"):
        try:
            _validate_readonly_url(bad_msg)
            raise AssertionError("应拒绝非白名单消息写接口: " + bad_msg)
        except ReadOnlyViolation:
            pass
    for _ep in ALLOWED_VC_ENDPOINTS | ALLOWED_MESSAGE_ENDPOINTS:
        assert not any(w in _ep for w in bad_words), _ep
    msg_t = _classify_target(
        "https://www.bilibili.com/video/BV1TEST00004?dm_progress=16795&p=1&dmid=3000000000000004",
        "bilibili://video/100000000000004?dm_progress=16795&cid=200000000004&dmid=3000000000000004",
        "弹幕", "danmu")
    assert msg_t["kind"] == "video" and msg_t["bvid"] == "BV1TEST00004" and msg_t["aid"] == 100000000000004, msg_t
    assert msg_t["cid"] == 200000000004 and msg_t["page"] == 1, msg_t
    assert _classify_target("https://t.bilibili.com/1000000000000005",
                            "bilibili://comment/detail/x?anchor=1&enterUri=bilibili://opus/detail/1000000000000005")["kind"] == "opus"
    assert _classify_target("https://www.bilibili.com/read/cv12345")["id"] == "cv12345"
    assert _classify_target("https://www.bilibili.com/audio/au98765")["kind"] == "audio"
    assert _classify_target("https://www.bilibili.com/opus/1000000000000005")["url"] == "https://www.bilibili.com/opus/1000000000000005"
    rf = _norm_feed_item({
        "id": 9000000000000001, "user": {"mid": 100, "nickname": "甲"}, "reply_time": 1700000000,
        "item": {"business_id": 1, "business": "评论", "type": "reply",
                 "subject_id": 100000000000004,
                 "uri": "https://www.bilibili.com/video/BV1TEST00004",
                 "native_uri": "bilibili://video/100000000000004?page=0&comment_root_id=0&comment_secondary_id=1",
                 "title": "示例视频", "source_id": 400000000004, "target_id": 123, "root_id": 123,
                 "source_content": "新回复", "target_reply_content": "我的评论", "root_reply_content": "根评论"},
    }, "reply")
    assert rf["target"]["kind"] == "video" and rf["target"]["page"] == 1 and rf["target"]["title"] == "示例视频", rf
    assert rf["location"]["rpid"] == 400000000004 and rf["location"]["anchor"] == "#reply400000000004", rf
    assert rf["location"]["url"] == "https://www.bilibili.com/video/BV1TEST00004?p=1#reply400000000004", rf
    assert rf["snippet"] == {"reply": "新回复", "my_comment": "我的评论", "root_comment": "根评论"}, rf
    rf_at = _norm_feed_item({
        "id": 2, "user": {"mid": 100, "nickname": "甲"}, "at_time": 1700000001,
        "item": {"business_id": 17, "business": "评论", "type": "reply", "source_id": 999,
                 "uri": "https://t.bilibili.com/1000000000000005",
                 "native_uri": "bilibili://comment/detail/999?anchor=12&enterUri=bilibili://opus/detail/1000000000000005",
                 "title": "图文标题", "source_content": "@我 看这个", "root_id": 0, "target_id": 0},
    }, "at")
    assert rf_at["target"]["kind"] == "opus" and rf_at["target"]["id"] == "1000000000000005", rf_at
    assert rf_at["location"]["url"] == "https://www.bilibili.com/opus/1000000000000005#reply999", rf_at
    assert rf_at["snippet"]["mention"] == "@我 看这个", rf_at
    rl_dm = _norm_like_item({
        "id": 10, "like_time": 1700000002, "counts": 18, "users": [{"mid": 7, "nickname": "乙"}],
        "item": {"item_id": 3000000000000004, "business": "弹幕", "type": "danmu", "title": "前方高能",
                 "uri": "https://www.bilibili.com/video/BV1TEST00004?dm_progress=16795&p=1&dmid=3000000000000004",
                 "native_uri": "bilibili://video/100000000000004?dm_progress=16795&cid=200000000004&dmid=3000000000000004"},
    }, is_new=True)
    assert rl_dm["liked_type"] == "danmu" and rl_dm["is_new"] and rl_dm["like_count"] == 18, rl_dm
    assert rl_dm["location"]["dmid"] == "3000000000000004" and rl_dm["location"]["progress_ms"] == 16795, rl_dm
    assert rl_dm["location"]["time_text"] == "00:16.8" and rl_dm["location"]["cid"] == 200000000004, rl_dm["location"]
    assert rl_dm["location"]["url"].startswith("https://www.bilibili.com/video/BV1TEST00004?") and "dmid=3000000000000004" in rl_dm["location"]["url"], rl_dm["location"]
    assert rl_dm["snippet"] == {"danmu": "前方高能"}, rl_dm
    rl_cm = _norm_like_item({
        "id": 11, "like_time": 1700000003, "counts": {"count": 2},
        "item": {"item_id": 400000000004, "business": "评论", "type": "reply", "title": "我的评论",
                 "uri": "https://www.bilibili.com/video/BV1TEST00004",
                 "native_uri": "bilibili://video/1?page=1&comment_root_id=5&comment_secondary_id=400000000004"},
    })
    assert rl_cm["liked_type"] == "comment" and rl_cm["like_count"] == 2, rl_cm
    assert rl_cm["location"]["rpid"] == 400000000004 and rl_cm["location"]["root_id"] == 5, rl_cm
    assert rl_cm["location"]["url"].endswith("#reply400000000004") and rl_cm["snippet"] == {"liked_comment": "我的评论"}, rl_cm
    sys_clean, sys_links = _clean_sys_content('您好，您举报的内容已处理。#{查看详情}{"https://www.bilibili.com/h5/comment/report/result?rp_id=1"}')
    assert "您举报的内容已处理" in sys_clean and "#{" not in sys_clean and len(sys_links) == 1, (sys_clean, sys_links)
    sc2, _ = _clean_sys_content('{"web":"隐私政策更新"}')
    assert sc2 == "隐私政策更新", sc2
    ns = _norm_session({
        "talker_id": 100, "session_type": 1, "system_msg_type": 0, "unread_count": 3,
        "session_ts": 1700000004000000, "last_msg": {"msg_type": 1, "timestamp": 1700000004,
                                                     "content": '{"content":"你好"}'},
    }, {"100": {"mid": 100, "name": "甲", "face": "//i0.hdslb.com/a.jpg"}})
    assert ns["name"] == "甲" and ns["last_msg_preview"] == "你好" and ns["session_time_text"] != NA, ns
    assert ns["last_msg_time_text"] != NA and ns["session_type_label"] == "单聊", ns
    nss = _norm_session({"talker_id": 844424930131964, "session_type": 1, "system_msg_type": 7,
                         "account_info": {"name": "社区中心", "pic_url": "//x/a.jpg"},
                         "last_msg": {"msg_type": 10, "content": '{"title":"通知","text":"正文"}'}}, {})
    assert nss["name"] == "社区中心" and nss["is_system"] and nss["last_msg_preview"] == "[通知] 通知：正文", nss
    assert _chat_content_info(2, '{"url":"https://x/a.jpg","width":1,"height":1}')[0] == "[图片]"
    rich_text, _ = _chat_content_info(18, json.dumps({"content": json.dumps([{"text": "富文本", "color_day": "#fff"}])}, ensure_ascii=False))
    assert rich_text == "富文本", rich_text
    nc = _norm_chat_message({"msg_seqno": 900000000000001, "msg_type": 1, "sender_uid": 100,
                             "timestamp": 1700000004, "content": '{"content":"在吗"}'}, 7, 100, "甲")
    assert nc["text"] == "在吗" and nc["sender_role"] == "talker" and nc["is_self"] is False, nc
    nc_self = _norm_chat_message({"msg_type": 1, "sender_uid": 7, "content": '{"content":"在"}'}, 7, 100, "甲")
    assert nc_self["sender_role"] == "self" and nc_self["sender_name"] == "我", nc_self
    assert _parse_feed_cursor("123:456", "reply_time") == {"id": 123, "reply_time": 456}
    try:
        _parse_feed_cursor("bad", "reply_time")
        raise AssertionError("应拒绝非法 cursor")
    except ReadOnlyError:
        pass
    ro_m = BiliRO()
    ro_m._nav_data = lambda: {"isLogin": False}
    em = ro_m.messages("reply")
    assert em["ok"] is False and em["error"]["code"] == "not_logged_in", em
    ro_m._nav_data = lambda: {"isLogin": True, "mid": 7}
    ro_m._get = lambda path, params=None, **k: [
        {"id": i, "title": f"通知{i}", "content": f"内容{i}", "time_at": 1700000000 + i,
         "cursor_str": str(1000 + i), "type": 1}
        for i in (1, 2, 3, 4)
    ]
    sys_env = ro_m.messages("system", limit=2)
    assert sys_env["ok"] and sys_env["data"]["count"] == 2 and sys_env["data"]["has_more"] is True, sys_env
    assert sys_env["data"]["next_cursor"] == "1002" and sys_env["data"]["items"][0]["title"] == "通知1", sys_env
    # 搜索日期/时长筛选、热搜/推荐、视频标签与图文解析
    assert parse_duration_arg("90") == 90 and parse_duration_arg("1:30") == 90
    assert parse_duration_arg("1:02:03") == 3723 and parse_duration_arg("1h2m3s") == 3723
    assert parse_duration_arg(None) is None and parse_duration_arg("") is None
    for bad_dur in ("-1", "1:99", "abc", "1:2:3:4"):
        try:
            parse_duration_arg(bad_dur)
            raise AssertionError("应拒绝非法时长: " + bad_dur)
        except ReadOnlyError:
            pass
    assert _search_duration_sec("12:7") == 727 and _search_duration_sec("1:02:03") == 3723
    assert _search_duration_sec("2398:14") == 2398 * 60 + 14 and _search_duration_sec(60) == 60
    assert _parse_images_spec(None, 5) == [1, 2, 3]
    assert _parse_images_spec("2", 5) == [2]
    assert _parse_images_spec("1,3-4", 5) == [1, 3, 4]
    assert _parse_images_spec("all", 2) == [1, 2]
    assert _parse_images_spec(None, 0) == []
    for spec, total in (("6", 5), ("1,9", 5), ("4-2", 5), ("x", 5), ("1", 0)):
        try:
            _parse_images_spec(spec, total)
            raise AssertionError(f"应拒绝非法图片序号: {spec}/{total}")
        except ReadOnlyError:
            pass
    assert BiliRO._search_video_matches({"pub_ts": 100, "duration_sec": 90}, 50, 150, 60, 120)
    assert not BiliRO._search_video_matches({"pub_ts": 100, "duration_sec": 90}, 101, 150, 60, 120)
    assert not BiliRO._search_video_matches({"pub_ts": 100, "duration_sec": 90}, 50, 150, 91, 120)
    assert not BiliRO._search_video_matches({"pub_ts": None, "duration_sec": 90}, 50, 150, None, None)
    sv_dur = BiliRO._norm_search_video({"bvid": "BV1x", "title": "t", "duration": "12:7",
                                        "pubdate": 1766361600})
    assert sv_dur["duration"] == "12:7" and sv_dur["duration_sec"] == 727 and sv_dur["duration_text"] == "12:07", sv_dur
    opus_item = {"id_str": "12345678", "basic": {"comment_id_str": "418863626", "comment_type": 11,
                                                   "title": "示例图文 - 哔哩哔哩"},
                 "modules": [
                     {"module_type": "MODULE_TYPE_AUTHOR", "module_author": {
                         "mid": 2, "name": "UP", "face": "//face", "pub_ts": 1766361600}},
                     {"module_type": "MODULE_TYPE_CONTENT", "module_content": {"paragraphs": [
                         {"para_type": 2, "pic": {"pics": [{"url": "//img/1.jpg", "width": 1200, "height": 900}]}},
                         {"para_type": 1, "text": {"nodes": [
                             {"type": "TEXT_NODE_TYPE_WORD", "word": {"words": "第一段"}},
                             {"type": "TEXT_NODE_TYPE_RICH", "rich": {"text": "查看详情"}}]}},
                         {"para_type": 1, "text": {"nodes": [{"type": "TEXT_NODE_TYPE_WORD", "word": {"words": "第二段"}}]}},
                     ]}},
                     {"module_type": "MODULE_TYPE_STAT", "module_stat": {"like": 3, "comment": 2, "forward": 1}},
                 ]}
    oi = BiliRO._opus_detail_info(opus_item)
    assert oi["title"] == "示例图文" and oi["text"] == "第一段查看详情\n第二段", oi
    assert oi["images"] == ["https://img/1.jpg"] and oi["image_items"][0]["width"] == 1200, oi
    assert oi["author"]["mid"] == 2 and oi["comment_id"] == "418863626" and oi["comment_type"] == 11, oi
    assert BiliRO._parse_opus_detail(opus_item)[2] == oi["text"]
    assert BiliRO._parse_opus_target("https://www.bilibili.com/opus/12345678")["id"] == "12345678"
    assert BiliRO._parse_opus_target("12345678")["id"] == "12345678"
    assert BiliRO._parse_article_target("https://www.bilibili.com/read/cv12345")["id"] == 12345
    assert BiliRO._parse_article_target("cv12345")["id"] == 12345
    assert _html_block_text("<p>A</p><p>B<br>C</p>") == "A\nB\nC"
    nd = BiliRO._norm_discover_video({"bvid": "BV1x", "title": "T", "duration": 60,
                                      "owner": {"mid": 1, "name": "UP"}, "stat": {"view": 7, "like": 2, "danmaku": 1}})
    assert nd["duration_text"] == "01:00" and nd["play"] == 7 and nd["comment"] == NA, nd
    ro_d = BiliRO()
    ro_d._get = lambda path, params=None, **k: {"trending": {"list": [{"keyword": "热搜一", "heat_score": 100},
                                                                       {"keyword": "热搜二", "heat_score": 90}]}}
    env_hot = ro_d.hot(1)
    assert env_hot["ok"] and env_hot["data"]["count"] == 1 and env_hot["data"]["items"][0]["keyword"] == "热搜一", env_hot
    ro_r = BiliRO()
    ro_r._get = lambda path, params=None, **k: {"item": [{"goto": "ad", "id": 0},
                                                          {"goto": "av", "bvid": "BV1x", "title": "视频",
                                                           "duration": 60, "owner": {"mid": 1, "name": "UP"},
                                                           "stat": {"view": 5, "like": 2, "danmaku": 1}}]}
    env_rc = ro_r.recommend(2)
    assert env_rc["ok"] and env_rc["data"]["count"] == 1 and env_rc["data"]["filtered_non_video"] == 1, env_rc
    ro_rel = BiliRO()
    ro_rel._get = lambda path, params=None, **k: [{"bvid": "BV1a", "title": "A", "duration": 90},
                                                   {"bvid": "BV1b", "title": "B", "duration": 30}]
    env_rel = ro_rel.related({"bvid": "BV1x"}, limit=1)
    assert env_rel["ok"] and env_rel["data"]["count"] == 1 and env_rel["data"]["total_available"] == 2, env_rel
    assert _truncate_output_text("abcdef", 3)[0] == "abc…" and _truncate_output_text("abc", 0) == ("abc", False)
    rp_t = BiliRO()
    rp_t._get = lambda path, params=None, **k: [{"tag_id": 1, "tag_name": "<em>科技</em>", "count": 5}]
    tags_t = rp_t._fetch_tags("BV1x", None)
    assert tags_t == [{"tag_id": 1, "name": "科技", "count": 5}], tags_t
    # 系统通知 links 始终为列表（无链接为 []）；搜索全空为软空结果；真实错误透传；无效 BV 细化 not_found
    assert sys_env["data"]["items"][0]["links"] == [], sys_env["data"]["items"][0]
    ns_link = _norm_system_item({"id": 2, "title": "含链接", "content": "看 https://www.bilibili.com/video/BV1TEST00014",
                                 "time_at": 1700000000, "type": 1})
    assert ns_link["links"] == ["https://www.bilibili.com/video/BV1TEST00014"], ns_link

    class _SearchMock(BiliRO):
        def __init__(self, mode):
            super().__init__()
            self._mode = mode

        def _search_one(self, keyword, typ, page, limit, variant, order, filters=None):
            if self._mode == "empty":
                return {"status": "empty", "reason": "empty", "count": 0, "items": [],
                        "variant_used": "mock", "value": NA, "message": "没有结果"}
            return _error_result("risk_control", NA, error_message="模拟风控", variant_used=None)

    sm_empty = _SearchMock("empty").search("绝不存在关键词", "bangumi")
    assert sm_empty["ok"] is True and sm_empty["error"] is None and sm_empty["data"]["status"] == "empty", sm_empty
    assert sm_empty["data"]["value"] == NA and sm_empty["data"]["reason"] == "empty", sm_empty
    sm_err = _SearchMock("err").search("关键词", "bangumi")
    assert sm_err["ok"] is False and sm_err["error"]["code"] == "risk_control", sm_err
    assert sm_err["error"]["message"] == "模拟风控", sm_err

    class _ViewMock(BiliRO):
        def _get(self, path, params=None, *, wbi=False):
            raise ReadOnlyError("bad_request", "请求错误", -400)

    try:
        _ViewMock()._fetch_view("BV1zzzzzzzzz", None, "auto")
        raise AssertionError("应把 bad_request 细化为 not_found")
    except ReadOnlyError as ve:
        assert ve.reason == "not_found" and ve.code == -400 and "BV1zzzzzzzzz" in ve.message, (ve.reason, ve.code, ve.message)
    # 评论图片/GIF 解析、下载与 GIF 抽帧拼图
    assert _num_or_none("17.06") == 17.06 and _num_or_none("--") is None
    cp = _comment_pictures_from_content({"pictures": [
        {"img_src": "//i0.hdslb.com/a.jpg", "img_width": 405, "img_height": 424, "img_size": 17.06},
        {"img_src": "https://i0.hdslb.com/b.gif", "img_width": 352, "img_height": 333, "img_size": 204},
        {"img_src": ""}, {"img_src": "//i0.hdslb.com/a.jpg"}]})
    assert len(cp) == 2 and cp[0]["index"] == 1 and cp[0]["url"] == "https://i0.hdslb.com/a.jpg", cp
    assert cp[0]["is_gif"] is False and cp[0]["width"] == 405 and cp[1]["is_gif"] is True and cp[1]["size"] == 204, cp
    assert "pictures" not in nc
    npic = BiliRO._norm_comment({"rpid": 321, "content": {
        "message": "gif[doge]", "pictures": [{"img_src": "//i0.hdslb.com/a.gif",
                                              "img_width": 352, "img_height": 333, "img_size": 204}]}})
    assert npic["pictures"][0]["is_gif"] is True and npic["pictures"][0]["url"].startswith("https://"), npic
    assert _gif_frame_indices(4, 6) == [0, 1, 2, 3] and _gif_frame_indices(10, 4) == [0, 3, 6, 9]
    assert _gif_frame_indices(100, 1) == [0] and len(_gif_frame_indices(100, 99)) == 12
    assert _gif_tile_layout(1) == (1, 1) and _gif_tile_layout(2) == (2, 1) and _gif_tile_layout(3) == (2, 2)
    assert _gif_tile_layout(4) == (2, 2) and _gif_tile_layout(5) == (3, 2) and _gif_tile_layout(7) == (3, 3)
    assert _media_tool_path("ffmpeg") and _media_tool_path("ffprobe")
    assert "winget install Gyan.FFmpeg" in FFMPEG_MISSING_HINT and "VLM_WATCH_FFMPEG" in FFMPEG_MISSING_HINT

    import tempfile
    class _MediaMock(BiliRO):
        def _fetch_image_bytes(self, url, *, max_bytes=20 * 1024 * 1024, label="图片"):
            ext = ".gif" if url.endswith(".gif") else ".jpg"
            return (b"GIF89a" if ext == ".gif" else b"\xff\xd8\xff", ext, url)

        def _make_gif_sheet(self, gif_path, sheet_path, *, max_frames=6, is_cache=True):
            sheet_path.parent.mkdir(parents=True, exist_ok=True)
            sheet_path.write_bytes(b"\x89PNG\r\n\x1a\n")
            if self._record_file is not None:
                self._record_file(str(sheet_path), is_cache)
            return {"ok": True, "frames": min(int(max_frames), 4), "layout": "2x2",
                    "total_frames": 4, "duration_ms": 320}

    rec = []
    with tempfile.TemporaryDirectory() as td:
        mm = _MediaMock(record_file=lambda p, is_cache: rec.append((p, is_cache)))
        mc = [{"rpid": 11, "pictures": [{"index": 1, "url": "https://x/a.jpg", "is_gif": False}],
               "replies_preview": [{"rpid": 12, "pictures": [
                   {"index": 1, "url": "https://x/b.gif", "is_gif": True}]}]}]
        warns = []
        mm._attach_comment_media(mc, context="ctx", out_dir=td, gif_frames=3, warnings=warns)
        p_j = Path(mc[0]["pictures"][0]["path"])
        p_r = mc[0]["replies_preview"][0]["pictures"][0]
        assert p_j.exists() and p_j.suffix == ".jpg" and mc[0]["pictures"][0]["is_gif"] is False, p_j
        assert Path(p_r["path"]).suffix == ".gif" and p_r["is_gif"] is True, p_r
        assert p_r["sheet_frames"] == 3 and p_r["sheet_layout"] == "2x2", p_r
        assert Path(p_r["sheet_path"]).exists() and not warns, (p_r, warns)
        assert rec and all(not is_cache for _, is_cache in rec), rec
        nm = [{"rpid": 13, "pictures": [{"index": 1, "url": "https://x/c.jpg"}]}]
        mm._attach_comment_media(nm, context="ctx", no_media=True, out_dir=td)
        assert "path" not in nm[0]["pictures"][0], nm
        old_home = os.environ.get("VLM_WATCH_HOME")
        os.environ["VLM_WATCH_HOME"] = td
        try:
            rec2 = []
            mm2 = _MediaMock(record_file=lambda p, is_cache: rec2.append((p, is_cache)))
            cc = [{"rpid": 14, "pictures": [{"index": 1, "url": "https://x/d.jpg"}]}]
            mm2._attach_comment_media(cc, context="BVtest")
            pth = Path(cc[0]["pictures"][0]["path"])
            assert pth.exists() and "comments" in pth.parts and "BVtest" in pth.parts, pth
            assert rec2 and rec2[0][1] is True, rec2
        finally:
            if old_home is None:
                os.environ.pop("VLM_WATCH_HOME", None)
            else:
                os.environ["VLM_WATCH_HOME"] = old_home
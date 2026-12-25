#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vlm_watch.py — 「AI看B站」（原 VLM 看视频）插件·技能的本地预处理脚本。

只依赖 Python 标准库 + ffmpeg/ffprobe。子命令：

  probe      <video> [--json]                    探测时长/分辨率/帧率/音轨/字幕轨
  frames     <video> --out DIR [--preset auto]   变化分选帧 -> 抽帧 -> 拼 contact sheet -> manifest
  bili       <B站链接|BV号|av号> --out DIR        ★ B站一站式：元数据+弹幕+字幕(需Cookie)+直连下载+选帧拼图+清单
  bili-ro    profile|posts|favorites|bangumi|coins|likes|upstat|followings|followers|messages|search|video|comment-replies
                                                 ★ B站只读查询（资料/投稿/收藏/订阅追番/最近投币/最近点赞/播放数/关注/粉丝/消息中心/搜索/视频/评论）
  sharecard  <图片> [--title ... --up ...]        ★ B站图片分享卡片一条龙：解码二维码→解析短链→视频详情/封面
  transcript <video> --out DIR                   字幕优先（B站AI字幕 / 同名 .srt/.vtt / 内嵌字幕轨）-> 本地 ASR 兜底
  range      <video> --start S --end E --out DIR 指定时段补看：按密度重抽帧 + 拼图（追加进 manifest）
  frame      <video> <时间点> [--out DIR]        抽取该时间点的源分辨率单帧 PNG（看清小字/表格）
  zoom       <video> <帧号> [--out DIR]          按清单帧号抽取源分辨率单帧 PNG
  cookie     set|status|clear|from-browser|qr-*  管理 B站 Cookie（可自动读取本机浏览器已登录的 B站 Cookie / 扫码）
  files      [--json] [--scan-dir DIR ...]       查看本插件登记的落盘产物、缓存与受保护登录文件
  cleanup    [--dry-run] [--outputs-only|--caches-only] [--id ...] [--path ...] [--command ...]
             [--older-than DUR] [--keep N] [--scan-dir DIR ...] [--json]
                                                 一键清理插件登记的产物（默认同时清理输出与头像等缓存，保留 Cookie）
  selftest                                       运行内置自检（纯函数）

视频来源优先级（最佳路径为主，其余为备用）：
  B站链接/编号  -> ① B站官方 API 直连（元数据/字幕/弹幕/playurl 下载，纯标准库）
                   ② yt-dlp 备用  ③ 本地已下载文件
  其它 http(s)  -> yt-dlp 下载（如本机已安装）
  本地路径      -> 直接使用

自适应策略（--preset auto / --quality auto，默认）：
  - 时长 <5 分钟自动 dense，5–15 分钟 normal，≥15 分钟 calm；
  - 扫描时检测高文本密度画面（浅色底幻灯片/报表/文字页占比高）：自动用 high 画质；
    旧扫描模式 B站输入默认 720P HEVC + 64K 音频，已登录时高文本自动升级 1080p（未登录则提示）。
  - 档位模式（默认）：固定档源视频最高 720P（无 720P 自动落 ≤720P 最高流），仅自定义档可用 1080P；
    全局最高 1080P，不下载 4K/8K；源视频/字幕共享缓存在 ~/.vlm-watch/cache/videos（不按档位重复存）。

无字幕兜底：导出音轨 audio.wav（16kHz 单声道）；本机有 whisper / faster-whisper 时自动转写，
没有则提示并把音轨路径写进清单，供上层转写（也支持 VLM_WATCH_ASR_CMD 自定义引擎命令）。

产物（--out 目录）：
  manifest.json   唯一事实来源：帧/拼图/字幕/时间码（B站输入另含 bilibili 段与 data_cache）
  summary.txt     档位模式确定性结构化文字稿（非模型总结）
  sheets/sheet_NNN.png   拼图（每格左上角烧有 #帧号 + 时间码；行优先：左上→右上→下一行）
  frames/*.png    源分辨率单帧（当前视频文件的实际分辨率，不缩放；frame / zoom 命令按需生成）
  transcript.json / transcript.srt / transcript.txt
  audio.wav       无字幕且有音轨时导出的 16kHz 单声道音轨（供 ASR / 上层转写）
  档位模式 <out> 不再写 manifest.txt/bili_meta.json/danmaku.*；B站元数据/弹幕/字幕/分段 VIP 弹幕/
  热评原始候选统一缓存在 ~/.vlm-watch/cache/bili/<BV>_p<分P>/（--refresh-data 强制刷新）。
  旧扫描模式仍在 <out> 写 manifest.txt / bili_meta.json / danmaku.json / danmaku.txt。

落盘登记与清理（目录级登记 + 配额）：
  每次写文件都会在 ~/.vlm-watch/artifacts.json 登记路径、类别（output/cache/temp）与来源命令；
  缓存按目录级归并（cache/videos、cache/bili、cache/media）避免逐文件膨胀；缓存默认 1GB LRU
  （VLM_WATCH_CACHE_MAX_MB，0=关闭）。默认工作目录 ./.vlm-watch/<...>、分享卡目录、单帧 PNG 都在记录中。
  `files` 查看清单（也扫描历史 cwd 与 --scan-dir 的旧式 ./.vlm-watch 遗留目录）；`cleanup` 一键清理
  已登记输出与缓存（支持按 id/路径/命令/时间/保留最近数量筛选），`cleanup --dry-run` 只预演；
  登录凭证 cookies.json 始终受保护不删。自定义 --out 仅按 .vlm-watch-owned.json 归属清单删除
  插件实际新建的文件，不改动用户既有文件；受管目录只限 ./.vlm-watch 与缓存根（cache/videos、cache/bili、cache/media 及旧顶层缓存目录）。
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import ctypes
import glob as _glob
import gzip
import hashlib
import html as _html
import importlib.util
import json
import math
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
from bili_qr import encode_qr_matrix  # noqa: E402  (同目录纯标准库 QR 编码器)
import vision_desc as _vision  # noqa: E402  (同目录纯标准库可选视觉描述模块)

SCHEMA = "vlm-watch/1"
PLUGIN_VERSION = "2.16.0"
LEDGER_NAME = "budget_ledger.json"
LEDGER_SCHEMA = "vlm-watch-budget/1"
BUDGET_SCOPE = "command-output"   # 预算/账本只覆盖命令产物，不含 SKILL/文档/重复读图
BUDGET_TTL_SEC = 2 * 3600         # 预算有效期 2 小时；过期自动失效，避免残留预算长期拦截
DEFAULT_SINGLE_MAX_EDGE = 1280
DEFAULT_SINGLE_CROP_MAX_EDGE = 1568
# B站下载默认：720P HEVC 视频 + 64K 音频；固定档最高 720P、仅自定义档可用 1080P、全局硬上限 1080P 不抓 4K/8K
DEFAULT_MAX_HEIGHT = 720
FIXED_TIER_MAX_HEIGHT = 720
MAX_SOURCE_HEIGHT = 1080
DEFAULT_VIDEO_CODEC = "hevc"
DEFAULT_AUDIO_QUALITY = 64
VIDEO_CODEC_IDS = {"avc": 7, "hevc": 12, "av1": 13}
VIDEO_CODEC_NAMES = {v: k for k, v in VIDEO_CODEC_IDS.items()}
AUDIO_QUALITY_IDS = {64: 30216, 132: 30232, 192: 30280}  # B站 64K / 132K / 192K 音频流 ID
AUDIO_ID_QUALITIES = {v: k for k, v in AUDIO_QUALITY_IDS.items()}
IMAGE_PATCH_PX = 42
IMAGE_ESTIMATE_SCALE_DEFAULT = 1.0
ARTIFACT_SCHEMA = "vlm-watch-files/2"
OWNED_SCHEMA = "vlm-watch-owned/1"
OWNED_MANIFEST_NAME = ".vlm-watch-owned.json"
TEMP_STALE_SEC = 600
QR_LOCK_STALE_SEC = 15.0
ARTIFACT_LOCK_STALE_SEC = 30.0
AVATAR_CACHE_TTL_SEC = 7 * 24 * 3600
AVATAR_CACHE_MAX_FILES = 50
AVATAR_CACHE_MAX_BYTES = 20 * 1024 * 1024
CACHE_QUOTA_DEFAULT_MB = 1024
BILI_RAW_CACHE_SCHEMA = 1
_ACTIVE_COMMAND = ""
SCAN_W, SCAN_H = 64, 36
SCAN_FPS_DEFAULT = 12
MAX_FRAMES_DEFAULT = 80
# 默认单次图像产物软上限：按画质反算默认帧数（约 1000–1200 tokens；要更多帧显式传 --max-frames / --profile detail）
DEFAULT_IMAGE_TOKEN_SOFT_CAP = 1200
DEFAULT_MAX_FRAMES_BY_QUALITY = {
    "overview": 9, "eco": 80, "low": 16, "standard": 12, "high": 12, "ultra": 8,
}
# profile=summary 的默认硬预算。账本按真实“清单+stdout”估算，旧默认 500
# 无法覆盖 1 张总览图(≈222)+清单/摘要(约 400–500，JSON 更多)，导致 --profile summary 默认即失败；
# 改为 1200 覆盖默认 LEAN 文本/JSON 与 B站前导行（显式 --token-budget 仍优先）。
SUMMARY_DEFAULT_BUDGET = 1200

# 自适应预设：时长阈值（秒）-> preset
AUTO_PRESET_RULES = [(300.0, "dense", "<5 分钟"), (900.0, "normal", "5–15 分钟"), (1e12, "calm", "≥15 分钟")]

# 去重 / 字幕带变化通道参数
SAME_PAGE_MAD = 12.0        # 中央区域 14x6 缩略图 MAD < 12 视为同一页（幻灯片/静止画面）
SAME_PAGE_WINDOW_SEC = 120.0  # 只与最近 120 秒内的保留帧比较，避免误合并很久后重现的同画面
SUB_BAND_THRESHOLD = 5.5    # 底部字幕带灰度 MAD 触发阈值
SUB_MAIN_STATIC = 6.0       # 主画面几乎不变（MAD < 6）时的字幕变化才算“字幕更新”
SUB_MIN_GAP_SEC = 0.6       # 字幕变化事件最小间隔
BAND_SAME_MAD = 3.0         # 字幕带缩略图 MAD < 3 视为同一条字幕
TEXT_HEAVY_RATIO = 0.20     # 高文本密度画面占比阈值
# 高速动态画面防过采样（默认值可经命令行覆盖）
MIN_KEEP_GAP_SEC = 0.8      # 默认：非 scene 预设相邻保留帧最小时间间隔（0=关闭）
SCENE_CUT_GAP_SEC = 0.4     # 默认：scene 预设相邻切点最小时间间隔（0=关闭）
FLASH_MAX_SEC = 0.4         # 默认：连续纯白/纯色帧不超过该时长才视为闪光过渡帧并过滤（0=关闭）
FLASH_LOW_STD = 14.0        # 画面亮度标准差低于此值视为“纯色/近乎均匀”
FLASH_WHITE_LUM = 220.0     # 纯白闪光：平均亮度阈值
FLASH_WHITE_SAT = 35.0      # 纯白闪光：平均饱和度上限
FLASH_COLOR_SAT = 120.0     # 纯色闪光：平均饱和度阈值（如纯红/纯绿/纯蓝转场）
FLASH_DARK_CUT = 24         # 亮度低于此值视为黑边/黑场，不计入纯白/纯色统计（避免宽银幕黑边干扰）
FLASH_WHITE_FRAC = 0.80     # 纯白闪光：有效画面中近白像素（亮度≥220 且饱和度≤35）最小占比
FLASH_WHITE_ACTIVE_LUM = 210.0  # 纯白闪光：有效画面平均亮度下限（允许带 HUD/水印/少量暗部）
FLASH_WHITE_ACTIVE_STD = 35.0   # 纯白闪光：有效画面亮度标准差上限（高于纯色阈值，容忍 HUD/水印）
# 无效帧：开场淡入黑场 / 持续过曝白闪帧，不作为 start / 候选帧占用配额
BLANK_BLACK_MEAN_LUM = 12.0     # 采样帧整体平均亮度 ≤ 此值且黑像素占比高 -> 黑场
BLANK_BLACK_FRAC = 0.90
BLANK_WHITE_MEAN_LUM = 225.0    # 有效画面平均亮度高 + 低方差 + 低饱和 + 近白占比高 -> 过曝/白闪
BLANK_WHITE_STD_LUM = 25.0
BLANK_WHITE_MEAN_SAT = 70.0
BLANK_WHITE_WHITE_FRAC = 0.55
# 字幕带时间线：未挂帧事件超过该数量时，清单只输出摘要分布（manifest.json 仍保留完整逐条）
SUB_TIMELINE_COMPACT_UNATTACHED = 60

# ASR 引擎相关
ASR_DEFAULT_LANG = os.environ.get("VLM_WATCH_ASR_LANG", "zh")
ASR_DEFAULT_MODEL = os.environ.get("VLM_WATCH_ASR_MODEL", "small")

# 画质档位：画布尺寸 + 网格（帧数/张）+ 估算 token（42px patch 网格，同 dsh-see-now 口径）
QUALITY = {
    "overview": {"canvas": (798, 450),  "cols": 3, "rows": 3, "tokens": 222},
    "eco":      {"canvas": (798, 450),  "cols": 4, "rows": 4, "tokens": 222},  # 经济网格：16 帧/张，13.9 tokens/帧
    "low":      {"canvas": (798, 450),  "cols": 2, "rows": 2, "tokens": 222},
    "standard": {"canvas": (1050, 600), "cols": 3, "rows": 2, "tokens": 392},
    "high":     {"canvas": (1260, 720), "cols": 3, "rows": 2, "tokens": 560},
    "ultra":    {"canvas": (1596, 900), "cols": 4, "rows": 2, "tokens": 860},
}

# 选帧预设：切点地板 / 尖峰倍数 / 积分阈值 / 兜底间隔
# integral_need 默认 144 = 4 分 x 12fps x 3s
PRESETS = {
    "calm":   {"cut_abs": 20.0, "cut_ratio": 2.5, "integral_need": 144.0, "floor_sec": 30.0},
    "normal": {"cut_abs": 12.0, "cut_ratio": 2.5, "integral_need": 144.0, "floor_sec": 15.0},
    "dense":  {"cut_abs": 7.0,  "cut_ratio": 2.5, "integral_need": 144.0, "floor_sec": 8.0},
    "scene":  {"cut_abs": 12.0, "cut_ratio": 2.5, "integral_need": 9e9,   "floor_sec": 20.0, "per_sheet": 1},
}

# range 补看时每种密度的抽样步长（秒）
RANGE_STEP = {"calm": 8.0, "normal": 4.0, "dense": 2.0, "scene": 4.0}

_TS_RE = re.compile(r"(\d{1,3}):(\d{2}):(\d{2})[,.](\d{1,3})")


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #

def setup_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_LEAN_CLI_OVERRIDE: bool | None = None


def _parse_lean_env(raw: str | None) -> bool | None:
    """解析 VLM_WATCH_LEAN：1/true/yes/on → True；0/false/no/off → False；未设置/其他 → None。"""
    val = str(raw if raw is not None else "").strip().lower()
    if val in ("1", "true", "yes", "on"):
        return True
    if val in ("0", "false", "no", "off"):
        return False
    return None


def _resolve_lean(cli_flag: bool | None, env_raw: str | None) -> bool:
    if cli_flag is not None:
        return bool(cli_flag)
    env = _parse_lean_env(env_raw)
    return True if env is None else env


def lean_enabled() -> bool:
    """省 token 默认值（默认开启）：紧凑 JSON / 视频精简 / 长视频总览 / 清单摘要。

    优先级：全局 --lean / --no-lean > VLM_WATCH_LEAN > 默认开启（True）。
    """
    return _resolve_lean(_LEAN_CLI_OVERRIDE, os.environ.get("VLM_WATCH_LEAN"))


def _extract_lean_flags(argv: list[str]) -> tuple[list[str], bool | None]:
    """从任意位置提取全局 --lean / --no-lean（不出现在子命令参数表里也能生效）。"""
    rest: list[str] = []
    flag: bool | None = None
    for tok in argv:
        if tok == "--lean":
            flag = True
        elif tok == "--no-lean":
            flag = False
        else:
            rest.append(tok)
    return rest, flag


def _manifest_mode_arg(args, lean: bool, overview: bool = False) -> str:
    """manifest 默认值：显式 --manifest 优先；LEAN 默认 minimal（总览/非总览一致，需弹幕/时间线则默认 brief），--no-lean 默认 full。"""
    explicit = getattr(args, "manifest", None)
    if explicit in ("minimal", "brief", "full"):
        return str(explicit)
    if lean:
        if getattr(args, "with_danmaku", False) or getattr(args, "with_timeline", False):
            return "brief"
        return "minimal"
    return "full"


def _apply_json_implied_args(args) -> None:
    """--compact / --fields 是 JSON 输出修饰参数，省略 --json 时自动启用 --json。"""
    if not hasattr(args, "json") or getattr(args, "json", False):
        return
    if getattr(args, "fields", None) is not None or getattr(args, "compact", False):
        args.json = True


def _budget_fields_spec(obj, fields: str | None) -> str | None:
    """--fields 自动保留有效的预算字段。
    - budget_remaining 仅在非 None 时追加（无预算时不白花 ~7 tokens 输出 null）；
    - budget_expired 仅在 True 时追加，确保过期提示不被筛选掉。"""
    if not fields or not isinstance(obj, dict):
        return fields
    auto: list[str] = []
    if obj.get("budget_remaining") is not None:
        auto.append("budget_remaining")
    if obj.get("budget_expired") is True:
        auto.append("budget_expired")
    if not auto:
        return fields
    parts = [p.strip() for p in str(fields).split(",") if p.strip()]
    for k in auto:
        if k not in parts:
            parts.append(k)
    return ",".join(parts)


def _json_text(obj, *, compact: bool = False, fields: str | None = None) -> str:
    """把 JSON 输出渲染为字符串（与 _print_json 完全一致，供文本 token 估算复用）。"""
    if fields:
        fields = _budget_fields_spec(obj, fields)
        obj = _project_fields(obj, fields)
    if compact:
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _print_json(obj, *, compact: bool = False, fields: str | None = None) -> None:
    """统一 JSON 输出：--compact 紧凑单行；--fields 支持逗号分隔的点路径（如 ok,data.title,data.stat）。"""
    print(_json_text(obj, compact=compact, fields=fields))


def _project_fields(obj, spec: str | list[str] | tuple[str, ...]):
    """按点路径筛选 JSON 字段；只保留命中的路径，缺失路径静默忽略。"""
    paths = [p.strip() for p in (spec.split(",") if isinstance(spec, str) else spec) if str(p).strip()]
    if not paths:
        return obj

    def _merge(dst: dict, src: dict) -> None:
        for k, v in src.items():
            if k in dst and isinstance(dst[k], dict) and isinstance(v, dict):
                _merge(dst[k], v)
            else:
                dst[k] = v

    out: dict = {}
    for path in paths:
        parts = [p for p in str(path).split(".") if p]
        if not parts:
            continue
        cur = obj
        ok = True
        for part in parts:
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]
            else:
                ok = False
                break
        if not ok:
            continue
        node: dict = {}
        ref = node
        for part in parts[:-1]:
            ref[part] = {}
            ref = ref[part]
        ref[parts[-1]] = cur
        _merge(out, node)
    return out


def _lean_frames_payload(payload: dict) -> dict:
    """LEAN 模式下 frames/bili --json 只保留下一步要用的核心字段。"""
    keys = ("ok", "out", "manifest", "manifest_json", "transcript_file", "transcript_txt",
            "frames", "sheets", "tokens_est_image", "tokens_est_text", "tokens_est_total",
            "transcript_segments", "transcript_source", "none_reason", "notes", "overview",
            "token_budget", "budget_remaining", "quality", "preset", "profile", "manifest_mode",
            "lean", "ledger", "dry_run", "include_danmaku", "include_timeline", "selection_scheme",
            "estimate_scale", "scope", "estimated", "effective", "vision")
    slim = {k: payload[k] for k in keys if k in payload}
    if "bilibili" in payload and isinstance(payload["bilibili"], dict):
        b = payload["bilibili"]
        slim["bilibili"] = {k: b.get(k) for k in ("bvid", "title", "uploader", "url", "duration", "pubdate")
                            if b.get(k) is not None}
    return slim


# --------------------------------------------------------------------------- #
# token 估算 / 任务预算账本
# --------------------------------------------------------------------------- #

def _is_cjk_char(ch: str) -> bool:
    """兼容旧调用：汉字/假名/谚文。"""
    o = ord(ch)
    return ((0x3400 <= o <= 0x4DBF) or (0x4E00 <= o <= 0x9FFF) or (0xF900 <= o <= 0xFAFF)
            or (0x20000 <= o <= 0x2FA1F) or (0x3040 <= o <= 0x30FF) or (0x31F0 <= o <= 0x31FF)
            or (0xAC00 <= o <= 0xD7AF) or (0x1100 <= o <= 0x11FF) or (0x3130 <= o <= 0x318F))


def _text_token_units(ch: str) -> float:
    """文本 token 权重（折中偏保守；中文约 0.9，全角标点 1.0，英文 0.25，数字 0.3，半角符号 0.75）。"""
    o = ord(ch)
    if ch.isspace():
        return 0.25
    if (0x3400 <= o <= 0x4DBF) or (0x4E00 <= o <= 0x9FFF) or (0xF900 <= o <= 0xFAFF) or (0x20000 <= o <= 0x2FA1F):
        return 0.9
    if (0x3040 <= o <= 0x30FF) or (0x31F0 <= o <= 0x31FF):
        return 0.9
    if (0xAC00 <= o <= 0xD7AF) or (0x1100 <= o <= 0x11FF) or (0x3130 <= o <= 0x318F):
        return 0.9
    if 0xFF10 <= o <= 0xFF19:
        return 0.3
    if ((0x3000 <= o <= 0x303F) or (0xFF01 <= o <= 0xFF0F) or (0xFF1A <= o <= 0xFF20)
            or (0xFF3B <= o <= 0xFF40) or (0xFF5B <= o <= 0xFF65)
            or o in (0x2018, 0x2019, 0x201C, 0x201D, 0x2014, 0x2013, 0x2026, 0x00B7)):
        return 1.0
    if ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
        return 0.25
    if "0" <= ch <= "9":
        return 0.3
    if o <= 0x7F:
        return 0.75
    return 1.5


def estimate_text_tokens(text: str | None) -> int:
    """估算文本 token（比例：汉字/假名/谚文 0.9、全角标点 1.0、空格换行 0.25、英文 0.25、数字 0.3、半角符号 0.75、emoji/其它非 ASCII 1.5）；合计向上取整，用于预算与报数，不是计费口径。"""
    if not text:
        return 0
    units = sum(_text_token_units(ch) for ch in str(text))
    return max(1, int(math.ceil(units)))


def image_estimate_scale() -> float:
    """图像 token 估算校准系数（默认 1.0，可用 VLM_WATCH_IMAGE_ESTIMATE_SCALE 覆盖，供未来真实 usage 校准）。"""
    raw = os.environ.get("VLM_WATCH_IMAGE_ESTIMATE_SCALE")
    if raw not in (None, ""):
        try:
            v = float(raw)
            if math.isfinite(v) and v > 0:
                return v
        except Exception:
            pass
    return IMAGE_ESTIMATE_SCALE_DEFAULT


def estimate_image_tokens(width: int, height: int, *, scale: float | None = None) -> int:
    """单张图的静态图像 token 估算：按 42px patch 网格 rows*(cols+1)+2（同 798x450≈222 口径），不再按面积线性。"""
    try:
        w, h = max(1, int(width)), max(1, int(height))
    except Exception:
        return 1
    cols = (w + IMAGE_PATCH_PX - 1) // IMAGE_PATCH_PX
    rows = (h + IMAGE_PATCH_PX - 1) // IMAGE_PATCH_PX
    raw = rows * (cols + 1) + 2
    s = image_estimate_scale() if scale is None else float(scale)
    return max(1, int(round(raw * s)))


def _ledger_path(out: Path) -> Path:
    return Path(out) / LEDGER_NAME


class BudgetCycleError(RuntimeError):
    """共享账本已有进行中预算时，拒绝静默重置；提示用 --reset-budget 或提高总额度。"""


def _fmt_budget_time(ts) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(ts)))
    except Exception:
        return "此前"


def _budget_expired_line(ledger: dict) -> str:
    """预算过期后的统一提示行（文本输出/range/frame/zoom/transcript 共用）。"""
    when = _fmt_budget_time(ledger.get("budget_expired_at"))
    old_b = ledger.get("budget_expired_budget")
    extra = f"（原预算 {old_b} tokens）" if old_b is not None else ""
    return (f"提示: 命令产物预算已于 {when} 过期{extra}（2 小时无操作自动失效）；"
            f"本次未设置预算，如需继续限制请重新传 --token-budget")


def _new_budget_ledger(budget: int | None = None) -> dict:
    now = time.time()
    b = None if budget is None else max(0, int(budget))
    return {"schema": LEDGER_SCHEMA, "scope": BUDGET_SCOPE, "estimated": True, "calibrated": False,
            "estimate_scale": image_estimate_scale(), "budget": b,
            "budget_set_at": now if b is not None else None,
            "budget_expires_at": (now + BUDGET_TTL_SEC) if b is not None else None,
            "spent_image": 0, "spent_text": 0, "spent_total": 0, "remaining": b,
            "operations": [], "updated_at": ""}


def _ledger_budget_active(ledger: dict) -> bool:
    if ledger.get("budget") is None:
        return False
    exp = ledger.get("budget_expires_at")
    if exp is None:
        return False  # 旧版无 TTL 的残留预算按过期处理，避免永久拦截
    try:
        return time.time() <= float(exp)
    except Exception:
        return False


def _ledger_remaining(ledger: dict) -> int | None:
    if not _ledger_budget_active(ledger):
        return None
    try:
        return max(0, int(ledger.get("budget")) - int(ledger.get("spent_total") or 0))
    except Exception:
        return 0


def _set_ledger_budget(ledger: dict, budget) -> dict:
    if budget is None:
        ledger["budget"] = None
        ledger["budget_set_at"] = None
        ledger["budget_expires_at"] = None
    else:
        b = max(0, int(budget))
        now = time.time()
        ledger["budget"] = b
        ledger["budget_set_at"] = now
        ledger["budget_expires_at"] = now + BUDGET_TTL_SEC
    ledger["remaining"] = _ledger_remaining(ledger)
    return ledger


def _ledger_touch_budget_ttl(ledger: dict) -> None:
    """滑动 TTL——每次实际记账都顺延 2 小时，活跃看片会话不会中途无声过期。"""
    if _ledger_budget_active(ledger):
        ledger["budget_expires_at"] = time.time() + BUDGET_TTL_SEC


def _load_budget_ledger(out: Path) -> dict:
    p = _ledger_path(out)
    if p.is_file():
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and obj.get("schema") == LEDGER_SCHEMA:
                base = _new_budget_ledger(None)
                base.update({k: obj.get(k) for k in ("budget", "budget_set_at", "budget_expires_at",
                                                       "spent_image", "spent_text", "spent_total",
                                                       "estimate_scale", "calibrated", "operations",
                                                       "updated_at") if k in obj})
                base["scope"] = BUDGET_SCOPE
                base["estimated"] = True
                base["calibrated"] = bool(base.get("calibrated"))
                base["estimate_scale"] = image_estimate_scale()
                base["operations"] = list(base.get("operations") or [])[-50:]
                if base.get("budget") is not None and not _ledger_budget_active(base):
                    # 过期不只清成 None，保留本次检测标记供输出 budget_expired 与提示行
                    base["budget_expired"] = True
                    base["budget_expired_at"] = base.get("budget_expires_at")
                    base["budget_expired_budget"] = base.get("budget")
                    base["budget"] = None
                    base["budget_set_at"] = None
                    base["budget_expires_at"] = None
                base["remaining"] = _ledger_remaining(base)
                return base
        except Exception:
            pass
    return _new_budget_ledger()


def _ledger_record(ledger: dict, cmd: str, image_tokens: int, text_tokens: int,
                   *, extra: dict | None = None) -> dict:
    img = max(0, int(image_tokens))
    txt = max(0, int(text_tokens))
    ledger["spent_image"] = int(ledger.get("spent_image") or 0) + img
    ledger["spent_text"] = int(ledger.get("spent_text") or 0) + txt
    ledger["spent_total"] = int(ledger["spent_image"]) + int(ledger["spent_text"])
    _ledger_touch_budget_ttl(ledger)
    rem = _ledger_remaining(ledger)
    ledger["remaining"] = rem
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    op = {"cmd": cmd, "at": now, "image_tokens": img, "text_tokens": txt,
          "total_tokens": img + txt, "budget": ledger.get("budget") if _ledger_budget_active(ledger) else None,
          "remaining": rem, "scope": BUDGET_SCOPE, "estimated": True}
    if extra:
        op.update(extra)
    ops = list(ledger.get("operations") or [])
    ops.append(op)
    ledger["operations"] = ops[-50:]
    ledger["updated_at"] = now
    return ledger


def _save_budget_ledger(out: Path, ledger: dict) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ledger["schema"] = LEDGER_SCHEMA
    ledger["scope"] = BUDGET_SCOPE
    ledger["estimated"] = True
    ledger.setdefault("calibrated", False)
    _ledger_touch_budget_ttl(ledger)
    ledger["remaining"] = _ledger_remaining(ledger)
    # 过期标记是本次调用的瞬时状态，不长期写回账本（否则下次会重复报过期）
    data = {k: v for k, v in ledger.items()
            if k not in ("budget_expired", "budget_expired_at", "budget_expired_budget")}
    if ledger.get("budget_expired"):
        data["last_budget_expired_at"] = ledger.get("budget_expired_at")
    _ledger_path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _is_dry_run(args) -> bool:
    return bool(getattr(args, "dry_run", False))


# --------------------------------------------------------------------------- #
# 非视频命令统一文本账本（bili-ro/sharecard/files/cleanup/transcript）
# --------------------------------------------------------------------------- #

def _ledger_scope_from_args(args, *, out_dir: Path | None = None) -> tuple[Path, bool]:
    """账本目录 + 是否启用跨命令共享预算。
    优先级：显式 --ledger-dir > 任务工作目录 out_dir > VLM_WATCH_LEDGER_DIR > ~/.vlm-watch。
    bili-ro/files/cleanup 等独立命令默认落 ~/.vlm-watch，但默认不启用共享预算（单次 --token-budget 用完即弃、不残留拦截）；
    只有显式 --ledger-dir、环境变量或任务工作目录 out_dir 才跨命令累计。"""
    ld = getattr(args, "ledger_dir", None)
    if ld:
        return Path(str(ld)).expanduser().resolve(), True
    if out_dir is not None:
        return Path(out_dir).expanduser().resolve(), True
    env = os.environ.get("VLM_WATCH_LEDGER_DIR")
    if env:
        return Path(env).expanduser().resolve(), True
    return _watch_home().resolve(), False


def _ledger_dir_from_args(args, *, out_dir: Path | None = None) -> Path:
    return _ledger_scope_from_args(args, out_dir=out_dir)[0]


def _apply_budget_cycle_policy(ledger: dict, budget_arg, *, reset_budget: bool = False,
                               shared_budget: bool = True, cmd: str = "") -> tuple[dict, int | None]:
    """统一预算周期语义（不再静默重置已花额度）。
    - 独立单次（shared_budget=False）：忽略/清除旧预算，显式预算仅本次有效。
    - 共享账本已有未过期预算时，再传 --token-budget：
      * 更大值视为提高总额度上限（保留已花额度与操作历史）；
      * 小于等于当前上限 → BudgetCycleError（提示省略预算共用剩余额度，或加 --reset-budget）；
      * 确认开新周期传 --reset-budget（可同时带 --token-budget）。
    - 预算已过期或从未设置时，--token-budget 正常开启新周期。"""
    if not shared_budget:
        ledger["budget"] = None
        ledger["budget_set_at"] = None
        ledger["budget_expires_at"] = None
        ledger["remaining"] = None
        for k in ("budget_expired", "budget_expired_at", "budget_expired_budget"):
            ledger.pop(k, None)
        if reset_budget and budget_arg is None:
            return _new_budget_ledger(None), None
        if budget_arg is not None:
            ledger = _new_budget_ledger(max(0, int(budget_arg)))
        return ledger, _ledger_remaining(ledger)
    if reset_budget:
        ledger = _new_budget_ledger(max(0, int(budget_arg)) if budget_arg is not None else None)
        return ledger, _ledger_remaining(ledger)
    if budget_arg is not None:
        b = max(0, int(budget_arg))
        if _ledger_budget_active(ledger):
            cur = int(ledger.get("budget") or 0)
            spent = int(ledger.get("spent_total") or 0)
            if b > cur:
                ledger["budget"] = b
                ledger["budget_set_at"] = ledger.get("budget_set_at") or time.time()
                for k in ("budget_expired", "budget_expired_at", "budget_expired_budget"):
                    ledger.pop(k, None)
                _ledger_touch_budget_ttl(ledger)
                ledger["remaining"] = _ledger_remaining(ledger)
                return ledger, ledger["remaining"]
            rem = max(0, cur - spent)
            cmd_label = f" {cmd}" if cmd else ""
            raise BudgetCycleError(
                f"已有进行中预算：上限 {cur}，已花 {spent}，剩余 {rem}（scope={BUDGET_SCOPE}）；"
                f"本次{cmd_label}传 --token-budget {b} 不会静默重置已花额度。"
                f"追问请省略 --token-budget 共用剩余额度；提高总额度请传 > {cur}；确认开新周期请加 --reset-budget")
        ledger = _new_budget_ledger(b)
    return ledger, _ledger_remaining(ledger)


def _ledger_load_for_command(ledger_dir: Path, budget_arg, *, shared_budget: bool = True,
                             reset_budget: bool = False, cmd: str = "") -> tuple[dict, int | None]:
    """加载账本并应用预算周期策略；已有未过期预算时不再被显式预算静默重置。"""
    ledger = _load_budget_ledger(Path(ledger_dir))
    return _apply_budget_cycle_policy(ledger, budget_arg, reset_budget=reset_budget,
                                      shared_budget=shared_budget, cmd=cmd)


def _frames_budget_reset_required(out: Path | None, args, cmd: str) -> str | None:
    """frames/bili 重跑会覆盖任务账本：同目录已有未过期预算且显式传预算时，必须加 --reset-budget。"""
    budget_arg = getattr(args, "token_budget", None)
    if budget_arg is None or getattr(args, "reset_budget", False):
        return None
    if out is None or not _ledger_path(out).is_file():
        return None
    ledger = _load_budget_ledger(out)
    if not _ledger_budget_active(ledger):
        return None
    cur = int(ledger.get("budget") or 0)
    spent = int(ledger.get("spent_total") or 0)
    return (f"已有进行中预算：上限 {cur}，已花 {spent}，剩余 {max(0, cur - spent)}（scope={BUDGET_SCOPE}）；"
            f"重跑 {cmd} 传 --token-budget {budget_arg} 不会静默重置已花额度；"
            f"确认开新周期请加 --reset-budget（可同时带 --token-budget），或换 --out")


def _ledger_for_save(ledger: dict, shared_budget: bool) -> dict:
    """独立命令的单次预算不落盘为新余额，只把本次操作记入历史；共享任务才持久化预算。"""
    if shared_budget:
        return ledger
    saved = dict(ledger)
    saved["budget"] = None
    saved["budget_set_at"] = None
    saved["budget_expires_at"] = None
    saved["remaining"] = None
    return saved


def _ledger_json_output(obj, *, compact: bool = False, fields: str | None = None,
                        ledger_dir: Path, budget_arg=None, shared_budget: bool = True,
                        reset_budget: bool = False, commit: bool = True,
                        cmd: str = "", extra: dict | None = None, extra_tokens: int = 0):
    """渲染 JSON（含 tokens_est_text/budget_remaining/scope/estimated 并迭代到稳定）、严格检查预算并记账。
    commit=False 仅做执行前预算预检（不记账、不写账本），供 cleanup 先校验后删除。
    返回 (rc, text|None, enriched_obj, text_tok_total, remaining_after, error_text|None)。"""
    ledger, rem_before = _ledger_load_for_command(
        ledger_dir, budget_arg, shared_budget=shared_budget, reset_budget=reset_budget, cmd=cmd)
    extra_tokens = max(0, int(extra_tokens))
    base = dict(obj) if isinstance(obj, dict) else obj
    tok = 0
    rem_after = rem_before
    text = ""
    enriched = base
    for _ in range(10):
        enriched = dict(base) if isinstance(base, dict) else base
        if isinstance(enriched, dict):
            enriched["tokens_est_text"] = extra_tokens + tok
            enriched["budget_remaining"] = rem_after
            enriched["scope"] = BUDGET_SCOPE
            enriched["estimated"] = True
            if ledger.get("budget_expired"):
                enriched["budget_expired"] = True
        text = _json_text(enriched, compact=compact, fields=fields)
        new_tok = estimate_text_tokens(text)
        new_rem = max(0, rem_before - extra_tokens - new_tok) if rem_before is not None else None
        if new_tok == tok and new_rem == rem_after:
            break
        tok, rem_after = new_tok, new_rem
    else:
        enriched = dict(base) if isinstance(base, dict) else base
        if isinstance(enriched, dict):
            enriched["tokens_est_text"] = extra_tokens + tok
            enriched["budget_remaining"] = rem_after
            enriched["scope"] = BUDGET_SCOPE
            enriched["estimated"] = True
            if ledger.get("budget_expired"):
                enriched["budget_expired"] = True
        text = _json_text(enriched, compact=compact, fields=fields)
        tok = estimate_text_tokens(text)
        rem_after = max(0, rem_before - extra_tokens - tok) if rem_before is not None else None
    total_text = extra_tokens + tok
    if rem_before is not None and total_text > rem_before:
        err = (f"ERROR: 命令产物预算剩余 {rem_before} tokens 不足：{cmd or 'command'} 输出约 {total_text} tokens"
               f"（scope={BUDGET_SCOPE}）；请缩小 --fields/--limit/--compact 或提高 --token-budget / 换 --ledger-dir")
        return 2, None, enriched, total_text, rem_before, err
    if commit:
        _ledger_record(ledger, cmd or "command", 0, total_text, extra=extra)
        _save_budget_ledger(ledger_dir, _ledger_for_save(ledger, shared_budget))
    return 0, text, enriched, total_text, rem_after, None


def _ledger_text_output(text: str, *, ledger_dir: Path, budget_arg=None, shared_budget: bool = True,
                        reset_budget: bool = False, commit: bool = True,
                        cmd: str = "", extra: dict | None = None, extra_tokens: int = 0,
                        add_footer: bool = True):
    """文本输出记账：有预算时追加一行“文本≈N tokens；预算剩余 R”（迭代到稳定），严格检查预算。
    commit=False 仅做执行前预算预检（不记账、不写账本）。
    返回 (rc, final_text|None, text_tok_total, remaining_after, error_text|None)。"""
    ledger, rem_before = _ledger_load_for_command(
        ledger_dir, budget_arg, shared_budget=shared_budget, reset_budget=reset_budget, cmd=cmd)
    extra_tokens = max(0, int(extra_tokens))
    expired_note = _budget_expired_line(ledger) if ledger.get("budget_expired") else None
    body = text if not expired_note else ((text + "\n" + expired_note) if text else expired_note)
    show_footer = bool(add_footer and rem_before is not None)
    tok = extra_tokens + estimate_text_tokens(body)
    rem_after = max(0, rem_before - tok) if rem_before is not None else None
    final_text = body
    if show_footer:
        for _ in range(10):
            footer = f"文本≈{tok} tokens；预算剩余 {rem_after}"
            final_text = (body + "\n" + footer) if body else footer
            new_tok = extra_tokens + estimate_text_tokens(final_text)
            new_rem = max(0, rem_before - new_tok) if rem_before is not None else None
            if new_tok == tok and new_rem == rem_after:
                break
            tok, rem_after = new_tok, new_rem
    if rem_before is not None and tok > rem_before:
        err = (f"ERROR: 命令产物预算剩余 {rem_before} tokens 不足：{cmd or 'command'} 输出约 {tok} tokens"
               f"（scope={BUDGET_SCOPE}）；请缩小查询范围或用 --fields 筛选，或提高 --token-budget / 换 --ledger-dir")
        return 2, None, tok, rem_before, err
    if commit:
        _ledger_record(ledger, cmd or "command", 0, tok, extra=extra)
        _save_budget_ledger(ledger_dir, _ledger_for_save(ledger, shared_budget))
    return 0, final_text, tok, rem_after, None


class ToolMissingError(RuntimeError):
    """缺少外部命令行工具（ffmpeg/ffprobe）。"""


def _tool_missing_message(name: str) -> str:
    if name in ("ffmpeg", "ffprobe"):
        return ("未找到 ffmpeg/ffprobe。请先安装 FFmpeg 并确保 ffmpeg、ffprobe 在 PATH 中"
                "（Windows: winget install Gyan.FFmpeg；macOS: brew install ffmpeg；"
                "Ubuntu/Debian: sudo apt install ffmpeg），或设置 VLM_WATCH_FFMPEG / "
                "VLM_WATCH_FFPROBE 指向可执行文件。")
    return f"未找到 {name}，请安装并加入 PATH。"


def _tool(name: str) -> str:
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
    raise ToolMissingError(_tool_missing_message(name))


def _find_ytdlp() -> str | None:
    env = os.environ.get("VLM_WATCH_YTDLP")
    if env and Path(env).exists():
        return env
    found = shutil.which("yt-dlp")
    if found:
        return found
    for pat in (
        r"C:\Users\*\AppData\Local\Python\*\Scripts\yt-dlp.exe",
        r"C:\Users\*\AppData\Roaming\Python\*\Scripts\yt-dlp.exe",
        r"C:\Users\*\AppData\Local\Programs\Python\*\Scripts\yt-dlp.exe",
    ):
        hits = sorted(_glob.glob(pat))
        if hits:
            return hits[-1]
    return None


BILI_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def _default_max_height() -> int:
    try:
        h = int(os.environ.get("VLM_WATCH_MAX_HEIGHT") or DEFAULT_MAX_HEIGHT)
    except ValueError:
        h = DEFAULT_MAX_HEIGHT
    if h <= 0:
        h = DEFAULT_MAX_HEIGHT
    return min(h, MAX_SOURCE_HEIGHT)


def bili_video_cache_dir() -> Path:
    """档位模式共享源视频缓存目录（所有档位复用同一份，不往每个 --out 复制）。"""
    return _watch_home() / "cache" / "videos"


def _bili_cache_stem(meta: dict, max_height: int, video_codec: str | None,
                     audio_quality: int | None) -> str:
    """共享缓存文件名（不含扩展名）：按 分P/分辨率上限/编码/音频 区分，避免不同画质互相误用。"""
    cap = min(int(max_height or DEFAULT_MAX_HEIGHT), MAX_SOURCE_HEIGHT)
    codec = (video_codec or DEFAULT_VIDEO_CODEC).lower()
    aq = int(audio_quality or DEFAULT_AUDIO_QUALITY)
    return f"{meta['bvid']}_p{meta['page']}_{cap}p_{codec}_{aq}k"


def bili_raw_cache_dir(bvid: str | None, page: int | None = None) -> Path:
    """单个视频分P的共享原始数据目录（meta/弹幕/字幕/VIP分段/原始评论）。"""
    safe = re.sub(r"[^0-9A-Za-z_.-]+", "_", str(bvid or "unknown")).strip("._") or "unknown"
    return _watch_home() / "cache" / "bili" / f"{safe}_p{int(page or 1)}"


def bili_raw_cache_dir_for_meta(meta: dict) -> Path:
    key = meta.get("bvid") or (f"av{meta.get('aid')}" if meta.get("aid") is not None else "unknown")
    return bili_raw_cache_dir(key, meta.get("page") or 1)


def _bili_raw_write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    for attempt in range(6):
        try:
            os.replace(tmp, path)
            return
        except OSError:
            if attempt == 5:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            time.sleep(0.04)


def _bili_raw_read_json(path: Path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d
    except Exception:
        return None


def _bili_raw_read_meta(bvid: str | None, page: int | None) -> dict | None:
    if not bvid:
        return None
    d = _bili_raw_read_json(bili_raw_cache_dir(bvid, page) / "meta.json")
    if not isinstance(d, dict) or not d.get("cid"):
        return None
    if d.get("bvid") != bvid:
        return None
    try:
        if int(d.get("page") or 1) != int(page or 1):
            return None
    except Exception:
        return None
    return d


def _bili_raw_write_meta(meta: dict, *, storage: str | None = None, note: str | None = None) -> Path:
    d = dict(meta)
    if storage:
        d["storage"] = storage
    if note:
        d["cache_note"] = note
    p = bili_raw_cache_dir_for_meta(d) / "meta.json"
    _bili_raw_write_json(p, d)
    return p


def _bili_refresh_loaded_meta(meta: dict, src: str, start_sec: float | None) -> dict:
    out = dict(meta)
    out["source_url"] = (src or "").strip()
    if start_sec is not None and float(start_sec) > 0:
        out["start_sec"] = round(float(start_sec), 3)
    else:
        out["start_sec"] = None
    try:
        pages_n = int(out.get("pages") or 1)
    except Exception:
        pages_n = 1
    canon = _canonical_bili_video_url(out.get("bvid") or (f"av{out.get('aid')}" if out.get("aid") else ""),
                                      out.get("page") or 1, pages_n, out.get("start_sec"))
    if canon:
        out["url"] = canon
    if out.get("cover"):
        out["cover"] = _bili_https_url(out.get("cover"))
    return out


def _bili_out_page_hint(out: Path | None, tgt: dict) -> int | None:
    """档位模式 --out 不再写 bili_meta.json 后，从已有 manifest.json 继承裸 BV 的分P。"""
    if out is None or tgt.get("page") is not None or not tgt.get("bvid"):
        return None
    p = Path(out) / "manifest.json"
    if not p.is_file():
        return None
    try:
        m = json.loads(p.read_text(encoding="utf-8"))
        b = m.get("bilibili") if isinstance(m, dict) else None
        if isinstance(b, dict) and b.get("bvid") == tgt.get("bvid") and b.get("page"):
            return int(b["page"])
    except Exception:
        pass
    return None


def _tier_source_height_cap(args, cfg: dict) -> tuple[int, str | None]:
    """档位模式源分辨率策略：
    - 固定档：最高 720P（原片无 720P 自动落到 ≤720P 的最高流）；显式 >720 报错并提示改 custom。
    - 自定义档：默认 720P，可显式 --resolution 1080；任何档位都不允许 >1080（不抓 4K/8K）。
    返回 (cap, error)；error 非空时由调用方 rc=2。"""
    req = getattr(args, "max_height", None)
    if cfg.get("custom"):
        if req is None:
            return _default_max_height(), None
        try:
            cap = int(req)
        except (TypeError, ValueError):
            return 0, "--resolution/--max-height 必须是正整数（常用 360/480/720/1080）"
        if cap <= 0:
            return 0, "--resolution/--max-height 必须 > 0（常用 360/480/720/1080）"
        if cap > MAX_SOURCE_HEIGHT:
            return 0, (f"--resolution {cap} 超过最高清晰度 1080P：本插件不下载 4K/8K；"
                       f"自定义档最高请用 --resolution 1080")
        return cap, None
    if req is None:
        return FIXED_TIER_MAX_HEIGHT, None
    try:
        cap = int(req)
    except (TypeError, ValueError):
        return 0, "--resolution/--max-height 必须是正整数（常用 360/480/720）"
    if cap <= 0:
        return 0, "--resolution/--max-height 必须 > 0（常用 360/480/720）"
    if cap > FIXED_TIER_MAX_HEIGHT:
        return 0, (f"固定档位的视频源最高 720P（当前 --resolution {cap}）：固定档只用 720P/更低清晰度；"
                   f"需要 1080P 请改用 --tier custom --resolution 1080")
    return cap, None


def _default_url_download_dir(url: str) -> Path:
    """非 B 站链接默认下载目录：按输入 URL 分目录，避免所有下载混堆在同一个 downloads/ 下。"""
    try:
        host = urllib.parse.urlparse(url).hostname or "url"
    except Exception:
        host = "url"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", host).strip("._-")[:32] or "url"
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    return Path.cwd() / ".vlm-watch" / "downloads" / f"{slug}_{digest}"


def _write_cookie_temp_private(store: dict) -> Path:
    """把 yt-dlp 需要的 Netscape Cookie 临时文件写到 <home>/tmp（0600），绝不放进输出目录。"""
    tdir = _watch_home() / "tmp"
    tdir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(tdir, 0o700)
    except OSError:
        pass
    p = tdir / f"vlm_cookie_{uuid.uuid4().hex[:12]}.txt"
    fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(_netscape_from_cookie(store["cookie"]))
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return p


def download_url(url: str, out: Path | None = None, max_height: int | None = None,
                 video_codec: str | None = None, audio_quality: int | None = None) -> Path:
    """备用路径：用 yt-dlp 把链接视频下载为 ≤max_height mp4（附带尝试下载字幕）。
    默认输出到 ./.vlm-watch/downloads/<host_hash>/；Cookie 临时文件放在 <home>/tmp 且权限 0600。
    传 video_codec/audio_quality 时优先匹配对应编码/音频档位（B站 64/132/192K 对应格式 ID 30216/30232/30280）。"""
    yt = _find_ytdlp()
    if not yt:
        raise RuntimeError("这是链接，但本机没有 yt-dlp：请先 `pip install yt-dlp`，或改传本地视频文件")
    dl = out if out is not None else _default_url_download_dir(url)
    dl.mkdir(parents=True, exist_ok=True)
    h = min(max_height or _default_max_height(), MAX_SOURCE_HEIGHT)
    if video_codec or audio_quality:
        vc = video_codec or DEFAULT_VIDEO_CODEC
        aq = int(audio_quality or DEFAULT_AUDIO_QUALITY)
        vf = {"avc": "[vcodec^=avc]", "hevc": "[vcodec^=hev]", "av1": "[vcodec^=av01]"}.get(vc, "")
        aid = AUDIO_QUALITY_IDS.get(aq)
        af = f"[format_id={aid}]" if aid else ""
        fmt = (f"bv*[height<={h}]{vf}+ba{af}/"
               f"bv*[height<={h}]+ba{af}/"
               f"bv*[height<={h}]{vf}+ba/"
               f"bv*[height<={h}]+ba/b[height<={h}]")
    else:
        fmt = f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]"
    cookie_tmp = None
    cookie = load_bili_cookie() if is_bili_input(url) else ""
    if cookie:
        cookie_tmp = _write_cookie_temp_private({"cookie": cookie})
    cmd = [yt, "--no-playlist",
           "-f", fmt,
           "--merge-output-format", "mp4", "--no-warnings",
           "--write-subs", "--write-auto-subs", "--sub-langs", "zh.*,ai-zh", "--convert-subs", "srt",
           "--no-simulate", "--print", "after_move:filepath",
           "-o", str(dl / "%(id)s.%(ext)s")]
    if cookie_tmp is not None:
        cmd += ["--cookies", str(cookie_tmp)]
    cmd.append(url)
    try:
        r = subprocess.run(cmd, capture_output=True)
    finally:
        if cookie_tmp is not None:
            try:
                cookie_tmp.unlink()
            except OSError:
                pass
    lines = [ln.strip() for ln in r.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    if r.returncode == 0 and lines and Path(lines[-1]).exists():
        if out is None:
            register_artifact(dl, category="output", kind="dir")
        return Path(lines[-1])
    err = r.stderr.decode("utf-8", "replace").strip()[-400:]
    raise RuntimeError("yt-dlp 下载失败: " + (err or "未知错误"))


# --------------------------------------------------------------------------- #
# 网络请求 + B站 Cookie 存储 / 浏览器读取 + AES-256-GCM（纯标准库）
# --------------------------------------------------------------------------- #

def _http_request(url: str, headers: dict | None = None, timeout: int = 20, method: str = "GET"):
    hdrs = {"User-Agent": BILI_UA, "Accept": "*/*", "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            enc = (r.headers.get("Content-Encoding") or "").lower()
            if enc == "gzip":
                try:
                    data = gzip.decompress(data)
                except OSError:
                    pass
            elif enc == "deflate":
                try:
                    data = zlib.decompress(data)
                except zlib.error:
                    try:
                        data = zlib.decompress(data, -15)
                    except zlib.error:
                        pass
            return data, dict(r.headers), r.geturl()
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code} {url} {body}".strip()) from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络错误 {e.reason}: {url}") from e


# ---- AES-256-GCM（仅用于解密本机浏览器 Cookie，标准库实现） --------------------- #

def _aes_sbox() -> list[int]:
    sbox = [0] * 256
    p, q = 1, 1
    while True:
        p = (p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)) & 0xFF
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = (q ^ ((q << 1 | q >> 7) & 0xFF) ^ ((q << 2 | q >> 6) & 0xFF)
             ^ ((q << 3 | q >> 5) & 0xFF) ^ ((q << 4 | q >> 4) & 0xFF))
        sbox[p] = (x ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    return sbox


_AES_SBOX = _aes_sbox()
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36, 0x6C, 0xD8, 0xAB, 0x4D]


def _gmul(a: int, b: int) -> int:
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return r


def _aes256_round_keys(key: bytes) -> list[bytes]:
    if len(key) != 32:
        raise ValueError("AES-256 需要 32 字节密钥")
    w = [list(key[4 * i:4 * i + 4]) for i in range(8)]
    for i in range(8, 60):
        t = list(w[i - 1])
        if i % 8 == 0:
            t = [_AES_SBOX[t[1]] ^ _RCON[i // 8 - 1], _AES_SBOX[t[2]], _AES_SBOX[t[3]], _AES_SBOX[t[0]]]
        elif i % 8 == 4:
            t = [_AES_SBOX[x] for x in t]
        w.append([w[i - 8][j] ^ t[j] for j in range(4)])
    return [bytes(x for word in w[4 * r:4 * r + 4] for x in word) for r in range(15)]


def _aes256_encrypt_block(rks: list[bytes], block: bytes) -> bytes:
    s = [block[i] ^ rks[0][i] for i in range(16)]
    for rnd in range(1, 15):
        s = [_AES_SBOX[b] for b in s]
        s = [s[4 * ((c + r) % 4) + r] for c in range(4) for r in range(4)]
        if rnd != 14:
            t = [0] * 16
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                t[4 * c] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
                t[4 * c + 1] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
                t[4 * c + 2] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
                t[4 * c + 3] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)
            s = t
        rk = rks[rnd]
        s = [s[i] ^ rk[i] for i in range(16)]
    return bytes(s)


def _gf128_mul(x: int, y: int) -> int:
    z = 0
    v = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= v
        if v & 1:
            v = (v >> 1) ^ (0xE1 << 120)
        else:
            v >>= 1
    return z


def _ghash(h: int, aad: bytes, ct: bytes) -> int:
    y = 0
    for data in (aad, ct):
        for i in range(0, len(data), 16):
            blk = data[i:i + 16].ljust(16, b"\x00")
            y = _gf128_mul(y ^ int.from_bytes(blk, "big"), h)
    lblock = (len(aad) * 8).to_bytes(8, "big") + (len(ct) * 8).to_bytes(8, "big")
    return _gf128_mul(y ^ int.from_bytes(lblock, "big"), h)


def _aes256_gcm_decrypt(key: bytes, nonce: bytes, data: bytes, aad: bytes = b"") -> bytes:
    """纯 Python AES-256-GCM 解密（data = ciphertext || 16 字节 tag）。"""
    if len(nonce) != 12 or len(data) < 16:
        raise ValueError("GCM 输入格式错误")
    ct, tag = data[:-16], data[-16:]
    rks = _aes256_round_keys(key)
    h = int.from_bytes(_aes256_encrypt_block(rks, b"\x00" * 16), "big")
    s = _ghash(h, aad, ct)
    j0 = nonce + b"\x00\x00\x00\x01"
    tag_calc = (s ^ int.from_bytes(_aes256_encrypt_block(rks, j0), "big")).to_bytes(16, "big")
    if tag_calc != tag:
        raise ValueError("GCM 校验失败")
    out = bytearray()
    ctr = int.from_bytes(j0[12:], "big")
    for i in range(0, len(ct), 16):
        ctr = (ctr + 1) & 0xFFFFFFFF
        ks = _aes256_encrypt_block(rks, nonce + ctr.to_bytes(4, "big"))
        blk = ct[i:i + 16]
        out += bytes(a ^ b for a, b in zip(blk, ks))
    return bytes(out)


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_unprotect(blob: bytes) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI 仅在 Windows 可用")
    buf = ctypes.create_string_buffer(blob, len(blob))
    inb = _DATA_BLOB(len(blob), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _DATA_BLOB()
    fn = ctypes.windll.crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_DATA_BLOB)]
    fn.restype = ctypes.c_int
    if not fn(ctypes.byref(inb), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("DPAPI 解密失败")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


# ---- Cookie 规范化 / 存储 --------------------------------------------------- #

_COOKIE_NAMES = {
    "SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5", "sid", "buvid3", "buvid4",
    "b_nut", "buvid_fp", "buvid_fp_plain", "_uuid", "b_lsid", "rpdid", "bili_ticket",
    "bili_ticket_expires", "CURRENT_FNVAL", "CURRENT_QUALITY", "header_ck", "blackside_state",
    "PVID", "bsource", "home_feed_column", "browser_resolution", "theme_style", "hit-dyn-v2",
    "enable_web_push", "user_site", "default_sites", "b_shot", "bp_video_offset",
}
_COOKIE_PREFIXES = ("buvid", "bili_", "Dede", "_uuid", "b_lsid")


def _is_bili_cookie_name(name: str) -> bool:
    return name in _COOKIE_NAMES or any(name.startswith(p) for p in _COOKIE_PREFIXES)


def _merge_cookie_pairs(pairs) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    idx: dict[str, int] = {}
    for k, v in pairs:
        k = str(k or "").strip()
        v = str(v or "").strip()
        if not k or not _is_bili_cookie_name(k):
            continue
        if k in idx:
            out[idx[k]] = (k, v)
        else:
            idx[k] = len(out)
            out.append((k, v))
    out.sort(key=lambda kv: 0 if kv[0] == "SESSDATA" else 1)  # 稳定排序：SESSDATA 放最前
    return out


def _pairs_from_cookie(cookie: str) -> list[tuple[str, str]]:
    pairs = []
    for seg in re.split(r"[;\r\n]+", cookie or ""):
        if "=" not in seg:
            continue
        k, v = seg.split("=", 1)
        pairs.append((k.strip(), v.strip()))
    return _merge_cookie_pairs(pairs)


def normalize_cookie_text(text: str) -> str:
    """把多种形式的 Cookie 输入规范成 `k=v; k=v`：原始 Cookie 头 / JSON(Cookie-Editor·Playwright) / Netscape cookies.txt。"""
    t = (text or "").strip().lstrip("\ufeff")
    if not t:
        return ""
    if t[0] in "[{":
        try:
            obj = json.loads(t)
        except Exception:
            obj = None
        if obj is not None:
            items = []
            if isinstance(obj, list):
                items = obj
            elif isinstance(obj, dict):
                if isinstance(obj.get("cookies"), list):
                    items = obj["cookies"]
                elif obj.get("cookie"):
                    return normalize_cookie_text(str(obj["cookie"]))
                else:
                    items = [{"name": k, "value": v} for k, v in obj.items() if isinstance(v, (str, int, float))]
            jp = []
            for it in items:
                if not isinstance(it, dict) or not it.get("name"):
                    continue
                dom = str(it.get("domain") or "")
                if dom and "bilibili" not in dom:
                    continue
                jp.append((str(it["name"]), str(it.get("value", ""))))
            if jp:
                return "; ".join(f"{k}={v}" for k, v in _merge_cookie_pairs(jp))
    ns = []
    for line in t.splitlines():
        s = line.strip()
        if s.startswith("#HttpOnly_"):
            s = s[len("#HttpOnly_"):]
        if not s or s.startswith("#"):
            continue
        parts = s.split("\t")
        if len(parts) >= 7 and ("bilibili" in parts[0] or not parts[0]):
            ns.append((parts[5].strip(), parts[6].strip()))
    if ns:
        return "; ".join(f"{k}={v}" for k, v in _merge_cookie_pairs(ns))
    t = re.sub(r"^\s*cookie\s*:\s*", "", t, flags=re.I)
    return "; ".join(f"{k}={v}" for k, v in _pairs_from_cookie(t))


def _netscape_from_cookie(cookie: str) -> str:
    lines = ["# Netscape HTTP Cookie File"]
    for k, v in _pairs_from_cookie(cookie):
        lines.append(f".bilibili.com\tTRUE\t/\tFALSE\t0\t{k}\t{v}")
    return "\n".join(lines) + "\n"


def _watch_home() -> Path:
    """插件持久状态目录：默认 ~/.vlm-watch，可用 VLM_WATCH_HOME 覆盖。"""
    return Path(os.environ.get("VLM_WATCH_HOME") or (Path.home() / ".vlm-watch")).expanduser()


def _cookie_store_path() -> Path:
    return _watch_home() / "cookies.json"


# ---- 落盘产物登记与清理 ------------------------------------------- #
# 插件所有持久输出（工作目录/单帧/分享卡/头像缓存）统一登记到 <home>/artifacts.json。
# cleanup 默认清理 output + cache + temp；cookies.json 永不自动删除，活跃扫码文件受保护。
# 自定义 --out 目录用目录内 .vlm-watch-owned.json 记录插件实际写过的文件，清理仅按清单删除。
# 受管目录只限 <cwd>/.vlm-watch 与 <home>/avatars，避免 VLM_WATCH_HOME 指向普通目录时误删用户项目。

def _artifact_registry_path() -> Path:
    return _watch_home() / "artifacts.json"


def _path_key(p) -> str:
    try:
        return os.path.normcase(str(Path(p).expanduser().resolve()))
    except Exception:
        return os.path.normcase(str(Path(p).expanduser()))


def _is_under_path(child: Path, root: Path) -> bool:
    ck, rk = _path_key(child), _path_key(root)
    return ck == rk or ck.startswith(rk + os.sep)


def _artifact_id(p: Path) -> str:
    return hashlib.sha1(_path_key(p).encode("utf-8")).hexdigest()[:10]


def _managed_roots() -> list[Path]:
    roots: list[Path] = []
    try:
        roots.append((Path.cwd() / ".vlm-watch").resolve())
    except Exception:
        pass
    home = _watch_home()
    for rel in ("cache", "mcp-runs", "avatars", "covers", "comments", "opus", "article"):
        try:
            sub = (home / rel).resolve()
            if sub not in roots:
                roots.append(sub)
        except Exception:
            pass
    return roots


def _cache_managed_roots() -> list[Path]:
    """统一缓存子根（新 cache/* + 旧顶层缓存目录，用于读取兼容与清理扫描）。"""
    home = _watch_home()
    out: list[Path] = []
    for rel in ("cache/videos", "cache/bili", "cache/media",
                "avatars", "covers", "comments", "opus", "article"):
        try:
            out.append((home / rel).resolve())
        except Exception:
            pass
    return out


def _media_cache_root(kind: str) -> Path:
    """媒体缓存统一到 <home>/cache/media/{avatars,covers,comments,opus,article}。"""
    return _watch_home() / "cache" / "media" / kind


def _cache_root_for_path(p: Path) -> Path | None:
    """把缓存路径归并到唯一缓存目录条目（目录级登记，避免 artifacts.json 随文件数膨胀）。"""
    try:
        rp = Path(p).expanduser().resolve()
    except Exception:
        rp = Path(p).expanduser()
    for root in _cache_managed_roots():
        if _is_under_path(rp, root):
            return root
    try:
        cr = (_watch_home() / "cache").resolve()
        if _is_under_path(rp, cr):
            return cr
    except Exception:
        pass
    return None


def _normalize_cache_entries(reg: dict) -> bool:
    """schema 迁移：旧版逐文件 cache 条目 -> 目录级缓存条目（保留最近时间/命令）。"""
    entries = reg.get("entries") or []
    keep: list[dict] = []
    collapsed: dict[str, dict] = {}
    changed = False
    for e in entries:
        if str(e.get("category") or "output") != "cache":
            keep.append(e)
            continue
        try:
            p = Path(e.get("path", "")).expanduser().resolve()
        except Exception:
            keep.append(e)
            continue
        root = _cache_root_for_path(p)
        if root is None:
            keep.append(e)
            continue
        if _path_key(root) == _path_key(p) and e.get("kind") == "dir":
            keep.append(e)
            continue
        changed = True
        k = _path_key(root)
        cur = collapsed.setdefault(k, {"path": str(root), "last_used_at": 0.0, "created_at": 0.0,
                                       "last_command": "", "note": "共享缓存目录"})
        for f in ("last_used_at", "updated_at", "created_at"):
            v = e.get(f)
            if isinstance(v, (int, float)) and v > cur.get(f, 0.0):
                cur[f] = v
        ec = str(e.get("last_command") or "")
        if ec:
            cur["last_command"] = ec
    existing_dir_keys = {_path_key(Path(e.get("path", ""))) for e in keep
                         if str(e.get("category") or "") == "cache" and e.get("kind") == "dir"}
    for k, meta in collapsed.items():
        p = Path(meta["path"])
        if not (p.exists() or k in existing_dir_keys):
            continue
        if k in existing_dir_keys:
            continue
        exists_entry = next((e for e in keep if _path_key(e.get("path", "")) == k), None)
        if exists_entry is not None:
            continue
        now = time.time()
        entry = {
            "id": _artifact_id(p), "path": str(p), "kind": "dir", "category": "cache",
            "managed": True,
            "created_at": round(meta.get("created_at") or now, 3),
            "updated_at": round(now, 3),
            "last_used_at": round(meta.get("last_used_at") or now, 3),
            "last_command": meta.get("last_command") or "",
            "note": "共享缓存目录",
        }
        keep.append(entry)
        existing_dir_keys.add(k)
    if changed:
        reg["entries"] = keep
    return changed


def _managed_root_for(p) -> Path | None:
    try:
        rp = Path(p).expanduser().resolve()
    except Exception:
        rp = Path(p).expanduser()
    for r in _managed_roots():
        if _is_under_path(rp, r):
            return r
    return None


def _is_managed_path(p: Path) -> bool:
    return _managed_root_for(p) is not None


@contextlib.contextmanager
def _dir_lock_path(lock_path: Path, timeout: float = 15.0, stale_sec: float = 30.0):
    """mkdir 原子锁：返回是否成功拿到锁；超过 stale_sec 的残留锁目录会被回收。"""
    lp = Path(lock_path)
    try:
        lp.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    deadline = time.time() + max(0.5, float(timeout))
    acquired = False
    while True:
        try:
            os.mkdir(str(lp))
            acquired = True
            break
        except FileExistsError:
            try:
                age = time.time() - lp.stat().st_mtime
                if age >= float(stale_sec):
                    try:
                        os.rmdir(str(lp))
                    except OSError:
                        shutil.rmtree(lp, ignore_errors=True)
                    continue
            except FileNotFoundError:
                continue
            except OSError:
                pass
            if time.time() >= deadline:
                break
            time.sleep(0.02)
        except OSError:
            break
    try:
        yield acquired
    finally:
        if acquired:
            try:
                os.rmdir(str(lp))
            except OSError:
                pass


def _artifact_lock(timeout: float = 20.0):
    return _dir_lock_path(_watch_home() / "artifacts.lock", timeout=timeout,
                          stale_sec=ARTIFACT_LOCK_STALE_SEC)


def _default_artifact_registry() -> dict:
    return {"schema": ARTIFACT_SCHEMA, "updated_at": "", "entries": [], "cwd_roots": []}


def _backup_corrupt_registry(p: Path) -> Path | None:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bak = p.with_name(f"{p.name}.corrupt-{stamp}")
    n = 1
    while bak.exists():
        bak = p.with_name(f"{p.name}.corrupt-{stamp}-{n}")
        n += 1
    try:
        os.replace(str(p), str(bak))
        return bak
    except OSError:
        try:
            shutil.copy2(str(p), str(bak))
            return bak
        except OSError:
            return None


def _load_artifact_registry() -> dict:
    p = _artifact_registry_path()
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _default_artifact_registry()
    except OSError as e:
        print(f"警告：无法读取落盘登记表 {p}（{type(e).__name__}: {e}），本次按空表处理", file=sys.stderr)
        return _default_artifact_registry()
    try:
        d = json.loads(raw)
        if not (isinstance(d, dict) and isinstance(d.get("entries"), list)):
            raise ValueError("登记表结构不符（缺少 entries 列表）")
    except Exception as e:
        bak = _backup_corrupt_registry(p)
        where = f"已备份到 {bak}" if bak else "备份失败"
        print(f"警告：落盘登记表损坏（{type(e).__name__}: {e}），{where}；本次按空表继续",
              file=sys.stderr)
        out = _default_artifact_registry()
        if bak:
            out["corrupt_backup"] = str(bak)
        return out
    d["schema"] = ARTIFACT_SCHEMA
    d["entries"] = [e for e in d["entries"]
                    if isinstance(e, dict) and isinstance(e.get("path"), str) and e.get("path")]
    d["cwd_roots"] = [str(x) for x in (d.get("cwd_roots") or []) if isinstance(x, str) and x]
    _normalize_cache_entries(d)
    return d


def _save_artifact_registry(reg: dict) -> None:
    p = _artifact_registry_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    reg["schema"] = ARTIFACT_SCHEMA
    reg["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    tmp = p.with_name(p.name + f".{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    for attempt in range(6):
        try:
            os.replace(tmp, p)
            return
        except OSError:
            if attempt == 5:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            time.sleep(0.04)


def _remember_cwd_root_in_reg(reg: dict) -> None:
    try:
        root = str((Path.cwd() / ".vlm-watch").resolve())
    except Exception:
        return
    roots = [str(x) for x in (reg.get("cwd_roots") or []) if isinstance(x, str) and x]
    if not any(_path_key(x) == _path_key(root) for x in roots):
        roots.append(root)
    reg["cwd_roots"] = roots[-100:]


def _prune_avatar_cache_locked(reg: dict, keep_path: Path) -> int:
    """在同 UID 新头像写入后清理旧头像及超龄/超额缓存；调用方须持有登记表锁。"""
    try:
        avatars = _media_cache_root("avatars").resolve()
        keep = keep_path.resolve()
    except Exception:
        return 0
    if not _is_under_path(keep, avatars) or not avatars.is_dir():
        return 0
    keep_key = _path_key(keep)
    uid_prefix = (keep.name.split("_", 1)[0] + "_") if "_" in keep.name else None
    now = time.time()
    removed_keys: set[str] = set()

    def _drop(f: Path) -> bool:
        try:
            f.unlink()
            removed_keys.add(_path_key(f))
            return True
        except OSError:
            return False

    candidates: list[Path] = []
    try:
        entries = list(avatars.iterdir())
    except OSError:
        entries = []
    for f in entries:
        try:
            if not f.is_file() or f.is_symlink():
                continue
            fk = _path_key(f)
            if fk == keep_key:
                candidates.append(f)
                continue
            mtime = f.stat().st_mtime
            if (uid_prefix and f.name.startswith(uid_prefix)) or (now - mtime) > AVATAR_CACHE_TTL_SEC:
                if _drop(f):
                    continue
            candidates.append(f)
        except OSError:
            continue
    # 配额：文件数与总字节上限，优先保留最新（绝不删当前刚写入的头像）
    info: list[tuple[Path, float, int]] = []
    for f in candidates:
        try:
            st = f.stat()
            info.append((f, st.st_mtime, int(st.st_size)))
        except OSError:
            pass
    info.sort(key=lambda x: x[1], reverse=True)
    total_files = 0
    total_bytes = 0
    for f, _mt, size in info:
        is_keep = _path_key(f) == keep_key
        if not is_keep and (total_files + 1 > AVATAR_CACHE_MAX_FILES
                            or total_bytes + size > AVATAR_CACHE_MAX_BYTES):
            if _drop(f):
                continue
        total_files += 1
        total_bytes += size
    reg["entries"] = [e for e in reg.get("entries", [])
                      if _path_key(e.get("path", "")) not in removed_keys
                      and not (_is_under_path(Path(e.get("path", "")), avatars)
                               and not Path(e.get("path", "")).exists())]
    return len(removed_keys)


def _cache_quota_max_bytes() -> int:
    """总缓存配额：VLM_WATCH_CACHE_MAX_MB，默认 1024 MB，0=关闭。"""
    raw = os.environ.get("VLM_WATCH_CACHE_MAX_MB", "").strip()
    try:
        mb = float(raw) if raw else float(CACHE_QUOTA_DEFAULT_MB)
    except Exception:
        mb = float(CACHE_QUOTA_DEFAULT_MB)
    if mb <= 0:
        return 0
    return int(mb * 1024 * 1024)


def enforce_cache_quota(protect: set[str] | None = None) -> dict:
    """共享缓存 LRU 配额（按文件 mtime 淘汰最旧，保护当前写入文件与 Cookie）。"""
    max_bytes = _cache_quota_max_bytes()
    if max_bytes <= 0:
        return {"enabled": False, "max_bytes": 0, "used_bytes": 0, "removed_files": 0, "removed_bytes": 0}
    prot: set[str] = set()
    for x in (protect or set()):
        try:
            prot.add(_path_key(Path(x)))
        except Exception:
            pass
    try:
        prot.add(_path_key(_cookie_store_path()))
    except Exception:
        pass
    out = {"enabled": True, "max_bytes": max_bytes, "used_bytes": 0, "removed_files": 0, "removed_bytes": 0}
    try:
        with _artifact_lock(timeout=3.0) as acquired:
            if not acquired:
                out["skipped"] = "lock_timeout"
                return out
            roots: list[Path] = []
            seen_roots: set[str] = set()
            for r in _cache_managed_roots():
                if not r.is_dir():
                    continue
                rk = _path_key(r)
                if rk not in seen_roots:
                    seen_roots.add(rk)
                    roots.append(r)
            files: list[tuple[Path, float, int]] = []
            total = 0
            for r in roots:
                for dirpath, _dirs, fnames in os.walk(r):
                    for fn in fnames:
                        fp = Path(dirpath) / fn
                        try:
                            if fp.is_symlink():
                                continue
                            st = fp.stat()
                            if not os.path.isfile(fp):
                                continue
                            files.append((fp, st.st_mtime, int(st.st_size)))
                            total += int(st.st_size)
                        except OSError:
                            continue
            out["used_bytes"] = total
            if total <= max_bytes:
                return out
            files.sort(key=lambda x: x[1])
            removed_keys: set[str] = set()
            removed_bytes = 0
            for fp, _mt, size in files:
                if total <= max_bytes:
                    break
                fk = _path_key(fp)
                if fk in prot:
                    continue
                try:
                    fp.unlink()
                    total -= size
                    removed_bytes += size
                    removed_keys.add(fk)
                    out["removed_files"] += 1
                except OSError:
                    continue
            out["used_bytes"] = total
            out["removed_bytes"] = removed_bytes
            if removed_keys:
                reg = _load_artifact_registry()
                for r in roots:
                    for dirpath, _dirs, _fnames in os.walk(r, topdown=False):
                        d = Path(dirpath)
                        if d == r:
                            continue
                        try:
                            d.rmdir()
                        except OSError:
                            pass
                live_entries = []
                for e in reg.get("entries", []):
                    p = Path(e.get("path", ""))
                    if e.get("category") == "cache" and not p.exists():
                        continue
                    live_entries.append(e)
                reg["entries"] = live_entries
                _save_artifact_registry(reg)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def register_artifact(path, *, category: str = "output", kind: str | None = None,
                      command: str | None = None, managed: bool | None = None,
                      note: str = "", root=None) -> dict:
    """登记一个由插件写入的目录/文件（不存在也记录；列表/清理时按磁盘现状刷新）。"""
    try:
        p = Path(path).expanduser().resolve()
    except Exception:
        p = Path(path).expanduser()
    orig_p = p
    # MCP 默认输出目录（home/mcp-runs）属于可再生成的运行缓存，按 cache 归类清理
    try:
        if (category or "output") == "output" and _is_under_path(p, (_watch_home() / "mcp-runs").resolve()):
            category = "cache"
    except Exception:
        pass
    if (category or "output") == "cache":
        croot = _cache_root_for_path(p)
        if croot is not None:
            p = croot
            kind = "dir"
            note = note or "共享缓存目录"
    if kind not in ("dir", "file"):
        try:
            kind = "dir" if p.is_dir() else "file"
        except OSError:
            kind = "file"
    now = time.time()
    cmd = _ACTIVE_COMMAND if command is None else command
    eid = _artifact_id(p)
    entry = {"id": eid, "path": str(p), "created_at": round(now, 3)}
    try:
        with _artifact_lock() as acquired:
            if not acquired:
                raise TimeoutError("等待 artifacts.lock 超时")
            reg = _load_artifact_registry()
            _remember_cwd_root_in_reg(reg)
            exists_entry = next((e for e in reg["entries"]
                                 if e.get("id") == eid or _path_key(e.get("path", "")) == _path_key(p)), None)
            if exists_entry is not None:
                entry = exists_entry
            else:
                reg["entries"].append(entry)
            entry.update({
                "id": eid, "path": str(p), "kind": kind, "category": category or "output",
                "managed": bool(_is_managed_path(p) if managed is None else managed),
                "updated_at": round(now, 3), "last_used_at": round(now, 3),
                "last_command": cmd or entry.get("last_command") or "",
            })
            if root is not None:
                try:
                    entry["root"] = str(Path(root).expanduser().resolve())
                except Exception:
                    entry["root"] = str(Path(root).expanduser())
            if note:
                entry["note"] = note
            if (category or "output") == "cache" and orig_p != p:
                _prune_avatar_cache_locked(reg, orig_p)
            _save_artifact_registry(reg)
    except Exception as e:
        print(f"警告：落盘登记写入失败（{p}）：{type(e).__name__}: {e}；"
              f"该产物可能未被登记", file=sys.stderr)
        entry.update({
            "id": eid, "path": str(p), "kind": kind, "category": category or "output",
            "managed": bool(_is_managed_path(p) if managed is None else managed),
            "updated_at": round(now, 3), "last_used_at": round(now, 3),
            "last_command": cmd or entry.get("last_command") or "",
            "registered": False,
        })
    return entry


def _artifact_stats(path: Path) -> tuple[bool, int, int]:
    """返回 (存在?, 文件数, 总字节数)。目录递归统计。"""
    try:
        if path.is_file():
            return True, 1, int(path.stat().st_size)
        if path.is_dir():
            n = 0
            total = 0
            for r, _dirs, files in os.walk(path):
                for x in files:
                    if x == OWNED_MANIFEST_NAME:
                        continue
                    try:
                        total += os.path.getsize(os.path.join(r, x))
                        n += 1
                    except OSError:
                        pass
            return True, n, total
    except OSError:
        pass
    return False, 0, 0


def _fmt_bytes(n: int) -> str:
    v = float(max(0, int(n)))
    for unit in ("B", "KB", "MB", "GB"):
        if v < 1024 or unit == "GB":
            return f"{int(v)} {unit}" if unit == "B" else f"{v:.1f} {unit}"
        v /= 1024
    return f"{v:.1f} GB"


def _read_qr_state_safe() -> dict:
    try:
        d = json.loads(_qr_state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _active_qr_paths() -> set[str]:
    st = _read_qr_state_safe()
    if str(st.get("status") or "") not in ("pending", "scanned"):
        return set()
    out: set[str] = set()
    for k in ("qr_png", "qr_txt"):
        if st.get(k):
            out.add(_path_key(st[k]))
    return out


def _protected_artifacts() -> list[dict]:
    out: list[dict] = []
    ck = _cookie_store_path()
    if ck.exists():
        out.append({"path": str(ck), "label": "B站登录凭证", "protected": True,
                    "size_bytes": ck.stat().st_size, "key": "cookies.json",
                    "note": "cleanup 永不删除；需要注销请运行 cookie clear"})
    qp = _qr_state_path()
    if qp.is_file():
        st = _read_qr_state_safe()
        status = str(st.get("status") or "unknown")
        if status in ("pending", "scanned"):
            out.append({"path": str(qp), "label": "扫码登录状态", "protected": True,
                        "size_bytes": qp.stat().st_size, "key": "qr_login.json",
                        "status": status,
                        "note": "仅在扫码进行中保护；cancelled/expired/error 状态可由 cleanup 清掉"})
    active = _active_qr_paths()
    for k in sorted(active):
        try:
            p = Path(k)
            if p.exists():
                out.append({"path": str(p), "label": "当前进行中的扫码二维码文件", "protected": True,
                            "size_bytes": p.stat().st_size if p.is_file() else 0, "key": "qr_active"})
        except OSError:
            pass
    return out


def _artifact_display_path(p: Path) -> str:
    return str(p)


def _make_untracked(p: Path, category: str, exclusive: bool = False) -> dict:
    try:
        p = p.resolve()
    except Exception:
        pass
    kind = "dir" if p.is_dir() else "file"
    item = {"id": _artifact_id(p), "path": str(p), "kind": kind, "category": category,
            "managed": True, "untracked": True, "created_at": 0, "updated_at": 0,
            "last_used_at": 0, "last_command": "(未登记遗留)"}
    if exclusive:
        item["_exclusive_delete"] = True
    return item


def _scan_root_from_arg(raw) -> Path | None:
    try:
        p = Path(str(raw)).expanduser()
        if p.name.lower() != ".vlm-watch":
            p = p / ".vlm-watch"
        return p.resolve()
    except Exception:
        return None


def _scan_untracked_managed(extra_scan_dirs=None) -> list[dict]:
    """扫描插件命名空间里未被登记的遗留项（旧版本产物 / 崩溃残留）。
    覆盖当前及历史 cwd 的 ./.vlm-watch（+ --scan-dir）、home 的 avatars / qr 临时文件 /
    tmp 下超龄 Cookie 临时文件 / 过期 qr_login.lock、以及系统临时目录中超过 TEMP_STALE_SEC
    的 vlm_watch_*/vlm_cookie_*；不扫用户其它目录。"""
    reg = _load_artifact_registry()
    reg_paths: list[Path] = []
    for e in reg.get("entries", []):
        try:
            reg_paths.append(Path(e["path"]).expanduser().resolve())
        except Exception:
            pass
    now = time.time()
    out: list[dict] = []
    seen: set[str] = set()

    def add(p: Path, cat: str, exclusive: bool = False) -> None:
        k = _path_key(p)
        if k in seen:
            return
        seen.add(k)
        out.append(_make_untracked(p, cat, exclusive=exclusive))

    def exact_or_under_some(c: Path) -> bool:
        return any(_is_under_path(c, rp) for rp in reg_paths)

    def ancestor_of_some(c: Path) -> bool:
        ck = _path_key(c)
        for rp in reg_paths:
            rk = _path_key(rp)
            if rk != ck and rk.startswith(ck + os.sep):
                return True
        return False

    home = _watch_home().resolve()
    home_key = _path_key(home)

    def collect(c: Path, cat: str, top: bool = False, scan_root: Path | None = None) -> None:
        try:
            children = sorted(c.iterdir(), key=lambda x: x.name.lower())
        except OSError:
            return
        for ch in children:
            _low = ch.name.lower()
            if top and _low in ("cookies.json", "qr_login.json", "artifacts.json",
                                "qr_login.lock", "artifacts.lock"):
                continue
            if top and scan_root is not None and _path_key(scan_root) == home_key:
                if _low in ("avatars", "tmp", "cache", "mcp-runs", "covers", "comments",
                            "opus", "article") or _low.startswith("qr_login_"):
                    continue
                if _low.startswith("artifacts.json.") or _low.startswith("cookies.") or _low.startswith(".cookies."):
                    continue
            if exact_or_under_some(ch):
                continue
            if ch.is_dir() and ancestor_of_some(ch):
                collect(ch, cat, top=False, scan_root=scan_root)
                continue
            add(ch, cat, exclusive=cat == "output" and scan_root is not None)

    scan_roots: list[Path] = []
    root_seen: set[str] = set()

    def want_root(p: Path | None) -> None:
        if p is None:
            return
        k = _path_key(p)
        if k not in root_seen:
            root_seen.add(k)
            scan_roots.append(p)

    want_root(_scan_root_from_arg(Path.cwd() / ".vlm-watch"))
    for raw in reg.get("cwd_roots") or []:
        want_root(_scan_root_from_arg(raw))
    for raw in extra_scan_dirs or []:
        want_root(_scan_root_from_arg(raw))
    for root in scan_roots:
        if root.is_dir():
            collect(root, "output", top=True, scan_root=root)
    # 头像/共享缓存/旧顶层缓存/MCP 运行目录下未被登记的遗留项（按 cache 归类）
    for rel in ("avatars", "covers", "comments", "opus", "article", "mcp-runs"):
        base = home / rel
        if base.is_dir() and not exact_or_under_some(base):
            collect(base, "cache", top=False)
    cache_base = home / "cache"
    if cache_base.is_dir():
        for sub in ("videos", "bili", "media"):
            sp = cache_base / sub
            if sp.is_dir() and not exact_or_under_some(sp):
                collect(sp, "cache", top=False)
    # 首页扫码临时文件 / 失效扫码状态 / 超龄残留锁
    active = _active_qr_paths()
    if home.is_dir():
        for pat in ("qr_login_*.png", "qr_login_*.txt"):
            for p in home.glob(pat):
                if _path_key(p) not in active:
                    add(p, "temp")
        lp = home / "qr_login.lock"
        try:
            if lp.exists() and now - lp.stat().st_mtime >= QR_LOCK_STALE_SEC:
                add(lp, "temp", exclusive=True)
        except OSError:
            pass
    qp = _qr_state_path()
    if qp.is_file():
        st = _read_qr_state_safe()
        if str(st.get("status") or "") not in ("pending", "scanned"):
            add(qp, "temp")
    # home/tmp 下超龄 Cookie 临时文件（强杀残留；正常 finally 会删）
    htmp = home / "tmp"
    if htmp.is_dir():
        try:
            for p in htmp.glob("vlm_cookie_*"):
                try:
                    if now - p.stat().st_mtime >= TEMP_STALE_SEC:
                        add(p, "temp")
                except OSError:
                    pass
            for p in htmp.glob("ytdlp_*"):
                try:
                    if now - p.stat().st_mtime >= TEMP_STALE_SEC:
                        add(p, "temp", exclusive=True)
                except OSError:
                    pass
        except OSError:
            pass
    # 系统临时目录里超龄的插件临时目录/文件（仅插件专属命名）
    td = Path(tempfile.gettempdir())
    try:
        for p in td.glob("vlm_watch_*"):
            try:
                if now - p.stat().st_mtime >= TEMP_STALE_SEC:
                    add(p, "temp", exclusive=True)
            except OSError:
                pass
        for p in td.glob("vlm_cookie_*"):
            try:
                if now - p.stat().st_mtime >= TEMP_STALE_SEC:
                    add(p, "temp", exclusive=True)
            except OSError:
                pass
    except OSError:
        pass
    return out


def _safe_rel_path(raw) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        p = Path(raw)
        if p.is_absolute():
            return None
        parts = [x for x in p.parts if x not in ("", ".")]
        if not parts or any(x == ".." for x in parts):
            return None
        return Path(*parts).as_posix()
    except Exception:
        return None


def _owned_manifest_path(root: Path) -> Path:
    return root / OWNED_MANIFEST_NAME


def _load_owned_manifest(root: Path) -> set[str] | None:
    """读取归属清单；不存在返回空集，损坏返回 None（调用方须按“不可信”处理）。"""
    p = _owned_manifest_path(root)
    if not p.is_file():
        return set()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or not isinstance(d.get("files"), list):
            raise ValueError("missing files list")
        return {r for r in (_safe_rel_path(x) for x in d["files"]) if r}
    except Exception as e:
        print(f"警告：输出目录归属清单损坏（{p}）：{type(e).__name__}: {e}；为安全起见按不可信清单处理，不删除该目录文件",
              file=sys.stderr)
        return None


def _save_owned_manifest(root: Path, files: set[str]) -> None:
    p = _owned_manifest_path(root)
    clean = sorted({r for r in (_safe_rel_path(x) for x in files) if r})
    if not clean:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass
        return
    root.mkdir(parents=True, exist_ok=True)
    payload = {"schema": OWNED_SCHEMA, "files": clean,
               "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    tmp = root / f".{OWNED_MANIFEST_NAME}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp"
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    for attempt in range(6):
        try:
            os.replace(str(tmp), str(p))
            return
        except OSError:
            if attempt == 5:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            time.sleep(0.04)


def _output_snapshot(root: Path | None) -> dict[str, tuple[int, int]]:
    """记录输出目录当前文件签名，用于识别本次命令实际写入/改写的文件。"""
    snap: dict[str, tuple[int, int]] = {}
    if root is None:
        return snap
    try:
        if not root.is_dir():
            return snap
        for r, _dirs, files in os.walk(root):
            rp = Path(r)
            try:
                rel_dir = rp.relative_to(root)
            except ValueError:
                continue
            parts = () if str(rel_dir) == "." else rel_dir.parts
            for f in files:
                if not parts and f == OWNED_MANIFEST_NAME:
                    continue
                fp = rp / f
                try:
                    st = fp.stat()
                except OSError:
                    continue
                key = (Path(*parts) / f).as_posix() if parts else f
                snap[key] = (int(st.st_size), int(st.st_mtime_ns))
    except OSError:
        pass
    return snap


def _record_written_files(root: Path | None, before: dict[str, tuple[int, int]]) -> set[str]:
    """把本次命令在自定义输出目录里新建/改写的文件合并进 .vlm-watch-owned.json。"""
    if root is None or _is_managed_path(root) or not root.is_dir():
        return set()
    prior = _load_owned_manifest(root)
    if prior is None:
        print(f"警告：输出归属清单损坏，未更新（{_owned_manifest_path(root)}）", file=sys.stderr)
        return set()
    owned = {rel for rel in prior if (root / rel).is_file()}
    after = _output_snapshot(root)
    added: set[str] = set()
    for rel, sig in after.items():
        if rel not in before:
            # 本次命令新建的文件：归插件所有
            owned.add(rel)
            added.add(rel)
        elif before[rel] != sig and rel in owned:
            # 已被改写的文件只有此前已属于插件时才继续归插件，避免把用户既有文件（如 manifest.json）纳入清理
            added.add(rel)
    _save_owned_manifest(root, owned)
    return added


def _custom_owned_targets(root: Path) -> list[Path]:
    """仅返回归属清单中确实存在且仍位于 root 内的文件；不按文件名猜归属。"""
    targets: list[Path] = []
    owned = _load_owned_manifest(root)
    if not owned:
        return targets
    for rel in sorted(owned):
        fp = root / Path(rel)
        try:
            if not (fp.is_file() or fp.is_symlink()):
                continue
            if not _is_under_path(fp, root):
                continue
            targets.append(fp)
        except OSError:
            continue
    return targets


def _removal_stats(entry: dict) -> tuple[bool, int, int]:
    """返回 (存在?, 将删除的文件数, 将释放的字节数)。"""
    p = Path(entry["path"])
    try:
        exists = p.exists() or p.is_symlink()
    except OSError:
        exists = False
    if not exists:
        return False, 0, 0
    if p.is_file() or p.is_symlink():
        try:
            return True, 1, int(p.stat().st_size)
        except OSError:
            return True, 1, 0
    if entry.get("_exclusive_delete") or _is_managed_path(p):
        return _artifact_stats(p)
    if p.is_dir():
        targets = _custom_owned_targets(p)
        total = 0
        for f in targets:
            try:
                total += f.stat().st_size
            except OSError:
                pass
        return True, len(targets), total
    return _artifact_stats(p)


def _ownership_manifest_missing(entry: dict) -> bool:
    if entry.get("_exclusive_delete") or entry.get("kind") == "file":
        return False
    p = Path(entry["path"])
    try:
        if not (p.is_dir() and not p.is_symlink() and not _is_managed_path(p)):
            return False
        if not _owned_manifest_path(p).is_file():
            return True
        return _load_owned_manifest(p) is None
    except OSError:
        return False


def _prune_empty_dirs(start: Path, stop: Path | None) -> None:
    """只从 start 向上删除空目录，绝不越过 stop（输出根/插件根本身不删）。"""
    if stop is None:
        return
    cur = start
    stop_r = stop
    try:
        cur = cur.resolve()
    except Exception:
        pass
    try:
        stop_r = stop_r.resolve()
    except Exception:
        pass
    if not _is_under_path(cur, stop_r):
        return
    while cur != cur.parent:
        if _path_key(cur) == _path_key(stop_r):
            break
        if not _is_under_path(cur, stop_r):
            break
        try:
            if cur.is_dir() and not cur.is_symlink() and not any(cur.iterdir()):
                cur.rmdir()
                cur = cur.parent
            else:
                break
        except OSError:
            break


def _count_files(path: Path) -> int:
    n = 0
    try:
        if path.is_file() or path.is_symlink():
            return 1
        for _r, _dirs, files in os.walk(path):
            n += len(files)
    except OSError:
        pass
    return n


def _delete_entry(entry: dict) -> dict:
    """按安全策略删除一个条目。返回 {ok, files, bytes, err, remain, failed_files, ownership_missing}。"""
    p = Path(entry["path"])
    try:
        exists = p.exists() or p.is_symlink()
    except OSError:
        exists = False
    if not exists:
        return {"ok": True, "files": 0, "bytes": 0, "err": None, "remain": 0,
                "failed_files": [], "ownership_missing": False}

    def _result(ok, files, nbytes, err, remain, failed=None, ownership_missing=False):
        return {"ok": ok, "files": files, "bytes": nbytes, "err": err, "remain": remain,
                "failed_files": failed or [], "ownership_missing": ownership_missing}

    try:
        is_dir = p.is_dir() and not p.is_symlink()
        if entry.get("kind") == "file" or not is_dir:
            try:
                nbytes = int(p.stat().st_size)
            except OSError:
                nbytes = 0
            p.unlink()
            stop = None
            if entry.get("root"):
                stop = Path(entry["root"])
            elif not entry.get("_exclusive_delete"):
                stop = _managed_root_for(p)
            if stop is not None:
                try:
                    _prune_empty_dirs(p.parent, stop)
                except Exception:
                    pass
            return _result(True, 1, nbytes, None, 0)
        if entry.get("_exclusive_delete"):
            exists, nfiles, nbytes = _artifact_stats(p)
            if is_dir:
                shutil.rmtree(p)
            else:
                p.unlink()
            return _result(True, nfiles, nbytes, None, 0)
        # 受管目录按当前环境重新判定（不信任旧登记表里的 managed=True）
        if _is_managed_path(p):
            exists, nfiles, nbytes = _artifact_stats(p)
            root = _managed_root_for(p)
            shutil.rmtree(p)
            if root is not None and _path_key(p) != _path_key(root):
                try:
                    _prune_empty_dirs(p.parent, root)
                except Exception:
                    pass
            return _result(True, nfiles, nbytes, None, 0)
        # 自定义 --out（或旧版误标 managed 的目录）：仅按归属清单删除
        root = p
        has_manifest = _owned_manifest_path(root).is_file()
        if not has_manifest:
            return _result(True, 0, 0, None, _count_files(root), ownership_missing=True)
        owned = _load_owned_manifest(root)
        if owned is None:
            return _result(False, 0, 0, "输出目录归属清单损坏，未删除任何文件", _count_files(root), [],
                           ownership_missing=True)
        targets = _custom_owned_targets(root)
        deleted = 0
        deleted_bytes = 0
        failures: list[dict] = []
        failed_rels: set[str] = set()
        rel_by_key = {_path_key(root / Path(rel)): rel for rel in owned}
        for fp in targets:
            rel = rel_by_key.get(_path_key(fp), fp.relative_to(root).as_posix())
            try:
                sz = int(fp.stat().st_size)
            except OSError:
                sz = 0
            try:
                fp.unlink()
                deleted += 1
                deleted_bytes += sz
            except OSError as e:
                failed_rels.add(rel)
                failures.append({"path": str(fp), "relative": rel,
                                 "error": f"{type(e).__name__}: {e}"})
        remaining_owned = {rel for rel in owned if (root / Path(rel)).exists()}
        if failures:
            try:
                _save_owned_manifest(root, remaining_owned)
            except Exception as e:
                failures.append({"path": str(_owned_manifest_path(root)), "relative": OWNED_MANIFEST_NAME,
                                 "error": f"更新归属清单失败 {type(e).__name__}: {e}"})
            detail = "; ".join(f"{f['relative']}（{f['error']}）" for f in failures)
            return _result(False, deleted, deleted_bytes,
                           f"{len(failures)} 个插件文件删除失败: {detail}",
                           _count_files(root), failures)
        try:
            _owned_manifest_path(root).unlink(missing_ok=True)
        except OSError as e:
            return _result(False, deleted, deleted_bytes,
                           f"归属清单删除失败: {type(e).__name__}: {e}", _count_files(root),
                           [{"path": str(_owned_manifest_path(root)),
                             "relative": OWNED_MANIFEST_NAME, "error": str(e)}])
        # 仅修剪输出根以下的空子目录，不删输出根本身
        try:
            for r, _dirs, _files in os.walk(root, topdown=False):
                rp = Path(r)
                if _path_key(rp) == _path_key(root):
                    continue
                try:
                    if rp.is_dir() and not rp.is_symlink() and not any(rp.iterdir()):
                        rp.rmdir()
                except OSError:
                    pass
        except OSError:
            pass
        return _result(True, deleted, deleted_bytes, None, _count_files(root))
    except Exception as e:
        return _result(False, 0, 0, f"{type(e).__name__}: {e}", _count_files(p) if p.exists() else 0)


def _split_multi_values(values) -> list[str]:
    out: list[str] = []
    if not values:
        return out
    if isinstance(values, str):
        values = [values]
    for raw in values:
        if raw is None:
            continue
        for part in str(raw).split(","):
            s = part.strip()
            if s:
                out.append(s)
    return out


def _entry_recency(entry: dict) -> float:
    for k in ("last_used_at", "updated_at", "created_at"):
        v = entry.get(k)
        if isinstance(v, (int, float)) and v > 0:
            return float(v)
    try:
        return float(Path(entry.get("path", "")).stat().st_mtime)
    except Exception:
        return 0.0


def _parse_duration_sec(raw) -> float:
    s = str(raw).strip().lower()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([smhdw]?)", s)
    if not m:
        raise ValueError(f"无法识别的时间长度: {raw!r}（示例: 30m / 12h / 7d）")
    val = float(m.group(1))
    mult = {"": 1.0, "s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0, "w": 604800.0}[m.group(2)]
    total = val * mult
    if not math.isfinite(total) or total < 0:
        raise ValueError(f"时间长度必须为非负有限值: {raw!r}")
    return total


def _duration_arg(raw: str) -> float:
    try:
        return _parse_duration_sec(raw)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))


def _nonneg_int_arg(raw: str) -> int:
    try:
        v = int(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"需要非负整数，收到: {raw!r}")
    if v < 0:
        raise argparse.ArgumentTypeError(f"需要非负整数，收到: {raw!r}")
    return v


def _path_matches(entry_path: str, target: Path) -> bool:
    try:
        p = Path(entry_path).expanduser()
        return _is_under_path(p, target)
    except Exception:
        return False


def _command_matches(cmd, wanted: list[str]) -> bool:
    c = str(cmd or "").strip().lower()
    if not c:
        return False
    return any(c == w or c.startswith(w + " ") for w in wanted)


def _fmt_registry_time(v) -> str:
    try:
        ts = float(v)
        if ts > 0:
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
    except Exception:
        pass
    return "-"


def _selected_cleanup_entries(args) -> list[dict]:
    want_out = not getattr(args, "caches_only", False)
    want_cache = not getattr(args, "outputs_only", False)
    reg = _load_artifact_registry()
    raw: list[dict] = []
    for e in reg["entries"]:
        cat = str(e.get("category") or "output")
        if cat == "auth":
            continue
        if cat == "output" and not want_out:
            continue
        if cat in ("cache", "temp") and not want_cache:
            continue
        e = dict(e)
        e["tracked"] = True
        raw.append(e)
    for u in _scan_untracked_managed(getattr(args, "scan_dirs", None)):
        cat = str(u.get("category") or "output")
        if cat == "output" and not want_out:
            continue
        if cat in ("cache", "temp") and not want_cache:
            continue
        raw.append(u)
    # 筛选：id / 路径（精确或目录前缀） / 命令 / 最近使用时间早于 / 只保留最新 N 项
    wanted_ids = set(_split_multi_values(getattr(args, "ids", None)))
    if wanted_ids:
        raw = [e for e in raw if str(e.get("id")) in wanted_ids]
    wanted_paths: list[Path] = []
    for rawp in _split_multi_values(getattr(args, "paths", None)):
        try:
            wanted_paths.append(Path(rawp).expanduser().resolve())
        except Exception:
            pass
    if wanted_paths:
        raw = [e for e in raw if any(_path_matches(str(e.get("path", "")), t) for t in wanted_paths)]
    wanted_cmds = [c.lower() for c in _split_multi_values(getattr(args, "commands", None))]
    if wanted_cmds:
        raw = [e for e in raw if _command_matches(e.get("last_command"), wanted_cmds)]
    older_than = getattr(args, "older_than", None)
    if older_than is not None:
        cutoff = time.time() - float(older_than)
        raw = [e for e in raw if _entry_recency(e) <= cutoff]
    # 同一路径或已被目录条目覆盖的子路径只处理一次：先处理浅层目录条目（先归组再做 --keep，避免父子重复占名额）
    raw.sort(key=lambda e: len(str(e.get("path", ""))))
    grouped: list[dict] = []
    dir_paths: list[dict] = []
    for e in raw:
        p = Path(e["path"])
        parent = next((d for d in dir_paths
                       if _path_key(p) != _path_key(d["path"]) and _is_under_path(p, Path(d["path"]))), None)
        if parent is not None:
            # 子路径将被父目录条目一并清理；记住登记 id 以便清理后同步移除记录（dry-run 不改）
            if e.get("tracked"):
                parent.setdefault("_covered_ids", []).append(str(e.get("id")))
            continue
        grouped.append(e)
        if e.get("kind") == "dir":
            dir_paths.append(e)
    keep_n = getattr(args, "keep", None)
    if keep_n is not None:
        grouped.sort(key=_entry_recency, reverse=True)
        # --keep N：保留最近使用的 N 项，清理其余较旧项
        grouped = grouped[max(0, min(len(grouped), int(keep_n))):]
    return grouped


def _load_files_registry() -> tuple[dict, list[dict], str | None]:
    """cmd_files 专用：加锁读登记表并自动修剪磁盘上已不存在的条目。"""
    try:
        with _artifact_lock() as acquired:
            if not acquired:
                raise TimeoutError("等待 artifacts.lock 超时")
            reg = _load_artifact_registry()
            changed = False
            roots_before = list(reg.get("cwd_roots") or [])
            _remember_cwd_root_in_reg(reg)
            if roots_before != reg.get("cwd_roots"):
                changed = True
            kept: list[dict] = []
            pruned: list[dict] = []
            for e in reg.get("entries", []):
                p = Path(e["path"])
                try:
                    alive = p.exists() or p.is_symlink()
                except OSError:
                    alive = False
                if alive:
                    kept.append(e)
                else:
                    pruned.append({"id": e.get("id"), "path": e.get("path"),
                                   "category": e.get("category")})
                    changed = True
            reg["entries"] = kept
            if changed:
                _save_artifact_registry(reg)
            return reg, pruned, None
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        print(f"警告：落盘登记表更新失败（{err}）；本次仅以只读快照列出", file=sys.stderr)
        return _load_artifact_registry(), [], err


def cmd_files(args) -> int:
    reg, pruned_missing, reg_warn = _load_files_registry()
    entries: list[dict] = []
    seen: set[str] = set()
    for e in reg["entries"]:
        p = Path(e["path"])
        exists, nfiles, nbytes = _removal_stats(e)
        item = dict(e)
        item.update({"exists": exists, "files": nfiles, "bytes": nbytes, "tracked": True,
                     "managed": bool(_is_managed_path(p)) or bool(e.get("_exclusive_delete"))})
        entries.append(item)
        seen.add(_path_key(p))
    for u in _scan_untracked_managed(getattr(args, "scan_dirs", None)):
        if _path_key(u["path"]) in seen:
            continue
        p = Path(u["path"])
        exists, nfiles, nbytes = _artifact_stats(p)
        item = dict(u)
        item.update({"exists": exists, "files": nfiles, "bytes": nbytes, "tracked": False})
        entries.append(item)
    protected = _protected_artifacts()
    # 汇总按父子去重：已被现存目录条目覆盖的子条目只展示，不重复计入 total
    existing_dirs = sorted(
        [e for e in entries if e.get("exists") and e.get("kind") == "dir"],
        key=lambda e: len(str(e.get("path", ""))))
    total_files = 0
    total_bytes = 0
    for e in entries:
        if not e.get("exists"):
            continue
        ep = Path(e["path"])
        parent = next((d for d in existing_dirs
                       if _path_key(ep) != _path_key(Path(d["path"]))
                       and _is_under_path(ep, Path(d["path"]))), None)
        if parent is not None:
            e["covered_by"] = parent.get("id")
            continue
        total_files += e["files"]
        total_bytes += e["bytes"]
    doc = {
        "schema": ARTIFACT_SCHEMA, "plugin": "AI看B站", "version": PLUGIN_VERSION,
        "command": "files", "ok": True,
        "home": str(_watch_home().resolve()), "registry": str(_artifact_registry_path().resolve()),
        "total_entries": len(entries), "total_files": total_files, "total_bytes": total_bytes,
        "entries": entries, "protected": protected,
        "pruned_missing": pruned_missing,
    }
    if reg_warn:
        doc["registry_warning"] = reg_warn
    ledger_dir, ledger_shared = _ledger_scope_from_args(args)
    ledger_reset = bool(getattr(args, "reset_budget", False))
    if getattr(args, "json", False):
        rc, text, _obj, _tok, _rem, err = _ledger_json_output(
            doc, compact=bool(getattr(args, "compact", False)), fields=getattr(args, "fields", None),
            ledger_dir=ledger_dir, budget_arg=getattr(args, "token_budget", None),
            shared_budget=ledger_shared, reset_budget=ledger_reset, cmd="files",
            extra={"entries": len(entries), "files": total_files, "bytes": total_bytes})
        if err:
            print(err)
            return 2
        print(text)
        return rc
    lines_out: list[str] = [f"落盘登记：{doc['registry']}"]
    if pruned_missing:
        lines_out.append(f"已自动移除 {len(pruned_missing)} 条磁盘上已不存在的登记项。")
    if not entries:
        lines_out.append("没有登记的产物或遗留目录。")
    else:
        lines_out.append(f"共 {len(entries)} 项（存在 {sum(1 for e in entries if e.get('exists'))} 项，"
                         f"{total_files} 个文件，{_fmt_bytes(total_bytes)}）：")
        for e in entries:
            flag = "" if e.get("exists") else " [已不存在]"
            tag = "" if e.get("tracked") else " [未登记遗留]"
            if e.get("covered_by"):
                tag += " [已计入父目录]"
            cmd = e.get("last_command") or "-"
            lines_out.append(f"  - [{e.get('category', 'output')}] {e['id']} {cmd} | {e.get('kind', 'dir')} | "
                             f"{e.get('files', 0)} 文件 {_fmt_bytes(e.get('bytes', 0))}{flag}{tag}")
            lines_out.append(f"      {e['path']}")
            lines_out.append(f"      创建 {_fmt_registry_time(e.get('created_at'))} | "
                             f"最近使用 {_fmt_registry_time(e.get('last_used_at'))}")
    if protected:
        lines_out.append("受保护登录文件（cleanup 不会删除 cookies.json；活跃扫码文件也保留）：")
        for p in protected:
            extra = f" 状态 {p.get('status')}" if p.get("status") else ""
            lines_out.append(f"  - {p['path']}（{_fmt_bytes(p.get('size_bytes', 0))}，{p.get('label')}{extra}）")
    lines_out.append("提示：`cleanup --dry-run` 预演清理，`cleanup` 实际清理；支持 --id/--path/--command/--older-than/--keep 筛选。")
    rc, final_text, _tok, _rem, err = _ledger_text_output(
        "\n".join(lines_out), ledger_dir=ledger_dir, budget_arg=getattr(args, "token_budget", None),
        shared_budget=ledger_shared, reset_budget=ledger_reset, cmd="files",
        extra={"entries": len(entries), "files": total_files, "bytes": total_bytes})
    if err:
        print(err)
        return 2
    print(final_text)
    return rc


def cmd_cleanup(args) -> int:
    dry = bool(getattr(args, "dry_run", False))
    entries = _selected_cleanup_entries(args)
    ledger_dir, ledger_shared = _ledger_scope_from_args(args)
    ledger_reset = bool(getattr(args, "reset_budget", False))
    filters = {
        "ids": _split_multi_values(getattr(args, "ids", None)),
        "paths": _split_multi_values(getattr(args, "paths", None)),
        "commands": _split_multi_values(getattr(args, "commands", None)),
        "older_than_sec": getattr(args, "older_than", None),
        "keep": getattr(args, "keep", None),
    }

    def _build_doc(removed_v, missing_v, errors_v, files_n, bytes_n, partial_n, protected_v):
        return {
            "schema": ARTIFACT_SCHEMA, "plugin": "AI看B站", "version": PLUGIN_VERSION,
            "command": "cleanup", "ok": not errors_v, "dry_run": dry,
            "removed_or_would_remove": removed_v, "missing": missing_v, "errors": errors_v,
            "removed_entries": len(removed_v), "removed_files": files_n, "freed_bytes": bytes_n,
            "partial_entries": partial_n, "protected": protected_v,
            "filters": filters,
        }

    def _build_text(removed_v, missing_v, errors_v, files_n, bytes_n, protected_v):
        verb = "将清理" if dry else "已清理"
        lines_out: list[str] = [f"{verb} {len(removed_v)} 项 / {files_n} 个文件 / {_fmt_bytes(bytes_n)}"
                                f"（跳过不存在 {len(missing_v)} 项，失败 {len(errors_v)} 项）"
                                + (" [预演，未实际删除]" if dry else "")]
        for r in removed_v:
            extra = ""
            if r.get("untracked"):
                extra += " [未登记遗留]"
            if r.get("ownership_missing"):
                extra += " [无可信归属清单，未删除任何文件]"
            if r.get("left_unrelated"):
                extra += f" [保留无关文件 {r['left_unrelated']} 个]"
            lines_out.append(f"  - [{r['category']}] {r['path']}（{r['files']} 文件，{_fmt_bytes(r['bytes'])}）{extra}")
        for e in errors_v:
            lines_out.append(f"  ! 失败 [{e.get('category')}] {e['path']}: {e['error']}")
        if protected_v:
            kept = ", ".join(f"{Path(p['path']).name}（{_fmt_bytes(p.get('size_bytes', 0))}）" for p in protected_v)
            lines_out.append(f"已保留受保护文件: {kept}")
        return "\n".join(lines_out)

    # --- 置预算校验：先按“计划输出”试算；不足则直接 ERROR，绝不先删文件 ---
    planned_removed: list[dict] = []
    planned_missing: list[dict] = []
    planned_files = 0
    planned_bytes = 0
    protected_plan = _protected_artifacts()
    for e in entries:
        exists, nfiles, nbytes = _removal_stats(e)
        if not exists:
            planned_missing.append({"path": e["path"], "category": e.get("category"),
                                    "tracked": bool(e.get("tracked"))})
            continue
        own_missing = _ownership_manifest_missing(e)
        item = {"path": e["path"], "kind": e.get("kind", "dir"), "category": e.get("category"),
                "files": 0 if own_missing else nfiles, "bytes": 0 if own_missing else nbytes,
                "tracked": bool(e.get("tracked")), "untracked": not bool(e.get("tracked")),
                "managed": bool(_is_managed_path(Path(e["path"]))) or bool(e.get("_exclusive_delete")),
                "ownership_missing": own_missing}
        if not dry:
            # 与成功删除后的实际字段保持一致，保证预检估算准确
            item["partial"] = False
            item["left_unrelated"] = 0
        planned_removed.append(item)
        if not own_missing:
            planned_files += nfiles
            planned_bytes += nbytes
    if getattr(args, "json", False):
        pre_doc = _build_doc(planned_removed, planned_missing, [], planned_files, planned_bytes, 0, protected_plan)
        _prc, _ptext, _pobj, _ptok, _prem, pre_err = _ledger_json_output(
            pre_doc, compact=bool(getattr(args, "compact", False)), fields=getattr(args, "fields", None),
            ledger_dir=ledger_dir, budget_arg=getattr(args, "token_budget", None),
            shared_budget=ledger_shared, reset_budget=ledger_reset, commit=False, cmd="cleanup",
            extra={"removed_entries": len(planned_removed), "removed_files": planned_files,
                   "freed_bytes": planned_bytes})
    else:
        pre_text = _build_text(planned_removed, planned_missing, [], planned_files, planned_bytes, protected_plan)
        _prc, _ptext, _ptok, _prem, pre_err = _ledger_text_output(
            pre_text, ledger_dir=ledger_dir, budget_arg=getattr(args, "token_budget", None),
            shared_budget=ledger_shared, reset_budget=ledger_reset, commit=False, cmd="cleanup",
            extra={"removed_entries": len(planned_removed), "removed_files": planned_files,
                   "freed_bytes": planned_bytes})
    if pre_err:
        print(pre_err)
        return 2

    removed: list[dict] = []
    missing: list[dict] = []
    errors: list[dict] = []
    freed_bytes = 0
    freed_files = 0
    partial_count = 0
    drop_ids: set[str] = set()
    for e in entries:
        covered_ids = [str(x) for x in (e.get("_covered_ids") or [])]
        exists, nfiles, nbytes = _removal_stats(e)
        if not exists:
            missing.append({"path": e["path"], "category": e.get("category"), "tracked": bool(e.get("tracked"))})
            if e.get("tracked"):
                drop_ids.add(str(e.get("id")))
                drop_ids.update(covered_ids)
            continue
        if dry:
            own_missing = _ownership_manifest_missing(e)
            removed.append({"path": e["path"], "kind": e.get("kind", "dir"), "category": e.get("category"),
                            "files": 0 if own_missing else nfiles,
                            "bytes": 0 if own_missing else nbytes,
                            "tracked": bool(e.get("tracked")),
                            "untracked": not bool(e.get("tracked")),
                            "managed": bool(_is_managed_path(Path(e["path"]))) or bool(e.get("_exclusive_delete")),
                            "ownership_missing": own_missing})
            if not own_missing:
                freed_files += nfiles
                freed_bytes += nbytes
            continue
        res = _delete_entry(e)
        if res.get("err"):
            errors.append({"path": e["path"], "error": res["err"], "category": e.get("category"),
                           "failed_files": res.get("failed_files") or []})
            continue
        remain = int(res.get("remain") or 0)
        own_missing = bool(res.get("ownership_missing"))
        removed.append({"path": e["path"], "kind": e.get("kind", "dir"), "category": e.get("category"),
                        "files": int(res.get("files") or 0), "bytes": int(res.get("bytes") or 0),
                        "tracked": bool(e.get("tracked")),
                        "untracked": not bool(e.get("tracked")),
                        "managed": bool(_is_managed_path(Path(e["path"]))) or bool(e.get("_exclusive_delete")),
                        "partial": bool(remain > 0 and not own_missing),
                        "left_unrelated": remain if remain > 0 else 0,
                        "ownership_missing": own_missing})
        freed_files += int(res.get("files") or 0)
        freed_bytes += int(res.get("bytes") or 0)
        if remain > 0 and not own_missing:
            partial_count += 1
        if e.get("tracked") and not own_missing:
            drop_ids.add(str(e.get("id")))
            drop_ids.update(covered_ids)
    if not dry:
        if drop_ids:
            try:
                with _artifact_lock() as acquired:
                    if not acquired:
                        raise TimeoutError("等待 artifacts.lock 超时")
                    reg = _load_artifact_registry()
                    reg["entries"] = [e for e in reg["entries"] if str(e.get("id")) not in drop_ids]
                    _remember_cwd_root_in_reg(reg)
                    _save_artifact_registry(reg)
            except Exception as e:
                errors.append({"path": str(_artifact_registry_path()),
                               "error": f"登记表更新失败: {type(e).__name__}: {e}",
                               "category": "registry"})
        # 若当前目录的 ./.vlm-watch 已空且不是 ~/.vlm-watch，顺手移除空壳目录
        try:
            cwd_root = (Path.cwd() / ".vlm-watch").resolve()
            hp = _watch_home().resolve()
            if cwd_root.is_dir() and _path_key(cwd_root) != _path_key(hp) and not any(cwd_root.iterdir()):
                cwd_root.rmdir()
        except OSError:
            pass
    protected = _protected_artifacts()
    doc = _build_doc(removed, missing, errors, freed_files, freed_bytes, partial_count, protected)
    base_rc = 0 if not errors else 1
    if getattr(args, "json", False):
        rc, text, _obj, _tok, _rem, err = _ledger_json_output(
            doc, compact=bool(getattr(args, "compact", False)), fields=getattr(args, "fields", None),
            ledger_dir=ledger_dir, budget_arg=getattr(args, "token_budget", None),
            shared_budget=ledger_shared, reset_budget=ledger_reset, cmd="cleanup",
            extra={"removed_entries": len(removed), "removed_files": freed_files, "freed_bytes": freed_bytes})
        if err:
            print(err)
            return 2
        print(text)
        return rc if not errors else base_rc
    lines_text = _build_text(removed, missing, errors, freed_files, freed_bytes, protected)
    rc, final_text, _tok, _rem, err = _ledger_text_output(
        lines_text, ledger_dir=ledger_dir, budget_arg=getattr(args, "token_budget", None),
        shared_budget=ledger_shared, reset_budget=ledger_reset, cmd="cleanup",
        extra={"removed_entries": len(removed), "removed_files": freed_files, "freed_bytes": freed_bytes})
    if err:
        print(err)
        return 2
    print(final_text)
    return base_rc


def _load_cookie_store() -> dict:
    try:
        d = json.loads(_cookie_store_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_cookie_store(store: dict) -> None:
    """Cookie 写盘改临时文件 + os.replace 原子替换，避免崩溃留下半截 JSON。"""
    p = _cookie_store_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, p)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def load_bili_cookie() -> str:
    env = os.environ.get("VLM_WATCH_BILI_COOKIE")
    if env:
        return env.strip()
    b = _load_cookie_store().get("bilibili") or {}
    return str(b.get("cookie") or "")


def save_bili_cookie(cookie: str, source: str = "") -> None:
    store = _load_cookie_store()
    store["bilibili"] = {"cookie": cookie, "source": source, "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _save_cookie_store(store)


def clear_bili_cookie() -> None:
    store = _load_cookie_store()
    store.pop("bilibili", None)
    _save_cookie_store(store)


def cookie_summary(cookie: str) -> str:
    """脱敏摘要：只返回数量与是否含登录字段，绝不返回任何 Cookie 名称/值（防止泄露给 AI）。"""
    pairs = _pairs_from_cookie(cookie)
    has_login = any(k == "SESSDATA" for k, _ in pairs)
    return f"{len(pairs)} 项，{'含登录字段' if has_login else '缺少 SESSDATA 登录字段'}"


def mask_cookie(cookie: str) -> str:
    """兼容旧调用；不再输出任何 Cookie 字符。"""
    return cookie_summary(cookie)


# ---- B站扫码登录（独立后台守护进程持续轮询，二维码 PNG 供 AI 贴到聊天栏） -------- #

_QR_GENERATE_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
_QR_POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"


def _qr_state_path() -> Path:
    return _cookie_store_path().parent / "qr_login.json"


@contextlib.contextmanager
def _qr_lock(timeout: float = 15.0):
    """跨进程文件锁（mkdir 原子性）：串行化 qr-start/qr-cancel/守护进程对状态文件的读改写。
    超过 QR_LOCK_STALE_SEC 的崩溃残留锁会在下次获取时自动回收；锁不可用时退化为无锁。"""
    lp = _cookie_store_path().parent / "qr_login.lock"
    with _dir_lock_path(lp, timeout=timeout, stale_sec=QR_LOCK_STALE_SEC) as _acquired:
        yield


def _atomic_write_private_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    for attempt in range(6):
        try:
            os.replace(tmp, path)
            return
        except OSError:
            if attempt == 5:
                raise
            time.sleep(0.04)


def _read_qr_state() -> dict:
    p = _qr_state_path()
    for attempt in range(5):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except FileNotFoundError:
            return {}
        except Exception:
            if attempt == 4:
                return {}
            time.sleep(0.04)
    return {}


def _write_qr_state(state: dict) -> None:
    with _qr_lock():
        _atomic_write_private_json(_qr_state_path(), state)


def _qr_update_if_current(path: Path, qr_id: str, key: str,
                          update_fn) -> dict | None:
    """在锁内重读状态并确认仍是当前二维码后，才写入更新；避免已取消/被取代的守护进程写回旧状态。"""
    with _qr_lock():
        try:
            cur = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(cur, dict):
            return None
        if cur.get("qr_id") != qr_id or cur.get("qrcode_key") != key:
            return None
        if cur.get("status") in ("cancelled", "expired", "confirmed", "error"):
            return None
        try:
            update_fn(cur)
        except Exception:
            return None
        _atomic_write_private_json(path, cur)
        return cur


def _qr_cleanup_files(extra_dirs=()) -> list[str]:
    """清理所有 qr_login_*.png / qr_login_*.txt 旧成品（默认目录 + 指定目录）。"""
    dirs = {_cookie_store_path().parent}
    for d in extra_dirs:
        if not d:
            continue
        try:
            dirs.add(Path(str(d)).expanduser())
        except Exception:
            pass
    removed: list[str] = []
    for d in dirs:
        if not d.exists():
            continue
        for pat in ("qr_login_*.png", "qr_login_*.txt"):
            for p in d.glob(pat):
                try:
                    p.unlink()
                    removed.append(str(p))
                except OSError:
                    pass
    return removed


def _bili_qr_generate() -> dict:
    """请求 B站扫码登录二维码；返回 {url, qrcode_key}。禁止把 qrcode_key 输出给 AI。"""
    raw, _headers, _final = _http_request(_QR_GENERATE_URL, {"Referer": "https://www.bilibili.com/"}, timeout=20)
    j = json.loads(raw.decode("utf-8", "replace"))
    if j.get("code") != 0:
        raise RuntimeError(f"B站 generate 返回 code={j.get('code')} message={j.get('message') or j.get('msg')}")
    d = j.get("data") or {}
    if not d.get("url") or not d.get("qrcode_key"):
        raise RuntimeError("B站 generate 响应缺少 url/qrcode_key")
    return d


def _bili_qr_poll(qrcode_key: str):
    """轮询扫码状态；返回 (json_dict, set_cookie_headers)。"""
    url = _QR_POLL_URL + "?" + urllib.parse.urlencode({"qrcode_key": qrcode_key})
    hdrs = {
        "User-Agent": BILI_UA,
        "Referer": "https://www.bilibili.com/",
        "Origin": "https://www.bilibili.com",
        "Accept": "*/*",
    }
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
            sc = r.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} poll") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络错误 {e.reason}") from e
    j = json.loads(raw.decode("utf-8", "replace"))
    return j, sc


def _cookie_from_set_cookies(set_cookies) -> str:
    pairs: list[tuple[str, str]] = []
    for line in set_cookies or []:
        first = str(line).split(";", 1)[0]
        if "=" in first:
            k, v = first.split("=", 1)
            pairs.append((k.strip(), v.strip()))
    merged = _merge_cookie_pairs(pairs)
    return "; ".join(f"{k}={v}" for k, v in merged)


def _render_qr_png(text: str, out_path: Path, scale: int = 8, border: int = 4) -> Path:
    modules = encode_qr_matrix(text.encode("utf-8"))
    n = len(modules)
    total = (n + 2 * border) * scale
    buf = bytearray(b"\xff" * (total * total * 3))
    black = b"\x00\x00\x00"
    for my, row in enumerate(modules):
        for mx, dark in enumerate(row):
            if not dark:
                continue
            x0 = (mx + border) * scale
            y0 = (my + border) * scale
            for dy in range(scale):
                start = ((y0 + dy) * total + x0) * 3
                buf[start:start + scale * 3] = black * scale
    out_path.parent.mkdir(parents=True, exist_ok=True)
    write_png(str(out_path), total, total, bytes(buf))
    try:
        os.chmod(out_path, 0o600)
    except OSError:
        pass
    return out_path


def _qr_padded_matrix(matrix: list[list[bool]], border: int = 4) -> list[list[bool]]:
    n = len(matrix)
    size = n + 2 * border
    padded = [[False] * size for _ in range(size)]
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                padded[y + border][x + border] = True
    return padded


def _qr_text_from_matrix(matrix: list[list[bool]], style: str = "unicode", border: int = 4) -> str:
    """把二维码矩阵渲染成文本符号成品。

    unicode（默认）：半块字符 █ ▀ ▄ + 空格，一个字符覆盖上下两个模块，宽约 n+8 列、高约 (n+8)/2 行；
    ascii：`##` 表示深色模块、两个空格表示浅色模块，兼容纯 ASCII 环境。
    """
    padded = _qr_padded_matrix(matrix, border)
    if style == "ascii":
        return "\n".join("".join("##" if dark else "  " for dark in row) for row in padded)
    rows = [list(r) for r in padded]
    if len(rows) % 2 == 1:
        rows.append([False] * len(rows[0]))
    lines: list[str] = []
    for y in range(0, len(rows), 2):
        top = rows[y]
        bot = rows[y + 1]
        chars = []
        for t, b in zip(top, bot):
            if t and b:
                chars.append("█")
            elif t:
                chars.append("▀")
            elif b:
                chars.append("▄")
            else:
                chars.append(" ")
        lines.append("".join(chars))
    return "\n".join(lines)


def _render_qr_text(text: str, style: str = "unicode", border: int = 4) -> str:
    return _qr_text_from_matrix(encode_qr_matrix(text.encode("utf-8")), style, border)


def _qr_card_markup(qr_png: str, style: str = "plain") -> str:
    """按 style 生成二维码展示文本；默认 plain 仅返回 PNG 路径，避免绑定单一宿主标记。"""
    if not qr_png:
        return ""
    style = str(style or "plain").lower()
    if style == "richmedia":
        return '<RichMediaCard>{"refs":' + json.dumps([qr_png], ensure_ascii=False) + '}</RichMediaCard>'
    if style == "markdown":
        try:
            uri = Path(qr_png).expanduser().resolve().as_uri()
        except Exception:
            uri = qr_png
        return "![B站登录二维码](" + uri + ")"
    return str(qr_png)


def _qr_text_block(qr_text: str) -> str:
    if not qr_text:
        return ""
    return "```text\n" + qr_text + "\n```"


def _unlink_quiet(path_str: str) -> None:
    if not path_str:
        return
    try:
        Path(str(path_str)).unlink(missing_ok=True)
    except OSError:
        pass


def _spawn_qr_daemon(state_path: Path) -> int:
    script = str(Path(__file__).resolve())
    cmd = [sys.executable, script, "_qr-daemon", "--state", str(state_path)]
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    return int(proc.pid)


def _qr_public_state(st: dict) -> dict:
    status = str(st.get("status") or "none")
    exp = float(st.get("expires_at") or 0)
    qr_png = str(st.get("qr_png") or "")
    qr_ready = bool(qr_png and Path(qr_png).exists())
    active = status in ("pending", "scanned")
    qr_text = str(st.get("qr_text") or "") if active else ""
    card_style = str(st.get("qr_card_style") or "plain").lower()
    out = {
        "status": status,
        "qr_id": st.get("qr_id") or "",
        "qr_png": qr_png,
        "qr_ready": qr_ready,
        "qr_card_style": card_style,
        "qr_card": _qr_card_markup(qr_png, card_style) if (active and qr_ready) else "",
        "qr_text": qr_text,
        "qr_text_block": _qr_text_block(qr_text),
        "qr_text_path": str(st.get("qr_txt") or "") if active else "",
        "expires_in": max(0, int(exp - time.time())) if active else 0,
        "message": st.get("message") or "",
    }
    if status == "confirmed":
        out.update({
            "cookie_count": int(st.get("cookie_count") or 0),
            "login_ok": bool(st.get("login_ok")),
            "login_brief": st.get("login_brief") or "",
        })
    return out


def _qr_run_daemon(state_path: Path) -> None:
    """脱离父会话的后台守护：持续轮询扫码状态，成功后保存 Cookie 并写回状态文件。

    约束：生命周期内不得向 stdout 输出任何内容（含 Cookie / qrcode_key / 账号名）。
    """
    path = Path(state_path)
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return
    key = str(st.get("qrcode_key") or "")
    qr_id = str(st.get("qr_id") or "")
    if not key or not qr_id:
        return
    deadline = float(st.get("expires_at") or (time.time() + 180))
    transient = object()

    def _current_matches():
        """返回当前状态 dict；None=已被取消/被新二维码取代；transient=读盘抖动稍后重试。"""
        for attempt in range(4):
            try:
                cur = json.loads(path.read_text(encoding="utf-8"))
                break
            except FileNotFoundError:
                return None
            except Exception:
                if attempt == 3:
                    return transient
                time.sleep(0.04)
        if not isinstance(cur, dict):
            return transient
        if cur.get("qr_id") != qr_id or cur.get("qrcode_key") != key:
            return None
        if cur.get("status") == "cancelled":
            return None
        return cur

    def _commit(update_fn) -> dict | None:
        """只在状态仍属于当前二维码且未取消时写入；返回写入后的状态，否则 None。"""
        removed: list[str] = []

        def _wrapped(c):
            update_fn(c)
            if c.get("_removed_txt"):
                removed.append(str(c.pop("_removed_txt")))

        res = _qr_update_if_current(path, qr_id, key, _wrapped)
        if res is not None:
            for p in removed:
                _unlink_quiet(p)
        return res

    while time.time() < deadline:
        cur = _current_matches()
        if cur is None:
            return
        if cur is transient:
            time.sleep(0.5)
            continue
        try:
            j, set_cookies = _bili_qr_poll(key)
            if j.get("code") == 0:
                data = j.get("data") or {}
                code = int(data.get("code", -1))
                if code == 86090:
                    def _mark_scanned(c):
                        if c.get("status") != "scanned":
                            c["status"] = "scanned"
                            c["message"] = "已扫码，请在手机上确认登录"
                        c["updated_at"] = time.time()
                        c["last_poll_at"] = time.time()
                    if _commit(_mark_scanned) is None:
                        return
                elif code == 86038:
                    def _mark_expired(c):
                        c["_removed_txt"] = str(c.get("qr_txt") or "")
                        c.update({"status": "expired", "message": "二维码已过期，请重新运行 cookie qr-start",
                                  "qrcode_key": "", "qr_text": "", "qr_txt": "", "qr_png": "", "updated_at": time.time()})
                    _commit(_mark_expired)
                    return
                elif code == 0:
                    cookie = _cookie_from_set_cookies(set_cookies)
                    if not cookie or "SESSDATA=" not in cookie:
                        def _mark_err(c):
                            c["_removed_txt"] = str(c.get("qr_txt") or "")
                            c.update({"status": "error", "message": "扫码成功但未从响应中取得登录 Cookie，请重新扫码",
                                      "qrcode_key": "", "qr_text": "", "qr_txt": "", "updated_at": time.time()})
                        _commit(_mark_err)
                        return
                    save_bili_cookie(cookie, source="qr")
                    try:
                        nav = bili_nav(cookie)
                    except Exception:
                        nav = {}

                    def _mark_confirmed(c):
                        c["_removed_txt"] = str(c.get("qr_txt") or "")
                        c.update({
                            "status": "confirmed",
                            "message": "扫码登录成功，Cookie 已保存",
                            "qrcode_key": "",
                            "qr_text": "",
                            "qr_txt": "",
                            "cookie_count": len(_pairs_from_cookie(cookie)),
                            "login_ok": bool(nav.get("is_login")) if isinstance(nav, dict) else False,
                            "login_brief": _nav_brief(nav) if isinstance(nav, dict) else "登录校验失败",
                            "updated_at": time.time(),
                            "last_poll_at": time.time(),
                        })
                    _commit(_mark_confirmed)
                    return

                def _touch(c):
                    c["last_poll_at"] = time.time()
                if _commit(_touch) is None:
                    return
            else:
                def _touch2(c):
                    c["last_poll_at"] = time.time()
                if _commit(_touch2) is None:
                    return
        except Exception:
            # 网络抖动等：保持 pending/scanned 继续尝试，直到过期
            time.sleep(1.5)
            continue
        time.sleep(1.5)

    def _timeout_expired(c):
        c["_removed_txt"] = str(c.get("qr_txt") or "")
        c.update({"status": "expired", "message": "二维码已过期（等待超时），请重新运行 cookie qr-start",
                  "qrcode_key": "", "qr_text": "", "qr_txt": "", "qr_png": "", "updated_at": time.time()})
    _commit(_timeout_expired)


# ---- 从本地浏览器读取 B站 Cookie ----------------------------------------------- #

def _read_cookie_db(db_path: Path, td: Path) -> Path:
    dst = td / ("db_" + uuid.uuid4().hex[:6] + ".sqlite")
    try:
        shutil.copyfile(db_path, dst)
        return dst
    except Exception:
        pass
    data = db_path.read_bytes()  # 有些浏览器只锁写不锁读
    dst.write_bytes(data)
    return dst


def _query_bili_cookies(db_path: Path, sql: str):
    with tempfile.TemporaryDirectory(prefix="vlm_cookie_") as td:
        tmp = _read_cookie_db(db_path, Path(td))
        con = sqlite3.connect(tmp)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()


def _chromium_user_data_dirs() -> dict[str, list[Path]]:
    home = Path.home()
    env = os.environ
    dirs: dict[str, list[Path]] = {}
    if os.name == "nt":
        la = Path(env.get("LOCALAPPDATA", home / "AppData" / "Local"))
        dirs["edge"] = [la / "Microsoft" / "Edge" / "User Data"]
        dirs["chrome"] = [la / "Google" / "Chrome" / "User Data"]
        dirs["quark"] = [la / "Quark" / "User Data"]
        dirs["brave"] = [la / "BraveSoftware" / "Brave-Browser" / "User Data"]
        dirs["chromium"] = [la / "Chromium" / "User Data"]
    elif sys.platform == "darwin":
        asup = home / "Library" / "Application Support"
        dirs["chrome"] = [asup / "Google" / "Chrome"]
        dirs["edge"] = [asup / "Microsoft Edge"]
        dirs["brave"] = [asup / "BraveSoftware" / "Brave-Browser"]
        dirs["chromium"] = [asup / "Chromium"]
    else:
        cfg = Path(env.get("XDG_CONFIG_HOME", home / ".config"))
        dirs["chrome"] = [cfg / "google-chrome", cfg / "google-chrome-beta"]
        dirs["edge"] = [cfg / "microsoft-edge"]
        dirs["brave"] = [cfg / "BraveSoftware" / "Brave-Browser"]
        dirs["chromium"] = [cfg / "chromium"]
    return dirs


def _chromium_master_key(user_data: Path) -> bytes | None:
    try:
        ls = json.loads((user_data / "Local State").read_text(encoding="utf-8"))
        ek = base64.b64decode((ls.get("os_crypt") or {}).get("encrypted_key") or "")
        if ek.startswith(b"DPAPI"):
            return _dpapi_unprotect(ek[5:])
    except Exception:
        return None
    return None


def _decrypt_chromium_cookie(enc, key: bytes | None, host_key: str) -> str | None:
    if not enc:
        return ""
    if isinstance(enc, str):
        enc = enc.encode("latin-1", "ignore")
    if enc[:3] not in (b"v10", b"v11", b"v20"):
        return enc.decode("utf-8", "replace")
    if enc[:3] == b"v20":
        return None  # App-bound 加密（Chrome/Edge 127+），DPAPI 解不开
    if not key:
        return None
    try:
        pt = _aes256_gcm_decrypt(key, enc[3:15], enc[15:])
    except Exception:
        return None
    digest = hashlib.sha256(host_key.encode("utf-8")).digest()
    if pt[:32] == digest:  # Chrome/Edge 130+（DB v24）明文前带 32 字节 SHA256(host_key)
        pt = pt[32:]
    elif pt[:1] == b"\x00":
        pt = pt[1:]
    return pt.decode("utf-8", "replace")


def _extract_chromium_cookies(user_data: Path, profile: str | None = None) -> tuple[list[tuple[str, str]], str]:
    if not user_data.exists():
        return [], "目录不存在"
    prof_names = [profile] if profile else (["Default"] + sorted(p.name for p in user_data.glob("Profile *")))
    key = _chromium_master_key(user_data)
    pairs: list[tuple[str, str]] = []
    notes: list[str] = []
    for prof in prof_names:
        db = next((d for d in (user_data / prof / "Network" / "Cookies", user_data / prof / "Cookies") if d.exists()), None)
        if db is None:
            continue
        try:
            rows = _query_bili_cookies(
                db, "SELECT host_key,name,value,encrypted_value FROM cookies WHERE host_key LIKE '%bilibili%'")
        except Exception as e:
            notes.append(f"{prof} 读取失败（{exc_brief(e)}）")
            continue
        failed_dec = 0
        for host, name, val, enc in rows:
            if val:
                v = val
            else:
                v = _decrypt_chromium_cookie(enc, key, host)
                if v is None:
                    failed_dec += 1
                    continue
            if v:
                pairs.append((str(name), str(v)))
        if failed_dec:
            if os.name == "nt":
                notes.append(f"{failed_dec} 项加密 Cookie 无法解密（新版浏览器 App-bound v20 加密）")
            else:
                notes.append(f"{failed_dec} 项加密 Cookie 无法解密（当前系统仅支持 Firefox 自动读取；Chromium 系自动读取仅 Windows）")
        if any(k == "SESSDATA" for k, _ in pairs):
            break
    return pairs, "；".join(dict.fromkeys(notes))


def _firefox_profile_dirs(profile: str | None = None) -> list[Path]:
    home = Path.home()
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming")) / "Mozilla" / "Firefox" / "Profiles"
    elif sys.platform == "darwin":
        root = home / "Library" / "Application Support" / "Firefox" / "Profiles"
    else:
        root = home / ".mozilla" / "firefox"
    if profile:
        return [root / profile] if (root / profile).exists() else []
    if not root.exists():
        return []
    return sorted([p for p in root.iterdir() if (p / "cookies.sqlite").exists()],
                  key=lambda p: p.stat().st_mtime, reverse=True)


def _extract_firefox_cookies(profile: str | None = None) -> tuple[list[tuple[str, str]], str]:
    dirs = _firefox_profile_dirs(profile)
    if not dirs:
        return [], "未找到 Firefox 配置目录"
    pairs: list[tuple[str, str]] = []
    notes: list[str] = []
    for d in dirs:
        db = d / "cookies.sqlite"
        if not db.exists():
            continue
        try:
            rows = _query_bili_cookies(db, "SELECT name,value FROM moz_cookies WHERE host LIKE '%bilibili%'")
        except Exception as e:
            notes.append(f"读取失败（{exc_brief(e)}）")
            continue
        pairs.extend((str(n), str(v)) for n, v in rows if v)
        if any(k == "SESSDATA" for k, _ in pairs):
            break
    return pairs, "；".join(notes)


def exc_brief(e: Exception) -> str:
    s = str(e).strip().replace("\n", " ")
    return s[:90] if s else e.__class__.__name__


def cookie_from_browsers(browser: str = "auto", profile: str | None = None) -> dict:
    """从本机浏览器读取 B站 Cookie。

    Windows：auto 顺序为 Edge 优先（主路径），其余 Chromium 系与 Firefox 备用。
    macOS/Linux：自动读取仅支持 Firefox（明文 cookies.sqlite），Chromium 系自动读取仅 Windows。
    """
    result: dict = {"pairs": [], "tried": [], "source": None}
    if browser == "firefox" or (browser == "auto" and os.name != "nt"):
        pairs, note = _extract_firefox_cookies(profile)
        result["tried"].append({"browser": "firefox", "found": len(pairs), "note": note})
        result["pairs"] = _merge_cookie_pairs(pairs)
        if any(k == "SESSDATA" for k, _ in result["pairs"]):
            result["source"] = "firefox"
        return result
    if browser != "auto" and os.name != "nt":
        result["tried"].append({"browser": browser, "found": 0,
                                "note": "当前系统仅支持 Firefox 自动读取（Chromium 系自动读取仅 Windows）"})
        return result
    dirs = _chromium_user_data_dirs()
    names = ["edge", "chrome", "quark", "brave", "chromium"] if browser == "auto" else [browser]
    for nm in names:
        for ud in dirs.get(nm, []):
            if not ud.exists():
                continue
            pairs, note = _extract_chromium_cookies(ud, profile)
            result["tried"].append({"browser": nm, "path": str(ud), "found": len(pairs), "note": note})
            result["pairs"].extend(pairs)
            if any(k == "SESSDATA" for k, _ in pairs):
                result["pairs"] = _merge_cookie_pairs(result["pairs"])
                result["source"] = nm
                return result
    if browser == "auto":
        pairs, note = _extract_firefox_cookies(profile)
        result["tried"].append({"browser": "firefox", "found": len(pairs), "note": note})
        result["pairs"].extend(pairs)
        if any(k == "SESSDATA" for k, _ in pairs):
            result["source"] = "firefox"
    result["pairs"] = _merge_cookie_pairs(result["pairs"])
    return result


# --------------------------------------------------------------------------- #
# B站（bilibili）主路径：链接解析 / 元数据 / 播放流 / 字幕 / 弹幕
# --------------------------------------------------------------------------- #

_BILI_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_BILI_AV_URL_RE = re.compile(r"/video/av(\d+)", re.I)
_BILI_AV_BARE_RE = re.compile(r"^av(\d+)$", re.I)


def is_bili_input(src: str) -> bool:
    s = (src or "").strip()
    if not s:
        return False
    if _BILI_BV_RE.fullmatch(s) or _BILI_AV_BARE_RE.fullmatch(s):
        return True
    low = s.lower()
    return any(d in low for d in ("bilibili.com", "b23.tv", "bili2233.cn"))


def _parse_bili_time_spec(s: str) -> float | None:
    """解析链接里的 t / start 参数：支持纯秒数（211、211.5）与 1h2m3s / 2m3s / 90s 格式。"""
    raw = urllib.parse.unquote((s or "").strip())
    if not raw:
        return None
    try:
        v = float(raw)
        return round(v, 3) if math.isfinite(v) and v >= 0 else None
    except ValueError:
        pass
    if not re.fullmatch(r"(?:\d+(?:\.\d+)?[hms])+", raw, re.I):
        return None
    total = 0.0
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)([hms])", raw, re.I):
        f = float(num)
        u = unit.lower()
        total += f * (3600.0 if u == "h" else 60.0 if u == "m" else 1.0)
    return round(total, 3) if total > 0 else None


def _extract_bili_start_param(url: str) -> float | None:
    """从链接 query 中提取 t= 或 start=（支持 B站「精准空降」时间点）。"""
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url or "").query)
    except Exception:
        return None
    for key in ("t", "start"):
        for val in q.get(key) or []:
            sec = _parse_bili_time_spec(val)
            if sec is not None and sec > 0:
                return sec
    return None


def _bili_https_url(u) -> str:
    """规范 B站图片/页面 URL：// 与 http:// 统一升级为 https://。"""
    s = str(u or "").strip()
    if not s:
        return ""
    if s.startswith("//"):
        return "https:" + s
    if s.startswith("http://"):
        return "https://" + s[7:]
    return s


def _canonical_bili_video_url(bvid: str | None, page_no: int | None = None,
                              pages: int | None = None, start_sec: float | None = None) -> str:
    """规范 B站视频链接：https://www.bilibili.com/video/<BV>，多 P 带 ?p=，空降点带 &t=秒。"""
    key = (bvid or "").strip()
    if not key:
        return ""
    base = f"https://www.bilibili.com/video/{key}"
    qs: list[str] = []
    if page_no and (not pages or int(pages) > 1):
        qs.append(f"p={int(page_no)}")
    if start_sec is not None and float(start_sec) > 0:
        t = float(start_sec)
        qs.append(f"t={t:g}")
    return base + ("?" + "&".join(qs) if qs else "")


def parse_bili_input(src: str) -> dict:
    """解析 B站链接/编号 -> {"bvid","aid","page","start_sec","raw"}。
    page 来自 ?p=N（缺省 None=第1P）；start_sec 来自 ?t= 或 ?start=（精准空降，超时与 211/1h2m3s 格式）。"""
    s = (src or "").strip()
    m = re.search(r"[?&]p=(\d+)", s)
    page = int(m.group(1)) if m else None
    start_sec = _extract_bili_start_param(s)
    if "b23.tv" in s or "bili2233.cn" in s:
        try:
            _, _, final = _http_request(s, {"Referer": "https://www.bilibili.com/"}, timeout=15)
            s = final
            m2 = re.search(r"[?&]p=(\d+)", s)
            if m2:
                page = int(m2.group(1))
            fs = _extract_bili_start_param(s)
            if fs is not None:
                start_sec = fs
        except Exception as e:
            raise RuntimeError(f"b23 短链解析失败: {exc_brief(e)}") from e
    mb = _BILI_BV_RE.search(s)
    if mb:
        return {"bvid": mb.group(1), "aid": None, "page": page, "start_sec": start_sec, "raw": (src or "").strip()}
    ma = _BILI_AV_URL_RE.search(s) or _BILI_AV_BARE_RE.search(s)
    if ma:
        return {"bvid": None, "aid": int(ma.group(1)), "page": page, "start_sec": start_sec, "raw": (src or "").strip()}
    raise ValueError("无法识别的 B站链接/编号（支持 BV号、av号、bilibili.com/video 链接、b23.tv 短链、?p=N 分P、?t=秒 空降点）")


def _bili_api_json(url: str, cookie: str | None = None) -> dict:
    ck = load_bili_cookie() if cookie is None else cookie
    hdrs = {"Referer": "https://www.bilibili.com/", "Origin": "https://www.bilibili.com"}
    if ck:
        hdrs["Cookie"] = ck
    raw, _, _ = _http_request(url, hdrs, timeout=20)
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        raise RuntimeError(f"接口返回非 JSON: {raw[:120]!r}") from e


def _bili_api(url: str, params: dict, cookie: str | None = None) -> dict:
    j = _bili_api_json(url + "?" + urllib.parse.urlencode(params), cookie)
    if j.get("code") != 0:
        raise RuntimeError(f"B站接口错误 code={j.get('code')} {j.get('message') or ''}".strip())
    return j.get("data") or {}


_WBI_TAB = [46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49, 33, 9,
            42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1,
            60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52]
_WBI_MIXIN_CACHE: dict = {"key": None, "ts": 0.0}


def _bili_wbi_mixin(ck: str) -> str:
    """WBI 签名用的 mixin key（取自 nav 接口 wbi_img，按固定表重排后取前 32 位；缓存 1 小时）。"""
    if _WBI_MIXIN_CACHE["key"] and time.time() - _WBI_MIXIN_CACHE["ts"] < 3600:
        return _WBI_MIXIN_CACHE["key"]
    j = _bili_api_json("https://api.bilibili.com/x/web-interface/nav", ck)
    wbi = ((j.get("data") or {}).get("wbi_img") or {})

    def key_of(u: str) -> str:
        return (u or "").rsplit("/", 1)[-1].split(".")[0]
    raw = key_of(wbi.get("img_url")) + key_of(wbi.get("sub_url"))
    mixin = "".join(raw[i] for i in _WBI_TAB if i < len(raw))[:32]
    _WBI_MIXIN_CACHE.update({"key": mixin, "ts": time.time()})
    return mixin


def _bili_wbi_api(path: str, params: dict, cookie: str | None = None) -> dict:
    """带 WBI 签名的 B站接口（如 /x/player/wbi/v2）；字幕接口走 WBI 才稳定返回当前分P的字幕。"""
    ck = load_bili_cookie() if cookie is None else cookie
    pr = dict(params)
    pr["wts"] = str(int(time.time()))
    mixin = _bili_wbi_mixin(ck)
    q = urllib.parse.urlencode(sorted(pr.items()))
    q = "".join(c for c in q if c not in "!'()*")
    pr["w_rid"] = hashlib.md5((q + mixin).encode("utf-8")).hexdigest()
    return _bili_api("https://api.bilibili.com" + path, pr, ck)


def bili_nav(cookie: str | None = None) -> dict:
    try:
        j = _bili_api_json("https://api.bilibili.com/x/web-interface/nav", cookie)
    except Exception as e:
        return {"ok": False, "is_login": False, "error": exc_brief(e)}
    d = j.get("data") or {}
    return {"ok": j.get("code") == 0, "is_login": bool(d.get("isLogin")), "uname": d.get("uname") or "",
            "level": (d.get("level_info") or {}).get("current_level") if isinstance(d.get("level_info"), dict) else d.get("level"),
            "vip": d.get("vipLabel") or ("大会员" if d.get("vipType") else "")}


def bili_meta_from_view(d: dict, page_no: int, src: str, start_sec: float | None = None) -> dict:
    pages = d.get("pages") or []
    pg = next((p for p in pages if p.get("page") == page_no), None)
    if pg is None:
        raise RuntimeError(f"该视频共 {len(pages)} P，找不到 p={page_no}")
    owner = d.get("owner") or {}
    stat = d.get("stat") or {}
    bvid = d.get("bvid") or ""
    urlish = _canonical_bili_video_url(bvid or f"av{d.get('aid')}", pg.get("page"), len(pages), start_sec)
    try:
        stat_danmaku = int(stat.get("danmaku")) if stat.get("danmaku") is not None else None
    except Exception:
        stat_danmaku = None
    dim = d.get("dimension") if isinstance(d.get("dimension"), dict) else {}
    return {
        "bvid": d.get("bvid"), "aid": d.get("aid"), "cid": pg.get("cid"),
        "page": pg.get("page"), "pages": len(pages), "part": pg.get("part") or "",
        "page_duration": pg.get("duration"), "duration": d.get("duration"),
        "title": d.get("title") or "", "uploader": owner.get("name") or "",
        "owner_uid": owner.get("mid"), "owner_name": owner.get("name") or "",
        "desc": " ".join((d.get("desc") or "").split()),
        "tags": [str(t.get("tag_name") if isinstance(t, dict) else t).strip()
                 for t in (d.get("tags") or []) if str(t.get("tag_name") if isinstance(t, dict) else t).strip()],
        "dimension": {"width": dim.get("width"), "height": dim.get("height"), "rotate": dim.get("rotate") or 0},
        "stat": {"view": stat.get("view"), "danmaku": stat.get("danmaku"), "like": stat.get("like"),
                 "coin": stat.get("coin"), "favorite": stat.get("favorite"), "share": stat.get("share"),
                 "reply": stat.get("reply")},
        "cover": _bili_https_url(d.get("pic")),
        "url": urlish, "source_url": (src or "").strip(),
        "start_sec": round(float(start_sec), 3) if start_sec is not None and float(start_sec) > 0 else None,
        "view": stat.get("view"), "like": stat.get("like"),
        "coin": stat.get("coin"), "favorite": stat.get("favorite"),
        "share": stat.get("share"), "reply": stat.get("reply"),
        "stat_danmaku": stat_danmaku,
        "pubdate": d.get("pubdate"),
    }


def bili_view(tgt: dict) -> dict:
    params = {"bvid": tgt["bvid"]} if tgt.get("bvid") else {"aid": tgt["aid"]}
    return _bili_api("https://api.bilibili.com/x/web-interface/view", params)


def _bili_codec_order(preferred: str | None) -> list[int]:
    want = VIDEO_CODEC_IDS.get((preferred or DEFAULT_VIDEO_CODEC).lower(),
                               VIDEO_CODEC_IDS[DEFAULT_VIDEO_CODEC])
    return [want] + [c for c in (12, 13, 7) if c != want]  # 首选之后：HEVC → AV1 → AVC


def _bili_stream_tier(v: dict) -> int:
    """B站清晰度档位按短边算：横屏 1280x720=720P，竖屏 720x1280 也是 720P。"""
    w = int(v.get("width") or 0)
    h = int(v.get("height") or 0)
    return min(w, h) if w and h else h


def _bili_pick_audio(auds: list[dict], quality: int | None) -> dict | None:
    if not auds:
        return None
    q = int(quality or DEFAULT_AUDIO_QUALITY)
    want_id = AUDIO_QUALITY_IDS.get(q)
    if want_id:
        for a in auds:
            if a.get("id") == want_id:
                return a
    ordered = sorted(auds, key=lambda a: a.get("bandwidth") or 0)
    if q <= 64:
        return ordered[0]
    if q >= 192:
        return ordered[-1]
    return ordered[len(ordered) // 2]


def bili_playurl(meta: dict, max_height: int = DEFAULT_MAX_HEIGHT, cookie: str | None = None,
                 video_codec: str = DEFAULT_VIDEO_CODEC,
                 audio_quality: int = DEFAULT_AUDIO_QUALITY) -> dict:
    cap = min(int(max_height or DEFAULT_MAX_HEIGHT), MAX_SOURCE_HEIGHT)
    # 请求 1080P 上限（qn=80）、关闭 4K（fourk=0）；选流严格 ≤cap，不再回退到超限流
    d = _bili_api("https://api.bilibili.com/x/player/playurl", {
        "bvid": meta["bvid"], "cid": meta["cid"], "qn": 80, "fnval": 16, "fnver": 0, "fourk": 0,
    }, cookie)
    dash = d.get("dash") or {}
    vids = dash.get("video") or []
    if not vids:
        raise RuntimeError("playurl 未返回 DASH 视频流（可能需要 Cookie 登录或该视频受限）")
    cand = [v for v in vids if 0 < _bili_stream_tier(v) <= cap]
    if not cand:
        avail = sorted({_bili_stream_tier(v) for v in vids if _bili_stream_tier(v) > 0})
        raise RuntimeError(f"该视频没有 ≤{cap}P 的视频流（可用: {avail or '未知'}）；"
                           f"插件最高只下 1080P，不抓取 4K/8K 等超限流")
    order = {cid: i for i, cid in enumerate(_bili_codec_order(video_codec))}
    cand.sort(key=lambda v: (order.get(v.get("codecid") or 0, 99),
                             -_bili_stream_tier(v), -(v.get("bandwidth") or 0)))
    audio = _bili_pick_audio(dash.get("audio") or [], audio_quality)
    return {"video": cand[0], "audio": audio, "quality": d.get("quality"), "accept": d.get("accept_quality")}


def _download_file(urls, dest: Path, headers: dict, label: str = "", timeout: int = 60) -> Path:
    if isinstance(urls, str):
        urls = [urls]
    last = None
    for u in urls[:5]:
        if not u:
            continue
        if u.startswith("//"):
            u = "https:" + u
        try:
            req = urllib.request.Request(u, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                last_report = time.time()
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if time.time() - last_report > 5:
                        last_report = time.time()
                        pct = f" {got * 100 // total}%" if total else ""
                        print(f"  下载{label}: {got / 1048576:.1f} MB{pct}", file=sys.stderr, flush=True)
            if dest.exists() and dest.stat().st_size > 0:
                return dest
        except Exception as e:
            last = e
            continue
    raise RuntimeError(f"下载{label}失败: {exc_brief(last) if last else '无可用地址'}")


def bili_download_video(meta: dict, out_dir: Path, max_height: int = DEFAULT_MAX_HEIGHT, cookie: str | None = None,
                        force: bool = False, video_codec: str = DEFAULT_VIDEO_CODEC,
                        audio_quality: int = DEFAULT_AUDIO_QUALITY, dl_dir: Path | None = None,
                        cache_stem: str | None = None) -> dict:
    dl = Path(dl_dir) if dl_dir is not None else (out_dir / "downloads")
    dl.mkdir(parents=True, exist_ok=True)
    stem = cache_stem or f"{meta['bvid']}_p{meta['page']}"
    final = dl / f"{stem}.mp4"
    if not force and final.exists() and final.stat().st_size > 100_000:
        return {"path": final, "reused": True, "source": "cache"}
    pl = bili_playurl(meta, min(int(max_height or DEFAULT_MAX_HEIGHT), MAX_SOURCE_HEIGHT), cookie,
                      video_codec=video_codec, audio_quality=audio_quality)
    v = pl["video"]
    a = pl.get("audio")
    want_codec = (video_codec or DEFAULT_VIDEO_CODEC).lower()
    actual_codec = VIDEO_CODEC_NAMES.get(v.get("codecid") or 0, f"codecid_{v.get('codecid')}")
    want_aq = int(audio_quality or DEFAULT_AUDIO_QUALITY)
    actual_aq = AUDIO_ID_QUALITIES.get(a.get("id") if a else None)
    if actual_aq is None and a:
        actual_aq = want_aq
    vurls = [v.get("baseUrl")] + list(v.get("backupUrl") or [])
    vtmp = dl / f".{stem}.video.m4s"
    atmp = dl / f".{stem}.audio.m4s"
    # force 重下（清晰度升级）时先写临时成片，成功后再替换，失败不破坏已有视频
    target = dl / f".{stem}.new.mp4" if force else final
    audio_txt = ""
    if a:
        abps = int(round((a.get("bandwidth") or 0) / 1000))
        audio_txt = f" + 音频 {actual_aq}K（id {a.get('id')}，{abps}kbps）"
    print(f"B站直连下载: {v.get('width')}x{v.get('height')} 视频流（{str(actual_codec).upper()}/codecid {v.get('codecid')}）"
          + (audio_txt or "（无音频流）"), file=sys.stderr, flush=True)
    if actual_codec != want_codec:
        print(f"  提示：该视频未提供 {want_codec.upper()} 流，已回退使用 {str(actual_codec).upper()}", file=sys.stderr, flush=True)
    if a and actual_aq != want_aq:
        print(f"  提示：该视频未提供 {want_aq}K 音频流，已回退使用 {actual_aq}K", file=sys.stderr, flush=True)
    stream_hdrs = {"User-Agent": BILI_UA, "Referer": "https://www.bilibili.com/"}
    try:
        _download_file(vurls, vtmp, stream_hdrs, "视频")
    except Exception:
        vtmp.unlink(missing_ok=True)
        raise
    info = {"path": final, "reused": False, "source": "bilibili-api", "width": v.get("width"),
            "height": v.get("height"), "video_codec": actual_codec, "video_codecid": v.get("codecid"),
            "stream_id": v.get("id"), "audio_quality": actual_aq,
            "audio_id": a.get("id") if a else None, "audio_bandwidth": a.get("bandwidth") if a else None}
    ok = False
    if a:
        try:
            _download_file([a.get("baseUrl")] + list(a.get("backupUrl") or []), atmp, stream_hdrs, "音频")
            r = subprocess.run([_tool("ffmpeg"), "-y", "-v", "error", "-nostdin", "-i", str(vtmp), "-i", str(atmp),
                                "-c", "copy", "-movflags", "+faststart", str(target)], capture_output=True)
            if r.returncode == 0 and target.exists() and target.stat().st_size > 0:
                vtmp.unlink(missing_ok=True)
                atmp.unlink(missing_ok=True)
                ok = True
            else:
                print("  ffmpeg 封装音视频失败，改仅保留视频流", file=sys.stderr)
        except Exception as e:
            print(f"  音频下载失败（{exc_brief(e)}），仅保留视频流", file=sys.stderr)
    if not ok:
        r = subprocess.run([_tool("ffmpeg"), "-y", "-v", "error", "-nostdin", "-i", str(vtmp),
                            "-c", "copy", "-movflags", "+faststart", str(target)], capture_output=True)
        if r.returncode != 0 or not target.exists() or target.stat().st_size == 0:
            shutil.move(str(vtmp), str(target))  # 最后手段：直接使用 m4s 视频流
        else:
            vtmp.unlink(missing_ok=True)
    if force:
        os.replace(str(target), str(final))
    return info


def bili_fetch_subs(meta: dict, out_dir: Path, cookie: str | None = None,
                    srt_dir: Path | None = None, srt_name: str | None = None) -> tuple[list[dict], dict]:
    """B站字幕：player/v2 列出字幕（多数需登录）-> 下载字幕 JSON -> 写成同名 .srt。
    档位共享缓存可传 srt_dir/srt_name，把字幕与共享源视频放在同一目录以便自动识别。"""
    info: dict = {"available": False, "lan": None, "lan_doc": None, "count": 0, "reason": None,
                  "login_ok": None, "state": None}
    ck = load_bili_cookie() if cookie is None else cookie
    # 先判定登录态，便于把“未登录”与“已登录但该视频确实没有字幕”区分开
    login_ok = False
    nav_err = None
    if ck:
        nav = bili_nav(ck)
        login_ok = bool(nav.get("is_login"))
        nav_err = nav.get("error")
    info["login_ok"] = login_ok
    cid_s = str(meta["cid"])
    # 老接口 x/player/v2 不带 WBI 签名时会随机返回别的视频字幕或空地址；
    # 走 WBI 签名的 x/player/wbi/v2（aid+cid）稳定返回当前分P字幕，再逐级兜底。
    attempts: list[tuple[str, str, dict]] = []
    if meta.get("aid"):
        attempts.append(("wbi", "/x/player/wbi/v2", {"aid": meta["aid"], "cid": meta["cid"]}))
        attempts.append(("plain", "/x/player/v2", {"aid": meta["aid"], "cid": meta["cid"]}))
    attempts.append(("wbi", "/x/player/wbi/v2", {"bvid": meta["bvid"], "cid": meta["cid"]}))
    attempts.append(("plain", "/x/player/v2", {"bvid": meta["bvid"], "cid": meta["cid"]}))
    subs: list = []
    last_err = None
    for kind, path, params in attempts:
        try:
            if kind == "wbi":
                d = _bili_wbi_api(path, params, ck)
            else:
                d = _bili_api("https://api.bilibili.com" + path, params, ck)
        except Exception as e:
            last_err = e
            continue
        cand = (d.get("subtitle") or {}).get("subtitles") or []
        urls = [s.get("subtitle_url") or "" for s in cand]
        if any(cid_s in u for u in urls):
            subs = cand
            break
        if not subs and any(urls):
            subs = cand
    if not subs:
        if last_err is not None:
            info["reason"] = f"player/v2 请求失败: {exc_brief(last_err)}"
            info["state"] = "error"
        elif not ck:
            info["reason"] = "未登录（未配置 Cookie）：B站字幕接口需要登录态"
            info["state"] = "not_logged_in"
        elif login_ok:
            info["reason"] = "已登录，但该视频没有 B站 AI 字幕（UP主未上传/未开放）"
            info["state"] = "none"
        else:
            info["reason"] = "Cookie 已失效（未登录）：B站字幕接口需要登录态" + (f"（{nav_err}）" if nav_err else "")
            info["state"] = "not_logged_in"
        return [], info

    def rank(s: dict) -> tuple:
        u = s.get("subtitle_url") or ""
        has_url = 0 if u else 1
        cid_ok = 0 if (cid_s in u) else 1
        lan = (s.get("lan") or "").lower()
        if lan in ("zh-cn", "zh-hans", "zh"):
            pri = 0
        elif lan.startswith("ai-zh"):
            pri = 1
        elif lan.startswith("zh"):
            pri = 2
        else:
            pri = 9
        return (has_url, cid_ok, pri)
    chosen = sorted(subs, key=rank)[0]
    lan, lan_doc = chosen.get("lan"), chosen.get("lan_doc") or chosen.get("lan")
    url = chosen.get("subtitle_url") or ""
    if url.startswith("//"):
        url = "https:" + url
    if not url:
        if login_ok:
            info["reason"] = "已登录，但该视频未提供可用字幕（字幕列表为空或地址为空）"
            info["state"] = "none"
        else:
            info["reason"] = "未登录或 Cookie 已失效：B站字幕接口需要登录态"
            info["state"] = "not_logged_in"
        return [], info
    try:
        raw, _, _ = _http_request(url, {"Referer": "https://www.bilibili.com/"}, timeout=20)
        j = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        info["reason"] = f"字幕文件下载失败: {exc_brief(e)}"
        return [], info
    raw_segs = []
    for it in j.get("body") or []:
        txt = (it.get("content") or "").strip()
        if txt:
            raw_segs.append({"start": round(float(it.get("from", 0)), 3), "end": round(float(it.get("to", 0)), 3), "text": txt})
    if not raw_segs:
        info["reason"] = "字幕内容为空"
        return [], info
    duration = meta.get("page_duration") or meta.get("duration")
    segs, cstats = clean_subtitle_segs(raw_segs, duration)
    dl = Path(srt_dir) if srt_dir is not None else (out_dir / "downloads")
    dl.mkdir(parents=True, exist_ok=True)
    srt = dl / (srt_name or f"{meta['bvid']}_p{meta['page']}.srt")
    info["raw_count"] = len(raw_segs)
    info["cleaning"] = cstats
    info["duration_used"] = duration
    if not segs:
        try:
            srt.unlink(missing_ok=True)
        except OSError:
            pass
        if cstats.get("music_only"):
            info.update({"available": False, "count": 0, "reason": "仅背景音乐，无可转写语音",
                         "state": "music_only"})
        else:
            info.update({"available": False, "count": 0,
                         "reason": "字幕内容为空（均超出视频时长或为无效片段）", "state": "none"})
        return [], info
    write_srt(srt, segs)
    info.update({"available": True, "lan": lan, "lan_doc": lan_doc, "count": len(segs), "file": str(srt),
                 "reason": None, "state": "ok", "source": "bilibili-ai"})
    return segs, info


def parse_danmaku_xml(raw: bytes) -> list[dict]:
    """解析 B站弹幕 XML（可能是 raw deflate 压缩）-> [{"t": 秒, "text": ...}] 按时间排序。"""
    text = None
    for dec in (lambda b: b.decode("utf-8"),
                lambda b: zlib.decompress(b, -15).decode("utf-8", "replace"),
                lambda b: zlib.decompress(b).decode("utf-8", "replace")):
        try:
            t = dec(raw)
        except Exception:
            continue
        if "<d " in t or "<?xml" in t or "<i>" in t:
            text = t
            break
    if text is None:
        return []
    items = []
    for pm in re.finditer(r'<d p="([^"]*)"[^>]*>([^<]*)</d>', text):
        attrs = pm.group(1).split(",")
        try:
            t = float(attrs[0])
        except Exception:
            continue
        txt = _html.unescape(pm.group(2)).strip()
        if not txt:
            continue
        def _ai(idx: int, default=0):
            try:
                return int(float(attrs[idx]))
            except Exception:
                return default
        items.append({"t": round(t, 2), "text": txt,
                      "mode": _ai(1, 1), "color": _ai(3, 16777215), "pool": _ai(5, 0),
                      "dmid": (attrs[7] if len(attrs) > 7 else ""), "attr": _ai(8, 0),
                      "vip_colorful": False, "pinned": False})
    items.sort(key=lambda x: x["t"])
    return items


def _pb_read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0; shift = 0
    while pos < len(buf):
        b = buf[pos]; pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
        if shift > 63:
            raise ValueError("protobuf varint too long")
    raise ValueError("protobuf truncated varint")


def _pb_fields(buf: bytes) -> list[tuple[int, int, object]]:
    """极简 protobuf 字段读取（varint/fixed/bytes），避免引入第三方依赖。"""
    pos = 0; out = []
    while pos < len(buf):
        tag, pos = _pb_read_varint(buf, pos)
        fno, wire = tag >> 3, tag & 7
        if wire == 0:
            val, pos = _pb_read_varint(buf, pos)
        elif wire == 1:
            val = buf[pos:pos + 8]; pos += 8
        elif wire == 2:
            ln, pos = _pb_read_varint(buf, pos)
            val = buf[pos:pos + ln]; pos += ln
        elif wire == 5:
            val = buf[pos:pos + 4]; pos += 4
        else:
            raise ValueError(f"protobuf unsupported wire {wire}")
        out.append((fno, wire, val))
    return out


def parse_danmaku_seg_proto(raw: bytes) -> list[dict]:
    """解析 B站 seg.so protobuf 弹幕（关注字段：时间/模式/颜色/文本/pool/dmid/attr/colorful）。"""
    items: list[dict] = []
    for fno, wire, val in _pb_fields(raw):
        if fno != 1 or wire != 2 or not isinstance(val, (bytes, bytearray)):
            continue
        d = {"t": 0.0, "mode": 1, "color": 16777215, "text": "", "pool": 0,
             "dmid": "", "attr": 0, "colorful": 0, "vip_colorful": False, "pinned": False}
        try:
            flds = _pb_fields(bytes(val))
        except Exception:
            continue
        for ff, ww, vv in flds:
            if ff == 2 and ww == 0:
                d["t"] = round(int(vv) / 1000.0, 2)
            elif ff == 3 and ww == 0:
                d["mode"] = int(vv)
            elif ff == 5 and ww == 0:
                d["color"] = int(vv)
            elif ff == 7 and ww == 2:
                d["text"] = bytes(vv).decode("utf-8", "replace").strip()
            elif ff == 11 and ww == 0:
                d["pool"] = int(vv)
            elif ff == 12 and ww == 2:
                d["dmid"] = bytes(vv).decode("ascii", "replace")
            elif ff == 13 and ww == 0:
                d["attr"] = int(vv)
            elif ff == 24 and ww == 0:
                d["colorful"] = int(vv)
        if d["text"]:
            d["vip_colorful"] = bool(d.get("colorful") == 60001)
            items.append(d)
    items.sort(key=lambda x: x["t"])
    return items


def bili_fetch_vip_danmaku(cid, times: list[float], raw_dir: Path | None = None,
                           refresh: bool = False) -> tuple[dict, dict, list[dict], str | None]:
    """按需抓取采样帧所在 6 分钟分段的 protobuf 弹幕（可选 raw_dir 缓存 seg_<n>.json）。
    返回 (按 dmid 的 VIP 映射, 按(t,text)的 VIP 映射, 分段全量 items, 错误)；
    分段 items 可补齐 XML 接口只返回部分弹幕池的缺口（覆盖采样帧所在分段）。"""
    segs = sorted({max(1, int(float(t) // 360.0) + 1) for t in times if t is not None and float(t) >= 0})
    by_dmid: dict = {}; by_txt: dict = {}; all_items: list[dict] = []; errs: list[str] = []
    for si in segs:
        seg_items: list[dict] | None = None
        seg_path = (raw_dir / f"seg_{si}.json") if raw_dir is not None else None
        if seg_path is not None and not refresh and seg_path.is_file():
            try:
                d = json.loads(seg_path.read_text(encoding="utf-8"))
                arr = d.get("items") if isinstance(d, dict) else d
                if isinstance(arr, list):
                    seg_items = [x for x in arr if isinstance(x, dict) and "t" in x and "text" in x]
            except Exception:
                seg_items = None
        if seg_items is None:
            try:
                u = f"https://api.bilibili.com/x/v2/dm/web/seg.so?type=1&oid={cid}&segment_index={si}"
                raw, _, _ = _http_request(u, {"Referer": "https://www.bilibili.com/"}, timeout=20)
                seg_items = parse_danmaku_seg_proto(raw)
                if seg_path is not None:
                    try:
                        _bili_raw_write_json(seg_path, {"version": 1, "segment": si, "items": seg_items})
                    except OSError:
                        pass
            except Exception as e:
                errs.append(f"seg{si}: {exc_brief(e)}")
                continue
        for d in seg_items:
            all_items.append(d)
            if d.get("vip_colorful"):
                if d.get("dmid"):
                    by_dmid[str(d["dmid"])] = True
                by_txt[(round(float(d["t"]), 1), d.get("text"))] = True
    return by_dmid, by_txt, all_items, ("；".join(errs) if errs else None)


DANMAKU_SPAM_NUM_RE = re.compile(r"^[0-9０-９]+$")


def danmaku_spam_kind(text: str) -> str | None:
    """刷屏分类：纯数字（含全角数字）-> 'numeric'；单字符 -> 'single'；完整文字 -> None。"""
    t = (text or "").strip()
    if not t:
        return None
    if DANMAKU_SPAM_NUM_RE.fullmatch(t) or len(t) == 1:
        return "numeric" if DANMAKU_SPAM_NUM_RE.fullmatch(t) else "single"
    return None


def _danmaku_bucket_stats(arr: list[dict]) -> dict:
    """把一个弹幕分桶拆成：完整文字弹幕计数 + 纯数字/单字符刷屏折叠统计。"""
    text_c: dict[str, int] = {}
    text_f: dict[str, float] = {}
    num_c: dict[str, int] = {}
    num_f: dict[str, float] = {}
    sgl_c: dict[str, int] = {}
    sgl_f: dict[str, float] = {}
    for it in arr:
        t, txt = it["t"], it["text"]
        k = danmaku_spam_kind(txt)
        if k == "numeric":
            num_c[txt] = num_c.get(txt, 0) + 1
            num_f.setdefault(txt, t)
        elif k == "single":
            sgl_c[txt] = sgl_c.get(txt, 0) + 1
            sgl_f.setdefault(txt, t)
        else:
            text_c[txt] = text_c.get(txt, 0) + 1
            text_f.setdefault(txt, t)

    def top_items(counts: dict[str, int], first: dict[str, float], n: int) -> list[dict]:
        return [{"text": k, "count": c, "t": first[k]}
                for k, c in sorted(counts.items(), key=lambda kv: (-kv[1], first[kv[0]]))[:n]]

    def fmt_top(items: list[dict]) -> str:
        return "、".join(f"{x['text']}×{x['count']}" for x in items)

    n_num, n_sgl = sum(num_c.values()), sum(sgl_c.values())
    num_top, sgl_top = top_items(num_c, num_f, 6), top_items(sgl_c, sgl_f, 6)
    parts = []
    if n_num:
        parts.append(f"纯数字刷屏 {n_num} 条：" + fmt_top(num_top[:4]) + ("…" if len(num_top) > 4 else ""))
    if n_sgl:
        parts.append(f"单字符刷屏 {n_sgl} 条：" + fmt_top(sgl_top[:4]) + ("…" if len(sgl_top) > 4 else ""))
    return {
        "total": len(arr),
        "text_count": sum(text_c.values()),
        "top": top_items(text_c, text_f, 8),
        "spam": {
            "numeric": n_num, "single": n_sgl, "total": n_num + n_sgl,
            "numeric_top": num_top, "single_top": sgl_top,
            "summary": "；".join(parts),
        },
    }


def _danmaku_stat_count(meta: dict) -> int | None:
    """B站页面/stat 展示的弹幕数（用于说明接口实际返回条数与页面统计的差异）。"""
    v = meta.get("stat_danmaku")
    if v is None:
        return None
    try:
        return int(v)
    except Exception:
        return None


def _apply_danmaku_stat(dm: dict, meta: dict) -> dict:
    """把页面统计弹幕数写入 danmaku.json，并在接口返回条数偏少时给出统计口径说明。"""
    stat_n = _danmaku_stat_count(meta)
    total = int(dm.get("total") or 0)
    dm["danmaku_stat"] = stat_n
    dm.pop("note", None)
    if stat_n is not None and stat_n != total:
        if stat_n > total:
            dm["note"] = (f"B站页面统计弹幕 {stat_n} 条，comment 接口实际返回 {total} 条：接口仅返回部分弹幕池（非全量），"
                          f"统计口径不同，并非解析丢失；弹幕摘要仅基于已返回的 {total} 条。")
        else:
            dm["note"] = (f"B站页面统计弹幕 {stat_n} 条，comment 接口实际返回 {total} 条（含页面统计未计入的弹幕），"
                          f"统计口径不同；弹幕摘要基于已返回的 {total} 条。")
    return dm


def bili_fetch_danmaku(meta: dict, out_dir: Path) -> dict:
    cid = meta["cid"]
    raw = None
    err = None
    for u in (f"https://comment.bilibili.com/{cid}.xml",
              f"https://api.bilibili.com/x/v1/dm/list.so?oid={cid}"):
        try:
            raw, _, _ = _http_request(u, {"Referer": "https://www.bilibili.com/"}, timeout=20)
            break
        except Exception as e:
            err = e
    if raw is None:
        dm_err = {"version": 3, "total": 0, "window_sec": 0, "windows": [], "top": [], "spam": {}, "items": [],
                  "error": exc_brief(err) if err else "获取失败"}
        return _apply_danmaku_stat(dm_err, meta)
    items = parse_danmaku_xml(raw)
    dur = float(meta.get("page_duration") or meta.get("duration") or 0)
    win = max(30.0, round(dur / 20.0 / 5.0) * 5.0) if dur else 60.0
    buckets: dict[int, list[dict]] = {}
    for it in items:
        buckets.setdefault(int(it["t"] // win), []).append(it)
    windows = []
    for bi in sorted(buckets):
        st = _danmaku_bucket_stats(buckets[bi])
        windows.append({"t0": round(bi * win, 1), "t1": round((bi + 1) * win, 1),
                        "count": st["total"], "text_count": st["text_count"],
                        "spam_count": st["spam"]["total"], "top": st["top"], "spam": st["spam"]})
    # 全片 Top 只保留完整文字弹幕；刷屏单独汇总
    all_st = _danmaku_bucket_stats(items)
    dm = {"version": 3, "total": len(items), "window_sec": win, "windows": windows,
          "top": all_st["top"], "spam": all_st["spam"], "items": items}
    return _apply_danmaku_stat(dm, meta)


def render_danmaku_txt(dm: dict, meta: dict | None = None) -> str:
    lines = ["# B站弹幕摘要（观众评论/吐槽，不是台词或字幕）"]
    stat_n = dm.get("danmaku_stat")
    stat_part = ""
    if stat_n is not None and int(stat_n) != int(dm.get("total") or 0):
        stat_part = f" | 页面统计 {stat_n} 条（接口仅返回部分弹幕池，摘要基于已返回 {dm.get('total', 0)} 条）"
    lines.append(f"视频: {(meta or {}).get('title') or ''} | 共 {dm.get('total', 0)} 条 | 时间窗口 {dm.get('window_sec', 0)}s{stat_part}")
    if dm.get("note"):
        lines.append(f"口径说明: {dm['note']}")
    gspam = dm.get("spam") or {}
    if gspam.get("summary"):
        lines.append(f"全片刷屏折叠: {gspam['summary']}")
    if dm.get("error"):
        lines.append(f"获取失败: {dm['error']}")
    lines.append("")
    lines.append("## 按时间窗口（每段条数 + 完整文字弹幕高频；纯数字/单字符刷屏折叠成一行）")
    for w in dm.get("windows", []):
        tops = " | ".join(x["text"] + (f"×{x['count']}" if x["count"] > 1 else "") for x in w.get("top", [])[:4])
        spam = w.get("spam") or {}
        extra = ""
        if spam.get("total"):
            text_n = w.get("text_count", w.get("count", 0) - spam.get("total", 0))
            extra = f"（完整文字 {text_n} 条）"
        lines.append(f"[{fmt_ts(w['t0'])}–{fmt_ts(w['t1'])}] {w['count']}条{extra}" + (f": {tops}" if tops else ""))
        if spam.get("summary"):
            lines.append(f"  ↳ {spam['summary']}")
    if dm.get("top"):
        lines.append("")
        lines.append("## 高频文字弹幕 Top（已剔除纯数字/单字符刷屏）")
        for x in dm["top"][:20]:
            lines.append(f"[{fmt_ts(x['t'])}] ×{x['count']} {x['text']}")
    return "\n".join(lines) + "\n"


def default_bili_out_dir(tgt: dict) -> Path:
    key = tgt.get("bvid") or f"av{tgt.get('aid')}"
    page = tgt.get("page") or 1
    return Path.cwd() / ".vlm-watch" / f"{key}_p{page}"


def ensure_bili(src: str, out: Path | None = None, max_height: int | None = None, log: bool = True,
                video_codec: str = DEFAULT_VIDEO_CODEC, audio_quality: int = DEFAULT_AUDIO_QUALITY,
                view_data: dict | None = None, shared_video: bool = False,
                refresh_data: bool = False) -> dict:
    """B站一站式准备：元数据 + 弹幕 + 字幕 + 下载视频（主路径 B站官方 API，备用 yt-dlp）。
    shared_video=True（档位模式）：源视频写 ~/.vlm-watch/cache/videos；
    起元数据/弹幕/字幕写 ~/.vlm-watch/cache/bili/<BV>_p<page>/ 共享，各档位/各 --out 复用；
    refresh_data=True 强制重取元数据。旧模式仍写 out 目录（兼容）。返回 {out, meta, video, subtitle, danmaku}。"""
    tgt = parse_bili_input(src)
    out = Path(out).expanduser().resolve() if out else default_bili_out_dir(tgt)
    out.mkdir(parents=True, exist_ok=True)
    register_artifact(out, category="output", kind="dir")
    dl = out / "downloads"
    meta_path = out / "bili_meta.json"
    if not shared_video:
        dl.mkdir(parents=True, exist_ok=True)
    cached_meta: dict = {}
    if meta_path.exists():
        try:
            cached_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if not isinstance(cached_meta, dict):
                cached_meta = {}
        except Exception:
            cached_meta = {}
    # 裸 BV/av 号（未带 ?p=）配合同一个已有 --out：沿用该目录已解析过的分P，避免误取第 1P
    if tgt.get("page") is None and cached_meta.get("bvid") == tgt.get("bvid") and cached_meta.get("page"):
        tgt["page"] = int(cached_meta["page"])
    if tgt.get("page") is None:
        hint_page = _bili_out_page_hint(out, tgt)
        if hint_page:
            tgt["page"] = int(hint_page)
    raw_key = tgt.get("bvid") or (f"av{tgt['aid']}" if tgt.get("aid") is not None else None)
    raw_page = tgt.get("page") or 1
    raw_dir = bili_raw_cache_dir(raw_key, raw_page)
    raw_meta_path = raw_dir / "meta.json"
    raw_meta = _bili_raw_read_meta(raw_key, raw_page)
    cached_any: dict = raw_meta if raw_meta else (
        cached_meta if (cached_meta.get("cid") or cached_meta.get("bvid")) else {})
    # 元数据：优先共享原始缓存；--refresh-data / 无缓存 / 传入 view_data 时请求 API
    meta = None
    if view_data is not None:
        meta = bili_meta_from_view(view_data, tgt.get("page") or 1, src, start_sec=tgt.get("start_sec"))
        meta["data_cache"] = {"source": "api", "refreshed": True,
                              "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    elif refresh_data or not cached_any:
        try:
            data = bili_view(tgt)
            meta = bili_meta_from_view(data, tgt.get("page") or 1, src, start_sec=tgt.get("start_sec"))
            meta["data_cache"] = {"source": "api", "refreshed": True,
                                  "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        except Exception as e:
            if cached_any.get("cid"):
                meta = dict(cached_any)
                meta["data_cache"] = {"source": "cache", "refreshed": False,
                                      "api_error": exc_brief(e),
                                      "path": str(raw_meta_path) if raw_meta else str(meta_path)}
                if log:
                    print(f"警告：B站元数据接口失败（{exc_brief(e)}），使用已缓存的元数据继续", file=sys.stderr)
            else:
                raise
    else:
        meta = dict(cached_any)
        meta["data_cache"] = {"source": "cache", "refreshed": False,
                              "path": str(raw_meta_path) if raw_meta else str(meta_path)}
    meta = _bili_refresh_loaded_meta(meta, src, tgt.get("start_sec"))
    if log and meta.get("start_sec") and tgt.get("start_sec") is not None:
        print(f"检测到链接空降时间点 t={float(meta['start_sec']):g}s（{fmt_ts(float(meta['start_sec']))}），"
              f"自动抽帧将优先包含该时刻", file=sys.stderr)
    prev_meta = raw_meta if raw_meta else cached_meta
    stem = f"{meta['bvid']}_p{meta['page']}"
    cap = min(int(max_height or _default_max_height()), MAX_SOURCE_HEIGHT)
    codec = (video_codec or DEFAULT_VIDEO_CODEC).lower()
    aq = int(audio_quality or DEFAULT_AUDIO_QUALITY)
    cache_stem = None
    cache_meta_path = None
    if shared_video:
        vdir = bili_video_cache_dir()
        vdir.mkdir(parents=True, exist_ok=True)
        raw_dir.mkdir(parents=True, exist_ok=True)
        cache_stem = _bili_cache_stem(meta, cap, codec, aq)
        video_path = vdir / f"{cache_stem}.mp4"
        # 字幕独立于清晰度，统一存 cache/bili/<BV>_p<page>/subtitle.srt
        srt_dir, srt_name = raw_dir, "subtitle.srt"
        old_srt = vdir / f"{cache_stem}.srt"
        if not (srt_dir / srt_name).exists() and old_srt.exists() and old_srt.stat().st_size > 0:
            try:
                shutil.copy2(old_srt, srt_dir / srt_name)
            except OSError:
                pass
        cache_meta_path = vdir / f"{cache_stem}.json"
    else:
        vdir = None
        video_path = dl / f"{stem}.mp4"
        srt_dir, srt_name = dl, f"{stem}.srt"
    srt = srt_dir / srt_name
    if not (video_path.exists() and video_path.stat().st_size > 100_000):
        try:
            info = bili_download_video(meta, out, max_height=cap, video_codec=codec, audio_quality=aq,
                                       dl_dir=(vdir if shared_video else None),
                                       cache_stem=(cache_stem if shared_video else None))
            meta["download"] = {"source": info.get("source"), "width": info.get("width"),
                                "height": info.get("height"), "video_codec": info.get("video_codec"),
                                "video_codecid": info.get("video_codecid"), "audio_quality": info.get("audio_quality"),
                                "audio_id": info.get("audio_id"), "audio_bandwidth": info.get("audio_bandwidth")}
            if shared_video:
                meta["download"].update({"shared_cache": True, "cache_key": cache_stem,
                                         "height_cap": cap, "path": str(video_path), "reused": False})
                cache_meta_path.write_text(json.dumps(meta["download"], ensure_ascii=False, indent=1), encoding="utf-8")
                register_artifact(cache_meta_path, category="cache", kind="file", command="bili")
                register_artifact(video_path, category="cache", kind="file", command="bili")
        except Exception as e1:
            if log:
                print(f"B站直连下载失败（{exc_brief(e1)}）；尝试 yt-dlp 备用路径…", file=sys.stderr)
            try:
                tdl = None
                if shared_video:
                    tdl = _watch_home() / "tmp" / f"ytdlp_{uuid.uuid4().hex[:8]}"
                    tdl.mkdir(parents=True, exist_ok=True)
                try:
                    vp = download_url(src, (tdl if shared_video else out),
                                      max_height=cap, video_codec=codec, audio_quality=aq)
                    if vp.resolve() != video_path.resolve():
                        video_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(vp), str(video_path))
                finally:
                    if tdl is not None:
                        shutil.rmtree(tdl, ignore_errors=True)
                meta["download"] = {"source": "yt-dlp"}
                if shared_video:
                    meta["download"].update({"shared_cache": True, "cache_key": cache_stem,
                                             "height_cap": cap, "path": str(video_path), "reused": False})
                    cache_meta_path.write_text(json.dumps(meta["download"], ensure_ascii=False, indent=1), encoding="utf-8")
                    register_artifact(cache_meta_path, category="cache", kind="file", command="bili")
                    register_artifact(video_path, category="cache", kind="file", command="bili")
            except Exception as e2:
                raise RuntimeError(f"B站视频下载失败：\n  ① B站直连 API：{e1}\n  ② yt-dlp 备用：{e2}") from e2
    elif shared_video:
        cached_dl: dict = {}
        if cache_meta_path.exists():
            try:
                cached_dl = json.loads(cache_meta_path.read_text(encoding="utf-8"))
                if not isinstance(cached_dl, dict):
                    cached_dl = {}
            except Exception:
                cached_dl = {}
        if not cached_dl:
            cached_dl = dict(cached_meta.get("download") or {"source": "cache"})
        cached_dl.update({"shared_cache": True, "cache_key": cache_stem, "height_cap": cap,
                          "path": str(video_path), "reused": True})
        cached_dl.setdefault("source", "cache")
        meta["download"] = cached_dl
        if not cache_meta_path.exists():
            try:
                cache_meta_path.write_text(json.dumps(meta["download"], ensure_ascii=False, indent=1), encoding="utf-8")
                register_artifact(cache_meta_path, category="cache", kind="file", command="bili")
            except OSError:
                pass
        register_artifact(video_path, category="cache", kind="file", command="bili")
    elif not meta.get("download"):
        meta["download"] = cached_meta.get("download") or {"source": "cache"}
    meta["video_path"] = str(video_path)
    # 字幕：已有同名 .srt 就解析复用（并重新清洗旧缓存）；否则走 B站接口（带 Cookie）
    segs: list[dict] = []
    if srt.exists() and srt.stat().st_size > 0:
        raw_cached = parse_subtitle(srt.read_text(encoding="utf-8", errors="replace"))
        dur_cached = meta.get("page_duration") or meta.get("duration")
        cached_segs, cached_stats = clean_subtitle_segs(raw_cached, dur_cached)
        prev = prev_meta.get("subtitle") or meta.get("subtitle") or {}
        if cached_segs:
            segs = cached_segs
            sub_info = {"available": True, "lan": prev.get("lan"), "lan_doc": prev.get("lan_doc"),
                        "count": len(segs), "file": str(srt), "reason": None, "state": "ok",
                        "source": "bilibili-ai", "raw_count": len(raw_cached), "cleaning": cached_stats,
                        "duration_used": dur_cached}
            if cached_stats.get("merged") or cached_stats.get("music_removed") or cached_stats.get("out_of_range"):
                write_srt(srt, segs)
        elif cached_stats.get("music_only"):
            try:
                srt.unlink(missing_ok=True)
            except OSError:
                pass
            sub_info = {"available": False, "lan": prev.get("lan"), "lan_doc": prev.get("lan_doc"),
                        "count": 0, "file": None, "reason": "仅背景音乐，无可转写语音", "state": "music_only",
                        "source": "bilibili-ai", "raw_count": len(raw_cached), "cleaning": cached_stats,
                        "duration_used": dur_cached}
        else:
            try:
                srt.unlink(missing_ok=True)
            except OSError:
                pass
            segs, sub_info = bili_fetch_subs(meta, out, srt_dir=srt_dir, srt_name=srt_name)
    else:
        segs, sub_info = bili_fetch_subs(meta, out, srt_dir=srt_dir, srt_name=srt_name)
    meta["subtitle"] = sub_info
    if shared_video and srt.exists() and srt.stat().st_size > 0:
        register_artifact(srt, category="cache", kind="file", command="bili")
    # 弹幕（匿名可取）；旧版缓存（无刷屏过滤 version<2）自动重取
    # 档位共享模式写 cache/bili/<BV>_p<page>/danmaku.json；不再写 <out>/danmaku.{json,txt}
    dm_path = (raw_dir / "danmaku.json") if shared_video else (out / "danmaku.json")
    dm = None
    if dm_path.exists():
        try:
            dm = json.loads(dm_path.read_text(encoding="utf-8"))
            if not isinstance(dm, dict) or int(dm.get("version") or 1) < 3 or not dm.get("items"):
                dm = None
        except Exception:
            dm = None
    if dm is None:
        dm = bili_fetch_danmaku(meta, raw_dir if shared_video else out)
    dm = _apply_danmaku_stat(dm, meta)
    if shared_video:
        _bili_raw_write_json(dm_path, dm)
    else:
        dm_path.write_text(json.dumps(dm, ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "danmaku.txt").write_text(render_danmaku_txt(dm, meta), encoding="utf-8")
    meta["danmaku"] = {"total": dm.get("total", 0), "window_sec": dm.get("window_sec", 0),
                       "stat": dm.get("danmaku_stat"), "note": dm.get("note")}
    if shared_video:
        dc = meta.get("data_cache") if isinstance(meta.get("data_cache"), dict) else {}
        dc["path"] = str(raw_meta_path)
        meta["data_cache"] = dc
        _bili_raw_write_json(raw_meta_path, meta)
        register_artifact(raw_dir, category="cache", kind="dir", command="bili", note="B站原始数据缓存")
        enforce_cache_quota(protect={str(video_path), str(srt), str(dm_path), str(raw_meta_path)})
    else:
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"out": out, "meta": meta, "video": video_path, "subtitle": sub_info, "danmaku": dm}


def load_bili_extra(out: Path) -> dict | None:
    """读取工作目录中的 B站信息（bili_meta.json + danmaku.json），拼成写进 manifest 的 bilibili 段。"""
    mp = out / "bili_meta.json"
    if not mp.exists():
        return None
    try:
        meta = json.loads(mp.read_text(encoding="utf-8"))
    except Exception:
        return None
    dm = {}
    dp = out / "danmaku.json"
    if dp.exists():
        try:
            dm = json.loads(dp.read_text(encoding="utf-8"))
        except Exception:
            dm = {}
    meta = {k: meta.get(k) for k in ("bvid", "aid", "cid", "page", "pages", "part", "title", "uploader",
                                      "duration", "page_duration", "desc", "url", "cover", "start_sec",
                                      "download", "subtitle", "danmaku", "pubdate", "view", "like",
                                      "stat_danmaku")}
    return {"meta": meta, "danmaku": {"total": dm.get("total", 0), "window_sec": dm.get("window_sec", 0),
                                      "stat": dm.get("danmaku_stat"),
                                      "note": dm.get("note"),
                                      "windows": dm.get("windows", []),
                                      "spam": dm.get("spam") or {}}}


def fmt_count(n) -> str:
    try:
        return f"{int(n):,}"
    except Exception:
        return str(n)


def bili_pubdate_str(meta: dict) -> str | None:
    v = meta.get("pubdate")
    if v is None or v == "":
        return None
    try:
        return time.strftime("%Y-%m-%d", time.localtime(int(v)))
    except Exception:
        return str(v)


def bili_meta_line(meta: dict) -> str:
    """B站信息行：标题只出现一次；播放/点赞/发布时间补全；单 P 且分 P 名与标题相同时不重复显示。"""
    title = (meta.get("title") or "").strip()
    part = (meta.get("part") or "").strip()
    parts = [f"B站: {title}"]
    if meta.get("uploader"):
        parts.append(f"UP主 {meta['uploader']}")
    try:
        pages = int(meta.get("pages") or 1)
    except Exception:
        pages = 1
    if pages > 1:
        pno = meta.get("page") or 1
        parts.append(f"分P {pno}/{pages}" + (f"「{part}」" if part and part != title else ""))
    elif part and part != title:
        parts.append(f"分P {meta.get('page') or 1}/{pages}「{part}」")
    bits = []
    pub = bili_pubdate_str(meta)
    if pub:
        bits.append(f"发布 {pub}")
    if meta.get("view") is not None:
        bits.append(f"播放 {fmt_count(meta.get('view'))}")
    if meta.get("like") is not None:
        bits.append(f"点赞 {fmt_count(meta.get('like'))}")
    if bits:
        parts.append(" · ".join(bits))
    return " | ".join(parts)


def resolve_video(src: str, out: Path | None = None) -> Path:
    """视频参数：B站链接/编号 -> B站直连(API→yt-dlp)；其它 http(s) -> yt-dlp；本地路径 -> 文件。"""
    if is_bili_input(src):
        return ensure_bili(src, out)["video"].resolve()
    if src.startswith("http://") or src.startswith("https://"):
        return download_url(src, out).resolve()
    p = Path(src).expanduser()
    if not p.exists():
        raise FileNotFoundError(f"视频文件不存在: {p}")
    return p.resolve()


def find_font(cjk: bool = False) -> str | None:
    env = os.environ.get("VLM_WATCH_FONT")
    if env and Path(env).exists():
        return env
    if cjk:
        cjk_cands = (
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\simsun.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        )
        for cand in cjk_cands:
            if Path(cand).exists():
                return cand
    for cand in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if Path(cand).exists():
            return cand
    return None


def _drawtext_font_filter(cjk: bool = False) -> str:
    """构造 ffmpeg drawtext 的 fontfile 选项。
    Windows 盘符冒号需转义，且整个 fontfile 值用单引号包住；否则 ffmpeg 9.x 会把
    `fontfile=C\\:/Windows/...` 解析成 `No option name near '/Windows/...'` 并导致标签静默丢失。"""
    font = find_font(cjk=cjk)
    if not font:
        return ""
    p = font.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    return "fontfile='" + p + "':"


_TILE_LABEL_WARNED = False


def _warn_tile_label(msg: str) -> None:
    global _TILE_LABEL_WARNED
    if not _TILE_LABEL_WARNED:
        _TILE_LABEL_WARNED = True
        print(f"警告：{msg}", file=sys.stderr)


def fmt_ts(t: float) -> str:
    """秒 -> mm:ss.s（超过 1 小时为 hh:mm:ss.s）；先按 0.1s 四舍五入再分解，避免 09:60.0 非法进位。"""
    tenths = int(round(max(0.0, float(t)) * 10))
    h, rem = divmod(tenths, 36000)
    m, rem = divmod(rem, 600)
    s = rem / 10.0
    if h:
        return f"{h:d}:{m:02d}:{s:04.1f}"
    return f"{m:02d}:{s:04.1f}"


def _ts_to_sec(m: re.Match) -> float:
    h, mi, s, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
    frac = int(ms.ljust(3, "0")[:3]) / 1000.0
    return h * 3600 + mi * 60 + s + frac


# --------------------------------------------------------------------------- #
# 探测
# --------------------------------------------------------------------------- #

def probe_video(video: Path) -> dict:
    cmd = [_tool("ffprobe"), "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(video)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("ffprobe 失败: " + r.stderr.decode("utf-8", "replace")[:400])
    data = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    if v is None:
        raise RuntimeError("没有找到视频流")
    dur = float(fmt.get("duration") or v.get("duration") or 0)
    fps = 0.0
    try:
        a, b = (v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1").split("/")
        fps = round(float(a) / float(b), 3) if float(b) else 0.0
    except Exception:
        pass
    sidecar = None
    cands = [video.with_suffix(".srt"), video.with_suffix(".vtt")]
    cands += sorted(video.parent.glob(video.stem + ".*.srt"))
    cands += sorted(video.parent.glob(video.stem + ".*.vtt"))
    for c in cands:
        if c.exists():
            sidecar = str(c)
            break
    return {
        "path": str(video),
        "name": video.name,
        "duration": round(dur, 3),
        "fps": fps,
        "width": int(v.get("width") or 0),
        "height": int(v.get("height") or 0),
        "video_codec": v.get("codec_name"),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "subtitle_streams": sum(1 for s in streams if s.get("codec_type") == "subtitle"),
        "sidecar_subtitle": sidecar,
    }


def default_out_dir(video: Path) -> Path:
    try:
        st = video.stat()
        key = f"{video.resolve()}|{st.st_size}|{int(st.st_mtime)}"
    except OSError:
        key = str(video)
    vid = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    return Path.cwd() / ".vlm-watch" / f"{video.stem}-{vid}"


# --------------------------------------------------------------------------- #
# 扫描 + 变化分 + 选帧
# --------------------------------------------------------------------------- #

def _page_sig(buf: bytes) -> bytes:
    """中央区域（x 4..59, y 4..27）4x4 块平均灰度缩略图 14x6=84 字节：判断是否同一页/同一画面。"""
    out = bytearray()
    for yb in range(4, 28, 4):
        for xb in range(4, 60, 4):
            s = 0
            for y in range(yb, yb + 4):
                off = (y * SCAN_W + xb) * 3
                for k in range(4):
                    j = off + k * 3
                    s += buf[j] + buf[j + 1] + buf[j + 2]
            out.append(s // (16 * 3))
    return bytes(out)


def _band_sig(buf: bytes) -> bytes:
    """底部字幕带（y 29/31/33/35，x 隔列采样）32x4=128 字节灰度缩略图：判断字幕条是否换了一句。"""
    out = bytearray()
    for y in (29, 31, 33, 35):
        base = y * SCAN_W * 3
        for x in range(1, SCAN_W, 2):
            j = base + x * 3
            out.append((buf[j] + buf[j + 1] + buf[j + 2]) // 3)
    return bytes(out)


def _sig_mad(a: bytes, b: bytes) -> float:
    if not a or not b or len(a) != len(b):
        return 255.0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def _text_stats(buf: bytes) -> tuple[float, float, float, float]:
    """主画面（rows 0..27）的亮度均值 / 平均饱和度 / 水平锐边密度 / 亮像素占比。
    用于识别“浅色底 + 密集小字”的幻灯片/报表/文字页（高文本密度）。"""
    n = 28 * SCAN_W
    g = [0] * n
    lum = sat = 0
    bright = 0
    for i in range(n):
        r = buf[i * 3]
        gg = buf[i * 3 + 1]
        b = buf[i * 3 + 2]
        v = (r * 299 + gg * 587 + b * 114) // 1000
        g[i] = v
        lum += v
        mx = r if r >= gg else gg
        if b > mx:
            mx = b
        mn = r if r <= gg else gg
        if b < mn:
            mn = b
        sat += mx - mn
        if v > 185:
            bright += 1
    edges = 0
    tot = 0
    for y in range(28):
        base = y * SCAN_W
        prev = g[base]
        for x in range(1, SCAN_W):
            cur = g[base + x]
            d = cur - prev
            if d > 28 or d < -28:
                edges += 1
            prev = cur
            tot += 1
    return lum / n, sat / n, edges / max(1, tot), bright / n


def _frame_flash_metrics(buf: bytes) -> dict:
    """扫描帧的亮度/饱和度/黑像素统计（64×36 采样约 1/3 像素），供闪光帧与无效帧判定共用。"""
    n_pix = SCAN_W * SCAN_H
    step = 3  # 64*36 像素中采样约 1/3，步长与宽度互质以覆盖各列
    samples = 0
    active = 0
    lum_sum = lum_sq = sat_sum = 0
    all_lum_sum = 0
    black_cnt = 0
    white_cnt = 0
    for p in range(0, n_pix, step):
        j = p * 3
        r = buf[j]
        g = buf[j + 1]
        b = buf[j + 2]
        v = (r * 299 + g * 587 + b * 114) // 1000
        samples += 1
        all_lum_sum += v
        if v < FLASH_DARK_CUT:
            black_cnt += 1
            continue
        mx = r if r >= g else g
        if b > mx:
            mx = b
        mn = r if r <= g else g
        if b < mn:
            mn = b
        sat = mx - mn
        active += 1
        lum_sum += v
        lum_sq += v * v
        sat_sum += sat
        if v >= FLASH_WHITE_LUM and sat <= FLASH_WHITE_SAT:
            white_cnt += 1
    if not samples:
        return {"samples": 0, "active": 0, "active_frac": 0.0, "all_mean_lum": 0.0,
                "black_frac": 0.0, "mean_lum": 0.0, "std_lum": 0.0, "mean_sat": 0.0, "white_frac": 0.0}
    active_frac = active / float(samples)
    if active:
        mean_lum = lum_sum / active
        var = max(0.0, lum_sq / active - mean_lum * mean_lum)
        std_lum = var ** 0.5
        mean_sat = sat_sum / active
        white_frac = white_cnt / float(active)
    else:
        mean_lum = std_lum = mean_sat = white_frac = 0.0
    return {
        "samples": samples, "active": active, "active_frac": active_frac,
        "all_mean_lum": all_lum_sum / float(samples), "black_frac": black_cnt / float(samples),
        "mean_lum": mean_lum, "std_lum": std_lum, "mean_sat": mean_sat, "white_frac": white_frac,
    }


def _is_solid_flash_metrics(m: dict) -> bool:
    if not m.get("active") or float(m.get("active_frac") or 0.0) < 0.25:
        return False
    mean_lum = float(m["mean_lum"])
    std_lum = float(m["std_lum"])
    mean_sat = float(m["mean_sat"])
    white_frac = float(m["white_frac"])
    white_flash = (
        (mean_lum >= FLASH_WHITE_ACTIVE_LUM and std_lum <= FLASH_WHITE_ACTIVE_STD
         and white_frac >= FLASH_WHITE_FRAC)
        or (mean_lum >= FLASH_WHITE_LUM and std_lum <= FLASH_LOW_STD and mean_sat <= FLASH_WHITE_SAT)
    )
    color_flash = std_lum <= FLASH_LOW_STD and mean_sat >= FLASH_COLOR_SAT
    return bool(white_flash or color_flash)


def _blank_kind_from_metrics(m: dict) -> int:
    """无效帧判定：1=黑场/淡入黑帧，2=过曝/持续白闪帧，0=有效画面。
    与短时闪光帧过滤互补：持续较久的纯黑开场/爆白过场也会被剔除，不占 start/候选帧配额。"""
    if not m.get("samples"):
        return 0
    if float(m["all_mean_lum"]) <= BLANK_BLACK_MEAN_LUM and float(m["black_frac"]) >= BLANK_BLACK_FRAC:
        return 1
    if float(m["active_frac"]) >= 0.5:
        if ((float(m["mean_lum"]) >= BLANK_WHITE_MEAN_LUM and float(m["std_lum"]) <= BLANK_WHITE_STD_LUM
             and float(m["mean_sat"]) <= BLANK_WHITE_MEAN_SAT and float(m["white_frac"]) >= BLANK_WHITE_WHITE_FRAC)
                or (float(m["mean_lum"]) >= 240.0 and float(m["std_lum"]) <= 20.0)):
            return 2
    return 0


def _solid_flash_frame(buf: bytes) -> bool:
    """判断扫描帧是否近乎纯白/纯色：自动忽略黑边/黑场（亮度 < FLASH_DARK_CUT），
    在有效画面上统计亮度均值/标准差、平均饱和度与近白像素占比。
    - 纯白闪光：有效画面平均亮度高、近白像素占比高且亮度方差低（容忍 HUD/水印/少量暗部）；
    - 纯色闪光：有效画面低方差且高饱和（如纯红/纯绿/纯蓝转场）。
    只用于识别短时爆闪/纯色转场，是否过滤还要看 run 长度（见 scan_video 的 flash_flags）。"""
    return _is_solid_flash_metrics(_frame_flash_metrics(buf))


def _flash_flags_from_solid(solid_like: list[bool], scan_fps: float,
                           max_sec: float = FLASH_MAX_SEC) -> list[bool]:
    """把“短时连续纯白/纯色”的帧标为闪光过渡帧；整段纯色画面（如纯色标题页）不误杀。
    max_sec <= 0 时关闭过滤（返回全 False）。"""
    flags = [False] * len(solid_like)
    if max_sec <= 0:
        return flags
    max_flash_frames = max(1, int(max_sec * scan_fps))
    k = 0
    while k < len(solid_like):
        if not solid_like[k]:
            k += 1
            continue
        j = k
        while j < len(solid_like) and solid_like[j]:
            j += 1
        run_len = j - k
        if run_len <= max_flash_frames and len(solid_like) > run_len:
            for q in range(k, j):
                flags[q] = True
        k = j
    return flags


def scan_video(video: Path, scan_fps: float, start: float | None = None,
               dur: float | None = None, flash_max_sec: float = FLASH_MAX_SEC) -> dict:
    """一次解码同时得到：
    - scores: 全画面亮度归一的 RGB 平均绝对差（cut/积分/兜底沿用，0–255 口径）
    - main_scores / sub_scores: 主画面（rows 0..25）与底部字幕带（rows 26..35）各自的 MAD
    - page_sigs: 每帧中央区域灰度缩略图（同页去重）
    - band_sigs: 每帧底部字幕带灰度缩略图（字幕是否换句）
    - text: 高文本密度画面检测统计（每 ~1 秒抽 1 帧）
    """
    n = SCAN_W * SCAN_H * 3
    row_b = SCAN_W * 3
    main_b = 26 * row_b
    sub_b = n - main_b
    vf = f"fps={scan_fps},scale={SCAN_W}:{SCAN_H}:flags=area"
    cmd = [_tool("ffmpeg"), "-v", "error", "-nostdin"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    if dur is not None:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", str(video), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    scores: list[float] = []
    main_mads: list[float] = []
    sub_mads: list[float] = []
    page_sigs: list[bytes] = []
    band_sigs: list[bytes] = []
    solid_like: list[bool] = []
    blank_kinds: list[int] = []
    text_samples: list[bool] = []
    prev = None
    text_stride = max(1, int(round(scan_fps)))
    text_hits = 0
    idx = 0
    try:
        while True:
            buf = proc.stdout.read(n)
            if len(buf) < n:
                break
            if prev is None:
                raw = mraw = sraw = 0.0
            else:
                s = 0
                for a, b in zip(buf, prev):
                    s += a - b if a >= b else b - a
                raw = s / n
                ms = 0
                for a, b in zip(buf[:main_b], prev[:main_b]):
                    ms += a - b if a >= b else b - a
                mraw = ms / main_b
                ss = 0
                for a, b in zip(buf[main_b:], prev[main_b:]):
                    ss += a - b if a >= b else b - a
                sraw = ss / sub_b
            mean_v = sum(buf) / n
            gain_full = min(1.85, max(1.0, 96.0 / max(40.0, mean_v))) if raw >= 2.0 else 1.0
            scores.append(raw * gain_full if raw >= 2.0 else raw)
            gain = min(1.85, max(1.0, 96.0 / max(40.0, mean_v)))
            main_mads.append(mraw * gain if mraw >= 1.5 else mraw)
            sub_mads.append(sraw * gain if sraw >= 1.5 else sraw)
            page_sigs.append(_page_sig(buf))
            band_sigs.append(_band_sig(buf))
            fmet = _frame_flash_metrics(buf)
            solid_like.append(_is_solid_flash_metrics(fmet))
            blank_kinds.append(_blank_kind_from_metrics(fmet))
            if idx % text_stride == 0:
                lum, sat, edge, bright = _text_stats(buf)
                hit = ((bright >= 0.45 and sat <= 50 and edge >= 0.07)
                       or (bright >= 0.30 and sat <= 40 and edge >= 0.12))
                text_samples.append(bool(hit))
                if hit:
                    text_hits += 1
            prev = buf
            idx += 1
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass
        try:
            proc.terminate()
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
    sampled = len(text_samples)
    ratio = (text_hits / sampled) if sampled else 0.0
    heavy = bool(sampled > 0 and ratio >= TEXT_HEAVY_RATIO and text_hits >= min(3, sampled))
    # 运动强度：用于 LEAN 下区分“文字/静态页→eco 多帧小格”与“高运动低文本→low/standard”
    motion_vals = scores[1:] if len(scores) > 1 else scores
    motion_mean = (sum(motion_vals) / len(motion_vals)) if motion_vals else 0.0
    motion_active_ratio = (sum(1 for v in motion_vals if v >= 8.0) / len(motion_vals)) if motion_vals else 0.0
    # 只把“短时连续”的纯白/纯色帧标为闪光帧（通常 1–5 帧）；整段纯色画面（如纯色标题页）不误杀
    flash_flags = _flash_flags_from_solid(solid_like, scan_fps, max_sec=flash_max_sec)
    return {
        "scores": scores, "main_scores": main_mads, "sub_scores": sub_mads,
        "page_sigs": page_sigs, "band_sigs": band_sigs, "text_samples": text_samples,
        "flash_flags": flash_flags, "flash_total": sum(1 for x in flash_flags if x),
        "blank_kinds": blank_kinds,
        "blank_black_total": sum(1 for x in blank_kinds if x == 1),
        "blank_white_total": sum(1 for x in blank_kinds if x == 2),
        "motion": {"mean": round(motion_mean, 2), "active_ratio": round(motion_active_ratio, 3),
                   "threshold": 8.0, "sampled": len(motion_vals)},
        "text": {"sampled": sampled, "text_like": text_hits, "ratio": round(ratio, 3), "heavy": heavy,
                 "note": "浅色底 + 低饱和 + 密集锐边（幻灯片/报表/文字页）占比"},
    }


def scan_scores(video: Path, scan_fps: float, start: float | None = None,
                dur: float | None = None) -> list[float]:
    """兼容旧接口：只返回全画面分数序列。"""
    return scan_video(video, scan_fps, start=start, dur=dur)["scores"]


def uniform_sample_cands(cand: list[dict], max_frames: int) -> list[dict]:
    """超出上限时按全片均匀抽样（保留首尾），不是只看开头。"""
    if max_frames and len(cand) > max_frames:
        n = len(cand)
        if max_frames > 1:
            keep = sorted({int(round(k * (n - 1) / (max_frames - 1))) for k in range(max_frames)})
        else:
            keep = [0]
        return [cand[i] for i in keep]
    return list(cand)


def information_sample_cands(cand: list[dict], max_frames: int, duration: float = 0.0,
                             scan: dict | None = None, scan_fps: float = 12.0) -> list[dict]:
    """总览选帧：按时间分桶保证覆盖，每桶选信息量最高候选（切点/高分/字幕更新/文字页优先）。"""
    if not cand or not max_frames or max_frames <= 0 or len(cand) <= max_frames:
        return list(cand)
    span = max(float(duration or 0.0), max(float(c.get("t") or 0.0) for c in cand) + 1e-3, 1.0)
    tsamples = (scan or {}).get("text_samples") or []
    sample_sec = max(1, int(round(scan_fps))) / float(scan_fps)

    def _text_like(t: float) -> bool:
        if not tsamples:
            return False
        si = max(0, min(len(tsamples) - 1, int(t / sample_sec)))
        return bool(tsamples[si])

    def _info(c: dict) -> float:
        kind_w = {"jump": 20.0, "start": 6.0, "cut": 4.0, "integral": 2.5, "floor": 1.0}.get(str(c.get("kind")), 1.0)
        s = kind_w + min(12.0, abs(float(c.get("score") or 0.0)) / 2.0)
        s += 1.5 * len(c.get("subtitle_updates") or [])
        s += min(3.0, 0.5 * len(c.get("merged") or []))
        if _text_like(float(c.get("t") or 0.0)):
            s += 2.0
        return s

    nb = max(1, int(max_frames))
    buckets: list[list[tuple[float, int, dict]]] = [[] for _ in range(nb)]
    for pos, c in enumerate(cand):
        t = max(0.0, min(span - 1e-6, float(c.get("t") or 0.0)))
        bi = min(nb - 1, int(t / span * nb))
        buckets[bi].append((_info(c), -pos, c))
    picked_pos: set[int] = set()
    picks: list[dict] = []
    for bucket in buckets:
        if not bucket:
            continue
        best = max(bucket, key=lambda x: (x[0], x[1]))
        c = best[2]
        pos = -best[1]
        picks.append(c)
        picked_pos.add(pos)
    if len(picks) < nb:
        rest = sorted((( _info(c), -pos, pos, c) for pos, c in enumerate(cand) if pos not in picked_pos),
                      key=lambda x: (x[0], x[1]), reverse=True)
        for _sc, _neg, pos, c in rest[: nb - len(picks)]:
            picks.append(c)
            picked_pos.add(pos)
    # 首帧（start）尽量保留，避免开场画面完全缺失
    if cand[0].get("kind") == "start" and 0 not in picked_pos:
        if len(picks) >= nb:
            victim = min(range(len(picks)), key=lambda k: _info(picks[k]))
            picks.pop(victim)
        picks.append(cand[0])
    seen: set[int] = set()
    out: list[dict] = []
    for c in sorted(picks, key=lambda x: float(x.get("t") or 0.0)):
        key = id(c)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out[:max_frames]


def detect_subtitle_events(sub_scores: list[float], main_scores: list[float], scan_fps: float,
                           offset: float = 0.0) -> list[dict]:
    """静态画面字幕通道（旧口径）：主画面基本静止、但底部字幕带发生明显变化 -> 记一条字幕事件。"""
    events: list[dict] = []
    if not sub_scores or not main_scores:
        return events
    n = min(len(sub_scores), len(main_scores))
    gap = max(1, int(round(SUB_MIN_GAP_SEC * scan_fps)))
    last = -10 ** 9
    for i in range(1, n):
        if sub_scores[i] >= SUB_BAND_THRESHOLD and main_scores[i] < SUB_MAIN_STATIC and i - last >= gap:
            events.append({"i": i, "t": round(offset + i / scan_fps, 3), "score": round(sub_scores[i], 2)})
            last = i
    return events


def effective_floor_sec(preset: str, duration: float) -> float:
    """兜底间隔：scene 预设遇短视频（< floor_sec）时压到 duration/3，保证至少 3 帧而非退化单帧。"""
    p = PRESETS[preset]
    fs = float(p["floor_sec"])
    try:
        dur = float(duration or 0)
    except Exception:
        dur = 0.0
    if preset == "scene" and dur > 0 and dur < fs:
        return round(min(fs, max(1.0, dur / 3.0)), 3)
    return fs


def _fmt_sec_effective(configured: float, effective: float | None = None) -> str:
    """显示配置秒数；若扫描帧量化后实际间隔不同，追加“（实际 Xs）”。"""
    s = f"{float(configured):g}s"
    if effective is not None:
        eff = float(effective)
        if eff > 0 and abs(eff - float(configured)) > 1e-6:
            s += f"（实际 {eff:g}s）"
    return s


def _oversample_param_warnings(preset: str, min_gap_sec: float, min_gap_explicit: bool,
                               scene_cut_gap_sec: float, scene_cut_gap_explicit: bool) -> list[str]:
    """显式传入对当前预设不生效的参数时给出提示，避免误以为参数未生效。"""
    out: list[str] = []
    if preset == "scene" and min_gap_explicit:
        out.append(f"--min-gap {float(min_gap_sec):g}s 对当前预设 scene 不生效（--min-gap 仅作用于非 scene 预设；scene 请用 --scene-cut-gap）")
    if preset != "scene" and scene_cut_gap_explicit:
        out.append(f"--scene-cut-gap {float(scene_cut_gap_sec):g}s 对当前预设 {preset} 不生效（--scene-cut-gap 仅用于 scene 预设；非 scene 请用 --min-gap）")
    return out


def select_frames(scores: list[float], scan_fps: float, preset: str,
                  max_frames: int = MAX_FRAMES_DEFAULT,
                  offset: float = 0.0,
                  sub_scores: list[float] | None = None,
                  main_scores: list[float] | None = None,
                  page_sigs: list[bytes] | None = None,
                  band_sigs: list[bytes] | None = None,
                  flash_flags: list[bool] | None = None,
                  stats: dict | None = None,
                  min_gap_sec: float = MIN_KEEP_GAP_SEC,
                  scene_cut_gap_sec: float = SCENE_CUT_GAP_SEC,
                  blank_kinds: list[int] | None = None) -> list[dict]:
    """切点 + 积分 + 兜底 三条判据 + 同页近似去重 + 字幕带变化通道，按时间顺序返回保留帧。

    - 未传 page_sigs 时与旧版完全一致（纯分数选帧，供自检/兼容）。
    - 传了 page_sigs：候选帧与最近 SAME_PAGE_WINDOW_SEC 内已保留帧比较中央缩略图 MAD < SAME_PAGE_MAD
      视为同一页 -> 不重复占帧，记入该帧的 merged；同页期间底部字幕带的变化记入 subtitle_updates。
    - 非 scene 预设下相邻保留帧至少间隔 min_gap_sec（默认 MIN_KEEP_GAP_SEC=0.8s）；积分达到阈值
      但离上一帧太近时不重置积分，继续累积到间隔满足再出帧。flash_flags（由 scan_video 识别）为 True 的
      短时纯白/纯色闪光帧直接跳过，不计入积分也不推进 last_kept。
    - min_gap_sec / scene_cut_gap_sec 可由调用方传入（命令行 --min-gap / --scene-cut-gap），
      传 0 关闭对应间隔约束；scene 预设用 scene_cut_gap_sec（默认 0.4s）限制切点间隔，不施加全局 min_gap。
    - start 帧初始化 last_cut（scene 首个切点也受切点间隔约束）；scene 被切点间隔拦截的候选
      计入 stats["scene_cut_suppressed"]。
    - blank_kinds（1=黑场/淡入黑帧，2=过曝/白闪帧）为无效帧：直接跳过，start 帧取首个非黑/
      非闪光有效帧（开场黑场不再占 #1），并计入 stats["blank_frames_skipped"/"blank_black_skipped"/
      "blank_white_skipped"]。
    """
    p = PRESETS[preset]
    cand: list[dict] = []
    if not scores:
        return cand
    n = len(scores)
    flash_flags = flash_flags or []
    blank_kinds = blank_kinds or []
    min_gap_sec = max(0.0, float(min_gap_sec))
    scene_cut_gap_sec = max(0.0, float(scene_cut_gap_sec))

    def is_flash(i: int) -> bool:
        return bool(i < len(flash_flags) and flash_flags[i])

    def blank_kind(i: int) -> int:
        try:
            return int(blank_kinds[i]) if i < len(blank_kinds) else 0
        except Exception:
            return 0

    def sec_to_frames(sec: float) -> int:
        # 向上取整，保证实际保留间隔不短于用户设置的秒数（0 -> 不限制）
        return 0 if sec <= 0 else max(1, int(math.ceil(sec * scan_fps - 1e-9)))

    if preset == "scene":
        min_keep = 0
        cut_gap = sec_to_frames(scene_cut_gap_sec)
    else:
        min_keep = sec_to_frames(min_gap_sec)
        cut_gap = min_keep
    floor_frames = max(1, int(round(effective_floor_sec(preset, n / float(scan_fps)) * scan_fps)))
    raw_cand: list[dict] = []
    scene_cut_suppressed = 0
    flash_skipped = 0
    blank_skipped = 0
    blank_black_skipped = 0
    blank_white_skipped = 0
    start_i: int | None = None
    for si in range(n):
        if is_flash(si):
            continue
        bk = blank_kind(si)
        if bk:
            blank_skipped += 1
            if bk == 1:
                blank_black_skipped += 1
            else:
                blank_white_skipped += 1
            continue
        start_i = si
        break
    if start_i is not None:
        raw_cand.append({"t": round(offset + start_i / scan_fps, 3), "score": 0.0, "kind": "start", "_i": start_i})
        last_kept = start_i
        # start 帧也作为初始“上一保留切点”，scene 的第一个切点同样受 scene_cut_gap 约束
        last_cut = start_i
    else:
        last_kept = -10 ** 9
        last_cut = -10 ** 9
    gap_suppressed = 0
    acc = 0.0
    for i in range((start_i if start_i is not None else 0) + 1, n):
        s = scores[i]
        nb = max(1.0, ((scores[i - 1] if i > 0 else 0.0) + (scores[i + 1] if i + 1 < n else 0.0)) / 2.0)
        cut_cond = s >= p["cut_abs"] and s > p["cut_ratio"] * nb
        if is_flash(i):
            flash_skipped += 1
            continue
        bk = blank_kind(i)
        if bk:
            blank_skipped += 1
            if bk == 1:
                blank_black_skipped += 1
            else:
                blank_white_skipped += 1
            continue
        if cut_cond:
            gap_ok = (i - last_cut) >= cut_gap
            if min_keep > 0:
                gap_ok = gap_ok and (i - last_kept) >= min_keep
            if gap_ok:
                raw_cand.append({"t": round(offset + i / scan_fps, 3), "score": round(s, 2), "kind": "cut", "_i": i})
                last_kept = i
                last_cut = i
                acc = 0.0
                continue
            if preset == "scene":
                scene_cut_suppressed += 1
            elif min_keep > 0:
                gap_suppressed += 1
        acc += s
        if acc >= p["integral_need"]:
            if min_keep <= 0 or (i - last_kept) >= min_keep:
                raw_cand.append({"t": round(offset + i / scan_fps, 3), "score": round(s, 2), "kind": "integral", "_i": i})
                last_kept = i
                acc = 0.0
            else:
                gap_suppressed += 1
        elif i - last_kept >= floor_frames:
            raw_cand.append({"t": round(offset + i / scan_fps, 3), "score": 0.0, "kind": "floor", "_i": i})
            last_kept = i
            acc = 0.0
    if isinstance(stats, dict):
        stats.update({
            "min_keep_gap_sec": 0.0 if preset == "scene" else round(min_gap_sec, 3),
            "min_keep_gap_effective_sec": 0.0 if min_keep <= 0 else round(min_keep / float(scan_fps), 3),
            "min_keep_gap_frames": min_keep,
            "scene_cut_gap_sec": round(scene_cut_gap_sec, 3) if preset == "scene" else 0.0,
            "scene_cut_gap_effective_sec": round(cut_gap / float(scan_fps), 3) if (preset == "scene" and cut_gap > 0) else 0.0,
            "scene_cut_gap_frames": cut_gap if preset == "scene" else 0,
            "flash_frames_flagged": sum(1 for x in flash_flags if x),
            "flash_frames_skipped": flash_skipped,
            "blank_frames_skipped": blank_skipped,
            "blank_black_skipped": blank_black_skipped,
            "blank_white_skipped": blank_white_skipped,
            "gap_suppressed": gap_suppressed,
            "scene_cut_suppressed": scene_cut_suppressed,
        })

    if page_sigs is None or preset == "scene":
        # scene 语义是“每个切点/间隔都出独立源分辨率帧”，不做同页合并（否则低变化短视频会被并回单帧）
        out = [{k: v for k, v in c.items() if k != "_i"} for c in uniform_sample_cands(raw_cand, max_frames)]
        return out

    # ---------- 同页去重合并 ----------
    win_frames = max(1, int(round(SAME_PAGE_WINDOW_SEC * scan_fps)))
    kept: list[dict] = []
    for c in raw_cand:
        i = c["_i"]
        sig = page_sigs[i] if i < len(page_sigs) else b""
        match = None
        for a in reversed(kept):
            if i - a["_i"] > win_frames:
                break
            ai = a["_i"]
            if ai < len(page_sigs) and _sig_mad(sig, page_sigs[ai]) < SAME_PAGE_MAD:
                match = a
                break
        if match is not None:
            match["merged"].append({"t": c["t"], "kind": c["kind"]})
            if band_sigs is not None and i < len(band_sigs):
                match["_upd"].append((c["t"], i))
            continue
        item = {"t": c["t"], "score": c["score"], "kind": c["kind"], "merged": [], "subtitle_updates": [],
                "_i": i, "_upd": []}
        kept.append(item)

    # ---------- 字幕带变化通道：记录同页期间的“字幕更新” ----------
    if sub_scores is not None and main_scores is not None and band_sigs is not None:
        settle_fr = max(1, int(round(0.35 * scan_fps)))
        for ev in detect_subtitle_events(sub_scores, main_scores, scan_fps, offset=offset):
            i = ev["i"]
            anchor = None
            for a in reversed(kept):
                if a["_i"] <= i:
                    anchor = a
                    break
            if anchor is None:
                continue
            ai = anchor["_i"]
            if ai < len(page_sigs) and i < len(page_sigs) and _sig_mad(page_sigs[ai], page_sigs[i]) >= SAME_PAGE_MAD:
                continue  # 主画面已换页，交给切点/积分处理
            si = min(len(band_sigs) - 1, i + settle_fr)
            anchor["_upd"].append((round(offset + si / scan_fps, 3), si))

    # 按时间顺序比较字幕带缩略图，只有真正换成另一条字幕才记一次
    for a in kept:
        ai = a["_i"]
        last_band = band_sigs[ai] if band_sigs is not None and ai < len(band_sigs) else b""
        ups: list[float] = []
        for t, si in sorted(a.get("_upd", []), key=lambda x: x[0]):
            if si >= len(band_sigs):
                continue
            bs = band_sigs[si]
            if _sig_mad(bs, last_band) >= BAND_SAME_MAD:
                if not ups or abs(t - ups[-1]) >= SUB_MIN_GAP_SEC:
                    ups.append(round(t, 3))
                last_band = bs
        a["subtitle_updates"] = ups

    out: list[dict] = []
    for a in kept:
        out.append({"t": a["t"], "score": a["score"], "kind": a["kind"],
                    "merged": a.get("merged", []), "subtitle_updates": a.get("subtitle_updates", [])})
    return uniform_sample_cands(out, max_frames)


# --------------------------------------------------------------------------- #
# 抽帧拼图（纯 Python PNG 编码，不依赖 PIL/numpy）
# --------------------------------------------------------------------------- #

def write_png(path: Path, width: int, height: int, rgb: bytes) -> None:
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def compose_sheet(tiles: list[bytes], cols: int, rows: int, tw: int, th: int) -> bytes:
    W, H = cols * tw, rows * th
    img = bytearray(W * H * 3)
    for k, tile in enumerate(tiles):
        r, c = divmod(k, cols)
        for y in range(th):
            src = y * tw * 3
            dst = ((r * th + y) * W + c * tw) * 3
            img[dst:dst + tw * 3] = tile[src:src + tw * 3]
    return bytes(img)


def extract_tile(video: Path, t: float, tw: int, th: int, label: str,
                 tmpdir: Path, font_filter: str, fontsize: int) -> bytes:
    """精确 seek 到 t 秒，缩放到 tw x th（黑边补齐），左上角烧 #帧号+时间码，返回 rgb24 原始字节。
    带标签版本失败时不再完全静默降级——首次会向 stderr 输出一次警告，便于发现字体/drawtext 配置问题。"""
    lbl = f"lbl_{uuid.uuid4().hex[:8]}.txt"
    (tmpdir / lbl).write_text(label, encoding="utf-8")
    base = (f"scale={tw}:{th}:force_original_aspect_ratio=decrease,"
            f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2:black")
    draw = (f"drawtext={font_filter}textfile={lbl}:x=6:y=6:fontsize={fontsize}:"
            f"fontcolor=white:box=1:boxcolor=black@0.82:boxborderw=4")
    text_err = ""
    for with_text in (True, False):
        vf = base + ("," + draw if with_text else "")
        cmd = [_tool("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{t:.3f}", "-i", str(video),
               "-frames:v", "1", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        r = subprocess.run(cmd, capture_output=True, cwd=str(tmpdir))
        if r.returncode == 0 and len(r.stdout) == tw * th * 3:
            if not with_text and text_err:
                _warn_tile_label(f"拼图标签 drawtext 绘制失败，已降级为无标签画面（{text_err}）；"
                                 f"请检查字体/ffmpeg 配置（font_filter={font_filter!r}）")
            return r.stdout
        if with_text:
            text_err = (r.stderr or b"").decode("utf-8", "replace").strip()[:240] or f"ffmpeg rc={r.returncode}"
    _warn_tile_label(f"拼图标签 drawtext 与无文字降级均失败，使用灰色占位（{text_err or '未知错误'}）")
    return b"\x30" * (tw * th * 3)  # 灰色占位


def tile_mad(a: bytes, b: bytes) -> float:
    if len(a) != len(b) or not a:
        return 255.0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def _oriented_canvas(quality: str, portrait: bool = False) -> tuple[int, int]:
    W, H = QUALITY[quality]["canvas"]
    return (H, W) if portrait else (W, H)


def grid_for(quality: str, preset: str, portrait: bool = False) -> tuple[int, int, int, int]:
    """基准网格（每张拼图放满时的布局），主要给 range 探测帧尺寸用。竖屏源自动换竖版画布/网格。"""
    q = QUALITY[quality]
    W, H = _oriented_canvas(quality, portrait)
    if PRESETS[preset].get("per_sheet"):
        return 1, 1, W, H
    cols, rows = (q["rows"], q["cols"]) if portrait else (q["cols"], q["rows"])
    return cols, rows, W // cols, H // rows


def layout_for_count(quality: str, preset: str, n: int, portrait: bool = False) -> tuple[int, int, int, int]:
    """按本组实际帧数自适应网格：不留下空格/大片灰边，帧少时放大单格或缩小画布。
    例：high(基准 3x2) 放 4 帧 -> 2x2 且单格放大到 630x360；放 3 帧 -> 3x1 单行（不再 2x2 留空一格）；
    放 2 帧 -> 2x1；放 1 帧 -> 1x1 铺满。
    竖屏源(portrait=True)：画布/基准网格旋转为竖版（high 为 720x1260、2 列 x 3 行），4 帧 -> 2x2 单格 360x630。"""
    q = QUALITY[quality]
    W, H = _oriented_canvas(quality, portrait)
    if PRESETS[preset].get("per_sheet"):
        return 1, 1, W, H
    n = max(1, int(n))
    if n == 1:
        return 1, 1, W, H
    if n == 3:
        # 3 帧单行 3×1，避免 2×2 右下留一整块黑格
        tw = W // 3
        th = min(H, int(round(tw * (16 / 9 if portrait else 9 / 16))))
        return 3, 1, tw, th
    if portrait:
        bc, br = q["rows"], q["cols"]  # 竖版基准：2 列 x 3 行
        n = min(n, bc * br)
        rows = (n + bc - 1) // bc
        cols = (n + rows - 1) // rows
        tw = W // cols
        th = H // rows
        if rows < br:
            # 未占满竖版行数时按 9:16 收紧高度，避免每格上下出现大片黑边
            th = min(th, int(round(tw * 16 / 9)))
        return cols, rows, tw, th
    bc, br = q["cols"], q["rows"]
    n = min(n, bc * br)
    rows = (n + bc - 1) // bc
    cols = (n + rows - 1) // rows
    tw = W // cols
    th = H // rows
    if rows < br:
        # 单行且未放满：按 16:9 收紧画布高度，避免每格上下出现大片黑边
        th = min(th, int(round(tw * 9 / 16)))
    return cols, rows, tw, th


def tokens_for_layout(quality: str, cols: int, rows: int, tw: int, th: int) -> int:
    """拼图 token 估算：统一复用 estimate_image_tokens(整张拼图尺寸)，与单帧同一 42px patch 网格公式。"""
    return estimate_image_tokens(max(1, int(cols)) * max(1, int(tw)),
                                 max(1, int(rows)) * max(1, int(th)))


def balanced_groups(items: list, per: int) -> list[list]:
    """把 items 按“组数不变、组大小尽量均匀”分组，避免最后一张拼图只剩 1 帧。
    组数 = ceil(n/per)；组大小只有 base 或 base+1 两种，多出的余数优先分给靠前的组。
    例：55 帧、per=6 -> 10 组 [6,6,6,6,6,5,5,5,5,5]（原为 9 组 6 帧 + 1 组 1 帧）。
    例：7 帧、per=6 -> [4,3]（原为 [6,1]）；per=1 时仍每组 1 帧。"""
    n = len(items)
    per = max(1, int(per))
    if n <= 0:
        return []
    k = (n + per - 1) // per
    base, rem = divmod(n, k)
    groups: list[list] = []
    pos = 0
    for gi in range(k):
        size = base + (1 if gi < rem else 0)
        groups.append(items[pos:pos + size])
        pos += size
    return groups


def tile_font_size(th: int) -> int:
    """小格标签字号下限 16px（原 14px 易糊），大格仍按 0.08×格高。"""
    return max(16, int(round(th * 0.08)))


def plan_sheets_meta(cands: list[dict], quality: str, preset: str, start_idx: int,
                     start_sheet: int, portrait: bool = False) -> tuple[list[dict], list[dict]]:
    """不抽帧，仅按 build_sheets 相同分组/布局生成 planned frames/sheets（用于预算、dry-run）。"""
    per = 1 if PRESETS[preset].get("per_sheet") else QUALITY[quality]["cols"] * QUALITY[quality]["rows"]
    frames: list[dict] = []
    sheets: list[dict] = []
    sid = start_sheet
    for group in balanced_groups(cands, per):
        cols, rows, tw, th = layout_for_count(quality, preset, len(group), portrait=portrait)
        fids: list[int] = []
        for k, c in enumerate(group):
            idx = start_idx + len(frames)
            fr = {"idx": idx, "t": c["t"], "kind": c["kind"],
                  "score": c.get("score", 0.0), "sheet": sid,
                  "row": k // cols, "col": k % cols}
            if c.get("merged"):
                fr["merged"] = c["merged"]
                fr["merged_count"] = len(c["merged"])
            if c.get("subtitle_updates"):
                fr["subtitle_updates"] = c["subtitle_updates"]
            if c.get("text_like"):
                fr["text_like"] = True
            frames.append(fr)
            fids.append(idx)
        sheets.append({"id": sid, "file": f"sheets/sheet_{sid:03d}.png",
                       "start": group[0]["t"], "end": group[-1]["t"],
                       "frame_ids": fids, "cols": cols, "rows": rows,
                       "portrait": bool(portrait),
                       "tokens_est": tokens_for_layout(quality, cols, rows, tw, th)})
        sid += 1
    return frames, sheets


def build_sheets(video: Path, out: Path, cands: list[dict], quality: str, preset: str,
                 start_idx: int, start_sheet: int, portrait: bool | None = None) -> tuple[list[dict], list[dict]]:
    """把候选帧列表抽帧并拼成若干 contact sheet；返回 (新 frames, 新 sheets)。
    portrait 未指定时自动探测源视频宽高；竖屏源切竖版画布/网格，避免横版画布里每帧过小。
    分页采用 balanced_groups 均分，避免最后一张只剩 1 帧的尴尬尾巴。"""
    if portrait is None:
        try:
            pr = probe_video(video)
            portrait = bool(pr.get("height") and pr.get("width") and int(pr["height"]) > int(pr["width"]) * 1.05)
        except Exception:
            portrait = False
    per = 1 if PRESETS[preset].get("per_sheet") else QUALITY[quality]["cols"] * QUALITY[quality]["rows"]
    font_filter = _drawtext_font_filter()
    frames: list[dict] = []
    sheets: list[dict] = []
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    sid = start_sheet
    with tempfile.TemporaryDirectory(prefix="vlm_watch_") as td:
        tmp = Path(td)
        for group in balanced_groups(cands, per):
            cols, rows, tw, th = layout_for_count(quality, preset, len(group), portrait=portrait)
            fs = tile_font_size(th)
            tiles: list[bytes] = []
            fids: list[int] = []
            for k, c in enumerate(group):
                idx = start_idx + len(frames)
                label = f"#{idx} {fmt_ts(c['t'])}"
                tiles.append(extract_tile(video, c["t"], tw, th, label, tmp, font_filter, fs))
                fr = {"idx": idx, "t": c["t"], "kind": c["kind"],
                      "score": c.get("score", 0.0), "sheet": sid,
                      "row": k // cols, "col": k % cols}
                if c.get("merged"):
                    fr["merged"] = c["merged"]
                    fr["merged_count"] = len(c["merged"])
                if c.get("subtitle_updates"):
                    fr["subtitle_updates"] = c["subtitle_updates"]
                frames.append(fr)
                fids.append(idx)
            img = compose_sheet(tiles, cols, rows, tw, th)
            rel = f"sheets/sheet_{sid:03d}.png"
            write_png(out / rel, cols * tw, rows * th, img)
            sheets.append({"id": sid, "file": rel, "start": group[0]["t"], "end": group[-1]["t"],
                           "frame_ids": fids, "cols": cols, "rows": rows,
                           "portrait": bool(portrait),
                           "tokens_est": tokens_for_layout(quality, cols, rows, tw, th)})
            sid += 1
    return frames, sheets


# --------------------------------------------------------------------------- #
# 字幕 / 台词
# --------------------------------------------------------------------------- #

def parse_subtitle(text: str) -> list[dict]:
    text = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    segs: list[dict] = []
    cur = None
    for raw in text.split("\n"):
        line = raw.strip()
        m = _TS_RE.search(line)
        if m and "-->" in line:
            if cur and cur["text"]:
                segs.append(cur)
            start = _ts_to_sec(m)
            m2 = _TS_RE.search(line, m.end())
            end = _ts_to_sec(m2) if m2 else start
            cur = {"start": round(start, 3), "end": round(end, 3), "text": []}
            continue
        if cur is not None:
            if not line:
                if cur["text"]:
                    segs.append(cur)
                cur = None
                continue
            cleaned = re.sub(r"<[^>]+>", "", re.sub(r"\{\\[^}]*\}", "", line)).strip()
            if cleaned:
                cur["text"].append(cleaned)
    if cur and cur["text"]:
        segs.append(cur)
    out = []
    for s in segs:
        out.append({"start": s["start"], "end": s["end"], "text": " ".join(s["text"])})
    return out


def srt_time(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(path: Path, segs: list[dict]) -> None:
    lines = []
    for i, seg in enumerate(segs, 1):
        lines.append(str(i))
        lines.append(f"{srt_time(seg['start'])} --> {srt_time(seg['end'])}")
        lines.append(seg["text"])
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def is_music_marker(text: str) -> bool:
    """判断字幕段是否只是纯音乐/音效占位标记（如「♪ 音乐 ♪」「[音乐]」「BGM」）。"""
    t = (text or "").strip()
    if not t:
        return False
    core = re.sub(r"[♪♫♬♩🎵🎶\s\[\]（）()【】<>《》「」『』\-—–_·.,，。!！?？~～/|]+", "", t).lower()
    if not core:
        return bool(re.search(r"[♪♫♬♩🎵🎶]", t))
    core = core.replace("背景音效", "音效").replace("背景音乐", "音乐")
    return core in {"音乐", "纯音乐", "配乐", "音效", "bgm", "music", "instrumental",
                    "soundeffect", "sfx", "bgm音乐", "音乐bgm"}


def clean_subtitle_segs(segs: list[dict], duration: float | None = None) -> tuple[list[dict], dict]:
    """清洗字幕段：剔除纯音乐/音效标记 -> 按 [0, duration] 裁剪 -> 合并连续相同文本。"""
    stats = {"input": len(segs), "music_removed": 0, "out_of_range": 0, "merged": 0,
             "output": 0, "music_only": False}
    dur = None
    try:
        if duration is not None and float(duration) > 0:
            dur = float(duration)
    except Exception:
        dur = None
    nonmusic: list[dict] = []
    for s in segs or []:
        if not isinstance(s, dict):
            continue
        txt = " ".join(str(s.get("text") or "").split())
        if not txt:
            continue
        if is_music_marker(txt):
            stats["music_removed"] += 1
            continue
        try:
            a = float(s.get("start", 0))
            b = float(s.get("end", a))
        except Exception:
            continue
        if dur is not None:
            if a >= dur or b <= 0:
                stats["out_of_range"] += 1
                continue
            a = max(0.0, a)
            b = min(b, dur)
        if b <= a:
            stats["out_of_range"] += 1
            continue
        nonmusic.append({"start": round(a, 3), "end": round(b, 3), "text": txt})
    nonmusic.sort(key=lambda x: (x["start"], x["end"]))
    merged: list[dict] = []
    for s in nonmusic:
        prev = merged[-1] if merged else None
        if prev and prev["text"] == s["text"] and (s["start"] - prev["end"]) <= 1.5:
            prev["end"] = max(prev["end"], s["end"])
            stats["merged"] += 1
        else:
            merged.append(dict(s))
    stats["output"] = len(merged)
    stats["music_only"] = bool(stats["music_removed"] > 0 and not merged)
    return merged, stats


def get_transcript(video: Path, pr: dict) -> tuple[list[dict], str | None]:
    """字幕优先：同名 sidecar(.srt/.vtt) -> 内嵌字幕轨。都没有则返回 ([], None)。"""
    if pr.get("sidecar_subtitle"):
        try:
            txt = Path(pr["sidecar_subtitle"]).read_text(encoding="utf-8", errors="replace")
            segs = parse_subtitle(txt)
            if segs:
                return segs, "sidecar:" + Path(pr["sidecar_subtitle"]).name
        except OSError:
            pass
    if pr.get("subtitle_streams", 0) > 0:
        r = subprocess.run([_tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(video),
                            "-map", "0:s:0", "-f", "srt", "-"], capture_output=True)
        if r.returncode == 0:
            segs = parse_subtitle(r.stdout.decode("utf-8", "replace"))
            if segs:
                return segs, "embedded"
    return [], None


def resolve_transcript_source(tsrc: str | None, video: Path, out: Path,
                              bili_meta: dict | None = None) -> str | None:
    """把“B站 AI 字幕下载成的同名 .srt”从 sidecar:<文件名> 纠正为 bilibili-ai。
    档位模式 <out> 不再写 bili_meta.json，可直接传入 bili_meta；
    旧模式仍回退读取 out/bili_meta.json。判据：subtitle.available 为真且路径一致。"""
    if not tsrc or not tsrc.startswith("sidecar:"):
        return tsrc
    side_name = tsrc.split(":", 1)[1]
    bm = bili_meta if isinstance(bili_meta, dict) and bili_meta.get("cid") else None
    if bm is None:
        bm_path = out / "bili_meta.json"
        if not bm_path.exists():
            return tsrc
        try:
            bm = json.loads(bm_path.read_text(encoding="utf-8"))
        except Exception:
            return tsrc
    try:
        sub = bm.get("subtitle") or {}
        if not sub.get("available"):
            return tsrc
        side_path = (video.parent / side_name).resolve()
        f = sub.get("file")
        if f:
            try:
                if Path(f).resolve() == side_path:
                    return "bilibili-ai"
            except Exception:
                pass
        stem = f"{bm.get('bvid')}_p{bm.get('page')}.srt"
        if side_name == stem and video.parent.name.lower() == "downloads":
            return "bilibili-ai"
    except Exception:
        pass
    return tsrc


def _tier_bili_transcript(meta: dict, video: Path | None, pr: dict | None, out: Path) -> tuple[list[dict], str | None]:
    """档位模式优先使用共享缓存里的 B站 AI 字幕（subtitle.file），否则回退 sidecar/内嵌。"""
    sub = meta.get("subtitle") if isinstance(meta, dict) else None
    if isinstance(sub, dict) and sub.get("available") and sub.get("file"):
        sp = Path(sub["file"])
        if sp.is_file():
            try:
                raw = parse_subtitle(sp.read_text(encoding="utf-8", errors="replace"))
                dur = (pr or {}).get("duration") or meta.get("page_duration") or meta.get("duration")
                segs, _stats = clean_subtitle_segs(raw, dur)
                if segs:
                    return segs, "bilibili-ai"
            except OSError:
                pass
    if video is None or pr is None:
        return [], None
    segs, tsrc = get_transcript(video, pr)
    if segs:
        tsrc = resolve_transcript_source(tsrc, video, out, bili_meta=meta)
    return segs, tsrc


# --------------------------------------------------------------------------- #
# 无字幕兜底：导出音轨 + 可选本地 ASR（whisper / faster-whisper / 自定义命令）
# --------------------------------------------------------------------------- #

def extract_audio(video: Path, out: Path) -> Path | None:
    """导出 16kHz 单声道 WAV 到 <out>/audio.wav；已存在且非空则复用。"""
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "audio.wav"
    if dest.exists() and dest.stat().st_size > 1000:
        return dest
    tmp = out / ".audio.tmp.wav"
    cmd = [_tool("ffmpeg"), "-y", "-v", "error", "-nostdin", "-i", str(video),
           "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)]
    try:
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1000:
            os.replace(str(tmp), str(dest))
            return dest
    finally:
        tmp.unlink(missing_ok=True)
    return None


def _find_cli(name: str) -> str | None:
    env = os.environ.get("VLM_WATCH_" + name.upper().replace("-", "_"))
    if env and Path(env).exists():
        return env
    found = shutil.which(name)
    if found:
        return found
    for pat in (
        rf"C:\Users\*\AppData\Local\Python\*\Scripts\{name}.exe",
        rf"C:\Users\*\AppData\Roaming\Python\*\Scripts\{name}.exe",
        rf"C:\Users\*\AppData\Local\Programs\Python\*\Scripts\{name}.exe",
        rf"C:\Users\*\AppData\Local\Programs\Python\Python*\Scripts\{name}.exe",
    ):
        hits = sorted(_glob.glob(pat))
        if hits:
            return hits[-1]
    return None


_ASR_FW_SCRIPT = r"""
import json, sys
audio, out, model, lang = sys.argv[1:5]
from faster_whisper import WhisperModel
m = WhisperModel(model, device="cpu", compute_type="int8")
kw = {"vad_filter": True}
if lang:
    kw["language"] = lang
segs, info = m.transcribe(audio, **kw)
res = []
for s in segs:
    t = (s.text or "").strip()
    if t:
        res.append({"start": round(float(s.start), 3), "end": round(float(s.end), 3), "text": t})
open(out, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False))
"""

_ASR_WHISPER_SCRIPT = r"""
import json, sys
audio, out, model, lang = sys.argv[1:5]
import whisper
m = whisper.load_model(model)
kw = {}
if lang:
    kw["language"] = lang
r = m.transcribe(audio, **kw)
res = []
for s in r.get("segments", []):
    t = str(s.get("text", "")).strip()
    if t:
        res.append({"start": round(float(s.get("start", 0)), 3), "end": round(float(s.get("end", 0)), 3), "text": t})
open(out, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False))
"""


def find_asr_engine() -> dict | None:
    """查找本机可用的本地 ASR 引擎（不联网、不自动安装）：
    ① 环境变量 VLM_WATCH_ASR_CMD 自定义命令；② 当前 Python 的 faster_whisper 模块；
    ③ whisper-ctranslate2 / faster-whisper-xxl / whisper 命令；④ 当前 Python 的 whisper 模块。"""
    env_cmd = os.environ.get("VLM_WATCH_ASR_CMD")
    if env_cmd:
        return {"name": "custom", "kind": "cmd", "cmd": env_cmd}
    try:
        if importlib.util.find_spec("faster_whisper"):
            return {"name": "faster-whisper", "kind": "faster_whisper_module"}
    except Exception:
        pass
    for name in ("whisper-ctranslate2", "faster-whisper-xxl", "whisper"):
        exe = _find_cli(name)
        if exe:
            return {"name": name, "kind": "cli", "exe": exe}
    try:
        if importlib.util.find_spec("whisper"):
            return {"name": "whisper", "kind": "whisper_module"}
    except Exception:
        pass
    return None


def parse_asr_segments(obj) -> list[dict]:
    """解析 ASR 输出：支持 [{"start","end","text"}] 或 {"segments":[...]} / {"body":[...]}。"""
    if isinstance(obj, dict):
        items = obj.get("segments") or obj.get("body") or []
    elif isinstance(obj, list):
        items = obj
    else:
        return []
    segs = []
    for it in items:
        if not isinstance(it, dict):
            continue
        txt = str(it.get("text") or it.get("content") or "").strip()
        if not txt:
            continue
        try:
            a = float(it.get("start", it.get("from", 0)))
            b = float(it.get("end", it.get("to", a)))
        except Exception:
            continue
        segs.append({"start": round(a, 3), "end": round(b, 3), "text": txt})
    segs.sort(key=lambda s: s["start"])
    return segs


def run_asr(engine: dict, audio: Path, out: Path, model: str | None = None) -> tuple[list[dict], str | None]:
    """调用本地 ASR 引擎转写 audio.wav，返回 (segments, error)。不抛出异常，失败由上层提示。"""
    model_name = model or ASR_DEFAULT_MODEL
    lang = ASR_DEFAULT_LANG
    tmpd = Path(tempfile.mkdtemp(prefix="vlm_watch_asr_"))
    out_json = tmpd / "asr_result.json"
    try:
        kind = engine.get("kind")
        if kind == "cmd":
            env = os.environ.copy()
            env.update({"VLM_WATCH_AUDIO": str(audio), "VLM_WATCH_ASR_OUT": str(out_json),
                        "VLM_WATCH_ASR_MODEL": model_name, "VLM_WATCH_ASR_LANG": lang})
            r = subprocess.run(engine["cmd"], shell=True, env=env, capture_output=True)
            if not out_json.exists():
                err = (r.stderr or b"").decode("utf-8", "replace")[-300:]
                return [], f"自定义 ASR 命令失败（退出码 {r.returncode}）: {err or '未写出结果文件'}"
        elif kind in ("faster_whisper_module", "whisper_module"):
            script = tmpd / ("asr_fw.py" if kind == "faster_whisper_module" else "asr_whisper.py")
            script.write_text(_ASR_FW_SCRIPT if kind == "faster_whisper_module" else _ASR_WHISPER_SCRIPT, encoding="utf-8")
            print(f"本地 ASR 转写中（{engine.get('name')}，模型 {model_name}）…", file=sys.stderr, flush=True)
            r = subprocess.run([sys.executable, str(script), str(audio), str(out_json), model_name, lang or ""],
                               capture_output=True)
            if r.returncode != 0 or not out_json.exists():
                err = (r.stderr or b"").decode("utf-8", "replace")[-300:]
                return [], f"{engine.get('name')} 转写失败（退出码 {r.returncode}）: {err}"
        elif kind == "cli":
            print(f"本地 ASR 转写中（{engine.get('name')}，模型 {model_name}）…", file=sys.stderr, flush=True)
            cmd = [engine["exe"], str(audio), "--model", model_name, "--output_format", "json",
                   "--output_dir", str(tmpd), "--verbose", "False"]
            if lang:
                cmd += ["--language", lang]
            r = subprocess.run(cmd, capture_output=True)
            cand = tmpd / (audio.stem + ".json")
            if not cand.exists():
                cands = sorted(tmpd.glob("*.json"))
                cand = cands[0] if cands else cand
            if r.returncode != 0 or not cand.exists():
                err = (r.stderr or b"").decode("utf-8", "replace")[-300:]
                return [], f"{engine.get('name')} 转写失败（退出码 {r.returncode}）: {err}"
            out_json = cand
        else:
            return [], f"未知 ASR 引擎类型: {kind}"
        try:
            obj = json.loads(out_json.read_text(encoding="utf-8", errors="replace"))
        except Exception as e:
            return [], f"ASR 结果不是合法 JSON: {exc_brief(e)}"
        segs = parse_asr_segments(obj)
        if not segs:
            return [], "ASR 结果为空（可能没有语音或模型语言不符）"
        return segs, None
    except Exception as e:
        return [], exc_brief(e)
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


# --------------------------------------------------------------------------- #
# 自适应预设 / 画质
# --------------------------------------------------------------------------- #

def auto_preset_for(duration: float) -> tuple[str, str]:
    for limit, name, label in AUTO_PRESET_RULES:
        if duration < limit:
            return name, f"时长 {fmt_ts(duration)} 属 {label}，自动用 {name} 预设"
    return "calm", "自动用 calm 预设"


def quality_cost_per_frame(quality: str) -> float:
    q = QUALITY[quality]
    return float(q["tokens"]) / float(max(1, q["cols"] * q["rows"]))


def quality_for_tokens_per_frame(target: float) -> tuple[str, float]:
    """按 tokens/帧 目标选画质：在不超过目标的档位里选单格面积最大的（同面积选更清晰的）。"""
    target = max(0.1, float(target))
    ok = [(QUALITY[q]["canvas"][0] * QUALITY[q]["canvas"][1], quality_cost_per_frame(q), q)
          for q in QUALITY if quality_cost_per_frame(q) <= target + 1e-9]
    if not ok:
        return "eco", quality_cost_per_frame("eco")
    _area, cost, q = max(ok, key=lambda x: (x[0], x[1]))
    return q, cost


def default_max_frames_for_quality(quality: str, preset: str | None = None) -> int:
    """默认帧数上限按画质单价反算，避免未传预算时默认图像支出无感抬高（目标 ≤ 约 1000–1200 tokens）。
    scene 预设每格一张（1×1 满画布），按单帧图像估算与软上限动态计算。"""
    q = quality if quality in QUALITY else "eco"
    if preset == "scene":
        qc = QUALITY[q]
        per = estimate_image_tokens(qc["canvas"][0], qc["canvas"][1])
        return max(1, int(DEFAULT_IMAGE_TOKEN_SOFT_CAP // max(1, per)))
    return int(DEFAULT_MAX_FRAMES_BY_QUALITY.get(q, MAX_FRAMES_DEFAULT))


def auto_quality_for(text_info: dict, lean: bool = True, tokens_per_frame: float | None = None,
                     motion: dict | None = None) -> tuple[str, str]:
    ratio = float(text_info.get("ratio") or 0)
    if tokens_per_frame is not None:
        q, cost = quality_for_tokens_per_frame(tokens_per_frame)
        return q, f"按 --tokens-per-frame {tokens_per_frame:g} 选择 {q}（约 {cost:.1f} tokens/帧）"
    if not lean:
        if text_info.get("heavy"):
            return "high", f"检测到高文本密度画面（{ratio:.0%} 采样帧为浅色底文字页），自动用 high 画质以看清小字"
        return "low", f"未检测到高文本密度画面（占比 {ratio:.0%}），自动用 low 画质省 token"
    m = motion if isinstance(motion, dict) else {}
    m_mean = float(m.get("mean") or 0.0)
    m_active = float(m.get("active_ratio") or 0.0)
    if text_info.get("heavy") or ratio >= 0.15:
        return ("eco",
                f"高文本/文字页画面（{ratio:.0%}）：默认经济网格 eco（16 帧/张，约 222 tokens），少帧定位、小字用 zoom/frame")
    if m_active >= 0.55 or m_mean >= 28.0:
        return ("standard",
                f"高运动低文本画面（变化帧 {m_active:.0%}，运动均值 {m_mean:.1f}，文本密度 {ratio:.0%}）："
                f"用 standard（3×2=6 帧/张，约 392 tokens）保留动作/商品细节，避免频繁 zoom")
    if m_active >= 0.22 or m_mean >= 10.0:
        return ("low",
                f"中等运动低文本画面（变化帧 {m_active:.0%}，运动均值 {m_mean:.1f}，文本密度 {ratio:.0%}）："
                f"用 low（2×2=4 帧/张，约 222 tokens）平衡画质与 token")
    return ("eco",
            f"低运动/静态画面（变化帧 {m_active:.0%}，运动均值 {m_mean:.1f}，文本密度 {ratio:.0%}）："
            f"默认经济网格 eco（16 帧/张，约 222 tokens，13.9 tokens/帧）；细节用 zoom/frame")


# --------------------------------------------------------------------------- #
# manifest
# --------------------------------------------------------------------------- #

def _clip_text(text: str, limit: int) -> str:
    """单行截断长文本，避免清单因简介等长字段膨胀。"""
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s
    return s[: max(0, limit - 1)].rstrip() + "…"


def _transcript_heading(m: dict, tr: list, suffix: str = "") -> str:
    src = m.get("transcript_source") or "subtitle"
    if src.startswith("asr:"):
        return f"## 台词/字幕（本地 ASR 语音识别 {len(tr)} 段，来源 {src}；非官方字幕，供参考）{suffix}"
    if src == "bilibili-ai":
        return f"## 台词/字幕（{len(tr)} 段，来源 bilibili-ai：B站 AI 字幕）{suffix}"
    return f"## 台词/字幕（{len(tr)} 段，{src}）{suffix}"


def render_transcript_txt(m: dict) -> str:
    """台词原文独立文件：逐段完整输出，供需要台词时按需读取，避免 manifest.txt 默认内联全文。"""
    tr = m.get("transcript") or []
    if not tr:
        return ""
    lines = ["# VLM Watch 台词/字幕（时间均相对视频起点）", _transcript_heading(m, tr, "")]
    for seg in tr:
        lines.append(f"[{fmt_ts(seg['start'])}–{fmt_ts(seg['end'])}] {seg['text']}")
    return "\n".join(lines) + "\n"


def render_manifest_txt(m: dict, mode: str | None = None) -> str:
    c = m.get("config", {})
    manifest_mode = str(mode or c.get("manifest_mode") or "brief").lower()
    if manifest_mode not in ("minimal", "brief", "full"):
        manifest_mode = "brief"
    v = m["video"]
    frames = m.get("frames", [])
    sheets = m.get("sheets", [])
    tr = m.get("transcript") or []
    has_tr = bool(tr)
    if manifest_mode == "minimal":
        # 极简清单：只留视频行 + 台词时间范围 + 每帧 #号 时间码（总览默认）
        lines = ["# VLM Watch 清单（minimal）",
                 f"视频: {v['name']} | 时长 {fmt_ts(v['duration'])} | {v['width']}x{v['height']}"]
        if tr:
            lines.append(f"台词/字幕: {len(tr)} 段 | 时间范围 {fmt_ts(tr[0]['start'])}–{fmt_ts(tr[-1]['end'])} | "
                         f"原文见 transcript.txt")
        else:
            lines.append("台词/字幕: 无")
        for f in frames:
            lines.append(f"#{f['idx']} {fmt_ts(f['t'])}")
        return "\n".join(lines) + "\n"
    lines = ["# VLM Watch 清单（时间均相对视频起点）"]
    lines.append(
        f"视频: {v['name']} | 时长 {fmt_ts(v['duration'])} | {v['width']}x{v['height']} @ {v['fps']}fps | "
        f"音轨 {'有' if v.get('has_audio') else '无'} | 字幕/台词 {'有' if tr else '无'}"
    )
    b = m.get("bilibili") or {}
    bm = b.get("meta") or {}
    if bm:
        lines.append(bili_meta_line(bm))
        if bm.get("url"):
            lines.append(f"链接: {bm['url']}")
        if bm.get("desc"):
            desc_full = str(bm["desc"])
            desc_short = _clip_text(desc_full, 160)
            lines.append(f"简介: {desc_short}"
                         + ("（完整见 bili_meta.json）" if len(desc_short) < len(" ".join(desc_full.split())) else ""))
        dl = bm.get("download") or {}
        if dl:
            lines.append("下载: 来源 " + str(dl.get("source"))
                         + (f" | {dl.get('width')}x{dl.get('height')}" if dl.get("height") else ""))
    cand_note = ""
    if c.get("candidates_total") and c["candidates_total"] > len(frames):
        how = "信息量优先覆盖抽样" if c.get("selection_scheme") == "info_coverage" else "全片均匀抽样"
        cand_note = f" | 候选 {c['candidates_total']} 帧→{how}"
    gap_sec = c.get("min_keep_gap_sec")
    gap_note = ""
    if gap_sec:
        gap_note = f" | 最小保留间隔 {_fmt_sec_effective(gap_sec, c.get('min_keep_gap_effective_sec'))}"
    scene_gap_sec = c.get("scene_cut_gap_sec")
    if c.get("preset") == "scene" and scene_gap_sec:
        gap_note += f" | 切点最小间隔 {_fmt_sec_effective(scene_gap_sec, c.get('scene_cut_gap_effective_sec'))}"
    lines.append(
        f"选帧: 预设 {c.get('preset')} | 画质 {c.get('quality')} | 扫描 {c.get('scan_fps')}fps | "
        f"保留 {len(frames)} 帧 / {len(sheets)} 张拼图{cand_note}{gap_note}"
    )
    for warn in c.get("param_warnings") or []:
        lines.append(f"参数提示: {warn}")
    if c.get("flash_frames_filtered"):
        flash_max = c.get("flash_max_sec")
        flash_lim = f"≤{float(flash_max):g}s，" if flash_max else ""
        lines.append(f"闪光帧过滤: 已跳过 {c['flash_frames_filtered']} 个短时纯白/纯色扫描帧（{flash_lim}不计入候选/积分）")
    if c.get("invalid_frames_filtered"):
        lines.append(f"无效帧过滤: 已跳过 {c['invalid_frames_filtered']} 个黑场/过曝无效帧"
                     f"（黑场 {int(c.get('invalid_black_filtered') or 0)}、过曝 {int(c.get('invalid_white_filtered') or 0)}）")
    if c.get("jump_sec") is not None:
        lines.append(f"空降点: 链接指定 t={float(c['jump_sec']):g}s（{fmt_ts(float(c['jump_sec']))}）"
                     + (f" | {c['jump_note']}" if c.get("jump_note") else ""))
    if c.get("preset_reason") and c.get("requested_preset") == "auto":
        lines.append(f"自适应预设: {c['preset_reason']}")
    if c.get("quality_reason") and c.get("requested_quality") == "auto":
        lines.append(f"自适应画质: {c['quality_reason']}")
    if c.get("resolution_note"):
        lines.append(f"清晰度: {c['resolution_note']}")
    td = c.get("text_density") or {}
    if td and (not c.get("lean") or td.get("heavy")):
        lines.append(f"文本密度: {'高' if td.get('heavy') else '低'}（{td.get('text_like', 0)}/{td.get('sampled', 0)} 采样帧={float(td.get('ratio') or 0):.0%}）")
    include_timeline = bool(c.get("include_timeline", True))
    include_danmaku = bool(c.get("include_danmaku", True))
    merged_n = int(c.get("merged_total") or 0)
    sub_upd_n = int(c.get("subtitle_updates_total") or 0)
    sub_ev_n = int(c.get("subtitle_events_total") or 0)
    sub_att_n = int(c.get("subtitle_timeline_attached") or 0)
    if include_timeline:
        if merged_n or sub_ev_n or sub_upd_n:
            if has_tr:
                tl_mode = ("未挂帧过多，清单仅给摘要分布，完整逐条见 manifest.json"
                           if c.get("subtitle_timeline_compact") else "全部列入独立时间线，含未挂帧的")
                lines.append(f"去重/字幕带: 同页近似去重合并 {merged_n} 帧；底部字幕带变化事件 {sub_ev_n} 次（{tl_mode}），时间线中与帧内字幕更新匹配 {sub_att_n} 次；帧内字幕更新共 {sub_upd_n} 次")
            else:
                lines.append(f"去重/画面底部变化带: 同页近似去重合并 {merged_n} 帧；画面底部变化带事件 {sub_ev_n} 次（无字幕：非字幕，已省略逐条时间线）；帧内底部画面变化共 {sub_upd_n} 次")
    elif merged_n or sub_upd_n:
        lines.append(f"去重: 同页合并 {merged_n} 帧；帧内字幕更新 {sub_upd_n} 次（字幕带时间线未生成，需要时重跑并加 --with-timeline）")
    lines.append("")
    lines.append("## 拼图（按 sheet 编号看；格左上角烧有 #帧号 时间码，格序=行优先）")
    for s in sheets:
        ids = s["frame_ids"]
        t0 = frames[ids[0] - 1]["t"] if ids and ids[0] - 1 < len(frames) else s.get("start", 0)
        t1 = frames[ids[-1] - 1]["t"] if ids and ids[-1] - 1 < len(frames) else s.get("end", 0)
        lines.append(f"- {s['file']} | 帧 #{ids[0]}–#{ids[-1]} | 覆盖 {fmt_ts(t0)} – {fmt_ts(t1)} | "
                     f"{s['cols']}x{s['rows']} 网格 | 约 {s['tokens_est']} tokens")
    lines.append("")
    lines.append("## 帧清单")
    if any(f.get("merged") or f.get("subtitle_updates") for f in frames):
        if has_tr:
            lines.append("（↳ 同页合并/字幕更新，归属同#帧号）")
        else:
            lines.append("（↳ 同页合并/底部画面变化，归属同#帧号）")
    for fi, f in enumerate(frames):
        line = f"#{f['idx']}  {fmt_ts(f['t'])}  {f['kind']:<8} s={f['score']}"
        if f.get("merged_count"):
            line += f"  [同页合并 {f['merged_count']} 帧]"
        if f.get("subtitle_updates"):
            if has_tr:
                line += f"  [字幕更新 {len(f['subtitle_updates'])} 次]"
            else:
                line += f"  [底部画面变化 {len(f['subtitle_updates'])} 次]"
        lines.append(line)
        next_f = frames[fi + 1] if fi + 1 < len(frames) else None

        def _owner_suffix(tt: float, _next=next_f) -> str:
            if _next is not None and tt > float(_next["t"]) + 1e-6:
                return f"（晚于#{_next['idx']}）"
            return ""

        ups = f.get("subtitle_updates") or []
        if has_tr and include_timeline:
            for ut in ups:
                lines.append(f"    ↳{fmt_ts(ut)} 同#{f['idx']}{_owner_suffix(ut)}")
        for mg in f.get("merged", []):
            if not any(abs(mg.get("t", -99) - ut) < SUB_MIN_GAP_SEC * 1.5 for ut in ups):
                tt = float(mg.get("t", 0))
                lines.append(f"    ↳{fmt_ts(tt)} 同#{f['idx']}{_owner_suffix(tt)}")
    lines.append("")
    tl = m.get("subtitle_timeline") or []
    if include_timeline and tl and has_tr:
        attached_n = sum(1 for e in tl if e.get("attached"))
        unattached_n = len(tl) - attached_n
        compact = bool(c.get("subtitle_timeline_compact")) or unattached_n > SUB_TIMELINE_COMPACT_UNATTACHED
        if compact:
            # 战斗/运动类视频未挂帧事件噪音过大（如 573 条占清单 26% 字符），清单改为摘要分布；
            # manifest.json 的 subtitle_timeline 仍保留完整逐条时刻。
            lines.append(f"## 字幕带变化时间线（压缩摘要；共 {len(tl)} 次，{attached_n} 次已挂帧，{unattached_n} 次未挂帧，逐条时刻见 manifest.json）")
            lines.append("（未挂帧过多：动态战斗/运动镜头下未挂帧事件多为特效/血条/UI 动画，不代表换句；以下仅给未挂帧时间分布与已挂帧时刻，台词原文见下方，不当作台词原文）")
            try:
                dur_tl = float(v.get("duration") or 0)
            except Exception:
                dur_tl = 0.0
            max_t = max((float(e.get("t", 0)) for e in tl), default=0.0)
            span = max(dur_tl, max_t, 1.0)
            bucket = max(30.0, math.ceil((span / 10.0) / 30.0) * 30.0)
            nb = max(1, int(math.ceil(span / bucket)))
            counts = [0] * nb
            for e in tl:
                if e.get("attached"):
                    continue
                try:
                    tt = float(e.get("t", 0))
                except Exception:
                    continue
                bi = min(nb - 1, max(0, int(tt // bucket)))
                counts[bi] += 1
            lines.append(f"未挂帧分布（每 {bucket:g} 秒）: "
                         + " | ".join(f"{fmt_ts(i * bucket)}–{fmt_ts((i + 1) * bucket)} {counts[i]}次" for i in range(nb)))
            attached_events = [e for e in tl if e.get("attached")]
            if attached_events:
                lines.append("已挂帧时刻: " + " ".join(
                    f"{fmt_ts(float(e.get('t', 0)))}(#{e.get('frame')})" for e in attached_events))
        else:
            lines.append(f"## 字幕带变化时间线（独立于帧；共 {len(tl)} 次，{attached_n} 次已挂到同页静态帧，{unattached_n} 次未挂帧/动态画面）")
            lines.append("（底部字幕带在主画面较静止时的换句近似时刻，按 30 秒分组；未挂帧的事件也全部列出，动态镜头下检测灵敏度会下降，可结合台词时间码与帧画面使用，不当作台词原文）")
            bucket = 30.0
            groups: dict[int, list[float]] = {}
            for e in tl:
                try:
                    tt = float(e.get("t", 0))
                except Exception:
                    continue
                groups.setdefault(int(tt // bucket), []).append(tt)
            for gi in sorted(groups):
                t0, t1 = gi * bucket, (gi + 1) * bucket
                lines.append(f"[{fmt_ts(t0)}–{fmt_ts(t1)}] " + " ".join(fmt_ts(x) for x in groups[gi]))
        lines.append("")
    bdm = b.get("danmaku") or {}
    if bm and include_danmaku:
        dm_total = int(bdm.get("total") or 0)
        dm_stat = bdm.get("stat")
        if dm_stat is None:
            dm_stat = bm.get("stat_danmaku")
        stat_note = ""
        try:
            if dm_stat is not None and int(dm_stat) != dm_total:
                stat_note = f"；页面统计 {int(dm_stat)} 条，接口仅返回部分弹幕池，摘要基于已返回 {dm_total} 条"
        except Exception:
            stat_note = ""
        lines.append(f"## 弹幕（观众评论/吐槽，不是台词；共 {dm_total} 条{stat_note}，完整见 danmaku.txt）")
        if bdm.get("note"):
            lines.append(f"口径说明: {bdm['note']}")
        for w in bdm.get("windows", []):
            tops = " | ".join(x["text"] + (f"×{x['count']}" if x["count"] > 1 else "")
                              for x in w.get("top", [])[:3])
            spam_sum = (w.get("spam") or {}).get("summary") or ""
            body = tops
            if spam_sum:
                body = (body + " ｜ " if body else "") + spam_sum
            lines.append(f"[{fmt_ts(w['t0'])}–{fmt_ts(w['t1'])}] {w['count']}条" + (f": {body}" if body else ""))
        lines.append("")
    if tr:
        if manifest_mode == "full":
            lines.append(_transcript_heading(m, tr, "；完整原文"))
            for seg in tr:
                lines.append(f"[{fmt_ts(seg['start'])}–{fmt_ts(seg['end'])}] {seg['text']}")
        else:
            lines.append(_transcript_heading(m, tr, "；已拆分到 transcript.txt"))
            lines.append(f"时间范围 {fmt_ts(tr[0]['start'])}–{fmt_ts(tr[-1]['end'])}；"
                         f"原文见 transcript.txt（或 --manifest full 内联）")
    else:
        reason = ((bm.get("subtitle") or {}).get("reason") if bm else None)
        lines.append("## 台词/字幕：无（没有同名字幕文件，也没有可读的内嵌字幕轨）"
                     + (f"；{reason}" if reason else ""))
        asr = m.get("asr") or {}
        if m.get("audio_path"):
            lines.append(f"音轨: {m['audio_path']}（16kHz 单声道 WAV，可供上层 ASR 转写）")
        if asr.get("status") == "no_engine":
            lines.append("本地 ASR: 未找到 whisper / faster-whisper（未做语音识别；可由上层对上述音轨转写）")
        elif asr.get("status") == "failed":
            lines.append(f"本地 ASR: 转写失败（{asr.get('engine')}）：{asr.get('error')}")
        elif asr.get("status") == "no_audio":
            lines.append("本地 ASR: 视频无音轨，无法转写")
        elif asr.get("status") == "off":
            lines.append("本地 ASR: 已关闭（--asr off）")
    return "\n".join(lines) + "\n"


def save_manifest(out: Path, m: dict, manifest_mode: str | None = None) -> None:
    """写 manifest.json / manifest.txt；台词原文单独写 transcript.txt（无字幕时移除旧文件）。"""
    mode = str(manifest_mode or (m.get("config") or {}).get("manifest_mode") or "brief").lower()
    if mode not in ("minimal", "brief", "full"):
        mode = "brief"
    m.setdefault("config", {})["manifest_mode"] = mode
    (out / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "manifest.txt").write_text(render_manifest_txt(m, mode), encoding="utf-8")
    tr_path = out / "transcript.txt"
    if m.get("transcript"):
        tr_path.write_text(render_transcript_txt(m), encoding="utf-8")
    else:
        try:
            tr_path.unlink()
        except FileNotFoundError:
            pass


# --------------------------------------------------------------------------- #
# 子命令
# --------------------------------------------------------------------------- #

def cmd_probe(args) -> int:
    try:
        video = resolve_video(args.video)
    except Exception as e:
        print(f"ERROR: {e}")
        return 2
    pr = probe_video(video)
    if args.json:
        _print_json(pr, compact=bool(getattr(args, "compact", False)) or lean_enabled(),
                    fields=getattr(args, "fields", None))
    else:
        print(f"文件: {pr['path']}")
        print(f"时长: {fmt_ts(pr['duration'])} ({pr['duration']}s) | 分辨率: {pr['width']}x{pr['height']} | "
              f"帧率: {pr['fps']} | 编码: {pr['video_codec']}")
        print(f"音轨: {'有' if pr['has_audio'] else '无'} | 内嵌字幕轨: {pr['subtitle_streams']} | "
              f"同名字幕文件: {pr['sidecar_subtitle'] or '无'}")
    return 0


def _apply_jump_candidate(cands: list[dict], max_frames: int, jump_sec: float | None,
                          duration: float) -> tuple[list[dict], str | None, bool, float | None]:
    """把链接空降点插入候选（满额时替换最近的非 start 候选，保证不超帧数）。"""
    out = [dict(c) for c in cands]
    jump_note: str | None = None
    jump_inserted = False
    jump_frame_t: float | None = None
    if jump_sec is None:
        return out, jump_note, jump_inserted, jump_frame_t
    try:
        js = round(float(jump_sec), 3)
    except Exception:
        return out, jump_note, jump_inserted, jump_frame_t
    if js <= 0:
        return out, jump_note, jump_inserted, jump_frame_t
    if duration and js > duration + 0.05:
        return out, f"链接空降点 t={js:g}s（{fmt_ts(js)}）超出视频时长 {fmt_ts(duration)}，未加入自动抽帧", False, None
    near = None
    for c in out:
        if near is None or abs(float(c["t"]) - js) < abs(float(near["t"]) - js):
            near = c
    if near is not None and abs(float(near["t"]) - js) <= 0.6:
        jump_frame_t = round(float(near["t"]), 3)
        jump_note = (f"链接空降点 t={js:g}s（{fmt_ts(js)}）已由自动抽帧 #{out.index(near) + 1} "
                     f"{fmt_ts(jump_frame_t)} 覆盖")
        return out, jump_note, False, jump_frame_t
    replaced_t = None
    if max_frames and len(out) >= max_frames:
        non_start = [c for c in out if c.get("kind") != "start"]
        if non_start:
            victim = min(non_start, key=lambda c: abs(float(c["t"]) - js))
            replaced_t = round(float(victim["t"]), 3)
            out.remove(victim)
    out.append({"t": js, "score": 0.0, "kind": "jump"})
    out.sort(key=lambda c: float(c["t"]))
    jump_inserted = True
    jump_frame_t = js
    replaced_note = f"（替换原 {fmt_ts(replaced_t)} 候选）" if replaced_t is not None else ""
    jump_note = f"链接空降点 t={js:g}s（{fmt_ts(js)}）已插入为自动抽帧候选{replaced_note}"
    return out, jump_note, jump_inserted, jump_frame_t


def build_subtitle_timeline(scan: dict, frames: list[dict], scan_fps: float,
                            include: bool = True) -> tuple[list[dict], int, int]:
    """构造字幕带时间线（默认不生成：include=False 时只返回空列表与事件总数）。"""
    raw_sub_events = detect_subtitle_events(scan.get("sub_scores") or [], scan.get("main_scores") or [], scan_fps)
    if not include:
        return [], len(raw_sub_events), 0
    all_ups = [float(ut) for f in frames for ut in (f.get("subtitle_updates") or [])]
    timeline: list[dict] = []
    for ev in raw_sub_events:
        t = float(ev["t"])
        anchor = frames[0]["idx"] if frames else None
        for f in frames:
            if f["t"] <= t + 1e-6:
                anchor = f["idx"]
            else:
                break
        attached = any(abs(t - ut) <= 0.8 for ut in all_ups)
        timeline.append({"t": t, "score": ev.get("score", 0.0), "frame": anchor, "attached": attached})
    attached_flags = [False] * len(timeline)
    for ut in all_ups:
        best_k, best_d = -1, 0.8
        for k, e in enumerate(timeline):
            if attached_flags[k]:
                continue
            d = abs(float(e["t"]) - ut)
            if d <= best_d:
                best_d, best_k = d, k
        if best_k >= 0:
            attached_flags[best_k] = True
    for k, e in enumerate(timeline):
        e["attached"] = bool(attached_flags[k])
    return timeline, len(raw_sub_events), sum(1 for e in timeline if e["attached"])


def run_frames(video: Path, out: Path, preset: str, quality: str, max_frames: int | None,
               scan_fps: float, bili: dict | None = None, asr: str = "auto",
               asr_model: str | None = None, scan: dict | None = None,
               notes: list[str] | None = None, resolution_note: str | None = None,
               min_gap_sec: float | None = None,
               scene_cut_gap_sec: float | None = None,
               flash_max_sec: float | None = None,
               jump_sec: float | None = None,
               manifest_mode: str | None = None, manifest_arg: str | None = None,
               overview: bool = False, token_budget: int | None = None,
               lean_auto: bool = False, profile: str | None = None,
               tokens_per_frame: float | None = None,
               with_danmaku: bool = False, with_timeline: bool = False,
               dry_run: bool = False, render_output=None) -> tuple[dict, dict]:
    """扫描 + 自适应预设/画质 + 选帧去重 + 抽帧拼图 + 字幕/ASR + 清单；返回 (manifest, summary)。
    render_output(manifest, summary)->str 由调用方传入实际输出渲染器（文本/JSON/fields/bili 前缀），
    账本按真正打印内容计文本 token；LEAN 默认 minimal；运动/文本自适应画质；ASR 成功后超预算则降档重规划。"""
    min_gap_explicit = min_gap_sec is not None
    scene_cut_gap_explicit = scene_cut_gap_sec is not None
    min_gap_sec = MIN_KEEP_GAP_SEC if min_gap_sec is None else max(0.0, float(min_gap_sec))
    scene_cut_gap_sec = SCENE_CUT_GAP_SEC if scene_cut_gap_sec is None else max(0.0, float(scene_cut_gap_sec))
    flash_max_sec = FLASH_MAX_SEC if flash_max_sec is None else max(0.0, float(flash_max_sec))
    max_frames_requested = max_frames is not None
    dry_run = bool(dry_run)
    lean_mode = bool(lean_enabled() or lean_auto)
    requested_preset, requested_quality = preset, quality
    profile_applied = str(profile).strip().lower() if profile else None
    if profile_applied not in ("summary", "qa", "detail"):
        profile_applied = None
    token_budget_applied: int | None = None
    if token_budget is not None:
        try:
            token_budget_applied = max(0, int(token_budget))
        except Exception:
            token_budget_applied = 0
    profile_note = None
    if profile_applied == "summary":
        if preset == "auto":
            preset = "calm"
        if quality == "auto":
            quality = "overview"
        if not max_frames_requested:
            max_frames = 9
        if token_budget_applied is None:
            token_budget_applied = SUMMARY_DEFAULT_BUDGET
        profile_note = f"profile=summary：固定总览（1 张 3×3=9 帧，图像≈222）+ 默认预算 {SUMMARY_DEFAULT_BUDGET} tokens（覆盖清单+摘要/JSON 文本；显式 --token-budget 优先）"
    elif profile_applied == "qa":
        if quality == "auto" and tokens_per_frame is None:
            quality = "eco"
        if not max_frames_requested:
            max_frames = 32
        profile_note = "profile=qa：经济网格 eco，默认最多 32 帧（2 张≈444 image tokens），细节用 zoom/frame"
    elif profile_applied == "detail":
        if preset == "auto":
            preset = "dense"
        if quality == "auto" and tokens_per_frame is None:
            quality = "high"
        if not max_frames_requested:
            max_frames = 24
        profile_note = "profile=detail：dense + high，默认最多 24 帧（4 张≈2240 image tokens）"

    t_start = time.time()
    pr = probe_video(video)
    if scan is None:
        scan = scan_video(video, scan_fps, flash_max_sec=flash_max_sec)
    text_info = scan["text"]
    use_overview = bool(
        overview or profile_applied == "summary" or (
            lean_mode and profile_applied is None
            and requested_preset == "auto" and requested_quality == "auto"
            and not max_frames_requested and token_budget_applied is None
            and float(pr.get("duration") or 0) >= 900.0
        )
    )
    preset_reason = None
    quality_reason = profile_note if profile_applied in ("qa", "detail") else None
    if use_overview:
        if preset == "auto":
            preset, preset_reason = "calm", "总览模式：calm 低密度覆盖抽样，先粗看再补看"
        if quality == "auto":
            quality, quality_reason = ("overview",
                                       "总览档：3×3=9 帧/张（约 222 tokens；标签下限 16px），先总览再 range/zoom")
        if not max_frames_requested:
            max_frames = 9
    else:
        if preset == "auto":
            preset, preset_reason = auto_preset_for(pr["duration"])
        if quality == "auto":
            quality, quality_reason = auto_quality_for(text_info, lean=lean_mode,
                                                       tokens_per_frame=tokens_per_frame,
                                                       motion=scan.get("motion"))
    if profile_applied == "summary":
        quality_reason = profile_note
        preset_reason = preset_reason or "profile=summary：calm 总览"
    elif profile_applied == "detail":
        preset_reason = preset_reason or profile_note
    if (token_budget_applied is not None and requested_quality == "auto" and not use_overview
            and profile_applied is None and tokens_per_frame is None):
        if token_budget_applied <= 300:
            quality, quality_reason = ("overview",
                                       f"token 预算 {token_budget_applied}：选择 overview（9 帧/张，约 222 tokens）")
        else:
            quality, quality_reason = ("eco",
                                       f"token 预算 {token_budget_applied}：选择经济网格 eco（16 帧/张，约 222 tokens）")
    if max_frames is None:
        if lean_mode:
            max_frames = default_max_frames_for_quality(quality, preset)
            if quality_reason and profile_applied is None and not use_overview:
                quality_reason += (f"；默认最多 {max_frames} 帧"
                                   f"（约 ≤{DEFAULT_IMAGE_TOKEN_SOFT_CAP} 图像 tokens；更多帧显式传 --max-frames 或 --profile detail）")
        elif (text_info.get("heavy") and requested_quality == "auto"
              and token_budget_applied is None and profile_applied is None
              and not use_overview and preset != "scene"):
            max_frames = 32
            if quality_reason:
                quality_reason += "；高文本兜底：默认最多 32 帧（2 张≈444 image tokens）"
        else:
            max_frames = MAX_FRAMES_DEFAULT
    max_frames = min(max(1, int(max_frames)), MAX_FRAMES_DEFAULT)

    if manifest_arg is not None:
        manifest_mode = _manifest_mode_arg(argparse.Namespace(
            manifest=manifest_arg, with_danmaku=with_danmaku, with_timeline=with_timeline),
            lean_mode, overview=use_overview)
    elif manifest_mode is None:
        if profile_applied == "summary" and not (with_danmaku or with_timeline):
            # summary 档优先保证极简清单，避免 --no-lean 时 full 清单把文本撑爆默认预算
            manifest_mode = "minimal"
        elif lean_mode:
            manifest_mode = "brief" if (with_danmaku or with_timeline) else "minimal"
        else:
            manifest_mode = "full"
    else:
        manifest_mode = str(manifest_mode).lower()
        if manifest_mode not in ("minimal", "brief", "full"):
            if lean_mode:
                manifest_mode = "brief" if (with_danmaku or with_timeline) else "minimal"
            else:
                manifest_mode = "full"
    include_danmaku = bool(with_danmaku) or (not lean_mode) or manifest_mode == "full"
    include_timeline = bool(with_timeline) or (not lean_mode) or manifest_mode == "full"

    p = PRESETS[preset]
    floor_eff = effective_floor_sec(preset, pr["duration"])
    portrait = bool(pr.get("height") and pr.get("width") and int(pr["height"]) > int(pr["width"]) * 1.05)
    scores = scan["scores"]
    select_stats: dict = {}
    all_cand = select_frames(scores, scan_fps, preset, max_frames=10 ** 9,
                             sub_scores=scan.get("sub_scores"), main_scores=scan.get("main_scores"),
                             page_sigs=scan.get("page_sigs"), band_sigs=scan.get("band_sigs"),
                             flash_flags=scan.get("flash_flags"), stats=select_stats,
                             min_gap_sec=min_gap_sec, scene_cut_gap_sec=scene_cut_gap_sec,
                             blank_kinds=scan.get("blank_kinds"))
    # 字幕先取（无副作用；ASR 仍等拼图完成后才执行），用于预算中的文本估算
    segs, tsrc = get_transcript(video, pr)
    tsrc = resolve_transcript_source(tsrc, video, out)

    param_warnings = _oversample_param_warnings(preset, min_gap_sec, min_gap_explicit,
                                                scene_cut_gap_sec, scene_cut_gap_explicit)
    flash_n = int(select_stats.get("flash_frames_skipped") or 0)
    blank_n = int(select_stats.get("blank_frames_skipped") or 0)
    blank_black_n = int(select_stats.get("blank_black_skipped") or 0)
    blank_white_n = int(select_stats.get("blank_white_skipped") or 0)
    gap_n = int(select_stats.get("gap_suppressed") or 0)
    scene_gap_n = int(select_stats.get("scene_cut_suppressed") or 0)
    selection_scheme = "info_coverage" if (use_overview or quality == "overview") else "uniform"
    tsamples = scan.get("text_samples") or []
    sample_sec = max(1, int(round(scan_fps))) / float(scan_fps)

    def _annotate_text(cs: list[dict]) -> list[dict]:
        for c in cs:
            if tsamples:
                si = max(0, min(len(tsamples) - 1, int(float(c["t"]) / sample_sec)))
                c["text_like"] = bool(tsamples[si])
            else:
                c["text_like"] = False
        return cs

    def _plan_for_cap(cap: int):
        if selection_scheme == "info_coverage":
            cs = information_sample_cands(all_cand, cap, duration=float(pr.get("duration") or 0),
                                          scan=scan, scan_fps=scan_fps)
        else:
            cs = uniform_sample_cands(all_cand, cap)
        cs = _annotate_text([dict(c) for c in cs])
        cs, jn, ji, jft = _apply_jump_candidate(cs, cap, jump_sec, float(pr.get("duration") or 0))
        fp, sp = plan_sheets_meta(cs, quality, preset, 1, 1, portrait=portrait)
        return cs, fp, sp, jn, ji, jft

    def _compose_notes(frames_v: list[dict], sheets_v: list[dict], jump_note_v: str | None,
                       budget_note_v: str | None) -> list[str]:
        nl: list[str] = []
        if preset_reason:
            nl.append(f"预设: {preset_reason}")
        if quality_reason:
            nl.append(f"画质: {quality_reason}")
        if use_overview:
            nl.append(f"总览模式: 本次仅 {len(sheets_v)} 张总览（{len(frames_v)} 帧）；挑 2–3 个疑点时段用 range 补看，"
                      f"细节用 zoom/frame，勿直接重跑 bili")
        if budget_note_v:
            nl.append(budget_note_v)
        nl.extend(param_warnings)
        if jump_note_v:
            nl.append(f"空降点: {jump_note_v}")
        if preset == "scene" and floor_eff < float(p["floor_sec"]):
            nl.append(f"预设: 短视频（{fmt_ts(pr['duration'])} < {p['floor_sec']:.0f}s）scene 兜底间隔自动降为 "
                      f"{floor_eff:.2f}s，保证至少 3 帧而非退化单帧")
        if portrait:
            nl.append("竖屏视频: 已自动切换竖版拼图画布（避免横版画布大片黑边、单帧过小；看不清细节仍可用 frame/zoom）")
        if flash_n or gap_n or scene_gap_n or blank_n:
            parts = []
            if gap_n:
                gap_eff = select_stats.get("min_keep_gap_effective_sec")
                parts.append(f"间隔约束拦截/合并 {gap_n} 次过密候选（非 scene 相邻保留帧最小间隔 "
                             f"{_fmt_sec_effective(min_gap_sec, gap_eff)}）")
            if scene_gap_n:
                scene_eff = select_stats.get("scene_cut_gap_effective_sec")
                parts.append(f"切点约束拦截 {scene_gap_n} 次过密切点（scene 切点最小间隔 "
                             f"{_fmt_sec_effective(scene_cut_gap_sec, scene_eff)}）")
            if flash_n:
                parts.append(f"过滤 {flash_n} 个短时纯白/纯色闪光帧（≤{flash_max_sec:g}s，不计入积分）")
            if blank_n:
                parts.append(f"过滤 {blank_n} 个黑场/过曝无效帧（黑场 {blank_black_n}、过曝 {blank_white_n}，"
                             f"start 取首个有效帧，不计入积分）")
            nl.append("防过采样: " + "；".join(parts))
        for nt in notes or []:
            nl.append(nt)
        return nl

    def _assemble(frames_v: list[dict], sheets_v: list[dict], timeline_v: list[dict],
                  sub_ev_total_v: int, timeline_attached_v: int, asr_v: dict | None,
                  audio_v: Path | None, maxf_v: int,
                  jump_note_v: str | None, jump_inserted_v: bool,
                  jump_frame_t_v: float | None, selection_scheme_v: str) -> dict:
        merged_v = sum(len(f.get("merged") or []) for f in frames_v)
        sub_upd_v = sum(len(f.get("subtitle_updates") or []) for f in frames_v)
        sub_unatt = max(0, int(sub_ev_total_v) - int(timeline_attached_v))
        cfg = {
            "preset": preset, "quality": quality,
            "requested_preset": requested_preset, "requested_quality": requested_quality,
            "preset_reason": preset_reason, "quality_reason": quality_reason,
            "scan_fps": scan_fps,
            "cut_abs": p["cut_abs"], "cut_ratio": p["cut_ratio"],
            "integral_need": p["integral_need"], "floor_sec": floor_eff,
            "floor_sec_configured": p["floor_sec"],
            "layout": "portrait" if portrait else "landscape",
            "has_transcript": bool(segs),
            "band_semantics": "subtitle_band" if segs else "bottom_change_band",
            "max_frames": maxf_v, "candidates_total": len(all_cand),
            "manifest_mode": manifest_mode, "overview": use_overview,
            "selection_scheme": selection_scheme_v,
            "token_budget": token_budget_applied, "lean": lean_mode,
            "profile": profile_applied, "tokens_per_frame": tokens_per_frame,
            "include_danmaku": include_danmaku, "include_timeline": include_timeline,
            "effective": {
                "profile": profile_applied or "auto", "budget": token_budget_applied,
                "manifest": manifest_mode, "frames": len(frames_v), "quality": quality,
                "preset": preset, "lean": bool(lean_mode), "overview": bool(use_overview),
                "include_danmaku": bool(include_danmaku), "include_timeline": bool(include_timeline),
            },
            "min_keep_gap_sec": select_stats.get("min_keep_gap_sec", 0.0),
            "min_keep_gap_effective_sec": select_stats.get("min_keep_gap_effective_sec", 0.0),
            "gap_suppressed": gap_n,
            "scene_cut_gap_sec": select_stats.get("scene_cut_gap_sec", 0.0),
            "scene_cut_gap_effective_sec": select_stats.get("scene_cut_gap_effective_sec", 0.0),
            "scene_cut_suppressed": scene_gap_n,
            "flash_max_sec": round(flash_max_sec, 3),
            "flash_frames_filtered": flash_n,
            "invalid_frames_filtered": blank_n,
            "invalid_black_filtered": blank_black_n,
            "invalid_white_filtered": blank_white_n,
            "jump_sec": round(float(jump_sec), 3) if (jump_sec is not None and jump_note_v) else None,
            "jump_frame_t": jump_frame_t_v,
            "jump_inserted": bool(jump_inserted_v),
            "jump_note": jump_note_v,
            "param_warnings": param_warnings,
            "merged_total": merged_v, "subtitle_updates_total": sub_upd_v,
            "subtitle_events_total": int(sub_ev_total_v),
            "subtitle_timeline_total": len(timeline_v),
            "subtitle_timeline_attached": int(timeline_attached_v),
            "subtitle_timeline_unattached": sub_unatt,
            "subtitle_timeline_compact": bool(segs and sub_unatt > SUB_TIMELINE_COMPACT_UNATTACHED),
            "motion": scan.get("motion"),
            "estimate_scale": image_estimate_scale(),
            "text_density": text_info,
        }
        if resolution_note:
            cfg["resolution_note"] = resolution_note
        m_obj = {
            "schema": SCHEMA,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "video": pr, "config": cfg, "frames": frames_v, "sheets": sheets_v,
            "subtitle_timeline": timeline_v, "transcript": segs, "transcript_source": tsrc,
            "audio_path": str(audio_v) if audio_v else None, "asr": asr_v,
        }
        if bili:
            m_obj["bilibili"] = bili
        return m_obj

    # ---- 统一摘要构造 / 实际输出渲染计费（含 --json/--fields 与 bili 前缀） ----
    def _calc_none_reason(segs_v: list[dict]):
        if segs_v:
            return None
        if bili and isinstance(bili.get("meta"), dict):
            return (bili["meta"].get("subtitle") or {}).get("reason") or "无可用字幕"
        return "没有同名字幕文件，也没有可读的内嵌字幕轨"

    def _render_stdout(manifest_v: dict, summary_v: dict) -> str:
        if render_output is not None:
            return str(render_output(manifest_v, summary_v))
        return "\n".join(_summary_lines(manifest_v, summary_v, transcript_printed=False))

    def _build_summary(frames_v: list[dict], sheets_v: list[dict], timeline_v: list[dict],
                       sub_ev_v: int, timeline_att_v: int, asr_v: dict | None, audio_v: Path | None,
                       cap_v: int, jn_v: str | None, ji_v: bool, jft_v: float | None, scheme_v: str,
                       *, segs_v: list[dict], tsrc_v: str,
                       text_tok_v: int = 0, total_tok_v: int | None = None, rem_v: int | None = None,
                       notes_v: list[str] | None = None, elapsed_v: float = 0.0,
                       dry_flag: bool = False, ledger_path_v: str | None = None) -> dict:
        img_v = sum(int(s["tokens_est"]) for s in sheets_v)
        total_v = img_v + text_tok_v if total_tok_v is None else total_tok_v
        merged_v = sum(len(f.get("merged") or []) for f in frames_v)
        sub_upd_v = sum(len(f.get("subtitle_updates") or []) for f in frames_v)
        sub_unatt_v = max(0, int(sub_ev_v) - int(timeline_att_v))
        return {
            "ok": True, "dry_run": bool(dry_flag), "out": str(out), "manifest": str(out / "manifest.txt"),
            "manifest_json": str(out / "manifest.json"),
            "transcript_file": str(out / "transcript.txt") if segs_v else None,
            "overview": use_overview, "token_budget": token_budget_applied,
            "budget_remaining": rem_v, "scope": BUDGET_SCOPE, "estimated": True,
            "manifest_mode": manifest_mode, "lean": lean_mode,
            "profile": profile_applied, "frames": len(frames_v),
            "effective": {
                "profile": profile_applied or "auto", "budget": token_budget_applied,
                "manifest": manifest_mode, "frames": len(frames_v), "quality": quality,
                "preset": preset, "lean": bool(lean_mode), "overview": bool(use_overview),
                "include_danmaku": bool(include_danmaku), "include_timeline": bool(include_timeline),
            },
            "sheets": [{"id": s["id"], "file": str(out / s["file"]), "t0": s["start"], "t1": s["end"],
                        "tokens_est": s["tokens_est"], "frame_ids": s["frame_ids"]} for s in sheets_v],
            "scanned": len(scores), "transcript_segments": len(segs_v), "transcript_source": tsrc_v,
            "none_reason": _calc_none_reason(segs_v),
            "tokens_est_image": img_v, "tokens_est_text": text_tok_v,
            "tokens_est_total": total_v, "elapsed_sec": round(elapsed_v, 2),
            "estimate_scale": image_estimate_scale(),
            "candidates_total": len(all_cand),
            "min_keep_gap_sec": select_stats.get("min_keep_gap_sec", 0.0),
            "min_keep_gap_effective_sec": select_stats.get("min_keep_gap_effective_sec", 0.0),
            "gap_suppressed": gap_n,
            "scene_cut_gap_sec": select_stats.get("scene_cut_gap_sec", 0.0),
            "scene_cut_gap_effective_sec": select_stats.get("scene_cut_gap_effective_sec", 0.0),
            "scene_cut_suppressed": scene_gap_n,
            "flash_max_sec": round(flash_max_sec, 3), "flash_frames_filtered": flash_n,
            "invalid_frames_filtered": blank_n, "invalid_black_filtered": blank_black_n,
            "invalid_white_filtered": blank_white_n,
            "jump_sec": round(float(jump_sec), 3) if (jump_sec is not None and jn_v) else None,
            "jump_frame_t": jft_v, "jump_inserted": bool(ji_v), "jump_note": jn_v,
            "param_warnings": param_warnings,
            "requested_preset": requested_preset, "preset": preset,
            "requested_quality": requested_quality, "quality": quality,
            "selection_scheme": scheme_v, "include_danmaku": include_danmaku,
            "include_timeline": include_timeline,
            "text_density": text_info, "motion": scan.get("motion"), "merged_total": merged_v,
            "has_transcript": bool(segs_v),
            "band_semantics": "subtitle_band" if segs_v else "bottom_change_band",
            "subtitle_updates_total": sub_upd_v, "subtitle_events_total": int(sub_ev_v),
            "subtitle_timeline_total": len(timeline_v),
            "subtitle_timeline_attached": int(timeline_att_v),
            "subtitle_timeline_unattached": sub_unatt_v,
            "subtitle_timeline_compact": bool(segs_v and sub_unatt_v > SUB_TIMELINE_COMPACT_UNATTACHED),
            "audio_path": str(audio_v) if audio_v else None, "asr": asr_v,
            "notes": list(notes_v or []), "ledger": ledger_path_v,
        }

    def _account(frames_v, sheets_v, timeline_v, sub_ev_v, att_v, asr_v, audio_v, cap_v,
                 jn_v, ji_v, jft_v, scheme_v, *, segs_v, tsrc_v, dry_flag=False, elapsed_v=0.0):
        """按真正要打印的内容（render_output）迭代估算文本 token；返回 (manifest, summary, manifest_tok, img_tok, text_tok, total_tok, rem)。"""
        m_v = _assemble(frames_v, sheets_v, timeline_v, sub_ev_v, att_v, asr_v, audio_v,
                        cap_v, jn_v, ji_v, jft_v, scheme_v)
        manifest_tok_v = estimate_text_tokens(render_manifest_txt(m_v, manifest_mode))
        img_v = sum(int(s["tokens_est"]) for s in sheets_v)
        if dry_flag:
            notes_v = _compose_notes(frames_v, sheets_v, jn_v, None)
            if not segs_v and asr != "off" and pr.get("has_audio"):
                notes_v.append("dry-run 未执行本地 ASR，文本估算不含 ASR 台词")
        else:
            budget_note = (f"命令产物预算 {token_budget_applied} 已记入 {LEDGER_NAME}（scope={BUDGET_SCOPE}，2 小时内有效）；后续 range/zoom/frame 共用剩余额度"
                           if token_budget_applied is not None else None)
            notes_v = _compose_notes(frames_v, sheets_v, jn_v, budget_note)
        ledger_path_v = None if dry_flag else str(_ledger_path(out))
        text_v = manifest_tok_v
        summary_v = None
        for _ in range(12):
            total_v = img_v + text_v
            rem_v = max(0, token_budget_applied - total_v) if token_budget_applied is not None else None
            summary_v = _build_summary(frames_v, sheets_v, timeline_v, sub_ev_v, att_v, asr_v, audio_v,
                                       cap_v, jn_v, ji_v, jft_v, scheme_v, segs_v=segs_v, tsrc_v=tsrc_v,
                                       text_tok_v=text_v, total_tok_v=total_v, rem_v=rem_v,
                                       notes_v=notes_v, elapsed_v=elapsed_v, dry_flag=dry_flag,
                                       ledger_path_v=ledger_path_v)
            out_str = _render_stdout(m_v, summary_v)
            new_text = manifest_tok_v + estimate_text_tokens(out_str)
            if new_text == text_v:
                break
            text_v = new_text
        total_v = img_v + text_v
        rem_v = max(0, token_budget_applied - total_v) if token_budget_applied is not None else None
        summary_v = _build_summary(frames_v, sheets_v, timeline_v, sub_ev_v, att_v, asr_v, audio_v,
                                   cap_v, jn_v, ji_v, jft_v, scheme_v, segs_v=segs_v, tsrc_v=tsrc_v,
                                   text_tok_v=text_v, total_tok_v=total_v, rem_v=rem_v,
                                   notes_v=notes_v, elapsed_v=elapsed_v, dry_flag=dry_flag,
                                   ledger_path_v=ledger_path_v)
        return m_v, summary_v, manifest_tok_v, img_v, text_v, total_v, rem_v

    # ---- 规划（预算 / dry-run 共用）：不落盘，不改 out ----
    best = None
    best_total = 0
    caps = [max_frames] if token_budget_applied is None else list(range(max_frames, 0, -1))
    for cap_i in caps:
        cs, frames_p, sheets_p, jn, ji, jft = _plan_for_cap(cap_i)
        timeline_p, raw_ev_p, att_p = build_subtitle_timeline(scan, frames_p, scan_fps, include=include_timeline)
        m_p, s_p, mt_p, img_p, text_p, total_p, rem_p = _account(
            frames_p, sheets_p, timeline_p, raw_ev_p, att_p, None, None, cap_i, jn, ji, jft, selection_scheme,
            segs_v=segs, tsrc_v=tsrc, dry_flag=dry_run, elapsed_v=0.0)
        best = (cap_i, cs, frames_p, sheets_p, jn, ji, jft, timeline_p, raw_ev_p, att_p, m_p, img_p, text_p)
        best_total = total_p
        if token_budget_applied is None or total_p <= token_budget_applied:
            break
    else:
        _cap, _cs, _fp, _sp, _jn, _ji, _jft, _tl, _rev, _att, _mp, img_min, text_min = best
        raise RuntimeError(
            f"token 预算 {token_budget_applied} 不足：预计文本约 {text_min} + 1 张拼图约 {img_min} = ≈{best_total} tokens；"
            f"请提高 --token-budget 至 ≥{best_total}，或改用 --manifest minimal / 去掉 --with-danmaku/--with-timeline"
        )
    cap, cs, frames_p, sheets_p, jn, ji, jft, timeline_p, raw_ev_p, att_p, m_p, img_p, text_p = best

    if dry_run:
        timeline_d, raw_ev_d, att_d = build_subtitle_timeline(scan, frames_p, scan_fps, include=include_timeline)
        m_d, summary_d, _mt, _img, _txt, _tot, _rem = _account(
            frames_p, sheets_p, timeline_d, raw_ev_d, att_d, None, None, cap, jn, ji, jft, selection_scheme,
            segs_v=segs, tsrc_v=tsrc, dry_flag=True, elapsed_v=round(time.time() - t_start, 2))
        return m_d, summary_d

    # ---- 实际执行：到这里才清理/写入 out ----
    out.mkdir(parents=True, exist_ok=True)
    old = out / "sheets"
    if old.exists():
        for p_old in old.glob("sheet_*.png"):
            p_old.unlink()
    for stale in ("transcript.json", "transcript.srt", "transcript.txt", "vision.txt"):
        sp = out / stale
        if sp.exists():
            sp.unlink()

    frames, sheets = build_sheets(video, out, cs, quality, preset, 1, 1, portrait=portrait)
    for fr, c in zip(frames, cs):
        if c.get("text_like"):
            fr["text_like"] = True

    # 无字幕兜底：导出音轨 + 有本地 ASR 就用
    asr_info = None
    audio_path = None
    if not segs:
        if asr == "off":
            asr_info = {"status": "off", "engine": None}
        elif not pr.get("has_audio"):
            asr_info = {"status": "no_audio", "engine": None}
        else:
            audio_path = extract_audio(video, out)
            if audio_path is None:
                asr_info = {"status": "audio_failed", "engine": None,
                            "error": "ffmpeg 导出音轨失败（可能视频没有可解码音频）"}
            else:
                eng = find_asr_engine()
                if eng:
                    asr_segs, err = run_asr(eng, audio_path, out, asr_model)
                    if asr_segs:
                        segs, tsrc = asr_segs, f"asr:{eng['name']}"
                        asr_info = {"status": "ok", "engine": eng["name"],
                                    "model": asr_model or ASR_DEFAULT_MODEL, "segments": len(segs)}
                    else:
                        asr_info = {"status": "failed", "engine": eng["name"], "error": err}
                else:
                    asr_info = {"status": "no_engine", "engine": None,
                                "message": "未找到本地 whisper / faster-whisper"}

    # ASR 成功/实际输出变化后超预算时，降帧重规划并重建拼图（严格不超）
    while True:
        timeline, sub_ev_total, timeline_attached = build_subtitle_timeline(
            scan, frames, scan_fps, include=include_timeline)
        manifest, summary_v, manifest_tok, img_tok, text_tok, total_tok, rem_v = _account(
            frames, sheets, timeline, sub_ev_total, timeline_attached, asr_info, audio_path,
            cap, jn, ji, jft, selection_scheme, segs_v=segs, tsrc_v=tsrc, dry_flag=False,
            elapsed_v=round(time.time() - t_start, 2))
        if token_budget_applied is None or total_tok <= token_budget_applied:
            break
        found_cap = None
        for c2 in range(cap - 1, 0, -1):
            cs2, fr2, sh2, jn2, ji2, jft2 = _plan_for_cap(c2)
            tl2, ev2, att2 = build_subtitle_timeline(scan, fr2, scan_fps, include=include_timeline)
            _m2, _s2, _mt2, _img2, _text2, total2, _rem2 = _account(
                fr2, sh2, tl2, ev2, att2, asr_info, audio_path, c2, jn2, ji2, jft2, selection_scheme,
                segs_v=segs, tsrc_v=tsrc, dry_flag=False, elapsed_v=round(time.time() - t_start, 2))
            if total2 <= token_budget_applied:
                found_cap = (c2, cs2, jn2, ji2, jft2)
                break
        if found_cap is None:
            raise RuntimeError(
                f"token 预算 {token_budget_applied} 不足：含 ASR/实际输出后预计至少 图像 {img_tok} + 文本 {text_tok} = ≈{total_tok} tokens；"
                f"请提高 --token-budget 至 ≥{total_tok}，或改用 --manifest minimal / 去掉 --with-danmaku/--with-timeline")
        cap, cs, jn, ji, jft = found_cap
        for p_old in (out / "sheets").glob("sheet_*.png"):
            p_old.unlink()
        frames, sheets = build_sheets(video, out, cs, quality, preset, 1, 1, portrait=portrait)
        for fr, c in zip(frames, cs):
            if c.get("text_like"):
                fr["text_like"] = True

    save_manifest(out, manifest, manifest_mode)
    if segs:
        (out / "transcript.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
        write_srt(out / "transcript.srt", segs)

    ledger = _new_budget_ledger(token_budget_applied)
    _ledger_record(ledger, "bili" if bili else "frames", img_tok, text_tok,
                   extra={"frames": len(frames), "sheets": len(sheets), "quality": quality,
                          "preset": preset, "profile": profile_applied})
    _save_budget_ledger(out, ledger)
    remaining = _ledger_remaining(ledger)
    summary_final = summary_v
    if summary_final.get("budget_remaining") != remaining:
        summary_final = dict(summary_final, budget_remaining=remaining)
    summary_final["ledger"] = str(_ledger_path(out))
    return manifest, summary_final


def _summary_lines(manifest: dict, summary: dict, transcript_printed: bool = False) -> list[str]:
    """生成文本摘要行（供实际输出与 token 估算共用；LEAN 下更紧凑）。"""
    out = Path(summary["out"])
    frames = manifest.get("frames", [])
    total_cand = manifest.get("config", {}).get("candidates_total")
    lean = bool(summary.get("lean"))
    dry = bool(summary.get("dry_run"))
    img_tok = int(summary.get("tokens_est_image") if summary.get("tokens_est_image") is not None
                  else (summary.get("tokens_est_total") or 0))
    txt_tok = int(summary.get("tokens_est_text") or 0)
    total_tok = int(summary.get("tokens_est_total") or (img_tok + txt_tok))
    rem = summary.get("budget_remaining")
    tok_part = f"图像≈{img_tok} + 文本≈{txt_tok} ≈ {total_tok} tokens"
    if rem is not None:
        tok_part += f"，预算剩余 {rem}"
    note = ""
    if total_cand and total_cand > len(frames) and not lean:
        how = "信息量优先覆盖抽样" if manifest.get("config", {}).get("selection_scheme") == "info_coverage" else "全片均匀抽样"
        note = f"（候选 {total_cand} 帧→{how}）"
    lines: list[str] = []
    if dry:
        lines.append(f"dry-run 估算：{summary['frames']} 帧 / {len(summary['sheets'])} 张拼图{note}"
                     f"（{tok_part}；未出图/未写清单/未记账本）")
    elif lean:
        lines.append(f"完成：{summary['frames']} 帧 / {len(summary['sheets'])} 张拼图{note}"
                     f"（扫描 {summary['scanned']} 帧，{summary['elapsed_sec']:.1f}s；{tok_part}）")
    else:
        lines.append(f"完成：保留 {summary['frames']} 帧 / {len(summary['sheets'])} 张拼图{note}"
                     f"（扫描 {summary['scanned']} 帧，用时 {summary['elapsed_sec']:.1f}s，预计 {tok_part}）")
    lines.append(f"工作目录: {out}")
    eff = summary.get("effective")
    if isinstance(eff, dict):
        def _ev(key):
            v = eff.get(key)
            if v is None:
                return "none"
            if isinstance(v, bool):
                return "on" if v else "off"
            return str(v)
        lines.append("生效配置: " + " ".join(
            f"{k}={_ev(src)}" for k, src in (
                ("profile", "profile"), ("budget", "budget"), ("manifest", "manifest"),
                ("frames", "frames"), ("quality", "quality"), ("preset", "preset"),
                ("lean", "lean"), ("overview", "overview"),
                ("danmaku", "include_danmaku"), ("timeline", "include_timeline"))))
    if lean:
        lines.append("清单: manifest.txt（完整 JSON: manifest.json）")
    else:
        lines.append(f"清单: {out / 'manifest.txt'}（完整 JSON: {out / 'manifest.json'}）")
    if not lean:
        lines.append("清理: 产物已登记（`files` 查看，`cleanup` 一键清理；凭证保留）")
    notes = list(summary.get("notes") or [])
    if lean:
        skip_prefixes = ("预设:", "画质:", "LEAN", "防过采样:", "竖屏视频:")
        if dry:
            skip_prefixes = skip_prefixes + ("dry-run 估算：",)
        new_notes: list[str] = []
        for nt in notes:
            s_nt = str(nt)
            if s_nt.startswith(skip_prefixes):
                continue
            if s_nt.startswith("任务预算 ") or s_nt.startswith("命令产物预算 "):
                continue  # 头部已报 图像+文本+预算剩余；预算明细在 JSON/账本
            if s_nt.startswith("总览模式:"):
                s_nt = "总览：疑点用 range/zoom/frame 补看，勿重跑 bili"
            new_notes.append(s_nt)
        notes = new_notes
    for nt in notes:
        lines.append(f"提示: {nt}")
    if summary.get("sheets"):
        lines.append("拼图（按顺序逐张查看）:" if not lean else "拼图:")
        for s in summary["sheets"]:
            t0 = s.get("t0", s.get("start", 0.0))
            t1 = s.get("t1", s.get("end", 0.0))
            fp = str(s["file"])
            if lean:
                try:
                    fp = Path(fp).resolve().relative_to(out.resolve()).as_posix()
                except Exception:
                    fp = Path(fp).name
                lines.append(f"  - {fp} (#{s['frame_ids'][0]}–#{s['frame_ids'][-1]}, "
                             f"{fmt_ts(t0)}–{fmt_ts(t1)}, ≈{s['tokens_est']})")
            else:
                lines.append(f"  - {fp}  (#{s['frame_ids'][0]}–#{s['frame_ids'][-1]}, "
                             f"{fmt_ts(t0)}–{fmt_ts(t1)}, 约 {s['tokens_est']} tokens)")
    segs_n = summary.get("transcript_segments") or 0
    tsrc = summary.get("transcript_source") or ""
    audio = summary.get("audio_path")
    asr = summary.get("asr") or {}
    if dry:
        if segs_n:
            lines.append(f"字幕/台词: {segs_n} 段（dry-run 未写 transcript.txt）")
        elif not transcript_printed:
            lines.append(f"字幕/台词: 无（{summary.get('none_reason') or '没有同名字幕文件，也没有可读的内嵌字幕轨'}）")
        return lines
    if segs_n:
        tr_file = summary.get("transcript_file") or str(out / "transcript.txt")
        if lean:
            src = f"本地ASR {tsrc}" if tsrc.startswith("asr:") else tsrc
            lines.append(f"字幕: {segs_n} 段（{src}）→ {tr_file}")
            if audio:
                lines.append(f"音轨: {audio}")
        elif tsrc.startswith("asr:"):
            lines.append(f"台词/字幕: {segs_n} 段（本地 ASR 语音识别，来源 {tsrc}；非官方字幕）已写入 {tr_file}")
            if audio:
                lines.append(f"音轨: {audio}")
        else:
            lines.append(f"字幕/台词: {segs_n} 段（来源 {tsrc}）已写入 {tr_file}（清单仅摘要）")
    else:
        if not transcript_printed:
            lines.append(f"字幕/台词: 无（{summary.get('none_reason') or '没有同名字幕文件，也没有可读的内嵌字幕轨'}）")
        if audio:
            lines.append(f"音轨已导出: {audio}（16kHz 单声道 WAV，可供上层/本地 ASR 转写）")
        if asr.get("status") == "no_engine":
            msg = "本地 ASR: 未找到 whisper / faster-whisper"
            if not lean:
                msg += "；安装 `pip install -U faster-whisper` 后重跑 transcript 可自动转写，或把上面的音轨交给上层转写"
            lines.append(msg)
        elif asr.get("status") == "failed":
            lines.append(f"本地 ASR: 转写失败（{asr.get('engine')}）: {asr.get('error')}")
        elif asr.get("status") == "audio_failed":
            lines.append(f"音轨导出失败: {asr.get('error')}")
        elif asr.get("status") == "no_audio":
            lines.append("本地 ASR: 视频无音轨，无法转写")
        elif asr.get("status") == "off":
            lines.append("本地 ASR: 已关闭（--asr off）")
    if isinstance(summary.get("vision"), dict):
        vt = _vision.format_vision_text(summary["vision"])
        if vt:
            lines.extend(["", *vt.splitlines()])
    return lines


def _print_frames_summary(manifest: dict, summary: dict, transcript_printed: bool = False) -> None:
    print("\n".join(_summary_lines(manifest, summary, transcript_printed=transcript_printed)))


def _cmd_frames_impl(args) -> int:
    err = _validate_cli_args(args)
    if err:
        print(f"ERROR: {err}")
        return 2
    if _is_tier_mode(args):
        return _cmd_tier_video(args, "frames")
    out = Path(args.out).expanduser().resolve() if args.out else None
    if out is None and is_bili_input(args.video):
        out = default_bili_out_dir(parse_bili_input(args.video))
    try:
        video = resolve_video(args.video, out)
    except Exception as e:
        print(f"ERROR: {e}")
        return 2
    if out is None:
        out = default_out_dir(video)
    budget_conflict = _frames_budget_reset_required(out, args, "frames")
    if budget_conflict:
        print(f"ERROR: {budget_conflict}")
        return 2
    bili = load_bili_extra(out) if is_bili_input(args.video) else None
    jump_sec = None
    if bili is not None:
        try:
            jump_sec = parse_bili_input(args.video).get("start_sec")
        except Exception:
            jump_sec = None
    lean = lean_enabled()
    fields_arg = getattr(args, "fields", None)
    compact_arg = bool(getattr(args, "compact", False)) or lean

    def _render_out(manifest_v, summary_v):
        if args.json:
            payload = _lean_frames_payload(summary_v) if lean else summary_v
            return _json_text(payload, compact=compact_arg, fields=fields_arg)
        return "\n".join(_summary_lines(manifest_v, summary_v))

    try:
        manifest, summary = run_frames(video, out, args.preset, args.quality, args.max_frames,
                                       args.scan_fps, bili=bili, asr=args.asr, asr_model=args.asr_model,
                                       min_gap_sec=args.min_gap,
                                       scene_cut_gap_sec=args.scene_cut_gap,
                                       flash_max_sec=args.flash_max_sec,
                                       jump_sec=jump_sec,
                                       manifest_mode=None,
                                       manifest_arg=getattr(args, "manifest", None),
                                       overview=bool(getattr(args, "overview", False)),
                                       token_budget=getattr(args, "token_budget", None),
                                       lean_auto=lean,
                                       profile=getattr(args, "profile", None),
                                       tokens_per_frame=getattr(args, "tokens_per_frame", None),
                                       with_danmaku=bool(getattr(args, "with_danmaku", False)),
                                       with_timeline=bool(getattr(args, "with_timeline", False)),
                                       dry_run=_is_dry_run(args), render_output=_render_out)
    except Exception as e:
        print(f"ERROR: 选帧/拼图失败: {e}")
        return 2
    if not summary.get("dry_run"):
        _legacy_attach_vision(args, out, manifest, summary)
        register_artifact(out, category="output", kind="dir")
    print(_render_out(manifest, summary))
    return 0


# --------------------------------------------------------------------------- #
# 视频解读档位（minimum/low/medium/high/max/custom）
# --------------------------------------------------------------------------- #

TIER_TABLE = {
    "minimum": {"label": "最低", "text_chars": 512, "pages": 0, "landscape": (2, 2), "portrait": (3, 3)},
    "low":     {"label": "低",   "text_chars": 512, "pages": 1, "landscape": (2, 2), "portrait": (3, 3)},
    "medium":  {"label": "中",   "text_chars": 1024, "pages": 3, "landscape": (2, 2), "portrait": (3, 3)},
    "high":    {"label": "高",   "text_chars": 1024, "pages": 6, "landscape": (2, 2), "portrait": (3, 3)},
    "max":     {"label": "最高", "text_chars": 1024, "pages": 9, "landscape": (2, 2), "portrait": (3, 3)},
}
TIER_ALIASES = {
    "minimum": "minimum", "min": "minimum", "最低": "minimum",
    "low": "low", "低": "low", "低档": "low",
    "medium": "medium", "mid": "medium", "中": "medium", "中档": "medium",
    "high": "high", "高": "high", "高档": "high",
    "max": "max", "maximum": "max", "最高": "max", "最高档": "max",
    "custom": "custom", "自定义": "custom", "自定义档": "custom",
}
TIER_UNLOCK_FACTORS = {"medium": 1, "high": 3, "max": 6}
TIER_FIXED_INTERVAL_SEC = 5.0
MIN_FILL_GAP_SEC = 0.1
_TIER_CUSTOM_VALUE_KEYS = ("sheets", "grid", "sheet_size", "text_budget", "sample_interval")
_TIER_ARG_KEYS = ("tier", "sheets", "grid", "sheet_size", "text_budget", "sample_interval",
                  "range_spec", "confirm_tier", "confirm_advanced")


class TierConfigError(ValueError):
    pass


def _is_tier_mode(args) -> bool:
    """未显式选择旧版 --profile/--quality/--max-frames 等时，frames/bili 默认走新档位；显式档位参数强制走新档位。"""
    cmd = getattr(args, "cmd", None)
    if cmd not in ("bili", "frames"):
        return False
    has_tier = any(getattr(args, k, None) not in (None, False) for k in _TIER_ARG_KEYS)
    if has_tier:
        return True
    legacy_keys = ("profile", "tokens_per_frame", "overview", "with_danmaku", "with_timeline", "manifest")
    if any(getattr(args, k, None) not in (None, False) for k in legacy_keys):
        return False
    if (getattr(args, "quality", "auto") or "auto") != "auto":
        return False
    if (getattr(args, "preset", "auto") or "auto") != "auto":
        return False
    if getattr(args, "max_frames", None) is not None:
        return False
    return True


def _tier_parse_grid(spec) -> tuple[int, int]:
    m = re.match(r"^\s*(\d+)\s*[xX×*,]\s*(\d+)\s*$", str(spec or ""))
    if not m:
        raise TierConfigError(f"无法识别 --grid: {spec!r}（示例: 3x3、2x2、2x3；列x行）")
    c, r = int(m.group(1)), int(m.group(2))
    if c <= 0 or r <= 0:
        raise TierConfigError(f"--grid 行列必须为正整数，收到: {spec!r}")
    return c, r


def _tier_parse_sheet_size(spec) -> tuple[str, object]:
    s = str(spec or "1080p").strip().lower()
    m = re.match(r"^(\d{3,4})p$", s)
    if m:
        return "p", int(m.group(1))
    m = re.match(r"^(\d+)\s*[xX×*,]\s*(\d+)$", s)
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        if w <= 0 or h <= 0:
            raise TierConfigError(f"--sheet-size 宽高必须为正整数，收到: {spec!r}")
        return "wxh", (w, h)
    raise TierConfigError(f"无法识别 --sheet-size: {spec!r}（示例: 1080p、720p、1920x1080、1080x1920）")


def _tier_sheet_dims(size_spec, portrait: bool) -> tuple[int, int]:
    kind, val = size_spec
    if kind == "p":
        return (int(val), int(round(int(val) * 16 / 9))) if portrait else (int(round(int(val) * 16 / 9)), int(val))
    return int(val[0]), int(val[1])


def _tier_orientation_from_video(width: int, height: int) -> bool:
    return bool(width and height and int(height) > int(width) * 1.05)


def _tier_orientation_from_meta(meta: dict) -> bool:
    dim = meta.get("dimension") if isinstance(meta.get("dimension"), dict) else {}
    w, h, rot = int(dim.get("width") or 0), int(dim.get("height") or 0), int(dim.get("rotate") or 0)
    if rot in (90, 270):
        w, h = h, w
    return _tier_orientation_from_video(w, h)


def _tier_resolve_config(args, portrait: bool | None = None) -> dict:
    """解析档位与自定义参数；语法错误抛 TierConfigError；未确认的越界通过 blocked 返回（不抛）。"""
    tier_raw = getattr(args, "tier", None)
    custom_vals = {k: getattr(args, k, None) for k in _TIER_CUSTOM_VALUE_KEYS}
    custom_any = any(v is not None for v in custom_vals.values())
    if tier_raw is None:
        tier = "custom" if custom_any else "low"
    else:
        key = str(tier_raw).strip().lower()
        if key not in TIER_ALIASES:
            raise TierConfigError(f"未知 --tier: {tier_raw!r}（可选: minimum/min、low、medium/mid、high、max/maximum、custom 或 最低/低/中/高/最高/自定义）")
        tier = TIER_ALIASES[key]
    if tier != "custom":
        extras = [k for k in _TIER_CUSTOM_VALUE_KEYS if custom_vals.get(k) is not None]
        if extras:
            raise TierConfigError(f"--{extras[0].replace('_', '-')} 等自定义参数仅用于 --tier custom；固定档请直接选 --tier {tier}")
        spec = TIER_TABLE[tier]
        cols, rows = spec["portrait" if portrait else "landscape"]
        return {"tier": tier, "label": spec["label"], "custom": False, "pages": spec["pages"],
                "cols": cols, "rows": rows, "text_budget": spec["text_chars"],
                "sample_interval": TIER_FIXED_INTERVAL_SEC, "sheet_size": ("p", 1080),
                "blocked": None}
    # custom
    sheets = 1 if custom_vals["sheets"] is None else int(custom_vals["sheets"])
    if sheets < 0:
        raise TierConfigError("--sheets 不能为负数（0=纯文本）")
    grid_spec = custom_vals["grid"]
    if grid_spec is None:
        cols, rows = (3, 3) if portrait else (2, 2)
    else:
        cols, rows = _tier_parse_grid(grid_spec)
    size_spec = _tier_parse_sheet_size(custom_vals["sheet_size"])
    tb = 1024 if custom_vals["text_budget"] is None else int(custom_vals["text_budget"])
    if tb < 0:
        raise TierConfigError("--text-budget 不能为负数（0=不输出正文）")
    interval = 5.0 if custom_vals["sample_interval"] is None else float(custom_vals["sample_interval"])
    if not math.isfinite(interval) or interval <= 0:
        raise TierConfigError("--sample-interval 必须为正数（秒）")
    reasons = []
    if sheets > 12:
        reasons.append(f"sheets={sheets} > 12")
    if cols > 3 or rows > 3:
        reasons.append(f"grid={cols}x{rows} 超过 3×3")
    if size_spec[0] == "p":
        if size_spec[1] > 1080:
            reasons.append(f"sheet-size={size_spec[1]}p 超过 1080P")
    else:
        sw, sh = size_spec[1]
        if max(sw, sh) > 1920 or min(sw, sh) > 1080:
            reasons.append(f"sheet-size={sw}x{sh} 超过 1080P（横 1920×1080 / 竖 1080×1920）")
    if tb > 2048:
        reasons.append(f"text-budget={tb} > 2048")
    if interval < 1 or interval > 30:
        reasons.append(f"sample-interval={interval:g}s 超出 1–30s")
    blocked = None
    if reasons and not getattr(args, "confirm_advanced", False):
        blocked = {"ok": False, "code": "advanced_confirmation_required", "tier": "custom",
                   "reasons": reasons, "requested": {"sheets": sheets, "grid": f"{cols}x{rows}",
                                                     "sheet_size": str(custom_vals["sheet_size"] or "1080p"),
                                                     "text_budget": tb, "sample_interval": interval},
                   "hint": "自定义参数超出自动放行区，需加 --confirm-advanced 确认后执行（不设硬拒绝上限）"}
    return {"tier": "custom", "label": "自定义", "custom": True, "pages": sheets,
            "cols": cols, "rows": rows, "text_budget": tb, "sample_interval": interval,
            "sheet_size": size_spec, "blocked": blocked, "advanced_reasons": reasons}


def _tier_max_feasible(duration: float, portrait: bool) -> tuple[str, dict]:
    per = 9 if portrait else 4
    p = (max(0.0, float(duration)) / TIER_FIXED_INTERVAL_SEC) / per
    feas = "low"
    for t in ("medium", "high", "max"):
        if p > TIER_UNLOCK_FACTORS[t]:
            feas = t
    return feas, {"p": round(p, 4), "per_sheet": per, "duration_sec": round(float(duration), 3)}


def _tier_fixed_unlock_hint(tier: str, duration: float, portrait: bool) -> dict | None:
    if tier not in TIER_UNLOCK_FACTORS:
        return None
    feas, calc = _tier_max_feasible(duration, portrait)
    order = ["low", "medium", "high", "max"]
    if order.index(tier) <= order.index(feas):
        return None
    spec = TIER_TABLE[tier]
    cols, rows = spec["portrait" if portrait else "landscape"]
    return {"ok": False, "code": "tier_locked", "requested_tier": tier,
            "requested_label": spec["label"], "max_feasible_tier": feas,
            "max_feasible_label": TIER_TABLE[feas]["label"],
            "duration_sec": round(float(duration), 3), "layout": "portrait" if portrait else "landscape",
            "estimated_frames": spec["pages"] * cols * rows, "estimated_interval_sec": TIER_FIXED_INTERVAL_SEC,
            "calc": calc,
            "hint": (f"视频{'竖屏' if portrait else '横屏'}{float(duration):g} 秒按 5 秒/帧不足 {spec['pages']} 张 "
                     f"{cols}×{rows} 拼图，{spec['label']}档未解锁；最高可用 {TIER_TABLE[feas]['label']}档，"
                     f"确认强制执行请加 --confirm-tier")}


def _tier_plan_times(start: float, end: float, interval: float, target_frames: int) -> tuple[list[dict], dict]:
    """在 [start,end] 内按 interval 生成基础采样时间；不够目标帧数时按最大间隔加密补帧并标 kind=fill。"""
    span = max(0.0, float(end) - float(start))
    if target_frames <= 0:
        return [], {"base_count": 0, "fill_count": 0, "reduced": False, "max_slots": 0}
    max_slots = max(1, int(math.floor(span / MIN_FILL_GAP_SEC)) + 1) if span > 0 else 1
    reduced = target_frames > max_slots
    target = min(int(target_frames), max_slots)
    base_n = max(1, int(math.ceil(span / interval))) if span > 0 else 1
    base = [start + (i + 0.5) * span / base_n for i in range(base_n)] if span > 0 else [start]
    if base_n >= target:
        if target == 1:
            sel = [base[len(base) // 2]]
        else:
            sel = [base[int(round(i * (base_n - 1) / (target - 1)))] for i in range(target)]
        times = sorted({round(t, 3) for t in sel})
        return [{"t": t, "kind": "sample"} for t in times], {
            "base_count": base_n, "fill_count": 0, "reduced": reduced, "max_slots": max_slots}
    times = [round(t, 3) for t in base]
    fill_set: set[float] = set()
    pts = sorted([start] + times + [end])
    while len(times) < target:
        best = None
        for i in range(len(pts) - 1):
            gap = pts[i + 1] - pts[i]
            if gap < MIN_FILL_GAP_SEC:
                continue
            mid = (pts[i] + pts[i + 1]) / 2.0
            if all(abs(mid - t) >= MIN_FILL_GAP_SEC for t in times):
                if best is None or gap > best[0]:
                    best = (gap, mid)
        if best is None:
            break
        mid = round(best[1], 3)
        times.append(mid); fill_set.add(mid); pts = sorted([start] + times + [end])
    times = sorted(times)
    out = [{"t": t, "kind": ("fill" if t in fill_set else "sample")} for t in times]
    return out, {"base_count": base_n, "fill_count": len(fill_set),
                 "reduced": reduced or len(out) < target_frames, "max_slots": max_slots}


def _tier_adaptive_grid(n: int, cols: int, rows: int, aspect: float) -> tuple[int, int]:
    """末页帧数不足时的无黑格自适应网格（尽量恰好放满）。"""
    n = max(1, int(n))
    if n == 1:
        return 1, 1
    best = None
    max_c = max(cols, n)
    max_r = max(rows, n)
    for r in range(1, max_r + 1):
        for c in range(1, max_c + 1):
            if c * r < n:
                continue
            empty = c * r - n
            score = empty * 1000 + abs(math.log(max(1e-6, (c / r) / max(1e-6, aspect))))
            if best is None or score < best[0]:
                best = (score, c, r)
    return (best[1], best[2]) if best else (cols, rows)


def _tier_partial_tile_dims(gc: int, gr: int, canvas_w: int, canvas_h: int,
                            portrait: bool) -> tuple[int, int]:
    """末页/缩减页的自适应格子尺寸：按视频朝向收紧画布，避免小格上下/左右出现大片黑边。"""
    tw_box = max(2, canvas_w // gc)
    th_box = max(2, canvas_h // gr)
    aspect = (9.0 / 16.0) if portrait else (16.0 / 9.0)
    if tw_box / aspect <= th_box:
        th = max(2, int(round(tw_box / aspect)))
        tw = tw_box
    else:
        th = th_box
        tw = max(2, min(tw_box, int(round(th * aspect))))
    return tw, th


def build_tier_sheets(video: Path, out: Path, plan_times: list[dict], cols: int, rows: int,
                      canvas_w: int, canvas_h: int, portrait: bool) -> tuple[list[dict], list[dict]]:
    """按档位网格/画布抽帧拼图；时间顺序入图；补帧画面左上角带“补”字标；末页不足时自适应无黑格。"""
    frames: list[dict] = []
    sheets: list[dict] = []
    if not plan_times:
        return frames, sheets
    per = cols * rows
    font_filter = _drawtext_font_filter(cjk=True)
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vlm_tier_") as td:
        tmp = Path(td)
        sid = 1
        for page_i in range(0, len(plan_times), per):
            group = plan_times[page_i:page_i + per]
            n = len(group)
            if n == per:
                gc, gr = cols, rows
                tw = max(2, canvas_w // gc); th = max(2, canvas_h // gr)
            else:
                gc, gr = _tier_adaptive_grid(n, cols, rows, canvas_w / float(canvas_h))
                tw, th = _tier_partial_tile_dims(gc, gr, canvas_w, canvas_h, portrait)
            fsize = tile_font_size(th)
            tiles: list[bytes] = []
            fids: list[int] = []
            for k, item in enumerate(group):
                idx = len(frames) + 1
                is_fill = item.get("kind") == "fill"
                label = (f"补 " if is_fill else "") + f"#{idx} {fmt_ts(item['t'])}"
                tiles.append(extract_tile(video, item["t"], tw, th, label, tmp, font_filter, fsize))
                fr = {"idx": idx, "t": item["t"], "kind": "fill" if is_fill else "sample",
                      "fill": bool(is_fill), "supplement": bool(is_fill), "sheet": sid,
                      "row": k // gc, "col": k % gc}
                frames.append(fr)
                fids.append(idx)
            img = compose_sheet(tiles, gc, gr, tw, th)
            rel = f"sheets/sheet_{sid:03d}.png"
            write_png(out / rel, gc * tw, gr * th, img)
            sheets.append({"id": sid, "file": rel, "start": group[0]["t"], "end": group[-1]["t"],
                           "frame_ids": fids, "cols": gc, "rows": gr, "portrait": bool(portrait),
                           "canvas_width": gc * tw, "canvas_height": gr * th,
                           "fill_count": sum(1 for x in group if x.get("kind") == "fill"),
                           "tokens_est": estimate_image_tokens(gc * tw, gr * th)})
            sid += 1
    return frames, sheets


def bili_fetch_hot_comments(aid, cookie: str | None = None, limit: int = 60) -> list[dict]:
    """取热评（按点赞降序；跳过带图片/GIF 的评论），只读接口；失败返回空列表由调用方记录。"""
    if not aid:
        return []
    replies: list[dict] = []
    endpoints = [
        ("https://api.bilibili.com/x/v2/reply/main", {"type": 1, "oid": aid, "mode": 3, "ps": min(30, max(1, limit)), "pn": 1}),
        ("https://api.bilibili.com/x/v2/reply/hot", {"type": 1, "oid": aid, "ps": min(30, max(1, limit)), "pn": 1}),
    ]
    for url, params in endpoints:
        try:
            d = _bili_api(url, params, cookie)
            arr = d.get("replies") or d.get("hots") or []
            if arr:
                replies = arr
                break
        except Exception:
            continue
    out: list[dict] = []
    seen: set = set()
    for c in replies:
        if not isinstance(c, dict):
            continue
        content = c.get("content") if isinstance(c.get("content"), dict) else {}
        if content.get("pictures"):
            continue
        msg = " ".join(str(content.get("message") or "").split())
        if not msg:
            continue
        member = c.get("member") if isinstance(c.get("member"), dict) else {}
        mid = member.get("mid") or c.get("mid") or ""
        name = member.get("uname") or member.get("name") or "匿名"
        rpid = c.get("rpid")
        if rpid in seen:
            continue
        seen.add(rpid)
        try:
            like = int(c.get("like") or 0)
        except Exception:
            like = 0
        out.append({"rpid": rpid, "like": like, "uid": mid, "name": name, "content": msg})
    out.sort(key=lambda x: -x["like"])
    return out[:max(0, int(limit))]


def bili_fetch_hot_comments_raw(aid, cookie: str | None = None, limit: int = 80) -> list[dict]:
    """抓热评原始候选（保留带图/GIF 标记，供 comments_raw.json 缓存；采样时再过滤）。"""
    if not aid:
        return []
    replies: list[dict] = []
    endpoints = [
        ("https://api.bilibili.com/x/v2/reply/main", {"type": 1, "oid": aid, "mode": 3, "ps": min(30, max(1, limit)), "pn": 1}),
        ("https://api.bilibili.com/x/v2/reply/hot", {"type": 1, "oid": aid, "ps": min(30, max(1, limit)), "pn": 1}),
    ]
    for url, params in endpoints:
        try:
            d = _bili_api(url, params, cookie)
            arr = d.get("replies") or d.get("hots") or []
            if arr:
                replies = arr
                break
        except Exception:
            continue
    out: list[dict] = []
    seen: set = set()
    for c in replies:
        if not isinstance(c, dict):
            continue
        content = c.get("content") if isinstance(c.get("content"), dict) else {}
        pics = content.get("pictures") if isinstance(content.get("pictures"), list) else []
        msg = " ".join(str(content.get("message") or "").split())
        if not msg:
            continue
        member = c.get("member") if isinstance(c.get("member"), dict) else {}
        mid = member.get("mid") or c.get("mid") or ""
        name = member.get("uname") or member.get("name") or "匿名"
        rpid = c.get("rpid")
        if rpid in seen:
            continue
        seen.add(rpid)
        try:
            like = int(c.get("like") or 0)
        except Exception:
            like = 0
        out.append({"rpid": rpid, "like": like, "uid": mid, "name": name, "content": msg,
                    "has_picture": bool(pics), "pictures_count": len(pics)})
    out.sort(key=lambda x: -x["like"])
    return out[:max(0, int(limit))]


def _bili_filter_hot_comments(raw: list[dict], limit: int = 60) -> list[dict]:
    """从原始热评候选过滤带图/GIF 与空内容，返回 build_tier_summary_text 所需字段。"""
    out: list[dict] = []
    for c in raw or []:
        if not isinstance(c, dict) or c.get("has_picture"):
            continue
        msg = " ".join(str(c.get("content") or "").split())
        if not msg:
            continue
        out.append({"rpid": c.get("rpid"), "like": int(c.get("like") or 0),
                    "uid": c.get("uid") or "", "name": c.get("name") or "匿名", "content": msg})
    out.sort(key=lambda x: -x["like"])
    return out[:max(0, int(limit))]


def bili_load_hot_comments(aid, raw_dir: Path, cookie: str | None = None, limit: int = 80,
                           refresh: bool = False, persist: bool = True) -> tuple[list[dict], str]:
    """优先读 cache/bili/<BV>_p<page>/comments_raw.json，无缓存或 refresh 时重取并落盘。"""
    p = Path(raw_dir) / "comments_raw.json"
    raw = None
    src = "cache"
    if not refresh and p.is_file():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            arr = d.get("replies") if isinstance(d, dict) else None
            if isinstance(arr, list):
                raw = arr
        except Exception:
            raw = None
    if raw is None:
        raw = bili_fetch_hot_comments_raw(aid, cookie=cookie, limit=limit)
        src = "api"
        if persist:
            try:
                _bili_raw_write_json(p, {"version": 1, "aid": aid,
                                         "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                                         "replies": raw})
            except OSError:
                pass
    return _bili_filter_hot_comments(raw, limit), src


def _tier_danmaku_candidates(items: list[dict], frames: list[dict]) -> list[dict]:
    """抽取采样帧时间窗内出现的弹幕：大会员渐变(60001) > 置顶(顶部 mode=5 兜底) > 带色；剔除白色。"""
    if not items or not frames:
        return []
    ftimes = sorted(float(f["t"]) for f in frames)
    cands: list[dict] = []
    seen_keys: set = set()
    for d in items:
        txt = str(d.get("text") or "").strip()
        if not txt:
            continue
        vip = bool(d.get("vip_colorful"))
        color = int(d.get("color") if d.get("color") is not None else 16777215)
        mode = int(d.get("mode") or 1)
        pinned = bool(d.get("pinned")) or mode == 5
        if not vip and not pinned and color == 16777215:
            continue
        colored = color != 16777215 or vip
        dur = 4.0 if mode in (4, 5) else min(8.0, max(4.0, 4.0 + max(0, len(txt) - 8) * 0.15))
        dt = float(d.get("t") or 0.0)
        hits = [ft for ft in ftimes if dt - 0.1 <= ft <= dt + dur]
        if not hits:
            continue
        dist = min(abs(ft - dt) for ft in hits)
        key = str(d.get("dmid") or "") or f"{round(dt, 1)}|{txt}"
        if key in seen_keys:
            continue
        seen_keys.add(key)
        prio = 3 if vip else (2 if pinned else (1 if colored else 0))
        cands.append({"t": round(dt, 2), "text": txt, "priority": prio, "dist": round(dist, 2),
                      "vip": vip, "pinned": pinned and not vip, "color": color})
    cands.sort(key=lambda x: (-x["priority"], x["dist"], x["t"]))
    # 同文去重，避免刷屏占满预算
    uniq: list[dict] = []
    seen_txt: set = set()
    for c in cands:
        k = c["text"]
        if k in seen_txt:
            continue
        seen_txt.add(k)
        uniq.append(c)
    return uniq


def _tier_fmt_pubdate(meta: dict) -> str:
    v = meta.get("pubdate")
    if v in (None, ""):
        return "未知"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(v)))
    except Exception:
        return str(v)


def build_tier_summary_text(meta: dict | None, video_stem: str, frames: list[dict],
                            danmaku_items: list[dict], text_budget: int,
                            comments: list[dict] | None = None,
                            comments_note: str | None = None) -> dict:
    """生成受字数预算约束的结构化文字稿；返回 text 与裁剪/额外内容统计。"""
    meta = meta or {}
    title = str(meta.get("title") or video_stem or "").strip() or video_stem
    bvid = str(meta.get("bvid") or "").strip() or "本地视频"
    author = str(meta.get("owner_name") or meta.get("uploader") or "未知").strip() or "未知"
    uid = meta.get("owner_uid")
    uid_s = str(uid) if uid not in (None, "") else "未知"
    pub = _tier_fmt_pubdate(meta) if meta else "未知"

    def _num(*keys):
        for k in keys:
            v = meta.get(k)
            if v is not None and not isinstance(v, (dict, list)):
                return fmt_count(v)
        return "未知"
    stat_line = ("统计: 播放 " + _num("view") + " | 弹幕 " + _num("stat_danmaku", "danmaku")
                 + " | 点赞 " + _num("like") + " | 投币 " + _num("coin") + " | 收藏 " + _num("favorite")
                 + " | 转发 " + _num("share") + " | 评论 " + _num("reply"))
    core_lines = [
        f"作者: {author} (UID:{uid_s})",
        f"标题: {title}",
        f"BVID: {bvid}",
        f"投稿时间: {pub}",
        stat_line,
    ]
    base_text = "\n".join(core_lines)
    desc = " ".join(str(meta.get("desc") or "").split())
    tags = [str(t).strip() for t in (meta.get("tags") or []) if str(t).strip()]

    def _with_opt(desc_s: str, tags_v: list[str]) -> str:
        ls = list(core_lines)
        if desc_s:
            ls.append(f"简介: {desc_s}")
        if tags_v:
            ls.append(f"标签: {', '.join(tags_v)}")
        return "\n".join(ls)

    tags_dropped = False; desc_truncated = False; text_over_budget = False
    mandatory = base_text
    if len(base_text) > text_budget:
        text_over_budget = True
        tags_dropped = bool(tags)
        desc_truncated = bool(desc)
        mandatory = base_text
    else:
        full = _with_opt(desc, tags)
        if len(full) <= text_budget:
            mandatory = full
        else:
            with_desc = _with_opt(desc, [])
            if len(with_desc) <= text_budget:
                mandatory = with_desc
                tags_dropped = bool(tags)
            else:
                tags_dropped = bool(tags)
                desc_truncated = True
                lo, hi = 0, len(desc)
                best_k = 0
                while lo <= hi:
                    mid = (lo + hi) // 2
                    if len(_with_opt(desc[:mid], [])) <= text_budget:
                        best_k = mid; lo = mid + 1
                    else:
                        hi = mid - 1
                mandatory = _with_opt(desc[:best_k] if best_k > 0 else "", [])

    lines = mandatory.split("\n") if mandatory else []
    used = len(mandatory)
    stats = {"tags_dropped": tags_dropped, "desc_truncated": desc_truncated,
             "text_over_budget": text_over_budget, "budget_chars": int(text_budget),
             "mandatory_chars": used, "comments_candidates": len(comments or []),
             "comments_included": 0, "danmaku_candidates": 0, "danmaku_included": 0,
             "extra_status": "skipped", "comments_note": comments_note}
    if text_budget <= 0:
        return {"text": "", "stats": {**stats, "chars": 0, "extra_status": "budget_zero"}}
    can_extra = (not tags_dropped) and (not desc_truncated) and (not text_over_budget) and used < text_budget
    if not can_extra:
        return {"text": mandatory, "stats": {**stats, "chars": len(mandatory)}}

    comments = list(comments or [])
    danmaku_cands = _tier_danmaku_candidates(danmaku_items, frames)
    stats["danmaku_candidates"] = len(danmaku_cands)
    comment_lines = [f"评论 @{c['name']}(UID:{c['uid']}): {c['content']}" for c in comments]
    danmaku_lines = [f"弹幕 [{fmt_ts(c['t'])}] {c['text']}" for c in danmaku_cands]
    used_comments: list[str] = []
    used_danmaku: list[str] = []
    ci = {"i": 0, "blocked": False, "header": False}
    di = {"i": 0, "blocked": False, "header": False}

    def _add(side: str) -> bool:
        nonlocal used
        src = comment_lines if side == "comment" else danmaku_lines
        st = ci if side == "comment" else di
        dst = used_comments if side == "comment" else used_danmaku
        header = "评论(热评，跳过带图/GIF):" if side == "comment" else "弹幕(采样帧时间窗内):"
        while st["i"] < len(src):
            line = src[st["i"]]; st["i"] += 1
            if line in dst:
                continue
            hdr_cost = (len(header) + 1) if not st["header"] else 0
            if used + hdr_cost + len(line) + 1 > text_budget:
                continue
            if not st["header"]:
                lines.append(header); used += len(header) + 1; st["header"] = True
            lines.append(line); used += len(line) + 1; dst.append(line)
            return True
        st["blocked"] = True
        return False

    # 轮流分配：评论 3 条 → 弹幕 1 条 → 评论 3 条 → 弹幕 1 条……
    guard = 0
    while (not ci["blocked"] or not di["blocked"]) and guard < 10000:
        guard += 1
        added = False
        if not ci["blocked"]:
            for _ in range(3):
                if _add("comment"):
                    added = True
                else:
                    break
        if not di["blocked"]:
            if _add("danmaku"):
                added = True
        if not added:
            break
    stats["comments_included"] = len(used_comments)
    stats["danmaku_included"] = len(used_danmaku)
    if not used_comments and not used_danmaku:
        note = "额外内容: 无（评论 0 条、弹幕 0 条）"
        if used + len(note) <= text_budget:
            lines.append(note); used += len(note)
            stats["extra_status"] = "none_noted"
        else:
            stats["extra_status"] = "none_no_space"
    else:
        stats["extra_status"] = "included"
    final = "\n".join(lines)
    return {"text": final, "stats": {**stats, "chars": len(final)}}


def _tier_hint_print(obj: dict, args) -> None:
    if getattr(args, "json", False):
        print(_json_text(obj, compact=True))
        return
    if obj.get("code") == "tier_locked":
        print(f"档位未解锁: 请求{obj['requested_label']}档，当前视频{obj['duration_sec']:g}s / {obj['layout']}，"
              f"最高可用{obj['max_feasible_label']}档；未下载、未抽帧。加 --confirm-tier 确认强制执行。")
    else:
        print("需要确认: " + "；".join(obj.get("reasons") or []) + "。未下载、未抽帧；加 --confirm-advanced 确认执行。")


def _vision_explicit_from_args(args) -> dict:
    """收集本次 CLI/MCP 显式视觉参数（未传的键不填，交给环境变量/配置文件）。"""
    src = (
        ("vision_backend", "backend"),
        ("vision_base_url", "base_url"),
        ("vision_model", "model"),
        ("vision_max_tokens", "max_tokens"),
        ("vision_timeout", "timeout"),
        ("vision_max_sheets", "max_sheets"),
    )
    out = {}
    for attr, key in src:
        if hasattr(args, attr):
            val = getattr(args, attr)
            if val is not None:
                out[key] = val
    return out


def _run_vision_for_cli(args, sheets: list[dict], out: Path, *, frames: list[dict] | None,
                        tier: str, layout: str, dry_run: bool = False):
    """可选视觉描述的 CLI 共享入口；默认 off 时返回 None，不改变任何既有输出。"""
    explicit = _vision_explicit_from_args(args)
    if not explicit:
        # 仍可能由 VLM_WATCH_VISION_* 或 config.json 的 vision 段开启
        explicit = None
    try:
        return _vision.describe_sheets(
            sheets, out_dir=out, frames=frames, tier=tier, layout=layout,
            explicit=explicit, dry_run=dry_run,
        )
    except Exception as exc:  # noqa: BLE001  (视觉兜底绝不能拖垮主流程)
        cfg_base = _vision.resolve_config(explicit)
        return _vision._error_result(cfg_base, "vision_failed", f"{type(exc).__name__}: {exc}",
                                     started=time.time(), summary="")


def _write_vision_txt(out: Path, vision: dict) -> None:
    try:
        (out / "vision.txt").write_text(_vision.format_vision_text(vision) + "\n", encoding="utf-8")
    except OSError:
        pass


def _legacy_attach_vision(args, out: Path, manifest: dict, summary: dict) -> None:
    """旧扫描模式（--profile/--preset 等）也支持显式视觉描述；默认 off 零改动。"""
    if not isinstance(manifest, dict) or not isinstance(summary, dict):
        return
    sheets = manifest.get("sheets")
    if not isinstance(sheets, list):
        return
    cfg = manifest.get("config") if isinstance(manifest.get("config"), dict) else {}
    tier_v = str(getattr(args, "profile", None) or cfg.get("quality") or "legacy")
    layout_v = str(cfg.get("layout") or "")
    frames_v = manifest.get("frames") if isinstance(manifest.get("frames"), list) else []
    vision_v = _run_vision_for_cli(args, sheets, out, frames=frames_v, tier=tier_v,
                                   layout=layout_v, dry_run=False)
    if vision_v is None:
        return
    manifest["vision"] = vision_v
    summary["vision"] = vision_v
    _write_vision_txt(out, vision_v)
    try:
        extra_tok = estimate_text_tokens(_vision.format_vision_text(vision_v))
        summary["tokens_est_text"] = int(summary.get("tokens_est_text") or 0) + extra_tok
        summary["tokens_est_total"] = int(summary.get("tokens_est_image") or 0) + int(summary["tokens_est_text"])
    except Exception:  # noqa: BLE001
        pass
    try:
        save_manifest(out, manifest, cfg.get("manifest_mode"))
    except Exception:  # noqa: BLE001
        pass


def _cmd_tier_video(args, cmd: str) -> int:
    """档位模式统一入口（bili/frames）：固定档/自定义、解锁拦截、补帧、时间段、文字稿。"""
    src = getattr(args, "target", None) or getattr(args, "video", "")
    out = Path(args.out).expanduser().resolve() if getattr(args, "out", None) else None
    # 档位配置初步校验（自定义确认在读元数据/下载之前拦截）
    try:
        cfg0 = _tier_resolve_config(args, portrait=None)
    except TierConfigError as e:
        print(f"ERROR: {e}")
        return 2
    if cfg0.get("blocked"):
        _tier_hint_print(cfg0["blocked"], args)
        return 0
    source_cap, cap_err = _tier_source_height_cap(args, cfg0)
    if cap_err:
        print(f"ERROR: {cap_err}")
        return 2
    # 旧参数混用检查
    legacy_keys = ("profile", "tokens_per_frame", "overview", "with_danmaku", "with_timeline", "manifest")
    used_legacy = [k for k in legacy_keys if getattr(args, k, None) not in (None, False)]
    if used_legacy:
        print(f"ERROR: 档位参数不能与旧版 --{used_legacy[0].replace('_', '-')} 混用；请去掉旧参数或改用旧模式")
        return 2
    if (getattr(args, "quality", "auto") or "auto") != "auto" or (getattr(args, "preset", "auto") or "auto") != "auto" or getattr(args, "max_frames", None) is not None:
        print("ERROR: 档位模式不能与旧版 --quality/--preset/--max-frames 混用；请去掉旧参数")
        return 2
    legacy_scan = [k for k in ("min_gap", "scene_cut_gap", "flash_max_sec") if getattr(args, k, None) is not None]
    scan_fps = getattr(args, "scan_fps", None)
    if scan_fps is not None and abs(float(scan_fps) - float(SCAN_FPS_DEFAULT)) > 1e-9:
        legacy_scan.append("scan_fps")
    if legacy_scan:
        print(f"ERROR: 档位模式按固定/自定义采样间隔抽帧，不适用旧版 --{legacy_scan[0].replace('_', '-')}；请去掉旧参数")
        return 2
    is_bili = is_bili_input(src)
    tgt = parse_bili_input(src) if is_bili else None
    if is_bili:
        out = out or default_bili_out_dir(tgt)
        if tgt.get("page") is None:
            hp = _bili_out_page_hint(out, tgt)
            if hp:
                tgt["page"] = int(hp)
    elif out is None and not (src.startswith("http://") or src.startswith("https://")):
        out = default_out_dir(Path(src).expanduser().resolve())
    if out is not None:
        budget_conflict = _frames_budget_reset_required(out, args, cmd)
        if budget_conflict:
            print(f"ERROR: {budget_conflict}")
            return 2
    view_data = None; meta = None; video = None; danmaku_items: list[dict] = []; meta_warn = None
    refresh_flag = bool(getattr(args, "refresh_data", False))
    raw_dir = None; raw_meta_path = None; raw_meta = None
    if is_bili:
        raw_key = tgt.get("bvid") or (f"av{tgt['aid']}" if tgt.get("aid") is not None else None)
        raw_page = tgt.get("page") or 1
        raw_dir = bili_raw_cache_dir(raw_key, raw_page)
        raw_meta_path = raw_dir / "meta.json"
        raw_meta = _bili_raw_read_meta(raw_key, raw_page)
        legacy_tier_meta = None
        if out is not None and (out / "bili_meta.json").is_file():
            try:
                lm = json.loads((out / "bili_meta.json").read_text(encoding="utf-8"))
                if isinstance(lm, dict) and lm.get("cid") and (not tgt.get("bvid") or lm.get("bvid") == tgt.get("bvid")):
                    legacy_tier_meta = lm
                    if tgt.get("page") is None and lm.get("page"):
                        tgt["page"] = int(lm["page"])
                        raw_page = tgt["page"]
                        raw_dir = bili_raw_cache_dir(raw_key, raw_page)
                        raw_meta_path = raw_dir / "meta.json"
                        raw_meta = _bili_raw_read_meta(raw_key, raw_page)
            except Exception:
                legacy_tier_meta = None
        cached_any = raw_meta if raw_meta else legacy_tier_meta
        cached_src_path = str(raw_meta_path) if raw_meta else str((out or Path.cwd()) / "bili_meta.json")
        if not refresh_flag and cached_any:
            pre_meta = _bili_refresh_loaded_meta(dict(cached_any), src, tgt.get("start_sec"))
            pre_meta["data_cache"] = {"source": "cache", "refreshed": False, "path": cached_src_path}
        else:
            try:
                view_data = bili_view(tgt)
                pre_meta = bili_meta_from_view(view_data, tgt.get("page") or 1, src, start_sec=tgt.get("start_sec"))
                pre_meta = _bili_refresh_loaded_meta(pre_meta, src, tgt.get("start_sec"))
                pre_meta["data_cache"] = {"source": "api", "refreshed": True,
                                          "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S")}
            except Exception as e:
                if cached_any and cached_any.get("cid"):
                    view_data = None
                    pre_meta = _bili_refresh_loaded_meta(dict(cached_any), src, tgt.get("start_sec"))
                    pre_meta["data_cache"] = {"source": "cache", "refreshed": False,
                                              "api_error": exc_brief(e), "path": cached_src_path}
                    meta_warn = f"B站元数据接口失败（{exc_brief(e)}），使用共享缓存元数据"
                else:
                    print(f"ERROR: 获取B站元数据失败: {e}")
                    return 2
        portrait = _tier_orientation_from_meta(pre_meta)
        duration = float(pre_meta.get("page_duration") or pre_meta.get("duration") or 0.0)
        try:
            cfg = _tier_resolve_config(args, portrait=portrait)
        except TierConfigError as e:
            print(f"ERROR: {e}")
            return 2
        if not cfg["custom"] and not getattr(args, "confirm_tier", False):
            hint = _tier_fixed_unlock_hint(cfg["tier"], duration, portrait)
            if hint:
                _tier_hint_print(hint, args)
                return 0
    else:
        if src.startswith("http://") or src.startswith("https://"):
            try:
                video = download_url(src, out, max_height=source_cap)
            except Exception as e:
                print(f"ERROR: 下载失败: {e}")
                return 2
            if out is None:
                out = default_out_dir(video)
            budget_conflict = _frames_budget_reset_required(out, args, cmd)
            if budget_conflict:
                print(f"ERROR: {budget_conflict}")
                return 2
        else:
            video = Path(src).expanduser().resolve()
            if not video.exists():
                print(f"ERROR: 视频文件不存在: {video}")
                return 2
        try:
            pr0 = probe_video(video)
        except Exception as e:
            print(f"ERROR: 探测视频失败: {e}")
            return 2
        duration = float(pr0.get("duration") or 0.0)
        portrait = _tier_orientation_from_video(pr0.get("width") or 0, pr0.get("height") or 0)
        try:
            cfg = _tier_resolve_config(args, portrait=portrait)
        except TierConfigError as e:
            print(f"ERROR: {e}")
            return 2
        if cfg.get("blocked"):
            _tier_hint_print(cfg["blocked"], args)
            return 0
        if not cfg["custom"] and not getattr(args, "confirm_tier", False):
            hint = _tier_fixed_unlock_hint(cfg["tier"], duration, portrait)
            if hint:
                _tier_hint_print(hint, args)
                return 0
    if out is None:
        out = default_out_dir(Path(src).expanduser().resolve())
    # 时间段解析
    r_start, r_end = 0.0, duration
    range_clamped = False; range_requested = None
    try:
        if getattr(args, "range_spec", None):
            range_requested = str(args.range_spec)
            r_start, r_end = _parse_time_range_spec(range_requested)
            if r_start < 0:
                raise ValueError("时间段开始不能为负数")
            if r_end <= r_start:
                raise ValueError("时间段结束必须大于开始")
            if r_end > duration > 0:
                r_end = duration; range_clamped = True
            if duration > 0 and r_start >= duration:
                raise ValueError(f"时间段开始 {r_start:g}s 超过视频时长 {duration:g}s")
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    if r_end <= r_start:
        print(f"ERROR: 采样时段无有效时长（{r_start:g}–{r_end:g}s，视频时长 {duration:g}s）")
        return 2
    cols, rows, pages = cfg["cols"], cfg["rows"], cfg["pages"]
    canvas_w, canvas_h = _tier_sheet_dims(cfg["sheet_size"], portrait)
    per_sheet = cols * rows
    requested_frames = pages * per_sheet if pages > 0 else 0
    notes: list[str] = []
    if meta_warn:
        notes.append(meta_warn)
    if cfg["custom"] and cfg.get("advanced_reasons"):
        notes.append("自定义参数经 --confirm-advanced 确认放行: " + "；".join(cfg["advanced_reasons"]))
    if not cfg["custom"] and cfg["tier"] in TIER_UNLOCK_FACTORS and getattr(args, "confirm_tier", False):
        fe = _tier_max_feasible(duration, portrait)[0]
        order = ["low", "medium", "high", "max"]
        if order.index(cfg["tier"]) > order.index(fe):
            notes.append(f"按 --confirm-tier 强制使用{cfg['label']}档（5s/帧估算最高{TIER_TABLE[fe]['label']}档）")
    if cfg["tier"] == "minimum" or pages == 0:
        plan_times = []
        plan_stats = {"base_count": 0, "fill_count": 0, "reduced": False, "max_slots": 0}
        actual_pages = 0
    else:
        plan_times, plan_stats = _tier_plan_times(r_start, r_end, cfg["sample_interval"], requested_frames)
        if plan_stats.get("reduced"):
            notes.append(f"时段/时长过短，自动减少帧数：{requested_frames}→{len(plan_times)}（不外采、不重复帧）")
        actual_pages = int(math.ceil(len(plan_times) / per_sheet)) if plan_times else 0
    if range_clamped:
        notes.append(f"时间段结束超过视频时长，已截到片尾 {fmt_ts(r_end)}（range_clamped）")
    if plan_stats.get("fill_count"):
        notes.append(f"基础采样不足，自动加密补帧 {plan_stats['fill_count']} 帧（画面标“补”，按时间顺序入图）")
    # B站准备/下载（纯文本档 minimum / custom sheets=0 不下载视频，只取元数据+热评）
    pr = None
    pure_text = (cfg["tier"] == "minimum" or pages == 0)
    if is_bili:
        if pure_text:
            meta = pre_meta
            dim = meta.get("dimension") if isinstance(meta.get("dimension"), dict) else {}
            d_w, d_h, d_rot = int(dim.get("width") or 0), int(dim.get("height") or 0), int(dim.get("rotate") or 0)
            if d_rot in (90, 270):
                d_w, d_h = d_h, d_w
            pr = {"duration": duration, "width": d_w, "height": d_h, "has_audio": False,
                  "source": meta.get("url") or src}
            if not _is_dry_run(args):
                dc = meta.get("data_cache") if isinstance(meta.get("data_cache"), dict) else {}
                dc["path"] = str(raw_meta_path)
                meta["data_cache"] = dc
                merged_meta = {**(raw_meta or {}), **meta}
                _bili_raw_write_json(raw_meta_path, merged_meta)
                register_artifact(raw_dir, category="cache", kind="dir", command="bili", note="B站原始数据缓存")
        else:
            try:
                video_codec = (getattr(args, "video_codec", None) or DEFAULT_VIDEO_CODEC).lower()
                audio_quality = int(getattr(args, "audio_quality", None) or DEFAULT_AUDIO_QUALITY)
                res = ensure_bili(src, out, max_height=source_cap,
                                  video_codec=video_codec, audio_quality=audio_quality,
                                  view_data=view_data, shared_video=True)
                meta = res["meta"]; video = res["video"]
                danmaku_items = list((res.get("danmaku") or {}).get("items") or [])
            except Exception as e:
                print(f"ERROR: B站准备/下载失败: {e}")
                return 2
    raw_dir_eff = bili_raw_cache_dir_for_meta(meta) if (is_bili and meta) else raw_dir
    if not pure_text:
        try:
            pr = probe_video(video)
            if not duration:
                duration = float(pr.get("duration") or 0.0)
            portrait = _tier_orientation_from_video(pr.get("width") or 0, pr.get("height") or 0)
            if cfg["custom"] is False:
                cfg2 = _tier_resolve_config(args, portrait=portrait)
                if cfg2 != cfg:
                    cfg = cfg2; cols, rows, pages = cfg["cols"], cfg["rows"], cfg["pages"]
                    canvas_w, canvas_h = _tier_sheet_dims(cfg["sheet_size"], portrait)
                    per_sheet = cols * rows
                    requested_frames = pages * per_sheet if pages > 0 else 0
                    if pages == 0:
                        plan_times = []; actual_pages = 0
                    else:
                        plan_times, plan_stats = _tier_plan_times(r_start, r_end, cfg["sample_interval"], requested_frames)
                        actual_pages = int(math.ceil(len(plan_times) / per_sheet)) if plan_times else 0
        except Exception as e:
            print(f"ERROR: 探测视频失败: {e}")
            return 2
    # VIP 渐变弹幕标记（protobuf 分段）
    vip_err = None
    if is_bili and plan_times and meta and meta.get("cid"):
        try:
            by_dmid, by_txt, seg_items, vip_err = bili_fetch_vip_danmaku(
                meta.get("cid"), [x["t"] for x in plan_times], raw_dir=raw_dir_eff,
                refresh=refresh_flag)
            enriched = []; seen_dm: set = set()
            for it in danmaku_items:
                d2 = dict(it)
                if str(d2.get("dmid") or "") in by_dmid or (round(float(d2.get("t") or 0), 1), d2.get("text")) in by_txt:
                    d2["vip_colorful"] = True
                k = str(d2.get("dmid") or "") or f"{round(float(d2.get('t') or 0), 1)}|{d2.get('text')}"
                if k not in seen_dm:
                    seen_dm.add(k); enriched.append(d2)
            # 补齐 XML 弹幕池可能缺失的分段弹幕（按 dmid 去重，优先保留 XML 版本并继承 VIP 标记）
            for d in seg_items:
                k = str(d.get("dmid") or "") or f"{round(float(d.get('t') or 0), 1)}|{d.get('text')}"
                if k in seen_dm:
                    continue
                if (round(float(d.get("t") or 0), 1), d.get("text")) in by_txt:
                    d = {**d, "vip_colorful": True}
                seen_dm.add(k); enriched.append(d)
            danmaku_items = enriched
        except Exception as e:
            vip_err = exc_brief(e)
    # 热评（只读；原始候选缓存到 comments_raw.json，采样时过滤带图/GIF）
    comments: list[dict] = []; comments_note = None; comments_source = None
    if is_bili and meta and meta.get("aid"):
        try:
            comments, comments_source = bili_load_hot_comments(
                meta.get("aid"), raw_dir_eff, cookie=load_bili_cookie(), limit=80,
                refresh=refresh_flag, persist=not _is_dry_run(args))
            if not comments:
                comments_note = "热评接口未返回可用评论（或均为带图/GIF/空内容）"
        except Exception as e:
            comments_note = f"热评获取失败: {exc_brief(e)}"
    if is_bili and meta and not _is_dry_run(args) and raw_dir_eff is not None:
        register_artifact(raw_dir_eff, category="cache", kind="dir", command="bili", note="B站原始数据缓存")
    frames_meta = [{"t": x["t"], "kind": x["kind"]} for x in plan_times]
    video_stem = video.stem if video is not None else str((meta or {}).get("bvid") or "video")
    text_res = build_tier_summary_text(meta, video_stem, frames_meta, danmaku_items,
                                       cfg["text_budget"], comments=comments, comments_note=comments_note)
    summary_text = text_res["text"]
    text_stats = text_res["stats"]
    if text_stats.get("text_over_budget"):
        notes.append("必填字段在剔除 tag 与简介后仍超出文本预算：已完整保留标题/作者/统计并标记 text_over_budget")
    if text_stats.get("tags_dropped"):
        notes.append("必填字段超文本预算：优先剔除了 tag（tags_dropped）")
    if text_stats.get("desc_truncated"):
        notes.append("必填字段超文本预算：从简介末尾往前裁剪（desc_truncated）")
    if vip_err:
        notes.append(f"大会员渐变弹幕标记获取失败（按普通带色/白色处理）：{vip_err}")
    dry_run = bool(_is_dry_run(args))
    t_start = time.time()
    if dry_run:
        frames, sheets = [], []
        for i, x in enumerate(plan_times, 1):
            frames.append({"idx": i, "t": x["t"], "kind": x["kind"], "fill": x["kind"] == "fill",
                           "supplement": x["kind"] == "fill"})
        # 用与正式一致的网格/画布估算 token（不落盘）
        sid = 1
        for pi in range(0, len(plan_times), per_sheet if per_sheet else 1):
            grp = plan_times[pi:pi + (per_sheet or 1)]
            if len(grp) == per_sheet:
                gc, gr = cols, rows
                tw, th = max(2, canvas_w // gc), max(2, canvas_h // gr)
            else:
                gc, gr = _tier_adaptive_grid(len(grp), cols, rows, canvas_w / float(canvas_h))
                tw, th = _tier_partial_tile_dims(gc, gr, canvas_w, canvas_h, bool(portrait))
            sheets.append({"id": sid, "file": f"sheets/sheet_{sid:03d}.png", "start": grp[0]["t"],
                           "end": grp[-1]["t"], "frame_ids": list(range(pi + 1, pi + 1 + len(grp))),
                           "cols": gc, "rows": gr, "portrait": bool(portrait),
                           "canvas_width": gc * tw, "canvas_height": gr * th,
                           "fill_count": sum(1 for x in grp if x["kind"] == "fill"),
                           "tokens_est": estimate_image_tokens(gc * tw, gr * th)})
            sid += 1
    else:
        out.mkdir(parents=True, exist_ok=True)
        # 档位模式 <out> 精简；若该目录此前是旧版档位输出，顺手清掉旧的冗余副本
        try:
            _prev_m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        except Exception:
            _prev_m = None
        if isinstance(_prev_m, dict) and _prev_m.get("mode") == "tier":
            for legacy_name in ("manifest.txt", "bili_meta.json", "danmaku.json", "danmaku.txt"):
                try:
                    (out / legacy_name).unlink(missing_ok=True)
                except OSError:
                    pass
        old_sheets = out / "sheets"
        if old_sheets.exists():
            for p_old in old_sheets.glob("sheet_*.png"):
                p_old.unlink()
        for stale in ("transcript.json", "transcript.srt", "transcript.txt", "vision.txt"):
            sp = out / stale
            if sp.exists():
                try: sp.unlink()
                except OSError: pass
        frames, sheets = build_tier_sheets(video, out, plan_times, cols, rows, canvas_w, canvas_h, portrait)
    # 字幕/ASR（与旧行为兼容：有字幕写 transcript；无字幕可本地 ASR）
    segs: list[dict] = []; tsrc = None; asr_info = None; audio_path = None
    try:
        if video is not None and pr is not None:
            if is_bili and meta is not None:
                segs, tsrc = _tier_bili_transcript(meta, video, pr, out)
            else:
                segs, tsrc = get_transcript(video, pr)
                tsrc = resolve_transcript_source(tsrc, video, out)
        if not segs and not dry_run and video is not None and pr is not None and getattr(args, "asr", "auto") != "off" and pr.get("has_audio"):
            audio_path = extract_audio(video, out)
            if audio_path is None:
                asr_info = {"status": "audio_failed", "engine": None}
            else:
                eng = find_asr_engine()
                if eng:
                    asr_segs, err = run_asr(eng, audio_path, out, getattr(args, "asr_model", None))
                    if asr_segs:
                        segs, tsrc = asr_segs, f"asr:{eng['name']}"
                        asr_info = {"status": "ok", "engine": eng["name"], "segments": len(segs)}
                    else:
                        asr_info = {"status": "failed", "engine": eng["name"], "error": err}
                else:
                    asr_info = {"status": "no_engine", "engine": None}
        elif dry_run and not segs:
            asr_info = {"status": "dry_run_skipped", "engine": None}
        elif pure_text and not segs:
            asr_info = {"status": "skipped_pure_text", "engine": None}
    except Exception as e:
        notes.append(f"字幕/ASR 处理失败（不影响档位文字稿）：{exc_brief(e)}")
    # 可选内置视觉描述（默认 off 返回 None；失败只写入 vision.ok=false，不影响主流程）
    vision_result = _run_vision_for_cli(
        args, sheets, out, frames=frames, tier=str(cfg["tier"]), layout=("portrait" if portrait else "landscape"),
        dry_run=dry_run,
    )
    img_tok = sum(int(s["tokens_est"]) for s in sheets)
    # 输出排版（先计算最终打印文本，再计文本 token）
    compact_arg = bool(getattr(args, "compact", False)) or lean_enabled()
    fields_arg = getattr(args, "fields", None)
    ledger_path_v = None if dry_run else str(_ledger_path(out))
    token_budget_applied = getattr(args, "token_budget", None)
    remaining_v = None
    def _tier_sheet_lines():
        ls = []
        for s in sheets:
            fp = Path(str(s["file"]))
            if lean_enabled():
                fp_s = fp.as_posix()
            else:
                fp_s = str(out / s["file"])
            ls.append(f"  - {fp_s} (#{s['frame_ids'][0]}–#{s['frame_ids'][-1]}, "
                      f"{fmt_ts(s['start'])}–{fmt_ts(s['end'])}, ≈{s['tokens_est']})")
        return ls
    def _nonjson_output():
        ls = [summary_text]
        if not pure_text and sheets:
            ls.append("")
            ls.append("拼图:")
            ls.extend(_tier_sheet_lines())
        elif not pure_text:
            ls.append("")
            ls.append("拼图: 无")
        if not dry_run:
            ls.append(f"工作目录: {out}")
            if lean_enabled():
                ls.append("清单: manifest.json（精简摘要: summary.txt）")
            else:
                ls.append(f"清单: {out / 'manifest.json'}（精简摘要: {out / 'summary.txt'}）")
        if not dry_run and segs:
            ls.append(f"提示: 字幕/ASR 已另存 transcript.txt（{len(segs)} 段；不计入文字稿 {cfg['text_budget']} 字预算）")
        if not dry_run and notes:
            for nt in notes:
                ls.append(f"提示: {nt}")
        if dry_run:
            ls.append(f"dry-run 估算：{len(frames)} 帧 / {len(sheets)} 张拼图（未出图/未写文件/未记账）")
        if isinstance(vision_result, dict):
            vt = _vision.format_vision_text(vision_result)
            if vt:
                ls.append("")
                ls.extend(vt.splitlines())
        return "\n".join(ls)
    # 预算与账本（使用与旧版一致的账本文件）
    if token_budget_applied is not None:
        try:
            token_budget_applied = max(0, int(token_budget_applied))
        except Exception:
            token_budget_applied = 0
    preview_out = _nonjson_output() if not getattr(args, "json", False) else ""
    # 先构造 summary（JSON 输出时文本 token 以 summary_text 为准，+少量结构文本估算）
    summary_obj = {
        "ok": True, "dry_run": dry_run, "mode": "tier", "out": str(out),
        "manifest": str(out / "manifest.json"), "manifest_json": str(out / "manifest.json"),
        "summary_file": str(out / "summary.txt"),
        "tier": cfg["tier"], "tier_label": cfg["label"], "requested_tier": cfg["tier"],
        "custom": bool(cfg["custom"]),
        "text_budget_chars": cfg["text_budget"], "text_chars": len(summary_text),
        "summary_text": summary_text,
        "text_stats": text_stats,
        "frames": len(frames), "sheets": [{"id": s["id"], "file": str(out / s["file"]),
                                            "start": s["start"], "end": s["end"],
                                            "cols": s["cols"], "rows": s["rows"],
                                            "canvas_width": s.get("canvas_width"),
                                            "canvas_height": s.get("canvas_height"),
                                            "tokens_est": s["tokens_est"],
                                            "fill_count": s.get("fill_count", 0),
                                            "frame_ids": s["frame_ids"]} for s in sheets],
        "fill_frames": sum(1 for f in frames if f.get("kind") == "fill"),
        "range": {"start": round(r_start, 3), "end": round(r_end, 3),
                  "requested": range_requested, "clamped": bool(range_clamped)},
        "interval_sec": cfg["sample_interval"],
        "canvas": [canvas_w, canvas_h], "grid": f"{cols}x{rows}",
        "layout": "portrait" if portrait else "landscape",
        "source_height_cap": source_cap, "duration_sec": round(duration, 3),
        "tokens_est_image": img_tok, "tokens_est_text": estimate_text_tokens(summary_text),
        "tokens_est_total": img_tok + estimate_text_tokens(summary_text),
        "token_budget": token_budget_applied, "budget_remaining": None,
        "ledger": ledger_path_v, "elapsed_sec": 0.0, "notes": notes,
        "transcript_segments": len(segs), "transcript_source": tsrc, "asr": asr_info,
        "transcript_file": str(out / "transcript.txt") if (segs and not dry_run) else None,
    }
    if isinstance(vision_result, dict):
        summary_obj["vision"] = vision_result
    if is_bili and isinstance((meta or {}).get("data_cache"), dict):
        summary_obj["data_cache"] = meta["data_cache"]
    if getattr(args, "json", False):
        summary_obj["effective"] = {"tier": cfg["tier"], "tier_label": cfg["label"], "custom": cfg["custom"],
                                     "pages": actual_pages, "cols": cols, "rows": rows,
                                     "canvas": [canvas_w, canvas_h], "frames": len(frames),
                                     "text_budget": cfg["text_budget"], "sample_interval": cfg["sample_interval"],
                                     "layout": summary_obj["layout"]}
        summary_obj["elapsed_sec"] = round(time.time() - t_start, 2)
        printed_json = _json_text(summary_obj, compact=compact_arg, fields=fields_arg)
        text_tok = estimate_text_tokens(printed_json)
        summary_obj["tokens_est_text"] = text_tok
        summary_obj["tokens_est_total"] = img_tok + text_tok
    else:
        _ = preview_out
        printed_text = _nonjson_output()
        text_tok = estimate_text_tokens(printed_text)
        summary_obj["tokens_est_text"] = text_tok
        summary_obj["tokens_est_total"] = img_tok + text_tok
    total_tok = summary_obj["tokens_est_total"]
    if token_budget_applied is not None and total_tok > token_budget_applied:
        print(f"ERROR: token 预算 {token_budget_applied} 不足：预计 图像 {img_tok} + 文本 {text_tok} = ≈{total_tok} tokens；"
              f"请提高 --token-budget 至 ≥{total_tok}，或下调档位/文字预算/拼图数")
        return 2
    if not dry_run:
        # 写 summary.txt / manifest.json / manifest.txt / transcript / 账本
        (out / "summary.txt").write_text(summary_text + "\n", encoding="utf-8")
        manifest = {
            "schema": SCHEMA, "version": PLUGIN_VERSION, "mode": "tier",
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "video": pr, "config": {
                "tier": cfg["tier"], "tier_label": cfg["label"], "requested_tier": cfg["tier"],
                "custom": bool(cfg["custom"]), "text_budget": cfg["text_budget"],
                "sample_interval_sec": cfg["sample_interval"], "range_start": round(r_start, 3),
                "range_end": round(r_end, 3), "range_requested": range_requested,
                "range_clamped": bool(range_clamped), "pages_requested": pages,
                "pages_actual": actual_pages, "cols": cols, "rows": rows,
                "canvas_size": [canvas_w, canvas_h], "layout": summary_obj["layout"],
                "confirm_tier": bool(getattr(args, "confirm_tier", False)),
                "confirm_advanced": bool(getattr(args, "confirm_advanced", False)),
                "advanced_reasons": cfg.get("advanced_reasons") or [],
                "token_budget": token_budget_applied, "estimate_scale": image_estimate_scale(),
                "source_height_cap": source_cap,
                "source_policy": ("custom" if cfg["custom"] else "fixed_720p"),
                "shared_video_cache": bool(is_bili and not pure_text),
                "shared_data_cache": bool(is_bili),
                "plan": plan_stats,
            },
            "frames": frames, "sheets": sheets,
            "text_summary": {"file": "summary.txt", **text_stats},
            "transcript": segs, "transcript_source": tsrc,
            "audio_path": str(audio_path) if audio_path else None, "asr": asr_info,
            "notes": notes,
        }
        if meta is not None:
            manifest["bilibili"] = meta
            manifest["data_cache"] = meta.get("data_cache")
        if isinstance(vision_result, dict):
            manifest["vision"] = vision_result
            _write_vision_txt(out, vision_result)
        (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        if segs:
            (out / "transcript.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
            write_srt(out / "transcript.srt", segs)
            (out / "transcript.txt").write_text(
                "\n".join(f"[{fmt_ts(s['start'])}–{fmt_ts(s['end'])}] {s['text']}" for s in segs) + "\n",
                encoding="utf-8")
        ledger = _new_budget_ledger(token_budget_applied)
        _ledger_record(ledger, cmd, img_tok, text_tok,
                       extra={"frames": len(frames), "sheets": len(sheets), "tier": cfg["tier"],
                              "quality": cfg["tier"], "preset": "tier"})
        _save_budget_ledger(out, ledger)
        remaining_v = _ledger_remaining(ledger)
        summary_obj["budget_remaining"] = remaining_v
        summary_obj["ledger"] = str(_ledger_path(out))
        register_artifact(out, category="output", kind="dir")
    if getattr(args, "json", False):
        print(_json_text(summary_obj, compact=compact_arg, fields=fields_arg))
    else:
        print(_nonjson_output())
    return 0


def _parse_time_range_spec(spec: str) -> tuple[float, float]:
    """解析 --range 时段：`mm:ss-mm:ss` / `秒-秒`（分隔符 - – — ~ , 至）。"""
    s = str(spec or "").strip()
    m = re.match(r"^\s*(.+?)\s*(?:-|–|—|~|,|至)\s*(.+?)\s*$", s)
    if not m:
        raise ValueError(f"无法识别时间段: {spec!r}（示例: 01:10-02:30 或 70-150）")
    a = parse_time_spec(m.group(1))
    b = parse_time_spec(m.group(2))
    if b <= a:
        raise ValueError(f"时间段结束必须大于开始: {spec!r}")
    return a, b


def _slice_transcript_segs(segs: list[dict], args) -> list[dict]:
    """按 --grep / --around --window / --range 过滤台词段（多个条件取交集）。"""
    sel = list(segs)
    grep = getattr(args, "grep", None)
    if grep:
        kw = str(grep).casefold()
        sel = [s for s in sel if kw in str(s.get("text") or "").casefold()]
    around = getattr(args, "around", None)
    if around is not None:
        t0 = parse_time_spec(str(around))
        win = float(getattr(args, "window", 30.0) if getattr(args, "window", None) is not None else 30.0)
        if win < 0:
            raise ValueError("--window 不能为负数（表示 --around 前后各多少秒）")
        lo, hi = t0 - win, t0 + win
        sel = [s for s in sel if float(s.get("end") or 0) >= lo and float(s.get("start") or 0) <= hi]
    range_spec = getattr(args, "range_spec", None)
    if range_spec:
        a, b = _parse_time_range_spec(str(range_spec))
        sel = [s for s in sel if float(s.get("end") or 0) >= a and float(s.get("start") or 0) <= b]
    return sel


def _transcript_slice_lines(sel: list[dict], max_chars: int | None) -> tuple[list[str], bool]:
    limit = 1200 if max_chars is None else max(0, int(max_chars))
    lines: list[str] = []
    used = 0
    truncated = False
    for s in sel:
        line = f"[{fmt_ts(s['start'])}–{fmt_ts(s['end'])}] {s['text']}"
        if limit > 0 and lines and used + len(line) > limit:
            truncated = True
            break
        if limit > 0 and not lines and len(line) > limit:
            lines.append(line[: max(1, limit - 1)].rstrip() + "…")
            truncated = True
            break
        lines.append(line)
        used += len(line) + 1
    return lines, truncated


def _emit_transcript_slice(prefix_lines: list[str], sel: list[dict], total_n: int, args, *,
                           out_dir: Path, extra_tokens: int = 0) -> int:
    """输出 transcript 切片并接入任务账本；预算不足时自动缩小 --max-chars（至少保留一段）。"""
    ledger_dir, ledger_shared = _ledger_scope_from_args(args, out_dir=out_dir)
    ledger, rem_before = _ledger_load_for_command(
        ledger_dir, getattr(args, "token_budget", None), shared_budget=ledger_shared,
        reset_budget=bool(getattr(args, "reset_budget", False)), cmd="transcript")
    expired_note = _budget_expired_line(ledger) if ledger.get("budget_expired") else None
    max_chars_arg = getattr(args, "max_chars", None)
    req_limit = 1200 if max_chars_arg is None else max(0, int(max_chars_arg))
    extra_tokens = max(0, int(extra_tokens))

    def _compose(limit: int, capped: bool = False) -> str:
        parts = list(prefix_lines)
        if expired_note:
            parts.append(expired_note)
        if not sel:
            parts.append(f"未找到匹配台词（共 {total_n} 段；可放宽 --grep / --window / --range，或设 --max-chars 0 看全部）")
            return "\n".join(parts)
        lines, truncated = _transcript_slice_lines(sel, limit)
        parts.extend(lines)
        if truncated:
            shown_limit = limit if (capped or req_limit == 0) else req_limit
            extra_note = f"；预算约束自动缩至 {limit} 字" if capped else ""
            parts.append(f"...（已截断：输出 {len(lines)} 段 / 匹配 {len(sel)} 段；--max-chars "
                         f"{shown_limit}{extra_note}，缩窄范围/关键词或用 --max-chars 0，完整见 transcript.txt）")
        elif len(sel) < total_n:
            parts.append(f"（匹配 {len(sel)}/{total_n} 段）")
        return "\n".join(parts)

    def _eval(limit: int, capped: bool = False):
        body = _compose(limit, capped)
        if rem_before is None:
            tok0 = extra_tokens + estimate_text_tokens(body)
            return body, tok0, None
        tok0 = extra_tokens + estimate_text_tokens(body)
        rem0 = max(0, rem_before - tok0)
        text_v = body
        for _ in range(10):
            footer = f"文本≈{tok0} tokens；预算剩余 {rem0}"
            text_v = body + "\n" + footer
            new_tok = extra_tokens + estimate_text_tokens(text_v)
            new_rem = max(0, rem_before - new_tok)
            if new_tok == tok0 and new_rem == rem0:
                break
            tok0, rem0 = new_tok, new_rem
        return text_v, tok0, rem0

    limit_try = req_limit if req_limit > 0 else 10 ** 9
    text_v, tok_v, _rem = _eval(limit_try, False)
    capped_used = False
    if rem_before is not None and tok_v > rem_before and sel:
        total_chars = sum(len(f"[{fmt_ts(s['start'])}–{fmt_ts(s['end'])}] {s['text']}") + 1 for s in sel)
        hi = min(limit_try if req_limit > 0 else total_chars, max(1, total_chars))
        lo, best = 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            t2, tok2, rem2 = _eval(mid, True)
            if tok2 <= rem_before:
                best = (mid, t2, tok2, rem2)
                lo = mid + 1
            else:
                hi = mid - 1
        if best:
            limit_try, text_v, tok_v, _rem = best
            capped_used = True
    if rem_before is not None and tok_v > rem_before:
        print(f"ERROR: 命令产物预算剩余 {rem_before} tokens 不足：transcript 切片至少约 {tok_v} tokens"
              f"（scope={BUDGET_SCOPE}）；请提高 --token-budget、缩小 --grep/--around/--range 或换 --ledger-dir")
        return 2
    _ledger_record(ledger, "transcript", 0, tok_v,
                   extra={"segments": len(sel), "total_segments": total_n,
                          "max_chars": limit_try if capped_used else req_limit,
                          "budget_capped": capped_used})
    _save_budget_ledger(ledger_dir, _ledger_for_save(ledger, ledger_shared))
    print(text_v)
    return 0


def _cmd_transcript_impl(args) -> int:
    out = Path(args.out).expanduser().resolve() if args.out else None
    if out is None and is_bili_input(args.video):
        out = default_bili_out_dir(parse_bili_input(args.video))
    # 已有清单时 --grep/--around/--range 直接切片读取，不重新下载/探测/转写
    has_slice = bool(getattr(args, "grep", None) or getattr(args, "around", None) is not None
                     or getattr(args, "range_spec", None))
    if has_slice and out is not None and (out / "manifest.json").is_file():
        try:
            _m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        except Exception:
            _m = None
        if _m:
            _segs = _m.get("transcript") or []
            if _segs:
                try:
                    _sel = _slice_transcript_segs(_segs, args)
                except ValueError as e:
                    print(f"ERROR: {e}")
                    return 2
                prefix = [f"字幕/台词：{len(_segs)} 段（来源 {_m.get('transcript_source') or '已缓存'}；切片输出，未重跑提取）"]
                return _emit_transcript_slice(prefix, _sel, len(_segs), args, out_dir=out)
    try:
        video = resolve_video(args.video, out)
    except Exception as e:
        print(f"ERROR: {e}")
        return 2
    if out is None:
        out = default_out_dir(video)
    out.mkdir(parents=True, exist_ok=True)
    register_artifact(out, category="output", kind="dir")
    pr = probe_video(video)
    segs, tsrc = get_transcript(video, pr)
    tsrc = resolve_transcript_source(tsrc, video, out)
    asr_info = None
    audio_path = None
    bili_reason = None
    if not segs and out.joinpath("bili_meta.json").exists():
        try:
            bm = json.loads((out / "bili_meta.json").read_text(encoding="utf-8"))
            bili_reason = (bm.get("subtitle") or {}).get("reason")
        except Exception:
            bili_reason = None
    if not segs:
        if args.asr == "off":
            asr_info = {"status": "off", "engine": None}
        elif not pr.get("has_audio"):
            asr_info = {"status": "no_audio", "engine": None}
        else:
            audio_path = extract_audio(video, out)
            if audio_path is None:
                asr_info = {"status": "audio_failed", "engine": None, "error": "ffmpeg 导出音轨失败"}
            else:
                eng = find_asr_engine()
                if eng:
                    asr_segs, err = run_asr(eng, audio_path, out, args.asr_model)
                    if asr_segs:
                        segs, tsrc = asr_segs, f"asr:{eng['name']}"
                        asr_info = {"status": "ok", "engine": eng["name"],
                                    "model": args.asr_model or ASR_DEFAULT_MODEL, "segments": len(segs)}
                    else:
                        asr_info = {"status": "failed", "engine": eng["name"], "error": err}
                else:
                    asr_info = {"status": "no_engine", "engine": None,
                                "message": "未找到本地 whisper / faster-whisper"}

    def _manifest_tok_for(m_obj: dict) -> int:
        mode = str((m_obj.get("config") or {}).get("manifest_mode") or "brief").lower()
        return estimate_text_tokens(render_manifest_txt(m_obj, mode))

    mpath = out / "manifest.json"
    before_mtok = 0
    if mpath.exists():
        try:
            _m0 = json.loads(mpath.read_text(encoding="utf-8"))
            before_mtok = _manifest_tok_for(_m0)
        except Exception:
            before_mtok = 0
    extra_lines: list[str] = []
    manifest_written = False
    if segs:
        (out / "transcript.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
        write_srt(out / "transcript.srt", segs)
        if mpath.exists():
            try:
                m = json.loads(mpath.read_text(encoding="utf-8"))
                m["transcript"] = segs
                m["transcript_source"] = tsrc
                _cfg = m.setdefault("config", {})
                _cfg["has_transcript"] = True
                _cfg["band_semantics"] = "subtitle_band"
                if audio_path:
                    m["audio_path"] = str(audio_path)
                if asr_info:
                    m["asr"] = asr_info
                save_manifest(out, m)
                manifest_written = True
            except Exception as e:
                extra_lines.append(f"警告: 更新 manifest 失败: {exc_brief(e)}")
        try:
            sel = _slice_transcript_segs(segs, args)
        except ValueError as e:
            print(f"ERROR: {e}")
            return 2
        prefix_lines = list(extra_lines)
        if tsrc and tsrc.startswith("asr:"):
            prefix_lines.append(f"台词/字幕（本地 ASR 语音识别，来源 {tsrc}，非官方字幕）：{len(segs)} 段")
        else:
            prefix_lines.append(f"字幕/台词：{len(segs)} 段（来源 {tsrc}）")
        prefix_lines.append(f"已写入: {out / 'transcript.json'} / transcript.srt / transcript.txt")
        if audio_path:
            prefix_lines.append(f"音轨: {audio_path}")
        delta_manifest = 0
        if manifest_written:
            try:
                _m1 = json.loads(mpath.read_text(encoding="utf-8"))
                delta_manifest = max(0, _manifest_tok_for(_m1) - before_mtok)
            except Exception:
                delta_manifest = 0
        return _emit_transcript_slice(prefix_lines, sel, len(segs), args, out_dir=out,
                                      extra_tokens=delta_manifest)

    # 没有字幕也没有 ASR 结果：把音频/ASR 状态写回已有清单，明确告知原因
    manifest_written_none = False
    if mpath.exists():
        try:
            m = json.loads(mpath.read_text(encoding="utf-8"))
            m["audio_path"] = str(audio_path) if audio_path else None
            m["asr"] = asr_info
            save_manifest(out, m)
            manifest_written_none = True
        except Exception:
            pass
    lines: list[str] = extra_lines
    lines.append("没有找到字幕：无同名字幕文件(.srt/.vtt)，也没有可读的内嵌字幕轨"
                 + (f"；{bili_reason}" if bili_reason else "。"))
    if audio_path:
        lines.append(f"音轨已导出: {audio_path}（16kHz 单声道 WAV，可供上层转写）")
    if asr_info and asr_info.get("status") == "no_engine":
        lines.append("本地 ASR: 未找到本地 whisper / faster-whisper。")
        lines.append("  - 可把上面的音轨交给上层转写；或安装 `pip install -U faster-whisper` 后重跑本命令（--asr auto 会自动识别）")
        lines.append("  - 也支持环境变量 VLM_WATCH_ASR_CMD 指定自定义转写命令（读取 VLM_WATCH_AUDIO，写出 VLM_WATCH_ASR_OUT 的 JSON）")
    elif asr_info and asr_info.get("status") == "failed":
        lines.append(f"本地 ASR 转写失败（{asr_info.get('engine')}）: {asr_info.get('error')}")
    elif asr_info and asr_info.get("status") == "audio_failed":
        lines.append(f"音轨导出失败: {asr_info.get('error')}")
    elif asr_info and asr_info.get("status") == "no_audio":
        lines.append("视频没有音轨，无法做语音识别。")
    lines.append("提示：可改用画面理解（frame/range 补看）；不要凭空编造台词。")
    delta_manifest = 0
    if manifest_written_none:
        try:
            _m2 = json.loads(mpath.read_text(encoding="utf-8"))
            delta_manifest = max(0, _manifest_tok_for(_m2) - before_mtok)
        except Exception:
            delta_manifest = 0
    ledger_dir, ledger_shared = _ledger_scope_from_args(args, out_dir=out)
    rc, final_text, _tok, _rem, err = _ledger_text_output(
        "\n".join(lines), ledger_dir=ledger_dir, budget_arg=getattr(args, "token_budget", None),
        shared_budget=ledger_shared, reset_budget=bool(getattr(args, "reset_budget", False)),
        cmd="transcript", extra={"segments": 0}, extra_tokens=delta_manifest)
    if err:
        print(err)
        return 2
    print(final_text)
    return 1


def _range_times(start: float, end: float, step: float, cap: int) -> list[float]:
    """在 [start,end] 按步长取点；超过上限时在整段范围均匀抽样（保留首尾），不截断到开头。"""
    if end <= start:
        return []
    n = int(math.floor((end - start) / max(1e-6, step) + 1e-9)) + 1
    times = [round(start + i * step, 3) for i in range(n)]
    if times and times[-1] < end - step * 0.5:
        times.append(round(end, 3))
    cap = max(1, int(cap))
    if len(times) > cap:
        if cap == 1:
            return [round(start, 3)]
        idxs = sorted({int(round(k * (len(times) - 1) / (cap - 1))) for k in range(cap)})
        times = [times[i] for i in idxs]
    return times


def _cmd_range_impl(args) -> int:
    dry = _is_dry_run(args)
    out = Path(args.out).expanduser().resolve() if args.out else None
    is_remote = is_bili_input(args.video) or args.video.startswith("http")
    if out is None:
        if is_remote:
            print("ERROR: 链接/BV号输入时请用 --out 指定已有清单的工作目录")
            return 2
        try:
            video = resolve_video(args.video)
        except Exception as e:
            print(f"ERROR: {e}")
            return 2
        out = default_out_dir(video)
    mpath = out / "manifest.json"
    if not mpath.exists():
        print(f"ERROR: 还没有清单，请先运行 frames/bili 生成: {out}")
        subcmd = "bili" if is_remote else "frames"
        print(f"修正: 先运行 `vlm_watch.py {subcmd} \"{args.video}\" --out \"{out}\"` 生成清单，再重跑 range")
        return 2
    if not dry:
        register_artifact(out, category="output", kind="dir")
    m = json.loads(mpath.read_text(encoding="utf-8"))
    if m.get("mode") == "tier" or (m.get("config") or {}).get("tier"):
        print("ERROR: 该目录是档位模式产物，旧版 range（往已有清单追加拼图）不适用于档位模式；请改用 "
              "`vlm_watch.py bili/frames ... --tier custom --range START-END --out <新目录>` 重新采样该时段"
              "（单帧可用 frame / zoom）")
        return 2
    if is_remote:
        video = Path(m.get("video", {}).get("path", ""))
    else:
        try:
            video = resolve_video(args.video)
        except Exception as e:
            print(f"ERROR: {e}")
            return 2
    if not video.exists():
        print(f"ERROR: 视频文件不存在: {video}")
        return 2
    pr = m["video"]
    dur = float(pr.get("duration") or 0)
    portrait = bool(pr.get("height") and pr.get("width") and int(pr["height"]) > int(pr["width"]) * 1.05)
    start = max(0.0, float(args.start))
    end_limit = max(0.0, dur - 0.05) if dur else float(args.end)
    end = min(float(args.end), end_limit) if dur else float(args.end)
    if end <= start:
        print("ERROR: 时间范围无效：需要 0 <= start < end <= 视频时长")
        return 2
    density = args.density
    step = RANGE_STEP[density]

    explicit_q = getattr(args, "quality", None)
    cfg_q = (m.get("config") or {}).get("quality")
    quality_note = None
    if explicit_q in (None, "auto"):
        if cfg_q in QUALITY and cfg_q != "overview":
            quality = cfg_q
        else:
            quality = "eco"
            if cfg_q == "overview":
                quality_note = "原清单为 overview，range 默认改用经济网格 eco（16 帧/张）"
    else:
        quality = explicit_q
    if quality not in QUALITY:
        quality = "eco"

    ledger = _load_budget_ledger(out)
    budget_arg = getattr(args, "token_budget", None)
    ledger, remaining = _apply_budget_cycle_policy(
        ledger, budget_arg, reset_budget=bool(getattr(args, "reset_budget", False)),
        shared_budget=True, cmd="range")
    budget_expired_note = _budget_expired_line(ledger) if ledger.get("budget_expired") else None
    budget_downgraded_q = False
    if remaining is not None and explicit_q in (None, "auto") and quality != "eco":
        quality = "eco"
        budget_downgraded_q = True
        quality_note = "预算约束：range 画质自动降档为 eco（16 帧/张）以保留更多帧"

    per = QUALITY[quality]["cols"] * QUALITY[quality]["rows"]
    cap = 12
    if getattr(args, "max_frames", None) is not None and int(args.max_frames) > 0:
        cap = int(args.max_frames)
    max_sheets_arg = getattr(args, "max_sheets", None)
    if max_sheets_arg is not None and int(max_sheets_arg) > 0:
        cap_by_sheets = per * int(max_sheets_arg)
        cap = cap_by_sheets if getattr(args, "max_frames", None) is None else min(cap, cap_by_sheets)
    cap = max(1, min(cap, MAX_FRAMES_DEFAULT))

    existing_frames = m.get("frames", [])
    existing_sheets = m.get("sheets", [])
    next_idx = (max((f["idx"] for f in existing_frames), default=0)) + 1
    next_sid = (max((s["id"] for s in existing_sheets), default=0)) + 1
    cfg = m.get("config") or {}
    manifest_mode = str(cfg.get("manifest_mode") or "brief")
    current_manifest_tok = estimate_text_tokens(render_manifest_txt(m, manifest_mode))

    def _report_lines(sheets_v: list[dict], img_v: int, text_v: int, rem_v: int | None,
                      is_dry: bool, extra_notes: list[str] | None = None) -> list[str]:
        total_v = img_v + text_v
        n_fr = sum(len(s["frame_ids"]) for s in sheets_v)
        head = (f"{'[dry-run] ' if is_dry else ''}range {fmt_ts(start)}–{fmt_ts(end)}"
                f"（{density}，步长 {step}s，画质 {quality}）："
                f"{'计划' if is_dry else '新增'} ≤{n_fr} 帧 / {len(sheets_v)} 张拼图")
        lines = [head]
        for s in sheets_v:
            lines.append(f"  - {out / s['file']}  (#{s['frame_ids'][0]}–#{s['frame_ids'][-1]}, "
                         f"{fmt_ts(s['start'])}–{fmt_ts(s['end'])}, 约 {s['tokens_est']} tokens)")
        tok_line = f"预计 图像≈{img_v} + 文本≈{text_v} ≈ {total_v} tokens"
        if rem_v is not None:
            tok_line += f"；预算剩余 {rem_v}"
        lines.append(tok_line)
        if budget_expired_note:
            lines.append(budget_expired_note)
        if is_dry:
            lines.append("未出图、未写清单/账本；按未去重上限估算，实际去重后 ≤ 该值")
        else:
            lines.append(f"清单已更新: {out / 'manifest.txt'}")
        for n in extra_notes or []:
            lines.append(f"提示: {n}")
        return lines

    def _plan_for(ncap: int):
        times_v = _range_times(start, end, step, ncap)
        cands_v = [{"t": tt, "kind": "range", "score": 0.0} for tt in times_v]
        fp, sp = plan_sheets_meta(cands_v, quality, "normal", next_idx, next_sid, portrait=portrait)
        img_v = sum(int(s["tokens_est"]) for s in sp)
        m2 = dict(m)
        m2["frames"] = list(existing_frames) + fp
        m2["sheets"] = list(existing_sheets) + sp
        m2["config"] = dict(cfg)
        delta_manifest = max(0, estimate_text_tokens(render_manifest_txt(m2, manifest_mode)) - current_manifest_tok)
        report_v = _report_lines(sp, img_v, 0, remaining, True, None)
        stdout_v = estimate_text_tokens("\n".join(report_v))
        text_v = delta_manifest + stdout_v
        return times_v, fp, sp, img_v, text_v, delta_manifest

    plan = None
    orig_cap = cap
    cap_try = cap
    while cap_try >= 1:
        times_p, fp_p, sp_p, img_p, text_p, dm_p = _plan_for(cap_try)
        if remaining is None or (img_p + text_p) <= remaining:
            plan = (cap_try, times_p, fp_p, sp_p, img_p, text_p, dm_p)
            break
        cap_try -= 1
    if plan is None:
        _t1, _f1, _s1, img1, text1, _dm1 = _plan_for(1)
        total1 = img1 + text1
        print(f"ERROR: 命令产物预算剩余 {remaining} tokens 不足：range 至少需 1 帧约 图像 {img1} + 文本 {text1} = ≈{total1} tokens；"
              f"请提高 --token-budget、缩小范围或降低 --quality")
        return 2
    cap_used, times, planned_frames, planned_sheets, img_est, text_est, _delta_m = plan
    notes_v: list[str] = []
    if quality_note:
        notes_v.append(quality_note)
    if budget_downgraded_q:
        notes_v.append("预算约束：画质已自动降档为 eco")
    if cap_used < orig_cap:
        notes_v.append(f"预算/上限约束：帧数上限 {orig_cap}→{cap_used}（整段范围均匀抽样）")
    if dry:
        rem_est = max(0, remaining - (img_est + text_est)) if remaining is not None else None
        print("\n".join(_report_lines(planned_sheets, img_est, text_est, rem_est, True, notes_v)))
        return 0

    # 探测用基准单格尺寸；最终拼图按本组实际帧数自适应网格
    pcols, prows, ptw, pth = grid_for(quality, "normal", portrait=portrait)
    font_filter = _drawtext_font_filter()
    per = pcols * prows
    fs_probe = tile_font_size(pth)
    new_frames: list[dict] = []
    new_sheets: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="vlm_watch_rng_") as td:
        tmp = Path(td)
        last_tile = None
        kept_times: list[float] = []
        for tt in times:
            tile = extract_tile(video, tt, ptw, pth, "probe", tmp, font_filter, fs_probe)
            if last_tile is not None and tile_mad(tile, last_tile) < 1.5:
                continue
            last_tile = tile
            kept_times.append(tt)
        sid = next_sid
        for group_t in balanced_groups(kept_times, per):
            cols, rows, tw, th = layout_for_count(quality, "normal", len(group_t), portrait=portrait)
            fs = tile_font_size(th)
            tiles: list[bytes] = []
            fids: list[int] = []
            for k, tt in enumerate(group_t):
                idx = next_idx + len(new_frames)
                label = f"#{idx} {fmt_ts(tt)}"
                tile = extract_tile(video, tt, tw, th, label, tmp, font_filter, fs)
                tiles.append(tile)
                new_frames.append({"idx": idx, "t": tt, "kind": "range", "score": 0.0,
                                   "sheet": sid, "row": k // cols, "col": k % cols})
                fids.append(idx)
            img = compose_sheet(tiles, cols, rows, tw, th)
            rel = f"sheets/sheet_{sid:03d}.png"
            write_png(out / rel, cols * tw, rows * th, img)
            new_sheets.append({"id": sid, "file": rel, "start": group_t[0], "end": group_t[-1],
                               "frame_ids": fids, "cols": cols, "rows": rows,
                               "tokens_est": tokens_for_layout(quality, cols, rows, tw, th)})
            sid += 1

    img_tok = sum(int(s["tokens_est"]) for s in new_sheets)
    delta_manifest = 0
    if new_frames:
        m.setdefault("frames", []).extend(new_frames)
        m.setdefault("sheets", []).extend(new_sheets)
        save_manifest(out, m)
        delta_manifest = max(0, estimate_text_tokens(render_manifest_txt(m, manifest_mode)) - current_manifest_tok)
    base_report = _report_lines(new_sheets, img_tok, 0, remaining, False, notes_v)
    stdout_tok = estimate_text_tokens("\n".join(base_report))
    text_tok = delta_manifest + stdout_tok
    total_tok = img_tok + text_tok
    ledger_exists = _ledger_path(out).is_file()
    new_remaining = remaining
    if new_frames or ledger_exists or budget_arg is not None or ledger.get("budget") is not None:
        _ledger_record(ledger, "range", img_tok, text_tok,
                       extra={"frames": len(new_frames), "sheets": len(new_sheets), "quality": quality,
                              "density": density, "start": start, "end": end})
        _save_budget_ledger(out, ledger)
        new_remaining = _ledger_remaining(ledger)
    from collections import Counter as _Counter
    kind_counts = _Counter(f.get("kind") for f in new_frames)
    print("\n".join(_report_lines(new_sheets, img_tok, text_tok, new_remaining, False, notes_v)))
    return 0


def _bili_login_check() -> dict:
    ck = load_bili_cookie()
    if not ck:
        return {"configured": False, "is_login": False}
    nav = bili_nav(ck)
    return {"configured": True, "is_login": bool(nav.get("is_login")), "uname": nav.get("uname") or "",
            "error": nav.get("error")}


def _cmd_bili_impl(args) -> int:
    err = _validate_cli_args(args)
    if err:
        print(f"ERROR: {err}")
        return 2
    if _is_tier_mode(args):
        return _cmd_tier_video(args, "bili")
    out = Path(args.out).expanduser().resolve() if args.out else None
    check_out = out
    if check_out is None:
        try:
            check_out = default_bili_out_dir(parse_bili_input(args.target))
        except Exception:
            check_out = None
    budget_conflict = _frames_budget_reset_required(check_out, args, "bili")
    if budget_conflict:
        print(f"ERROR: {budget_conflict}")
        return 2
    video_codec = (getattr(args, "video_codec", None) or DEFAULT_VIDEO_CODEC).lower()
    audio_quality = int(getattr(args, "audio_quality", None) or DEFAULT_AUDIO_QUALITY)
    try:
        res = ensure_bili(args.target, out, max_height=args.max_height,
                          video_codec=video_codec, audio_quality=audio_quality)
    except Exception as e:
        print(f"ERROR: {e}")
        return 2
    meta = res["meta"]
    out = res["out"]
    video = res["video"]
    scan_flash_max = FLASH_MAX_SEC if args.flash_max_sec is None else args.flash_max_sec
    try:
        scan = scan_video(video, args.scan_fps, flash_max_sec=scan_flash_max)
    except Exception as e:
        print(f"ERROR: 扫描视频失败: {e}")
        return 2
    notes: list[str] = []
    resolution_note: str | None = None
    text_heavy = bool(scan["text"].get("heavy"))
    if text_heavy:
        try:
            _pv = probe_video(video)
            _pw, _ph = int(_pv.get("width") or 0), int(_pv.get("height") or 0)
            cur_h = min(_pw, _ph) if _pw and _ph else _ph
        except Exception:
            _md = meta.get("download") or {}
            _mw, _mh = int(_md.get("width") or 0), int(_md.get("height") or 0)
            cur_h = min(_mw, _mh) if _mw and _mh else _mh
        ratio_pct = f"{float(scan['text'].get('ratio') or 0):.0%}"
        if args.max_height is not None:
            if args.max_height < 1080:
                resolution_note = (f"检测到高文本密度画面（{ratio_pct}）；当前按 --resolution {args.max_height} 下载"
                                   f"（{cur_h}p），如需看清正文/表格小字可改 --resolution 1080")
                notes.append(resolution_note)
        elif cur_h and cur_h < 900:
            login = _bili_login_check()
            if login.get("is_login"):
                print(f"检测到高文本密度画面（{ratio_pct}），登录态有效 → 自动升级下载 1080p…", file=sys.stderr, flush=True)
                try:
                    info = bili_download_video(meta, out, max_height=1080, cookie=load_bili_cookie(), force=True,
                                               video_codec=video_codec, audio_quality=audio_quality)
                    _nw, _nh = int(info.get("width") or 0), int(info.get("height") or 0)
                    new_h = min(_nw, _nh) if _nw and _nh else _nh
                    if new_h > cur_h:
                        meta["download"] = {"source": info.get("source"), "width": info.get("width"),
                                            "height": info.get("height"), "video_codec": info.get("video_codec"),
                                            "video_codecid": info.get("video_codecid"),
                                            "audio_quality": info.get("audio_quality"), "audio_id": info.get("audio_id"),
                                            "audio_bandwidth": info.get("audio_bandwidth")}
                        meta["video_path"] = str(video)
                        (out / "bili_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
                        resolution_note = (f"检测到高文本密度画面（{ratio_pct}）：已登录，自动从 {cur_h}p 升级为 "
                                           f"{new_h}p 下载，保证正文/表格小字可读")
                    else:
                        resolution_note = (f"检测到高文本密度画面（{ratio_pct}）；已尝试 1080p 但接口仅返回 "
                                           f"{new_h}p，保留原清晰度")
                    notes.append(resolution_note)
                except Exception as e:
                    resolution_note = (f"检测到高文本密度画面（{ratio_pct}）；已登录但 1080p 升级下载失败"
                                       f"（{exc_brief(e)}），继续用 {cur_h}p")
                    notes.append(resolution_note)
            else:
                why = "未配置 Cookie" if not login.get("configured") else "Cookie 未登录/已失效"
                resolution_note = (f"检测到高文本密度画面（{ratio_pct}）：当前 {cur_h}p 小字可能看不清；{why}，"
                                   f"登录后重跑会自动升级 1080p（`cookie from-browser` 或 `cookie set`）")
                notes.append(resolution_note)
        elif cur_h >= 900:
            resolution_note = f"检测到高文本密度画面（{ratio_pct}）：当前已按 {cur_h}p 高清下载（保证小字可读）"
    lean = lean_enabled()
    fields_arg = getattr(args, "fields", None)
    compact_arg = bool(getattr(args, "compact", False)) or lean

    def _bili_text_lines(manifest_v: dict) -> list[str]:
        pl: list[str] = [bili_meta_line(meta),
                         f"时长 {fmt_ts(float(manifest_v.get('video', {}).get('duration') or 0))} | "
                         f"下载来源 {(meta.get('download') or {}).get('source')} | 视频 {video}"]
        sub = meta.get("subtitle") or {}
        if sub.get("available"):
            sub_label = sub.get("lan_doc") or sub.get("lan")
            if not sub_label:
                sub_src = str(sub.get("source") or "")
                sub_label = ({"bilibili-ai": "B站 AI 字幕", "sidecar": "本地字幕", "embedded": "内嵌字幕"}
                             .get(sub_src) or sub_src or "已缓存字幕")
            pl.append(f"字幕: {sub.get('count')} 段（{sub_label}）已写入清单")
        else:
            why = sub.get("reason") or "无可用字幕"
            pl.append(f"字幕: 无（{why}）")
            state = sub.get("state")
            if state == "not_logged_in":
                pl.append("  提示：当前未登录或 Cookie 已失效。可运行 `cookie from-browser` 读取本机浏览器里已登录的 B站 Cookie，"
                          "或 `cookie set \"SESSDATA=...; bili_jct=...; DedeUserID=...\"`，然后重跑本命令（同一 --out 会复用已下载视频）。")
            elif state == "none":
                pl.append("  说明：登录态有效，该视频本身没有 B站 AI 字幕（与 Cookie 无关）；已转用本地 ASR/音轨兜底（见下方）。")
        dm_info = meta.get("danmaku") or {}
        dm_total = int(dm_info.get("total") or 0)
        dm_stat = dm_info.get("stat")
        dm_stat_txt = ""
        try:
            if dm_stat is not None and int(dm_stat) != dm_total:
                dm_stat_txt = f"；页面统计 {int(dm_stat)} 条（接口仅返回部分弹幕池，非全量）"
        except Exception:
            dm_stat_txt = ""
        pl.append(f"弹幕: {dm_total} 条{dm_stat_txt}（观众评论，摘要见 {out / 'danmaku.txt'}）")
        return pl

    def _render_out(manifest_v, summary_v):
        if args.json:
            payload = {"bilibili": meta, **summary_v}
            if lean:
                payload = _lean_frames_payload(payload)
            return _json_text(payload, compact=compact_arg, fields=fields_arg)
        return "\n".join(_bili_text_lines(manifest_v) +
                         _summary_lines(manifest_v, summary_v, transcript_printed=True))

    try:
        manifest, summary = run_frames(video, out, args.preset, args.quality,
                                       args.max_frames, args.scan_fps, bili=load_bili_extra(out),
                                       asr=args.asr, asr_model=args.asr_model, scan=scan,
                                       notes=notes, resolution_note=resolution_note,
                                       min_gap_sec=args.min_gap,
                                       scene_cut_gap_sec=args.scene_cut_gap,
                                       flash_max_sec=args.flash_max_sec,
                                       jump_sec=meta.get("start_sec"),
                                       manifest_mode=None,
                                       manifest_arg=getattr(args, "manifest", None),
                                       overview=bool(getattr(args, "overview", False)),
                                       token_budget=getattr(args, "token_budget", None),
                                       lean_auto=lean,
                                       profile=getattr(args, "profile", None),
                                       tokens_per_frame=getattr(args, "tokens_per_frame", None),
                                       with_danmaku=bool(getattr(args, "with_danmaku", False)),
                                       with_timeline=bool(getattr(args, "with_timeline", False)),
                                       dry_run=_is_dry_run(args), render_output=_render_out)
    except Exception as e:
        print(f"ERROR: 选帧/拼图失败: {e}")
        return 2
    if not summary.get("dry_run"):
        _legacy_attach_vision(args, out, manifest, summary)
        register_artifact(out, category="output", kind="dir")
    print(_render_out(manifest, summary))
    return 0
    return 0


def parse_time_spec(s: str) -> float:
    """解析时间参数：秒（83.5）、mm:ss(.s)、hh:mm:ss(.s)。"""
    s = (s or "").strip()
    try:
        return float(s)
    except ValueError:
        pass
    if ":" in s:
        parts = s.split(":")
        try:
            if len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        except ValueError:
            pass
    raise ValueError(f"无法识别的时间格式: {s}（支持秒 83.5、mm:ss 1:23.5、hh:mm:ss 1:02:03.4）")


def _time_slug(t: float) -> str:
    tenths = int(round(max(0.0, float(t)) * 10))
    h, rem = divmod(tenths, 36000)
    m, rem = divmod(rem, 600)
    s = rem / 10.0
    return (f"{h}h" if h else "") + f"{m:02d}m{s:04.1f}s"


_SINGLE_FRAME_EDGE_LADDER = (1280, 1024, 768, 512, 384, 256, 160)


def _parse_crop_spec(spec):
    """解析 --crop X,Y,W,H（像素，或四个 0-1 小数表示比例）。返回 (x,y,w,h,normalized) 或 None。"""
    if not spec:
        return None
    parts = [p.strip() for p in str(spec).replace("，", ",").split(",")]
    if len(parts) != 4:
        raise ValueError("--crop 需要 X,Y,W,H 四个数字，例如 --crop 100,80,640,360 或 --crop 0.25,0.2,0.5,0.5")
    try:
        x, y, w, h = [float(p) for p in parts]
    except ValueError:
        raise ValueError("--crop 需要四个数字，例如 --crop 100,80,640,360 或 --crop 0.25,0.2,0.5,0.5")
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        raise ValueError("--crop 需满足 X,Y >= 0 且 W,H > 0")
    if all(0 <= v <= 1 for v in (x, y, w, h)) and x + w <= 1.0001 and y + h <= 1.0001:
        return (x, y, w, h, True)
    return (int(round(x)), int(round(y)), int(round(w)), int(round(h)), False)


def _plan_single_frame(src_w: int, src_h: int, crop_spec, max_edge: int) -> dict:
    """计算单帧输出的裁剪区域、缩放尺寸与预估图像 tokens（不落盘）。"""
    src_w = int(src_w or 0)
    src_h = int(src_h or 0)
    if src_w <= 0 or src_h <= 0:
        raise ValueError("无法获取源视频分辨率")
    parsed = _parse_crop_spec(crop_spec) if isinstance(crop_spec, str) else crop_spec
    if parsed is None:
        cx, cy, cw, ch = 0, 0, src_w, src_h
    else:
        px, py, pw, ph, is_norm = parsed
        if is_norm:
            cx, cy = int(round(px * src_w)), int(round(py * src_h))
            cw, ch = int(round(pw * src_w)), int(round(ph * src_h))
        else:
            cx, cy, cw, ch = int(px), int(py), int(pw), int(ph)
    cx = max(0, min(cx, src_w - 1))
    cy = max(0, min(cy, src_h - 1))
    cw = max(1, min(cw, src_w - cx))
    ch = max(1, min(ch, src_h - cy))
    edge = int(max_edge) if max_edge and int(max_edge) > 0 else 0
    out_w, out_h = cw, ch
    scaled = False
    if edge and max(cw, ch) > edge:
        ratio = edge / float(max(cw, ch))
        out_w = max(2, int(round(cw * ratio)))
        out_h = max(2, int(round(ch * ratio)))
        out_w -= out_w % 2
        out_h -= out_h % 2
        out_w = max(2, out_w)
        out_h = max(2, out_h)
        scaled = True
    cropped = not (cx == 0 and cy == 0 and cw == src_w and ch == src_h)
    return {
        "source_width": src_w, "source_height": src_h,
        "crop_x": cx, "crop_y": cy, "crop_w": cw, "crop_h": ch,
        "cropped": cropped, "scaled": scaled,
        "width": out_w, "height": out_h, "max_edge": edge,
        "tokens_est_image": estimate_image_tokens(out_w, out_h),
    }


def extract_full_frame(video: Path, t: float, dest: Path, *, crop_spec=None, max_edge: int = 0,
                       src_width: int | None = None, src_height: int | None = None) -> Path:
    """精确抽取 t 秒的单帧 PNG；支持裁剪与 --max-edge 缩放（默认不缩放、不烧字、不拼接）。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src_width is None or src_height is None:
        pr = probe_video(video)
        src_width, src_height = pr["width"], pr["height"]
    plan = _plan_single_frame(src_width, src_height, crop_spec, max_edge)
    vf: list[str] = []
    if plan["cropped"]:
        vf.append(f"crop={plan['crop_w']}:{plan['crop_h']}:{plan['crop_x']}:{plan['crop_y']}")
    if plan["scaled"] or (plan["width"], plan["height"]) != (plan["crop_w"], plan["crop_h"]):
        vf.append(f"scale={plan['width']}:{plan['height']}:flags=lanczos")
    tmp = dest.with_name("." + dest.name + ".tmp.png")
    cmd = [_tool("ffmpeg"), "-y", "-v", "error", "-nostdin", "-ss", f"{t:.3f}", "-i", str(video)]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-frames:v", "1", str(tmp)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg 抽帧失败: " + r.stderr.decode("utf-8", "replace")[:300])
    os.replace(str(tmp), str(dest))
    return dest


def _prepare_single_ledger(out: Path | None, budget_arg, reset_budget: bool = False):
    """读取已有账本（没有也创建，保证 frame/zoom 也进入命令产物账本）；应用共享预算周期策略
    （已有未过期预算时：更大值提高总上限、较小值报 BudgetCycleError、--reset-budget 开新周期）。
    返回 (ledger, remaining|None)。"""
    ledger = None
    if out is not None and _ledger_path(out).is_file():
        ledger = _load_budget_ledger(out)
    if ledger is None:
        ledger = _new_budget_ledger(max(0, int(budget_arg)) if budget_arg is not None else None)
        remaining = _ledger_remaining(ledger)
        return ledger, remaining
    ledger, remaining = _apply_budget_cycle_policy(
        ledger, budget_arg, reset_budget=reset_budget, shared_budget=True, cmd="frame/zoom")
    return ledger, remaining


def _select_single_plan(src_w: int, src_h: int, crop_spec, edge_eff: int, remaining,
                        text_estimator) -> tuple[dict | None, bool, int, int, dict | None]:
    """在预算内选择单帧尺寸：先按首选 max-edge，超预算则沿尺寸阶梯自动降档。
    返回 (plan, downgraded, text_tok, total_tok, smallest_plan_if_none)。"""
    base = edge_eff if edge_eff and edge_eff > 0 else max(int(src_w), int(src_h))
    candidates = [base] + [e for e in _SINGLE_FRAME_EDGE_LADDER if e < base]
    seen = set()
    last = None
    for i, e in enumerate(candidates):
        plan = _plan_single_frame(src_w, src_h, crop_spec, e)
        key = (plan["crop_x"], plan["crop_y"], plan["crop_w"], plan["crop_h"],
               plan["width"], plan["height"])
        if key in seen:
            continue
        seen.add(key)
        last = plan
        # 降到原始尺寸以下才有意义；无缩放时后续阶梯会真正变小
        downgraded = i > 0 and (plan["width"], plan["height"]) != (
            _plan_single_frame(src_w, src_h, crop_spec, base)["width"],
            _plan_single_frame(src_w, src_h, crop_spec, base)["height"])
        text_tok = int(text_estimator(plan, downgraded))
        total = plan["tokens_est_image"] + text_tok
        if remaining is None or total <= remaining:
            return plan, downgraded, text_tok, total, None
    return None, False, 0, 0, last


def _resolve_manifest_or_video(src: str, out: Path | None) -> tuple[Path | None, Path | None]:
    """返回 (video, work_dir)；若 out 下已有 manifest 且视频存在则直接复用本地视频。"""
    if out is not None:
        mp = out / "manifest.json"
        if mp.exists():
            try:
                m = json.loads(mp.read_text(encoding="utf-8"))
                vinfo = m.get("video") if isinstance(m, dict) else None
                vp_raw = vinfo.get("path") if isinstance(vinfo, dict) else ""
                # 只认插件清单里非空且确实为文件的 video.path；避免把任意用户的 manifest.json 误当工作目录清单
                if isinstance(vp_raw, str) and vp_raw.strip():
                    vp = Path(vp_raw).expanduser()
                    if vp.is_file():
                        return vp.resolve(), out
            except Exception:
                pass
    if is_bili_input(src):
        p = out if out is not None else default_bili_out_dir(parse_bili_input(src))
        return resolve_video(src, p), p
    return resolve_video(src, out), out


def _cmd_frame_impl(args) -> int:
    try:
        t = parse_time_spec(args.time)
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    if t < 0:
        print("ERROR: 时间点必须 >= 0")
        return 2
    dry = _is_dry_run(args)
    out_dir = Path(args.out).expanduser().resolve() if args.out else (Path.cwd() / ".vlm-watch")
    try:
        video, _ = _resolve_manifest_or_video(args.video, out_dir if args.out else None)
    except Exception as e:
        print(f"ERROR: {e}")
        return 2
    if video is None or not video.exists():
        print(f"ERROR: 视频文件不存在: {video}")
        return 2
    try:
        pr = probe_video(video)
    except Exception as e:
        print(f"ERROR: probe 失败: {e}")
        return 2
    dur = float(pr.get("duration") or 0)
    if dur and t > dur + 1e-6:
        print(f"ERROR: 时间点 {fmt_ts(t)} 超出视频时长 {fmt_ts(dur)}")
        return 2
    try:
        crop_parsed = _parse_crop_spec(getattr(args, "crop", None))
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    lean = lean_enabled()
    edge_arg = getattr(args, "max_edge", None)
    if edge_arg is not None and int(edge_arg) < 0:
        print("ERROR: --max-edge 必须 >= 0（0 表示不限制）")
        return 2
    edge_eff = int(edge_arg) if edge_arg is not None else (
        (DEFAULT_SINGLE_CROP_MAX_EDGE if crop_parsed else DEFAULT_SINGLE_MAX_EDGE) if lean else 0)
    dest = out_dir / "frames" / f"{video.stem}_{_time_slug(t)}.png"
    compact = bool(getattr(args, "compact", False)) or lean
    fields = getattr(args, "fields", None)
    ledger, remaining = _prepare_single_ledger(out_dir, getattr(args, "token_budget", None),
                                               reset_budget=bool(getattr(args, "reset_budget", False)))

    def _build(plan, downgraded, rem_after, dry_flag, text_tok_placeholder=0, total_placeholder=0):
        cropped = plan["cropped"]
        payload = {"file": str(dest), "t": t, "ts": fmt_ts(t),
                   "width": plan["width"], "height": plan["height"],
                   "source_width": plan["source_width"], "source_height": plan["source_height"],
                   "crop": [plan["crop_x"], plan["crop_y"], plan["crop_w"], plan["crop_h"]] if cropped else None,
                   "max_edge": plan["max_edge"], "tokens_est_image": plan["tokens_est_image"],
                   "estimate_scale": image_estimate_scale(),
                   "scope": BUDGET_SCOPE, "estimated": True,
                   "budget_remaining": rem_after, "budget_downgraded": bool(downgraded),
                   "dry_run": bool(dry_flag), "video": str(video),
                   "resolution_note": "lean 下默认 --max-edge 1280（带 --crop 时 1568）；--no-lean 恢复源分辨率；--max-edge 0 不限制"}
        payload["tokens_est_text"] = text_tok_placeholder
        payload["tokens_est_total"] = total_placeholder
        if ledger.get("budget_expired"):
            payload["budget_expired"] = True
        report = [f"{'[dry-run] ' if dry_flag else ''}单帧 {plan['width']}x{plan['height']}"
                  f"（源 {plan['source_width']}x{plan['source_height']}，max_edge={plan['max_edge'] or '不限'}）: {dest}",
                  f"时间点 {fmt_ts(t)}（{t:.3f}s）| 来源 {video.name}"]
        if cropped:
            report.append(f"裁剪 XYWH={plan['crop_x']},{plan['crop_y']},{plan['crop_w']},{plan['crop_h']}")
        tok_line = f"预计 图像≈{plan['tokens_est_image']} + 文本≈{text_tok_placeholder} ≈ {total_placeholder} tokens"
        if rem_after is not None:
            tok_line += f"；预算剩余 {rem_after}"
        report.append(tok_line)
        if ledger.get("budget_expired"):
            report.append(_budget_expired_line(ledger))
        if downgraded:
            report.append(f"提示: 预算约束，max-edge 已自动降档至 {plan['max_edge']}")
        if dry_flag:
            report.append("未出图、未记账本")
        return payload, report

    def _text_est(plan, downgraded):
        img_v = plan["tokens_est_image"]
        tok_v = 0
        for _ in range(10):
            rem_g = max(0, remaining - img_v - tok_v) if remaining is not None else None
            payload, report = _build(plan, downgraded, rem_g, dry, tok_v, img_v + tok_v)
            if args.json:
                new_tok = estimate_text_tokens(_json_text(payload, compact=compact, fields=fields))
            else:
                new_tok = estimate_text_tokens("\n".join(report))
            if new_tok == tok_v:
                break
            tok_v = new_tok
        return tok_v

    plan, downgraded, text_est, total_est, smallest = _select_single_plan(
        pr["width"], pr["height"], crop_parsed, edge_eff, remaining, _text_est)
    if plan is None:
        min_tok = (smallest["tokens_est_image"] if smallest else 0) + _text_est(smallest or _plan_single_frame(pr["width"], pr["height"], crop_parsed, 160), True)
        print(f"ERROR: 命令产物预算剩余 {remaining} tokens 不足：单帧最小约需 {min_tok} tokens（--max-edge 160 / 裁剪）；"
              f"请提高 --token-budget、加 --crop 局部或 --max-edge 更小")
        return 2
    img_tok = plan["tokens_est_image"]
    if dry:
        rem_est = max(0, remaining - (img_tok + text_est)) if remaining is not None else None
        payload, report = _build(plan, downgraded, rem_est, True, text_est, img_tok + text_est)
        if args.json:
            _print_json(payload, compact=compact, fields=fields)
        else:
            print("\n".join(report))
        return 0
    try:
        extract_full_frame(video, t, dest, crop_spec=crop_parsed, max_edge=plan["max_edge"],
                           src_width=pr["width"], src_height=pr["height"])
    except Exception as e:
        print(f"ERROR: {e}")
        return 2
    register_artifact(dest, category="output", kind="file", root=out_dir)
    text_tok = _text_est(plan, downgraded)
    total_tok = img_tok + text_tok
    rem_after = max(0, remaining - total_tok) if remaining is not None else None
    if ledger is not None:
        _ledger_record(ledger, "frame", img_tok, text_tok,
                       extra={"time": t, "width": plan["width"], "height": plan["height"],
                              "source_width": plan["source_width"], "source_height": plan["source_height"]})
        _save_budget_ledger(out_dir, ledger)
        rem_after = _ledger_remaining(ledger)
    # 最终输出带真实剩余预算（文本 token 以最终输出重算一次）
    payload_tmp, report_tmp = _build(plan, downgraded, rem_after, False, text_tok, total_tok)
    if args.json:
        final_text = _json_text(payload_tmp, compact=compact, fields=fields)
        print(final_text)
    else:
        print("\n".join(report_tmp))
    return 0


def _cmd_zoom_impl(args) -> int:
    try:
        idx = int(str(args.frame).strip().lstrip("#"))
    except ValueError:
        print(f"ERROR: 无法识别帧号: {args.frame}（示例: zoom <视频> 12 或 zoom <视频> #12 --out <工作目录>）")
        return 2
    dry = _is_dry_run(args)
    out = Path(args.out).expanduser().resolve() if args.out else None
    if out is None:
        if is_bili_input(args.video):
            out = default_bili_out_dir(parse_bili_input(args.video))
        else:
            p = Path(args.video).expanduser()
            if p.exists():
                out = default_out_dir(p.resolve())
    if out is None:
        print("ERROR: 找不到工作目录，请用 --out 指定已有 manifest.json 的工作目录")
        return 2
    mp = out / "manifest.json"
    if not mp.exists():
        print(f"ERROR: 工作目录没有清单 manifest.json: {out}（请用 --out 指定 bili/frames 的输出目录）")
        zsub = "bili" if is_bili_input(args.video) else "frames"
        print(f"修正: 先运行 `vlm_watch.py {zsub} \"{args.video}\" --out \"{out}\"` 生成清单，或把 --out 指向已有工作目录")
        return 2
    try:
        m = json.loads(mp.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"ERROR: 读取清单失败: {e}")
        return 2
    frames = m.get("frames") or []
    fr = next((f for f in frames if int(f.get("idx", -1)) == idx), None)
    if fr is None:
        ids = [int(f.get("idx", 0)) for f in frames]
        rng = f"#{min(ids)}–#{max(ids)}" if ids else "无"
        print(f"ERROR: 清单里没有帧 #{idx}（现有帧号范围: {rng}）")
        return 2
    vp = m.get("video", {}).get("path") or ""
    video = Path(vp)
    if not vp or not video.exists():
        print(f"ERROR: 清单记录的本地视频不存在: {vp}")
        return 2
    try:
        crop_parsed = _parse_crop_spec(getattr(args, "crop", None))
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2
    lean = lean_enabled()
    edge_arg = getattr(args, "max_edge", None)
    if edge_arg is not None and int(edge_arg) < 0:
        print("ERROR: --max-edge 必须 >= 0（0 表示不限制）")
        return 2
    edge_eff = int(edge_arg) if edge_arg is not None else (
        (DEFAULT_SINGLE_CROP_MAX_EDGE if crop_parsed else DEFAULT_SINGLE_MAX_EDGE) if lean else 0)
    w_src = int(m.get("video", {}).get("width") or 0)
    h_src = int(m.get("video", {}).get("height") or 0)
    if w_src <= 0 or h_src <= 0:
        try:
            pr = probe_video(video)
            w_src, h_src = pr["width"], pr["height"]
        except Exception as e:
            print(f"ERROR: probe 失败: {e}")
            return 2
    t = float(fr["t"])
    dest = out / "frames" / f"frame_{idx:03d}_{_time_slug(t)}.png"
    compact = bool(getattr(args, "compact", False)) or lean
    fields = getattr(args, "fields", None)
    ledger, remaining = _prepare_single_ledger(out, getattr(args, "token_budget", None),
                                               reset_budget=bool(getattr(args, "reset_budget", False)))

    def _build(plan, downgraded, rem_after, dry_flag, text_tok_placeholder=0, total_placeholder=0):
        cropped = plan["cropped"]
        payload = {"file": str(dest), "frame": idx, "t": t, "ts": fmt_ts(t), "kind": fr.get("kind"),
                   "width": plan["width"], "height": plan["height"],
                   "source_width": plan["source_width"], "source_height": plan["source_height"],
                   "crop": [plan["crop_x"], plan["crop_y"], plan["crop_w"], plan["crop_h"]] if cropped else None,
                   "max_edge": plan["max_edge"], "tokens_est_image": plan["tokens_est_image"],
                   "estimate_scale": image_estimate_scale(),
                   "scope": BUDGET_SCOPE, "estimated": True,
                   "budget_remaining": rem_after, "budget_downgraded": bool(downgraded),
                   "dry_run": bool(dry_flag), "video": str(video),
                   "resolution_note": "lean 下默认 --max-edge 1280（带 --crop 时 1568）；--no-lean 恢复源分辨率；--max-edge 0 不限制"}
        payload["tokens_est_text"] = text_tok_placeholder
        payload["tokens_est_total"] = total_placeholder
        if ledger.get("budget_expired"):
            payload["budget_expired"] = True
        report = [f"{'[dry-run] ' if dry_flag else ''}帧 #{idx} {plan['width']}x{plan['height']}"
                  f"（源 {plan['source_width']}x{plan['source_height']}，max_edge={plan['max_edge'] or '不限'}）: {dest}",
                  f"时间点 {fmt_ts(t)}（{t:.3f}s，kind={fr.get('kind')}）| 来源 {video.name}"]
        if cropped:
            report.append(f"裁剪 XYWH={plan['crop_x']},{plan['crop_y']},{plan['crop_w']},{plan['crop_h']}")
        tok_line = f"预计 图像≈{plan['tokens_est_image']} + 文本≈{text_tok_placeholder} ≈ {total_placeholder} tokens"
        if rem_after is not None:
            tok_line += f"；预算剩余 {rem_after}"
        report.append(tok_line)
        if ledger.get("budget_expired"):
            report.append(_budget_expired_line(ledger))
        if downgraded:
            report.append(f"提示: 预算约束，max-edge 已自动降档至 {plan['max_edge']}")
        if dry_flag:
            report.append("未出图、未记账本")
        return payload, report

    def _text_est(plan, downgraded):
        img_v = plan["tokens_est_image"]
        tok_v = 0
        for _ in range(10):
            rem_g = max(0, remaining - img_v - tok_v) if remaining is not None else None
            payload, report = _build(plan, downgraded, rem_g, dry, tok_v, img_v + tok_v)
            if args.json:
                new_tok = estimate_text_tokens(_json_text(payload, compact=compact, fields=fields))
            else:
                new_tok = estimate_text_tokens("\n".join(report))
            if new_tok == tok_v:
                break
            tok_v = new_tok
        return tok_v

    plan, downgraded, text_est, total_est, smallest = _select_single_plan(
        w_src, h_src, crop_parsed, edge_eff, remaining, _text_est)
    if plan is None:
        min_tok = (smallest["tokens_est_image"] if smallest else 0) + _text_est(smallest or _plan_single_frame(w_src, h_src, crop_parsed, 160), True)
        print(f"ERROR: 命令产物预算剩余 {remaining} tokens 不足：单帧最小约需 {min_tok} tokens（--max-edge 160 / 裁剪）；"
              f"请提高 --token-budget、加 --crop 局部或 --max-edge 更小")
        return 2
    img_tok = plan["tokens_est_image"]
    if dry:
        rem_est = max(0, remaining - (img_tok + text_est)) if remaining is not None else None
        payload, report = _build(plan, downgraded, rem_est, True, text_est, img_tok + text_est)
        if args.json:
            _print_json(payload, compact=compact, fields=fields)
        else:
            print("\n".join(report))
        return 0
    try:
        extract_full_frame(video, t, dest, crop_spec=crop_parsed, max_edge=plan["max_edge"],
                           src_width=w_src, src_height=h_src)
    except Exception as e:
        print(f"ERROR: {e}")
        return 2
    register_artifact(dest, category="output", kind="file", root=out)
    text_tok = _text_est(plan, downgraded)
    total_tok = img_tok + text_tok
    rem_after = max(0, remaining - total_tok) if remaining is not None else None
    if ledger is not None:
        _ledger_record(ledger, "zoom", img_tok, text_tok,
                       extra={"frame": idx, "time": t, "width": plan["width"], "height": plan["height"],
                              "source_width": plan["source_width"], "source_height": plan["source_height"]})
        _save_budget_ledger(out, ledger)
        rem_after = _ledger_remaining(ledger)
    payload_tmp, report_tmp = _build(plan, downgraded, rem_after, False, text_tok, total_tok)
    if args.json:
        print(_json_text(payload_tmp, compact=compact, fields=fields))
    else:
        print("\n".join(report_tmp))
    return 0


def cmd_bili_ro(args) -> int:
    """B站只读查询命令族（账号/投稿/收藏追番/互动/消息/搜索推荐/视频图文，共 18 个子命令）。"""
    lean = lean_enabled()
    ledger_dir, ledger_shared = _ledger_scope_from_args(args)
    ledger_reset = bool(getattr(args, "reset_budget", False))
    if getattr(args, "ro_cmd", None) == "video" and lean and not getattr(args, "full", False):
        args.slim = True
    try:
        import bili_ro
    except Exception as e:
        err_env = {"schema": "ai-bilibili-ro/1", "plugin": "AI看B站",
                   "version": PLUGIN_VERSION, "ok": False,
                   "error": {"code": "internal_error", "message": f"加载 bili_ro 失败: {e}"}}
        rc, text, _obj, _tok, _rem, err = _ledger_json_output(
            err_env, compact=bool(getattr(args, "compact", False)) or lean,
            fields=getattr(args, "fields", None), ledger_dir=ledger_dir,
            budget_arg=getattr(args, "token_budget", None), shared_budget=ledger_shared,
            reset_budget=ledger_reset, cmd=f"bili-ro {getattr(args, 'ro_cmd', '')}".strip())
        print(text or err)
        return 2
    try:
        ck = load_bili_cookie()
    except Exception:
        ck = ""

    def _record_ro_artifact(path, is_cache: bool = True) -> None:
        register_artifact(path, category="cache" if is_cache else "output", kind="file",
                          command=f"bili-ro {getattr(args, 'ro_cmd', '')}".strip())

    out = bili_ro.run_command(args, cookie=ck, version=PLUGIN_VERSION, parse_video_ref=parse_bili_input,
                              record_file=_record_ro_artifact)
    try:
        enforce_cache_quota()
    except Exception:
        pass
    ro_cmd = getattr(args, "ro_cmd", "")
    rc, text, _obj, _tok, _rem, err = _ledger_json_output(
        out, compact=bool(getattr(args, "compact", False)) or lean,
        fields=getattr(args, "fields", None), ledger_dir=ledger_dir,
        budget_arg=getattr(args, "token_budget", None), shared_budget=ledger_shared,
        reset_budget=ledger_reset, cmd=f"bili-ro {ro_cmd}".strip(), extra={"ro_cmd": ro_cmd})
    if err:
        print(err)
        return 2
    print(text)
    return (0 if out.get("ok") else 1) if rc == 0 else rc


# --------------------------------------------------------------------------- #
# B站图片分享卡片（sharecard）：二维码解码 → 短链解析 → 视频详情/封面
# --------------------------------------------------------------------------- #

def _iso_now() -> str:
    t = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return t[:-2] + ":" + t[-2:] if len(t) >= 5 and t[-5] in "+-" else t


def _sharecard_envelope(ok: bool, data: dict, *, missing: list | None = None,
                        warnings: list | None = None, error: dict | None = None) -> dict:
    return {
        "schema": "ai-bilibili-sharecard/1",
        "plugin": "AI看B站",
        "version": PLUGIN_VERSION,
        "command": "sharecard",
        "ok": bool(ok),
        "fetched_at": _iso_now(),
        "data": data,
        "missing": missing or [],
        "warnings": warnings or [],
        "fallback": "无法获取或为空",
        "error": error,
    }


def _save_sharecard(out: dict, out_dir: Path | None) -> None:
    """把 sharecard 结果写入输出目录（失败只加 warning，不影响主结果）。"""
    if out_dir is None:
        return
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        out["data"]["out_dir"] = str(out_dir.resolve())
        (out_dir / "sharecard.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        out.setdefault("warnings", []).append(f"输出目录写入失败: {type(e).__name__}: {e}")


def _cmd_sharecard_impl(args) -> int:
    """B站图片分享卡片一条龙：离线解码二维码 → 解析链接/短链 → 获取视频详情并下载封面。

    - 图片需含 B站分享卡二维码（如「保存图片至相册 / 打开哔哩哔哩观看视频」卡片）；
    - 二维码不可用/非链接时，可由视觉模型读图后用 --title/--up 走 B站搜索兜底；
    - 始终输出 JSON（schema=ai-bilibili-sharecard/1）；ok=true 退出码 0，否则 1。
    """
    explicit_out_dir: Path | None = Path(args.out).expanduser() if getattr(args, "out", None) else None
    try:
        import bili_share
    except Exception as e:
        env = _sharecard_envelope(
            False, {}, missing=[{"field": "sharecard", "reason": "internal_error"}],
            error={"code": "internal_error", "message": f"加载 bili_share 失败: {e}"})
        ld, lsh = _ledger_scope_from_args(args, out_dir=explicit_out_dir)
        rc, text, _obj, _tok, _rem, lerr = _ledger_json_output(
            env, compact=bool(getattr(args, "compact", False)) or lean_enabled(),
            fields=getattr(args, "fields", None), ledger_dir=ld,
            budget_arg=getattr(args, "token_budget", None), shared_budget=lsh,
            reset_budget=bool(getattr(args, "reset_budget", False)), cmd="sharecard")
        print(text or lerr)
        return 2
    data: dict = {"image": str(Path(args.image).expanduser().resolve()), "resolved_by": None}
    warnings: list[str] = []
    out_dir: Path | None = explicit_out_dir

    lean = lean_enabled()
    slim_mode = bool(getattr(args, "slim", False) or (lean and not getattr(args, "full", False)))
    sc_comments = getattr(args, "comments", None)
    if sc_comments is None:
        sc_comments = 0 if slim_mode else 20
    sc_collections = getattr(args, "collections", None) or "off"

    def finish(ok: bool, *, missing: list | None = None, error: dict | None = None) -> int:
        out = _sharecard_envelope(ok, data, missing=missing, warnings=warnings, error=error)
        _save_sharecard(out, out_dir)
        if out_dir is not None and out_dir.exists():
            register_artifact(out_dir, category="output", kind="dir")
        ld, lsh = _ledger_scope_from_args(args, out_dir=explicit_out_dir)
        rc, text, _obj, _tok, _rem, lerr = _ledger_json_output(
            out, compact=bool(getattr(args, "compact", False)) or lean,
            fields=getattr(args, "fields", None),
            ledger_dir=ld, budget_arg=getattr(args, "token_budget", None),
            shared_budget=lsh, reset_budget=bool(getattr(args, "reset_budget", False)),
            cmd="sharecard")
        if lerr:
            print(lerr)
            return 2
        print(text)
        return 0 if ok else 1

    def fail(code: str, message: str) -> int:
        return finish(False, missing=[{"field": "sharecard", "reason": code}],
                      error={"code": code, "message": message})

    image_path = Path(args.image).expanduser()
    if not image_path.is_file():
        return fail("file_not_found", f"图片不存在: {image_path}")
    try:
        info = bili_share.inspect_share_image(image_path)
    except bili_share.ShareCardError as e:
        return fail(e.code, e.message)
    except Exception as e:
        return fail("internal_error", f"{type(e).__name__}: {e}")

    warnings.extend(info.get("warnings") or [])
    data.update({
        "image_size": info.get("image_size"),
        "qr_payloads": info.get("qr_payloads") or [],
        "qr": info.get("qr") or [],
        "qr_rejected_count": int(info.get("rejected_qr_count") or 0),
        "qr_rejected": info.get("rejected_qr") or [],
        "is_bilibili_share_card": bool(info.get("is_bilibili_share_card")),
    })
    if data["qr_rejected_count"]:
        warnings.append(f"已过滤 {data['qr_rejected_count']} 个低置信/含控制字符的二维码候选（未计入 qr_payloads）")
    primary = info.get("primary")
    target_ref: str | None = None
    page: int | None = None
    resolved_by: str | None = None
    url_type: str | None = None
    non_video = False

    if primary:
        url_type = primary.get("url_type")
        data["url_type"] = url_type
        data["url"] = primary.get("resolved_url") or primary.get("url")
        if primary.get("resolved_url"):
            data["resolved_url"] = primary["resolved_url"]
        data["target"] = primary.get("target")
        data["bvid"] = primary.get("bvid")
        data["aid"] = primary.get("aid")
        data["page"] = primary.get("page")
        if url_type == "video":
            target_ref = primary.get("bvid") or (
                f"av{primary['aid']}" if primary.get("aid") else None)
            page = primary.get("page")
            resolved_by = "qr"
        elif url_type == "short_link":
            if not primary.get("resolved_url") and not args.title:
                return fail("url_resolve_failed",
                            "二维码是 B站短链但解析失败，未能定位视频；可读图后用 --title \"标题\" [--up \"UP主\"] 搜索兜底")
        else:
            non_video = True

    if non_video:
        warnings.append(f"该分享卡指向 {url_type}（非视频），已解析链接与目标 ID；视频详情抓取仅支持视频卡片")
        return finish(True)

    # 二维码不可用 / 短链未解析出视频 / 非 B站：用读图得到的标题 + UP 主走 B站搜索兜底
    if target_ref is None:
        if not args.title:
            if data.get("qr_payloads"):
                return fail("not_bilibili_share_card",
                            "二维码已解码但不是可识别的 B站视频链接；可读图后用 --title \"标题\" [--up \"UP主\"] 搜索兜底")
            return fail("qr_not_found",
                        "未在图片中识别到二维码；可让视觉模型读出卡片标题后用 --title \"标题\" [--up \"UP主\"] 走 B站搜索兜底")
        try:
            import bili_ro
        except Exception as e:
            return fail("internal_error", f"加载 bili_ro 失败: {e}")
        try:
            ck = load_bili_cookie()
        except Exception:
            ck = ""
        sargs = argparse.Namespace(ro_cmd="search", keyword=args.title, type="video",
                                   page=1, limit=10, variant="auto", order=None)
        search_env = bili_ro.run_command(sargs, cookie=ck, version=PLUGIN_VERSION,
                                         parse_video_ref=parse_bili_input)
        data["title_query"] = args.title
        data["up_query"] = args.up
        vsec = ((search_env.get("data") or {}).get("results") or {}).get("video") or {}
        items = vsec.get("items") or []
        if not items:
            return fail("search_no_result",
                        f"B站搜索没有找到视频: {args.title!r}；请确认标题或改用 bili-ro search 手动检索")
        scored = bili_share.score_video_candidates(items, args.title, args.up)
        data["search_candidates"] = [
            {"bvid": it.get("bvid"), "title": it.get("title"), "author": it.get("author"),
             "play": it.get("play"), "like": it.get("like"), "danmaku": it.get("danmaku"),
             "duration": it.get("duration"), "pubdate": it.get("pubdate"),
             "url": it.get("url"), "cover": it.get("cover"),
             "score": sc.get("score"), "title_sim": sc.get("title_sim"), "up_match": sc.get("up_match")}
            for sc in scored[:5] for it in [sc["item"]]
        ]
        top = scored[0]
        pick = (top["title_sim"] >= 0.86
                or (top["up_match"] and top["title_sim"] >= 0.55))
        if not pick:
            data["ambiguous"] = True
            # 未锁定任何视频，不写入 title_search；仅真正锁定 BV 后由下方统一写入 resolved_by
            data["resolved_by"] = None
            warnings.append("标题搜索未得到高置信唯一匹配，已返回候选列表；确认后可用 bili-ro video <BV号> 取详情")
            if out_dir is None:
                out_dir = Path.cwd() / ".vlm-watch" / "sharecards" / "title-search"
            return finish(True)
        target_ref = top["item"].get("bvid")
        page = 1
        resolved_by = "title_search"
        data["bvid"] = target_ref
        data["target"] = target_ref
        data["url_type"] = "video"
        data["url"] = top["item"].get("url")
        data["page"] = 1

    if not target_ref:
        return fail("url_resolve_failed", "未能从分享卡定位到视频（缺 BV/av 标识）")

    # 取视频详情（复用只读层，不修改账号）
    try:
        import bili_ro
    except Exception as e:
        return fail("internal_error", f"加载 bili_ro 失败: {e}")
    try:
        ck = load_bili_cookie()
    except Exception:
        ck = ""
    vargs = argparse.Namespace(
        ro_cmd="video", target=target_ref, page=page, comments=sc_comments,
        comment_variant="auto", comment_sort="hot", view_variant="auto",
        playurl_variant="auto", collections=sc_collections, collection_variant="auto",
        slim=slim_mode, no_cover=True,
    )
    venv = bili_ro.run_command(vargs, cookie=ck, version=PLUGIN_VERSION,
                               parse_video_ref=parse_bili_input)
    vdata = venv.get("data") or {}
    data["resolved_by"] = resolved_by
    data["video_ok"] = bool(venv.get("ok"))
    missing = list(venv.get("missing") or [])
    warnings.extend(venv.get("warnings") or [])
    if venv.get("ok"):
        data["video"] = vdata
        data["bvid"] = vdata.get("bvid") or data.get("bvid") or target_ref
        data["aid"] = vdata.get("aid") or data.get("aid")
        data["page"] = vdata.get("page") or data.get("page") or 1
        data["title"] = vdata.get("title")
        data["owner"] = (vdata.get("owner") or {}).get("name")
        # 下载封面图，便于直接展示/核对
        cover_url = vdata.get("cover")
        if cover_url:
            try:
                curl = cover_url.replace("http://", "https://", 1)
                raw, _hdrs, _final = _http_request(curl, {"Referer": "https://www.bilibili.com/"}, timeout=20)
                ext = bili_share.guess_image_ext(raw, curl)
                if out_dir is None:
                    out_dir = Path.cwd() / ".vlm-watch" / "sharecards" / str(data.get("bvid") or target_ref)
                out_dir.mkdir(parents=True, exist_ok=True)
                cover_path = out_dir / f"cover{ext}"
                cover_path.write_bytes(raw)
                data["cover_path"] = str(cover_path.resolve())
            except Exception as e:
                warnings.append(f"封面下载失败: {type(e).__name__}: {e}")
    if out_dir is None:
        out_dir = Path.cwd() / ".vlm-watch" / "sharecards" / str(data.get("bvid") or target_ref)
    return finish(bool(venv.get("ok")), missing=missing, error=venv.get("error"))


def _nav_brief(nav: dict) -> str:
    """脱敏的登录校验结论（不含账号名/Cookie）。"""
    if not nav:
        return "请求失败（无响应）"
    if nav.get("error"):
        return f"请求失败（{nav['error']}）"
    if nav.get("is_login"):
        lv = f" Lv{nav['level']}" if nav.get("level") else ""
        vip = " 大会员" if nav.get("vip") else ""
        return f"有效（已登录{lv}{vip}）"
    return "未登录 / Cookie 失效（SESSDATA 可能过期）"


def _print_nav(nav: dict) -> None:
    """只打印登录状态与等级，不打印账号名/Cookie 等可识别信息。"""
    print("登录校验: " + _nav_brief(nav))


def _pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
            k.OpenProcess.restype = ctypes.c_void_p
            k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
            k.GetExitCodeProcess.restype = ctypes.c_int
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            k.CloseHandle.restype = ctypes.c_int
            h = k.OpenProcess(0x1000, 0, int(pid))
            if not h:
                return False
            code = ctypes.c_ulong(0)
            ok = k.GetExitCodeProcess(h, ctypes.byref(code))
            k.CloseHandle(h)
            return bool(ok and code.value == 259)
        except Exception:
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _resolve_qr_png_path(out_arg: str | None, qr_id: str) -> Path:
    if not out_arg:
        return _cookie_store_path().parent / f"qr_login_{qr_id}.png"
    p = Path(str(out_arg)).expanduser()
    if p.suffix.lower() == ".png":
        return p
    return p / f"qr_login_{qr_id}.png"


def cmd_cookie(args) -> int:
    action = args.action
    if action == "set":
        val = args.value
        if not val:
            print("用法: cookie set \"SESSDATA=...; bili_jct=...; DedeUserID=...\"（也支持 @文件 / - 从 stdin 读取）")
            return 2
        try:
            if val == "-":
                text = sys.stdin.read()
            elif val.startswith("@"):
                text = Path(val[1:]).expanduser().read_text(encoding="utf-8", errors="replace")
            elif "=" not in val and "\t" not in val and Path(val).expanduser().exists():
                text = Path(val).expanduser().read_text(encoding="utf-8", errors="replace")
            else:
                text = val
            cookie = normalize_cookie_text(text)
        except Exception as e:
            print(f"ERROR: 读取 Cookie 失败: {e}")
            return 2
        if not cookie:
            print("ERROR: 没有识别到 B站 Cookie（需要 SESSDATA / bili_jct / DedeUserID 等字段）")
            return 2
        save_bili_cookie(cookie, source="manual")
        print(f"已保存 B站 Cookie（{cookie_summary(cookie)}）")
        print(f"存储位置: {_cookie_store_path()}")
        nav = bili_nav(cookie)
        _print_nav(nav)
        return 0 if nav.get("is_login") else 1

    if action == "status":
        cookie = load_bili_cookie()
        if not cookie:
            print(f"未配置 B站 Cookie（配置文件: {_cookie_store_path()}）")
            print("当前为匿名模式：清晰度受片源/接口限制，字幕接口拿不到字幕。")
            if os.name == "nt":
                print("获取方式：`cookie from-browser --browser edge`（优先读取 Edge 的 B站 Cookie），"
                      "或 `cookie set \"SESSDATA=...; bili_jct=...; DedeUserID=...\"`")
            else:
                print("获取方式：`cookie from-browser`（macOS/Linux 自动读取仅 Firefox），"
                      "或 `cookie qr-start` 扫码登录，或 `cookie set \"SESSDATA=...; bili_jct=...; DedeUserID=...\"`")
            return 1
        print(f"已配置 B站 Cookie（{cookie_summary(cookie)}）")
        print(f"存储位置: {_cookie_store_path()}")
        _print_nav(bili_nav(cookie))
        return 0

    if action == "clear":
        clear_bili_cookie()
        print("已清除本地保存的 B站 Cookie")
        return 0

    if action == "from-browser":
        res = cookie_from_browsers(args.browser, args.profile)
        for t in res["tried"]:
            info = f"{t['browser']}: " + (f"找到 {t.get('found', 0)} 项" if t.get("found") else "未找到")
            if t.get("note"):
                info += f"（{t['note']}）"
            print("  - " + info)
        pairs = res["pairs"]
        if not any(k == "SESSDATA" for k, _ in pairs):
            print("没有从本机浏览器读取到 B站登录 Cookie（SESSDATA）。")
            if os.name != "nt":
                print("当前系统自动读取仅支持 Firefox（Chromium 系 Edge/Chrome/夸克/Brave 自动读取仅 Windows）。")
                print("请确认已在 Firefox 登录 bilibili.com 后重试，或改用 cookie qr-start 扫码登录，"
                      "或浏览器扩展导出 Cookie 文件后执行 cookie set @文件。")
            else:
                print("可能原因：浏览器正在运行锁住 Cookie 库，或使用 Edge/Chrome 127+ 的 v20 App-bound 加密（无法用 DPAPI 解密）。")
                print("请勿反复关闭/重启浏览器或使用非默认配置文件路径；请改用浏览器扩展导出 Cookie 文件后执行 "
                      "cookie set @文件，或确认已在 bilibili.com 登录后重试。")
            return 1
        cookie = "; ".join(f"{k}={v}" for k, v in pairs)
        src = f"from-browser:{res.get('source') or args.browser}"
        save_bili_cookie(cookie, source=src)
        print(f"已从本机浏览器保存 B站 Cookie（{cookie_summary(cookie)}，来源 {res.get('source') or args.browser}；Cookie 值不回显）")
        print(f"存储位置: {_cookie_store_path()}")
        nav = bili_nav(cookie)
        _print_nav(nav)
        return 0 if nav.get("is_login") else 1

    if action == "qr-start":
        try:
            qr = _bili_qr_generate()
        except Exception as e:
            print(f"ERROR: 生成 B站登录二维码失败: {e}")
            return 1
        qr_id = uuid.uuid4().hex[:8]
        style = str(getattr(args, "text_style", None) or "none")
        qr_text = ""
        out_txt: Path | None = None
        out_arg = getattr(args, "out", None)
        clean_dirs: list[Path] = []
        if out_arg:
            op = Path(str(out_arg)).expanduser()
            clean_dirs.append(op.parent if op.suffix.lower() == ".png" else op)
        old_removed = _qr_cleanup_files(clean_dirs)
        try:
            out_png = _resolve_qr_png_path(out_arg, qr_id)
            _render_qr_png(qr["url"], out_png)
            if style != "none":
                qr_text = _render_qr_text(qr["url"], style)
                out_txt = out_png.with_suffix(".txt")
                out_txt.write_text(qr_text, encoding="utf-8")
                try:
                    os.chmod(out_txt, 0o600)
                except OSError:
                    pass
        except Exception as e:
            print(f"ERROR: 生成二维码成品失败: {e}")
            return 1
        now = time.time()
        state = {
            "status": "pending",
            "qr_id": qr_id,
            "qrcode_key": qr["qrcode_key"],
            "qr_png": str(out_png.resolve()),
            "qr_txt": str(out_txt.resolve()) if out_txt else "",
            "qr_text": qr_text,
            "qr_text_style": style,
            "qr_card_style": str(getattr(args, "qr_card_style", None) or "plain"),
            "created_at": now,
            "updated_at": now,
            "last_poll_at": 0,
            "expires_at": now + 180,
            "daemon_pid": 0,
            "message": "等待用户使用 B站 App 扫码",
            "cookie_count": 0,
            "login_ok": False,
            "login_brief": "",
        }
        _write_qr_state(state)
        try:
            state["daemon_pid"] = _spawn_qr_daemon(_qr_state_path())
            _write_qr_state(state)
        except Exception as e:
            state.update({"status": "error", "message": f"启动后台扫码守护进程失败: {e}", "qrcode_key": "",
                          "qr_text": "", "qr_txt": ""})
            _write_qr_state(state)
            print(f"ERROR: 启动后台扫码守护进程失败: {e}")
            return 1
        pub = _qr_public_state(state)
        if getattr(args, "json", False):
            print(json.dumps(pub, ensure_ascii=False, indent=2))
        else:
            print("B站登录二维码已由插件生成成品（后台守护进程已启动，会持续轮询并自动保存 Cookie，即使本轮对话结束也不中断）")
            print(f"有效期约 {pub['expires_in']} 秒")
            print("")
            print("[图片二维码成品]")
            print(f"图片路径: {pub['qr_png']}")
            if pub["qr_card"] and pub["qr_card"] != pub["qr_png"]:
                print(f"二维码展示文本（可选）: {pub['qr_card']}")
            if pub["qr_text"]:
                print("")
                print("[文本符号二维码成品]")
                print(f"文本文件: {pub['qr_text_path']}")
                print("直接原样复制下面代码块到聊天栏（内容本身就是二维码，无需再编码/生成）:")
                print(pub["qr_text_block"])
            print("")
            print("展示上面的二维码 PNG 后不要结束本轮：继续调用 `cookie qr-wait --timeout 175`（工具超时设为 ≥190 秒）等待扫码确认，成功后继续原视频任务；过期则重新 qr-start")
        return 0

    if action == "qr-wait":
        try:
            timeout = float(getattr(args, "timeout", 175) or 175)
        except Exception:
            timeout = 175.0
        deadline = time.time() + max(1.0, timeout)
        while True:
            st = _read_qr_state()
            if not st:
                print("没有进行中的扫码登录；请先运行 `cookie qr-start`")
                return 1
            status = str(st.get("status") or "")
            pub = _qr_public_state(st)
            if status == "confirmed":
                if getattr(args, "json", False):
                    print(json.dumps(pub, ensure_ascii=False, indent=2))
                else:
                    print(f"扫码登录成功：Cookie 已保存（{pub['cookie_count']} 项，含登录字段；Cookie 值不回显）")
                    print("登录校验: " + (pub["login_brief"] or "有效"))
                    print(f"存储位置: {_cookie_store_path()}")
                return 0
            if status in ("expired", "cancelled", "error"):
                if getattr(args, "json", False):
                    print(json.dumps(pub, ensure_ascii=False, indent=2))
                else:
                    print(f"扫码登录未完成（{status}）：{pub['message'] or '请重新运行 cookie qr-start'}")
                return 1
            if time.time() >= deadline:
                if getattr(args, "json", False):
                    print(json.dumps(pub, ensure_ascii=False, indent=2))
                else:
                    print(f"等待扫码超时（当前状态: {status or 'pending'}；{pub['message'] or '等待扫码'}）。")
                    print("二维码可能已过期：请重新执行 `cookie qr-start` 并在同一轮再次贴图等待。")
                    print("后台守护进程若之后扫码成功仍会保存 Cookie，可运行 `cookie qr-status` 查询。")
                return 1
            time.sleep(0.4)

    if action == "qr-status":
        st = _read_qr_state()
        if not st:
            print("没有扫码登录记录")
            return 1
        pub = _qr_public_state(st)
        if getattr(args, "json", False):
            out = dict(pub)
            pid = int(st.get("daemon_pid") or 0)
            out["daemon_alive"] = _pid_alive(pid) if pub["status"] in ("pending", "scanned") else False
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            print(f"扫码登录状态: {pub['status']}（{pub['message'] or '-'}）")
            if pub["qr_png"]:
                print(f"二维码图片: {pub['qr_png']}（存在: {'是' if pub['qr_ready'] else '否'}）")
            if pub["status"] in ("pending", "scanned"):
                print(f"剩余有效期约 {pub['expires_in']} 秒")
                pid = int(st.get("daemon_pid") or 0)
                if pid:
                    print("后台扫码守护进程: " + ("运行中" if _pid_alive(pid) else "未运行（可重新 qr-start）"))
                if pub["qr_card"] and pub["qr_card"] != pub["qr_png"]:
                    print(f"二维码展示文本（可选）: {pub['qr_card']}")
                if pub["qr_text"]:
                    if pub["qr_text_path"]:
                        print(f"文本二维码文件: {pub['qr_text_path']}")
                    print("文本符号二维码（直接复制下面代码块，无需再生成）:")
                    print(pub["qr_text_block"])
            if pub["status"] == "confirmed":
                print(f"已保存 Cookie: {pub['cookie_count']} 项，含登录字段（Cookie 值不回显）")
                print("登录校验: " + (pub["login_brief"] or "有效"))
            else:
                cookie = load_bili_cookie()
                if cookie:
                    print(f"当前插件已有 Cookie（{cookie_summary(cookie)}）")
                else:
                    print("当前插件尚未配置 Cookie")
        return 0

    if action == "qr-cancel":
        extra_dirs: list[Path] = []
        removed_any = False
        with _qr_lock():
            st = _read_qr_state()
            if not st:
                print("没有进行中的扫码登录")
                _qr_cleanup_files()
                return 0
            png = str(st.get("qr_png") or "")
            txt = str(st.get("qr_txt") or "")
            for p in (png, txt):
                if p:
                    try:
                        extra_dirs.append(Path(p).expanduser().parent)
                    except Exception:
                        pass
            if st.get("status") in ("pending", "scanned"):
                # 同步落盘 cancelled 并清空文本/密钥，再清理文件；守护进程写回前会在锁内重读状态并放弃写入
                st.update({"status": "cancelled", "message": "已取消扫码登录", "qrcode_key": "",
                           "qr_text": "", "qr_txt": "", "qr_png": "", "updated_at": time.time()})
                _atomic_write_private_json(_qr_state_path(), st)
                _unlink_quiet(png)
                _unlink_quiet(txt)
                removed_any = True
                print("已取消扫码登录（状态已同步写为 cancelled；后台守护进程会自行退出）")
            else:
                print(f"当前扫码状态: {st.get('status')}，无需取消")
        old = _qr_cleanup_files(extra_dirs)
        if old and not removed_any:
            print(f"已清理旧二维码成品 {len(old)} 个")
        return 0

    return 2


def cmd_qr_daemon(args) -> int:
    try:
        _qr_run_daemon(Path(args.state))
    except Exception:
        return 0
    return 0


# --------------------------------------------------------------------------- #
# 自检
# --------------------------------------------------------------------------- #

def selftest() -> int:
    # fmt_ts
    assert fmt_ts(0) == "00:00.0" and fmt_ts(83.4) == "01:23.4" and fmt_ts(3723.4) == "1:02:03.4", (fmt_ts(83.4), fmt_ts(3723.4))
    # 秒小数四舍五入进位，不再输出 09:60.0 等非法时间码
    assert fmt_ts(599.98) == "10:00.0" and fmt_ts(59.96) == "01:00.0" and fmt_ts(3599.97) == "1:00:00.0", (
        fmt_ts(599.98), fmt_ts(59.96), fmt_ts(3599.97))
    assert _time_slug(599.98) == "10m00.0s", _time_slug(599.98)
    # AES-256 已知向量（FIPS-197）
    assert _AES_SBOX[0x00] == 0x63 and _AES_SBOX[0x01] == 0x7C and _AES_SBOX[0x53] == 0xED
    k = bytes.fromhex("000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f")
    ct = _aes256_encrypt_block(_aes256_round_keys(k), bytes.fromhex("00112233445566778899aabbccddeeff"))
    assert ct.hex() == "8ea2b7ca516745bfeafc49904b496089", ct.hex()
    # AES-256-GCM 已知向量（NIST：空明文 / 16 字节零明文）
    assert _aes256_gcm_decrypt(b"\x00" * 32, b"\x00" * 12,
                               bytes.fromhex("530f8afbc74536b9a963b4f1c4cb738b")) == b""
    pt = _aes256_gcm_decrypt(b"\x00" * 32, b"\x00" * 12,
                             bytes.fromhex("cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919"))
    assert pt == b"\x00" * 16
    # B站链接解析
    t = parse_bili_input("https://www.bilibili.com/video/BV1TEST00007/?spm_id_from=333.788&p=16")
    assert t["bvid"] == "BV1TEST00007" and t["page"] == 16, t
    assert parse_bili_input("BV1TEST00007")["bvid"] == "BV1TEST00007"
    assert parse_bili_input("https://www.bilibili.com/video/av170001")["aid"] == 170001
    assert parse_bili_input("av12345")["aid"] == 12345
    # 链接空降点 ?t= / ?start= 解析与规范链接
    t211 = parse_bili_input("https://www.bilibili.com/video/BV1TEST00008/?share_source=copy_web&vd_source=x&t=90")
    assert t211["bvid"] == "BV1TEST00008" and t211["start_sec"] == 90.0, t211
    assert parse_bili_input("https://www.bilibili.com/video/BV1TEST00008?p=2&t=1h2m3s")["start_sec"] == 3723.0
    assert parse_bili_input("https://www.bilibili.com/video/BV1TEST00008?start=90s")["start_sec"] == 90.0
    assert parse_bili_input("https://www.bilibili.com/video/BV1TEST00008?t=0")["start_sec"] is None
    assert _canonical_bili_video_url("BV1TEST00008", 1, 1, None) == "https://www.bilibili.com/video/BV1TEST00008"
    assert _canonical_bili_video_url("BV1TEST00008", 2, 3, 90) == "https://www.bilibili.com/video/BV1TEST00008?p=2&t=90"
    assert _bili_https_url("http://i1.hdslb.com/a.jpg") == "https://i1.hdslb.com/a.jpg"
    assert is_bili_input("https://www.bilibili.com/video/BV1TEST00007") and not is_bili_input("https://youtu.be/x")
    # Cookie 规范化：原始头 / JSON / Netscape
    raw = normalize_cookie_text("Cookie: SESSDATA=abc123; bili_jct=def456; other=1")
    assert raw == "SESSDATA=abc123; bili_jct=def456", raw
    js = normalize_cookie_text(json.dumps([
        {"name": "SESSDATA", "value": "zz", "domain": ".bilibili.com"},
        {"name": "foo", "value": "bar", "domain": ".example.com"}]))
    assert js == "SESSDATA=zz", js
    ns = normalize_cookie_text("# Netscape HTTP Cookie File\n.bilibili.com\tTRUE\t/\tFALSE\t0\tSESSDATA\tnetsess\n")
    assert ns == "SESSDATA=netsess", ns
    # Cookie 脱敏：摘要/旧 mask 均不得包含任何 Cookie 值片段
    for fn in (cookie_summary, mask_cookie):
        s = fn("SESSDATA=secret_value_123456; bili_jct=csrf_token_abcdef; DedeUserID=987654321")
        assert "secret_value" not in s and "csrf_token" not in s and "987654321" not in s and "SESSDATA=" not in s, s
    assert "3 项" in cookie_summary("SESSDATA=a; bili_jct=b; DedeUserID=c")
    # 登录状态输出不泄露账号名
    import io as _io, contextlib as _ctx
    _buf = _io.StringIO()
    with _ctx.redirect_stdout(_buf):
        _print_nav({"is_login": True, "uname": "secret_user_name", "level": 5, "vip": "大会员"})
    assert "secret_user_name" not in _buf.getvalue() and "有效" in _buf.getvalue(), _buf.getvalue()
    # 弹幕解析（raw deflate）
    xml = ('<i><d p="1.5,1,25,0,0,0,x,0,0">前排 &amp; 打卡</d>'
           '<d p="30.0,1,25,0,0,0,x,0,0">第二</d></i>').encode("utf-8")
    _co = zlib.compressobj(9, zlib.DEFLATED, -15)
    dm_items = parse_danmaku_xml(_co.compress(xml) + _co.flush())
    assert len(dm_items) == 2 and dm_items[0]["t"] == 1.5 and dm_items[0]["text"] == "前排 & 打卡", dm_items
    # parse_subtitle
    srt = ("1\n00:00:01,000 --> 00:00:04,500\n你好，世界\n\n2\n00:00:05,000 --> 00:00:06,000\n"
           "<i>第二句</i>\n换行\n")
    segs = parse_subtitle(srt)
    assert len(segs) == 2 and segs[0]["start"] == 1.0 and segs[0]["end"] == 4.5 and segs[0]["text"] == "你好，世界"
    assert segs[1]["text"] == "第二句 换行", segs
    # select_frames: 构造 12fps 的分数序列：一段静止 + 一个尖峰切点 + 持续高分（积分）
    fps = 12
    scores = [0.0] * 60 + [40.0] + [0.0] * 60 + [8.0] * 400
    cand = select_frames(scores, fps, "normal", max_frames=80)
    kinds = [c["kind"] for c in cand]
    assert kinds[0] == "start" and "cut" in kinds and "integral" in kinds, kinds
    cut_t = next(c["t"] for c in cand if c["kind"] == "cut")
    assert 4.5 <= cut_t <= 5.5, cut_t
    # 超过 max_frames 时全片均匀抽样（不截断到开头）
    many = [0.0] * 600
    for i in range(10, 600, 36):
        many[i] = 40.0
    sub = select_frames(many, 12, "calm", max_frames=5)
    assert len(sub) == 5 and sub[-1]["t"] >= 40.0, sub
    # write_png 可写出并回读签名
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "t.png"
        write_png(p, 2, 2, bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 255]))
        raw = p.read_bytes()
        assert raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR"
    # 刷屏分类 / 弹幕折叠 / 版式自适应 / ASR 解析 / 时间解析 / 预设自适应 / 清单行
    assert danmaku_spam_kind("5") == "numeric" and danmaku_spam_kind("１２") == "numeric"
    assert danmaku_spam_kind("好") == "single" and danmaku_spam_kind("招笑预测") is None
    bs = _danmaku_bucket_stats([{"t": 1.0, "text": "5"}] * 7 + [{"t": 2.0, "text": "4"}] * 2
                               + [{"t": 3.0, "text": "好"}] + [{"t": 4.0, "text": "示例弹幕文案"}] * 2)
    assert bs["spam"]["numeric"] == 9 and bs["spam"]["single"] == 1 and bs["text_count"] == 2, bs
    assert bs["spam"]["summary"].startswith("纯数字刷屏 9 条：5×7、4×2") and all(d["text"] != "5" for d in bs["top"]), bs
    assert layout_for_count("high", "normal", 4)[:2] == (2, 2)
    lc, lr, lw, lh = layout_for_count("high", "normal", 4)
    assert (lw, lh) == (630, 360), (lw, lh)
    assert layout_for_count("high", "normal", 1)[:2] == (1, 1) and layout_for_count("high", "normal", 2)[:2] == (2, 1)
    # 3 帧用 3×1 单行，不再 2×2 右下留黑格
    assert layout_for_count("low", "dense", 3) == (3, 1, 266, 150), layout_for_count("low", "dense", 3)
    assert layout_for_count("high", "normal", 3) == (3, 1, 420, 236), layout_for_count("high", "normal", 3)
    assert layout_for_count("high", "normal", 3, portrait=True) == (3, 1, 240, 427), layout_for_count("high", "normal", 3, portrait=True)
    assert auto_preset_for(144)[0] == "dense" and auto_preset_for(600)[0] == "normal" and auto_preset_for(1700)[0] == "calm"
    assert auto_quality_for({"heavy": True})[0] == "eco" and auto_quality_for({"heavy": False})[0] == "eco"
    assert auto_quality_for({"heavy": True}, lean=False)[0] == "high" and auto_quality_for({"heavy": False}, lean=False)[0] == "low"
    assert parse_time_spec("01:23.5") == 83.5 and parse_time_spec("1:02:03.4") == 3723.4 and parse_time_spec("66.9") == 66.9
    assert len(parse_asr_segments([{"start": 0, "end": 1, "text": "测试"}])) == 1
    assert len(parse_asr_segments({"segments": [{"from": 0, "to": 1, "text": "测试"}]})) == 1
    ml = bili_meta_line({"title": "显卡日报", "uploader": "UP", "pages": 1, "page": 1, "part": "显卡日报",
                         "pubdate": 1766361600, "view": 137841, "like": 7732})
    assert ml.count("显卡日报") == 1 and "播放 137,841" in ml and "点赞 7,732" in ml and "发布 " in ml, ml
    # 同页去重 + 字幕带：直接测试 select_frames 的新参数路径
    fps2 = 2
    n2 = 40
    sc = [0.0] * n2
    for i in (2, 10, 20, 30):
        sc[i] = 40.0
    pages = [bytes([i * 2] * 8) for i in range(n2)]
    pages[30] = pages[20]  # 20 与 30 同一页 -> 30 应合并进 20
    bands = [bytes([i % 256]) * 8 for i in range(n2)]
    bands[22] = bytes([200]) * 8   # 20 之后字幕带变化（主画面静止）
    bands[24] = bytes([250]) * 8   # 再次换句
    cands2 = select_frames(sc, fps2, "dense", max_frames=10, sub_scores=[0.0] * n2,
                           main_scores=[0.0] * n2, page_sigs=pages, band_sigs=bands)
    c20 = next((c for c in cands2 if abs(c["t"] - 10.0) < 1e-6), None)
    assert c20 is not None and len(c20.get("subtitle_updates") or []) >= 1, cands2
    assert all(abs(c["t"] - 15.0) > 1e-6 for c in cands2), cands2
    assert any(abs(m["t"] - 15.0) < 1e-6 for m in c20.get("merged") or []), c20
    # 字幕带独立时间线（主画面较静止时的字幕带变化事件全部列出）+ bilibili-ai 来源纠正
    fps3 = 12
    sub3 = [0.0] * 120
    for j in (12, 40, 70, 100):
        sub3[j] = 30.0
    tl3 = detect_subtitle_events(sub3, [0.0] * 120, fps3)
    assert len(tl3) == 4 and abs(tl3[0]["t"] - 1.0) < 1e-6, tl3
    with tempfile.TemporaryDirectory() as td3:
        o3 = Path(td3)
        (o3 / "downloads").mkdir()
        vid3 = o3 / "downloads" / "BV1TEST_p1.mp4"
        vid3.write_bytes(b"x")
        srt3 = o3 / "downloads" / "BV1TEST_p1.srt"
        srt3.write_text("1\n00:00:00,000 --> 00:00:01,000\n测试\n", encoding="utf-8")
        (o3 / "bili_meta.json").write_text(json.dumps({"bvid": "BV1TEST", "page": 1,
            "subtitle": {"available": True, "lan": "ai-zh", "state": "ok", "file": str(srt3)}},
            ensure_ascii=False), encoding="utf-8")
        assert resolve_transcript_source("sidecar:BV1TEST_p1.srt", vid3, o3) == "bilibili-ai"
        assert resolve_transcript_source("sidecar:other.srt", vid3, o3) == "sidecar:other.srt"
        m3 = {"video": {"name": "v.mp4", "duration": 10, "width": 100, "height": 100, "fps": 30},
              "config": {"preset": "dense", "quality": "high", "scan_fps": 12},
              "frames": [{"idx": 1, "t": 1.0, "kind": "cut", "score": 1, "sheet": 1, "row": 0, "col": 0,
                          "merged": [{"t": 4.2, "kind": "floor"}], "subtitle_updates": [2.0]}],
              "sheets": [{"id": 1, "file": "sheets/sheet_001.png", "frame_ids": [1], "cols": 1, "rows": 1,
                          "tokens_est": 100}],
              "subtitle_timeline": [{"t": 2.0, "score": 9, "frame": 1, "attached": True},
                                    {"t": 4.2, "score": 7, "frame": 1, "attached": False}],
              "transcript": [{"start": 0, "end": 1, "text": "测试"}], "transcript_source": "bilibili-ai"}
        txt3 = render_manifest_txt(m3)
        assert "同#1" in txt3 and "字幕带变化时间线" in txt3 and "bilibili-ai" in txt3, txt3
    # 纯 Python QR 编码 + 扫码登录状态脱敏
    qm = encode_qr_matrix(b"hello")
    assert len(qm) == 21 and all(len(r) == 21 for r in qm)
    assert qm[0][0] and qm[0][6] and qm[6][6] and not qm[1][1] and qm[2][2]  # 左上定位符 7x7 图案特征
    sc_cookie = _cookie_from_set_cookies(["SESSDATA=abc; Path=/; Domain=.bilibili.com",
                                          "bili_jct=xyz; Path=/", "unrelated=1; Path=/"])
    assert "SESSDATA=abc" in sc_cookie and "bili_jct=xyz" in sc_cookie and "unrelated" not in sc_cookie
    nav_s = _nav_brief({"is_login": True, "uname": "secret_user_name", "level": 5, "vip": "大会员"})
    assert "Lv5" in nav_s and "secret_user_name" not in nav_s
    pub_s = _qr_public_state({"status": "pending", "qr_id": "abc", "qrcode_key": "very_secret_key",
                              "qr_png": "", "expires_at": time.time() + 60})
    assert "qrcode_key" not in json.dumps(pub_s) and "very_secret_key" not in json.dumps(pub_s), pub_s
    # 插件直接返回图片卡片成品 + 文本符号二维码成品
    qt = _qr_text_from_matrix(qm)
    qlines = qt.splitlines()
    assert len(qlines) == 15 and all(len(l) == 29 for l in qlines), (len(qlines), [len(l) for l in qlines[:3]])
    assert set("".join(qlines)) <= set(" █▀▄")
    pad = _qr_padded_matrix(qm)
    pad.append([False] * len(pad[0]))
    for i, line in enumerate(qlines):
        for x, ch in enumerate(line):
            assert (ch in "█▀") == pad[2 * i][x] and (ch in "█▄") == pad[2 * i + 1][x]
    qa = _qr_text_from_matrix(qm, "ascii")
    assert len(qa.splitlines()) == 29 and all(len(l) == 58 for l in qa.splitlines())
    _qp = str(Path(__file__).resolve())
    assert _qr_card_markup(_qp) == _qp
    assert _qr_card_markup(_qp, "plain") == _qp
    md_s = _qr_card_markup(_qp, "markdown")
    assert md_s.startswith("![B站登录二维码](file:///") and md_s.endswith("vlm_watch.py)")
    card_s = _qr_card_markup(_qp, "richmedia")
    assert card_s.startswith("<RichMediaCard>") and json.loads(card_s[len("<RichMediaCard>"):-len("</RichMediaCard>")])["refs"] == [_qp]
    _pub_r = _qr_public_state({"status": "pending", "qr_id": "x", "qr_png": _qp,
                               "qr_card_style": "richmedia", "expires_at": time.time() + 60})
    assert _pub_r["qr_card_style"] == "richmedia" and _pub_r["qr_card"] == card_s
    _pub_p = _qr_public_state({"status": "pending", "qr_id": "x", "qr_png": _qp,
                               "expires_at": time.time() + 60})
    assert _pub_p["qr_card_style"] == "plain" and _pub_p["qr_card"] == _qp
    assert _qr_text_block(qt).startswith("```text\n") and _qr_text_block(qt).endswith("\n```")
    pub_t = _qr_public_state({"status": "pending", "qr_id": "x", "qr_text": qt, "qr_png": "",
                              "expires_at": time.time() + 60})
    assert pub_t["qr_text"] == qt and "```text" in pub_t["qr_text_block"]
    # B站字幕清洗 / scene 短视频不退化单帧 / 竖屏拼图版式
    mus_raw = [{"start": 0.0, "end": 1.22, "text": "♪ 音乐 ♪"}, {"start": 1.5, "end": 56.98, "text": "♪ 音乐 ♪"}]
    mus_clean, mus_stats = clean_subtitle_segs(mus_raw, duration=13.28)
    assert mus_clean == [] and mus_stats["music_only"] and mus_stats["music_removed"] == 2, mus_stats
    seg_in = [{"start": 0, "end": 2, "text": "你好"}, {"start": 2, "end": 3, "text": "你好"},
              {"start": 3, "end": 56.98, "text": "超出时长"}, {"start": 60, "end": 70, "text": "更远"}]
    seg_out, seg_stats = clean_subtitle_segs(seg_in, duration=12.0)
    assert len(seg_out) == 2 and seg_out[0]["end"] == 3.0 and seg_out[1]["end"] == 12.0, seg_out
    assert seg_stats["merged"] == 1 and seg_stats["out_of_range"] == 1, seg_stats
    assert is_music_marker("♪ 音乐 ♪") and is_music_marker("[音乐]") and is_music_marker("BGM")
    assert not is_music_marker("这是台词")
    sc_short = select_frames([0.0] * 160, 12, "scene")
    assert len(sc_short) >= 3 and sc_short[0]["t"] == 0.0 and sc_short[-1]["t"] > 5.0, sc_short
    assert effective_floor_sec("scene", 13.3) < 20.0 and effective_floor_sec("scene", 60.0) == 20.0
    assert layout_for_count("high", "normal", 4, portrait=True) == (2, 2, 360, 630)
    assert layout_for_count("high", "scene", 1, portrait=True) == (1, 1, 720, 1260)
    # 分页均分（55 帧 / 每张 6 -> 10 张 [6,6,6,6,6,5,5,5,5,5]，不再出现 6×9+1 的尾巴）
    bg55 = balanced_groups(list(range(55)), 6)
    assert [len(g) for g in bg55] == [6, 6, 6, 6, 6, 5, 5, 5, 5, 5], [len(g) for g in bg55]
    assert sum(len(g) for g in bg55) == 55 and [x for g in bg55 for x in g] == list(range(55))
    assert [len(g) for g in balanced_groups(list(range(7)), 6)] == [4, 3]
    assert [len(g) for g in balanced_groups(list(range(10)), 6)] == [5, 5]
    assert [len(g) for g in balanced_groups(list(range(4)), 6)] == [4]
    assert [len(g) for g in balanced_groups(list(range(5)), 1)] == [1, 1, 1, 1, 1]
    assert balanced_groups([], 6) == []
    # 无字幕清单不再把画面底部变化带写成“字幕”，只保留统计不逐条列出
    m3_nosub = {"video": {"name": "v.mp4", "duration": 10, "width": 100, "height": 100, "fps": 30},
                "config": {"preset": "dense", "quality": "high", "scan_fps": 12,
                           "merged_total": 0, "subtitle_events_total": 73, "subtitle_updates_total": 47,
                           "subtitle_timeline_total": 73, "subtitle_timeline_attached": 31},
                "frames": [{"idx": 36, "t": 1.0, "kind": "floor", "score": 0, "sheet": 1, "row": 0, "col": 0,
                            "merged": [], "subtitle_updates": [2.0, 3.0]}],
                "sheets": [{"id": 1, "file": "sheets/sheet_001.png", "frame_ids": [36], "cols": 1, "rows": 1,
                            "tokens_est": 100}],
                "subtitle_timeline": [{"t": 2.0, "score": 9, "frame": 36, "attached": True},
                                      {"t": 3.0, "score": 7, "frame": 36, "attached": False}],
                "transcript": [], "transcript_source": None}
    txt_ns = render_manifest_txt(m3_nosub)
    assert "画面底部变化带" in txt_ns and "底部画面变化" in txt_ns
    assert "字幕带变化时间线" not in txt_ns and "字幕已更新" not in txt_ns and "字幕更新" not in txt_ns, txt_ns
    assert "去重/画面底部变化带" in txt_ns and "已省略逐条时间线" in txt_ns, txt_ns
    assert "底部画面变化 2 次" in txt_ns and "字幕/台词 无" in txt_ns, txt_ns
    assert "↳ 00:02.0" not in txt_ns, txt_ns
    # 未挂帧字幕带事件过多时清单压缩为摘要分布（manifest.json 仍保留完整列表）
    tl_tc = [{"t": i * 15.0, "score": 5.5, "frame": 1, "attached": (i % 20 == 0)} for i in range(80)]
    m_tc = {"video": {"name": "v.mp4", "duration": 1200, "width": 100, "height": 100, "fps": 30},
            "config": {"preset": "dense", "quality": "low", "scan_fps": 12, "has_transcript": True,
                       "merged_total": 0, "subtitle_events_total": 80, "subtitle_updates_total": 4,
                       "subtitle_timeline_total": 80, "subtitle_timeline_attached": 4,
                       "subtitle_timeline_unattached": 76, "subtitle_timeline_compact": True,
                       "invalid_frames_filtered": 3, "invalid_black_filtered": 1, "invalid_white_filtered": 2,
                       "jump_sec": 90, "jump_note": "链接空降点已插入为自动抽帧候选"},
            "frames": [], "sheets": [], "subtitle_timeline": tl_tc,
            "transcript": [{"start": 0, "end": 1, "text": "台词"}], "transcript_source": "bilibili-ai",
            "bilibili": {"meta": {"title": "T", "url": "https://www.bilibili.com/video/BV1xx",
                                  "stat_danmaku": 120},
                         "danmaku": {"total": 80, "stat": 120, "note": "B站页面统计弹幕 120 条，comment 接口实际返回 80 条：接口仅返回部分弹幕池", "windows": [], "spam": {}}}}
    txt_tc = render_manifest_txt(m_tc)
    assert "字幕带变化时间线（压缩摘要" in txt_tc and "未挂帧分布" in txt_tc and "已挂帧时刻" in txt_tc, txt_tc
    assert "00:15.0" not in txt_tc and len(txt_tc) < 2500, len(txt_tc)
    assert "无效帧过滤: 已跳过 3 个" in txt_tc and "空降点: 链接指定 t=90s（01:30.0）" in txt_tc, txt_tc
    assert "页面统计 120 条" in txt_tc and "口径说明" in txt_tc, txt_tc
    # 高速画面防过采样（相邻保留帧最小间隔 0.8s + 短时纯白/纯色闪光帧过滤）
    white_px = bytes([255, 255, 255]) * (SCAN_W * SCAN_H)
    red_px = bytes([255, 0, 0]) * (SCAN_W * SCAN_H)
    gray_px = bytes([128, 128, 128]) * (SCAN_W * SCAN_H)
    black_px = bytes([0, 0, 0]) * (SCAN_W * SCAN_H)
    assert _solid_flash_frame(white_px) and _solid_flash_frame(red_px)
    assert not _solid_flash_frame(gray_px) and not _solid_flash_frame(black_px)
    # 无效帧（黑场/过曝白闪）判定与 start 取首个有效帧
    assert _blank_kind_from_metrics(_frame_flash_metrics(black_px)) == 1
    assert _blank_kind_from_metrics(_frame_flash_metrics(white_px)) == 2
    assert _blank_kind_from_metrics(_frame_flash_metrics(gray_px)) == 0
    st_blank: dict = {}
    cb_blank = select_frames([0.0] * 24, 12, "dense", max_frames=999, stats=st_blank,
                             blank_kinds=[1, 2] + [0] * 22)
    assert cb_blank and cb_blank[0]["t"] == round(2 / 12, 3) and cb_blank[0]["kind"] == "start", cb_blank
    assert st_blank.get("blank_frames_skipped") == 2 and st_blank.get("blank_black_skipped") == 1, st_blank
    assert st_blank.get("blank_white_skipped") == 1, st_blank
    assert select_frames([0.0] * 24, 12, "dense", max_frames=999)[0]["t"] == 0.0
    # 弹幕页面统计与接口实际返回条数口径说明
    dm_st = _apply_danmaku_stat({"version": 2, "total": 162, "window_sec": 60, "windows": [], "top": [], "spam": {}},
                                {"stat_danmaku": 241})
    assert dm_st["danmaku_stat"] == 241 and "241" in dm_st["note"] and "162" in dm_st["note"], dm_st
    txt_dm_st = render_danmaku_txt(dm_st, {"title": "T"})
    assert "页面统计 241" in txt_dm_st and "口径说明" in txt_dm_st, txt_dm_st
    # 宽银幕黑边 + 淡色水印的纯白爆闪帧（真实 480p 视频常见）也应识别
    letter_w = bytearray()
    for yy5 in range(SCAN_H):
        for xx5 in range(SCAN_W):
            if yy5 < 4 or yy5 >= SCAN_H - 4:
                px5 = (0, 0, 0)
            elif yy5 < 6 and 4 <= xx5 < 12:
                px5 = (205, 205, 205)
            else:
                px5 = (255, 255, 255)
            letter_w += bytes(px5)
    assert _solid_flash_frame(bytes(letter_w))
    textured = bytearray()
    for yy4 in range(SCAN_H):
        for xx4 in range(SCAN_W):
            v4 = 255 if ((xx4 // 4) + (yy4 // 4)) % 2 else 30
            textured += bytes([v4, v4, v4])
    assert not _solid_flash_frame(bytes(textured))
    ff4 = _flash_flags_from_solid([False, True, False, True, True, True, True, True, True, False], 12)
    assert ff4[1] and not any(ff4[3:9]), ff4
    sc_gap = [0.0] * 120
    for gi in (10, 12, 15):
        sc_gap[gi] = 100.0
    st_gap: dict = {}
    cg4 = select_frames(sc_gap, 12, "dense", max_frames=80, stats=st_gap)
    assert st_gap.get("min_keep_gap_sec") == 0.8 and st_gap.get("gap_suppressed", 0) > 0, st_gap
    t10_c = [c for c in cg4 if abs(c["t"] - 10 / 12) < 0.002]
    assert len(t10_c) == 1 and t10_c[0]["kind"] == "cut", cg4
    later_gap = [c for c in cg4 if c["t"] > t10_c[0]["t"] + 1e-6]
    assert later_gap and later_gap[0]["t"] >= 20 / 12 - 1e-6, cg4
    assert all((b4["t"] - a4["t"]) >= 0.8 - 1e-6 for a4, b4 in zip(cg4, cg4[1:])), cg4
    sc_fl = [0.0] * 180
    for fi4 in range(6, 180, 3):
        sc_fl[fi4] = 40.0
    fl4 = [False] * 180
    for fi4 in (30, 60, 90):
        fl4[fi4] = True
        sc_fl[fi4] = 200.0
    st_fl: dict = {}
    cfl4 = select_frames(sc_fl, 12, "dense", max_frames=999, flash_flags=fl4, stats=st_fl)
    assert st_fl.get("flash_frames_skipped") == 3, st_fl
    assert all(abs(c["t"] - tt4) > 1e-6 for c in cfl4 for tt4 in (2.5, 5.0, 7.5)), cfl4
    assert all((b4["t"] - a4["t"]) >= 0.8 - 1e-6 for a4, b4 in zip(cfl4, cfl4[1:])), cfl4
    st_scene4: dict = {}
    select_frames([0.0] * 60 + [40.0] + [0.0] * 60, 12, "scene", stats=st_scene4)
    assert st_scene4.get("min_keep_gap_sec") == 0.0, st_scene4
    m4 = {"video": {"name": "v.mp4", "duration": 10, "width": 100, "height": 100, "fps": 30},
          "config": {"preset": "dense", "quality": "low", "scan_fps": 12,
                     "min_keep_gap_sec": 0.8, "flash_frames_filtered": 2},
          "frames": [], "sheets": [], "transcript": []}
    txt4 = render_manifest_txt(m4)
    assert "最小保留间隔 0.8s" in txt4 and "闪光帧过滤: 已跳过 2 个" in txt4, txt4
    # 防过采样阈值暴露为命令行参数（--min-gap / --scene-cut-gap / --flash-max-sec），默认值不变
    sc_cfg = [0.0] * 240
    for gi6 in range(6, 240, 4):
        sc_cfg[gi6] = 50.0
    st_cfg: dict = {}
    cg6 = select_frames(sc_cfg, 12, "dense", max_frames=999, stats=st_cfg, min_gap_sec=1.2)
    assert st_cfg.get("min_keep_gap_sec") == 1.2 and st_cfg.get("min_keep_gap_frames") == 15, st_cfg
    assert st_cfg.get("min_keep_gap_effective_sec") == 1.25, st_cfg
    assert all((b6["t"] - a6["t"]) >= 1.2 - 1e-6 for a6, b6 in zip(cg6, cg6[1:])), cg6
    st_cfg0: dict = {}
    cg6_off = select_frames(sc_cfg, 12, "dense", max_frames=999, stats=st_cfg0, min_gap_sec=0)
    assert st_cfg0.get("min_keep_gap_sec") == 0.0 and st_cfg0.get("min_keep_gap_frames") == 0, st_cfg0
    assert len(cg6_off) > len(cg6), (len(cg6_off), len(cg6))
    sc_sc6 = [0.0] * 60
    for gi6 in range(3, 60, 3):
        sc_sc6[gi6] = 100.0
    st_sc6_def: dict = {}
    cdef6 = select_frames(sc_sc6, 12, "scene", max_frames=999, stats=st_sc6_def)
    assert st_sc6_def.get("scene_cut_gap_sec") == 0.4 and st_sc6_def.get("scene_cut_gap_frames") == 5, st_sc6_def
    # start 帧也作为初始基准，第一个切点同样受 scene 切点间隔约束（不会出现 0.0, 0.25 相邻）
    assert st_sc6_def.get("scene_cut_suppressed", 0) > 0, st_sc6_def
    assert cdef6[0]["t"] == 0.0 and cdef6[1]["t"] >= 5 / 12 - 1e-6, cdef6
    assert all((b6["t"] - a6["t"]) >= 5 / 12 - 1e-6 for a6, b6 in zip(cdef6, cdef6[1:])), cdef6
    st_sc6_02: dict = {}
    c026 = select_frames(sc_sc6, 12, "scene", max_frames=999, stats=st_sc6_02, scene_cut_gap_sec=0.2)
    assert st_sc6_02.get("scene_cut_gap_sec") == 0.2 and st_sc6_02.get("scene_cut_gap_frames") == 3, st_sc6_02
    assert len(c026) > len(cdef6), (len(c026), len(cdef6))
    assert all((b6["t"] - a6["t"]) >= 0.2 - 1e-6 for a6, b6 in zip(c026, c026[1:])), c026
    st_sc6_0: dict = {}
    c06 = select_frames(sc_sc6, 12, "scene", max_frames=999, stats=st_sc6_0, scene_cut_gap_sec=0)
    assert st_sc6_0.get("scene_cut_gap_frames") == 0 and st_sc6_0.get("scene_cut_suppressed") == 0, st_sc6_0
    assert len(c06) == len(c026), (st_sc6_0, len(c06), len(c026))
    # 显示配置值与向上取整后实际值；不适用预设的参数给出警告
    assert _fmt_sec_effective(0.8, 0.8) == "0.8s"
    assert _fmt_sec_effective(0.85, 0.917) == "0.85s（实际 0.917s）", _fmt_sec_effective(0.85, 0.917)
    assert _fmt_sec_effective(0.6, 0.667) == "0.6s（实际 0.667s）"
    assert _fmt_sec_effective(1.0, 1.0) == "1s"
    w_sc7 = _oversample_param_warnings("scene", 1.0, True, 0.4, False)
    assert len(w_sc7) == 1 and "--min-gap" in w_sc7[0] and "不生效" in w_sc7[0], w_sc7
    assert _oversample_param_warnings("scene", 0.8, False, 0.4, False) == []
    w_dn7 = _oversample_param_warnings("dense", 0.8, False, 1.0, True)
    assert len(w_dn7) == 1 and "--scene-cut-gap" in w_dn7[0] and "不生效" in w_dn7[0], w_dn7
    assert _oversample_param_warnings("dense", 0.8, True, 0.4, False) == []
    assert not any(_flash_flags_from_solid([False, True, True, False], 12, max_sec=0.1))
    ff6 = _flash_flags_from_solid([False, True, True, False], 12, max_sec=0.2)
    assert ff6[1] and ff6[2], ff6
    assert not any(_flash_flags_from_solid([False, True, False], 12, max_sec=0))
    for bad6 in ("-1", "nan", "inf"):
        try:
            _nonneg_float(bad6)
            raise AssertionError(f"应拒绝 {bad6}")
        except argparse.ArgumentTypeError:
            pass
    ap6 = build_parser()
    af6 = ap6.parse_args(["frames", "v.mp4", "--min-gap", "1.2", "--scene-cut-gap", "0.2", "--flash-max-sec", "0.6"])
    assert (af6.min_gap, af6.scene_cut_gap, af6.flash_max_sec) == (1.2, 0.2, 0.6)
    ab6 = ap6.parse_args(["bili", "BV1xx", "--min-gap", "0", "--scene-cut-gap", "0", "--flash-max-sec", "0"])
    assert (ab6.min_gap, ab6.scene_cut_gap, ab6.flash_max_sec) == (0.0, 0.0, 0.0)
    ad6 = ap6.parse_args(["frames", "v.mp4"])
    assert (ad6.min_gap, ad6.scene_cut_gap, ad6.flash_max_sec) == (None, None, None)
    m6 = {"video": {"name": "v.mp4", "duration": 10, "width": 100, "height": 100, "fps": 30},
          "config": {"preset": "scene", "quality": "low", "scan_fps": 12,
                     "scene_cut_gap_sec": 0.6, "scene_cut_gap_effective_sec": 0.667, "flash_max_sec": 0.4},
          "frames": [], "sheets": [], "transcript": []}
    txt6 = render_manifest_txt(m6)
    assert "切点最小间隔 0.6s（实际 0.667s）" in txt6, txt6
    m6w = {"video": {"name": "v.mp4", "duration": 10, "width": 100, "height": 100, "fps": 30},
           "config": {"preset": "dense", "quality": "low", "scan_fps": 12,
                      "min_keep_gap_sec": 0.85, "min_keep_gap_effective_sec": 0.917,
                      "param_warnings": ["--scene-cut-gap 1s 对当前预设 dense 不生效（--scene-cut-gap 仅用于 scene 预设；非 scene 请用 --min-gap）"]},
           "frames": [], "sheets": [], "transcript": []}
    txt6w = render_manifest_txt(m6w)
    assert "最小保留间隔 0.85s（实际 0.917s）" in txt6w, txt6w
    assert "参数提示: --scene-cut-gap 1s 对当前预设 dense 不生效" in txt6w, txt6w
    # B站只读查询层纯函数自检（只读白名单 / CSRF 剥离 / 日期 / 资料解析 / 评论结构）
    import bili_ro as _bro
    _bro.selftest()
    # 图片分享卡解析层自检（QR 编解码回环 / RS 纠错 / URL 分类 / 标题匹配）
    import bili_share as _bs
    _bs.selftest()
    # 文件管理安全与可靠性自检（隔离的临时 VLM_WATCH_HOME 与 cwd，不污染真实登记表）
    import io as _io2, contextlib as _ctx2, os as _os2, threading as _thr2, subprocess as _sub2
    _old_home, _old_cwd = _os2.environ.get("VLM_WATCH_HOME"), _os2.getcwd()
    with tempfile.TemporaryDirectory(prefix="vlm_watch_selftest_") as _td:
        _tp = Path(_td)
        _work = _tp / "work"
        _work.mkdir()

        def _cleanup_ns(**kw):
            d = dict(dry_run=True, outputs_only=False, caches_only=False, json=True,
                     ids=[], paths=[], commands=[], older_than=None, keep=None, scan_dirs=[])
            d.update(kw)
            return argparse.Namespace(**d)

        def _run_json(fn, ns):
            _buf = _io2.StringIO()
            with _ctx2.redirect_stdout(_buf):
                _rc = fn(ns)
            return _rc, json.loads(_buf.getvalue())

        def _empty_reg():
            _save_artifact_registry({"entries": [], "updated_at": "", "cwd_roots": []})

        def _sel_paths(**kw):
            return {Path(e["path"]).name for e in _selected_cleanup_entries(_cleanup_ns(**kw))}

        try:
            _os2.chdir(_work)
            # 非专用 VLM_WATCH_HOME 不把任意子目录视为受管
            _ai = _tp / "AI"
            _ai.mkdir()
            _os2.environ["VLM_WATCH_HOME"] = str(_ai)
            _proj = _ai / "my_project"
            _proj.mkdir()
            (_proj / "user_code.txt").write_text("keep", encoding="utf-8")
            assert _is_managed_path(_proj) is False
            assert _is_managed_path(_work / ".vlm-watch" / "x") is True
            _save_artifact_registry({"entries": [{
                "id": _artifact_id(_proj), "path": str(_proj.resolve()), "kind": "dir",
                "category": "output", "managed": True, "created_at": 1, "updated_at": 1,
                "last_used_at": 1, "last_command": "frames"}], "updated_at": "", "cwd_roots": []})
            _rc, _doc3 = _run_json(cmd_cleanup, _cleanup_ns(dry_run=False, outputs_only=True))
            assert _rc == 0 and (_proj / "user_code.txt").read_text(encoding="utf-8") == "keep"
            assert _doc3["removed_or_would_remove"][0]["ownership_missing"] is True

            # ---- 主测试环境 ----
            _home = _tp / "home"
            _os2.environ["VLM_WATCH_HOME"] = str(_home)
            _os2.chdir(_work)
            _home.mkdir(parents=True, exist_ok=True)
            _ck = _home / "cookies.json"
            _ck.write_text("{\"bilibili\": {\"cookie\": \"x\"}}", encoding="utf-8")
            assert _cookie_store_path().resolve() == _ck.resolve()
            assert _artifact_registry_path().parent.resolve() == _home.resolve()
            _empty_reg()

            # files 父子去重与文本输出时间戳
            _defout = _work / ".vlm-watch" / "BV1TEST_p1"
            (_defout / "frames").mkdir(parents=True)
            (_defout / "manifest.json").write_bytes(b"a" * 600)
            (_defout / "manifest.txt").write_bytes(b"b" * 500)
            _nested = _defout / "frames" / "frame_001.png"
            _nested.write_bytes(b"c" * 500)
            _e1 = register_artifact(_defout, category="output", kind="dir", command="bili")
            register_artifact(_nested, category="output", kind="file", command="zoom", root=_defout)
            assert _e1["id"] == _artifact_id(_defout.resolve())
            assert _e1["managed"] is True and _is_managed_path(_defout)
            _rc, _jf = _run_json(cmd_files, argparse.Namespace(json=True, cmd="files", scan_dirs=[]))
            assert _rc == 0 and _jf["total_files"] == 3 and _jf["total_bytes"] == 1600, _jf
            assert any(e.get("covered_by") for e in _jf["entries"]), _jf["entries"]
            _buf = _io2.StringIO()
            with _ctx2.redirect_stdout(_buf):
                assert cmd_files(argparse.Namespace(json=False, cmd="files", scan_dirs=[])) == 0
            _txt = _buf.getvalue()
            assert "创建 " in _txt and "最近使用 " in _txt and "已计入父目录" in _txt, _txt
            # 重复登记同路径：保持唯一、保留 created_at、更新 last_used/command
            register_artifact(_defout, category="output", kind="dir", command="range")
            _reg = _load_artifact_registry()
            assert len([e for e in _reg["entries"] if e["path"] == str(_defout.resolve())]) == 1
            assert len(_reg["entries"]) == 2
            # 父目录清理后父子登记项都应注销
            _rc, _jdel = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_defout)]))
            assert _rc == 0 and not _defout.exists(), _jdel
            assert not any(e["path"] in (str(_defout.resolve()), str(_nested.resolve()))
                           for e in _load_artifact_registry()["entries"])

            # 登记表损坏备份与告警
            _regp = _artifact_registry_path()
            _regp.write_text("{bad json", encoding="utf-8")
            _err = _io2.StringIO()
            with _ctx2.redirect_stderr(_err):
                _cor = _load_artifact_registry()
            assert _cor["entries"] == [] and "损坏" in _err.getvalue(), _err.getvalue()
            _baks = list(_home.glob("artifacts.json.corrupt-*"))
            assert _baks and "{bad json" in _baks[0].read_text(encoding="utf-8")
            _empty_reg()

            # 跨进程登记加锁与保存失败提示
            _conc = [_tp / f"conc_{i}.txt" for i in range(8)]
            _code = ("import sys\nsys.path.insert(0, sys.argv[1])\n"
                     "import vlm_watch as vw\n"
                     "for p in sys.argv[2:]:\n"
                     "    vw.register_artifact(p, category='output', kind='file', command='parallel')\n")
            _procs = [
                _sub2.Popen([sys.executable, "-c", _code, str(Path(__file__).resolve().parent),
                             *[str(x) for x in _conc[:4]]], env=_os2.environ.copy(),
                            stdout=_sub2.PIPE, stderr=_sub2.PIPE, text=True),
                _sub2.Popen([sys.executable, "-c", _code, str(Path(__file__).resolve().parent),
                             *[str(x) for x in _conc[4:]]], env=_os2.environ.copy(),
                            stdout=_sub2.PIPE, stderr=_sub2.PIPE, text=True),
            ]
            for _p in _procs:
                _o, _er = _p.communicate(timeout=30)
                assert _p.returncode == 0, _er
            _reg = _load_artifact_registry()
            _have = {e["path"] for e in _reg["entries"]}
            assert all(str(x.resolve()) in _have for x in _conc), sorted(_have)
            _empty_reg()
            _orig_save = _save_artifact_registry
            globals()["_save_artifact_registry"] = lambda reg: (_ for _ in ()).throw(OSError("disk full"))
            _err = _io2.StringIO()
            try:
                with _ctx2.redirect_stderr(_err):
                    _fe = register_artifact(_tp / "unregistered.txt", category="output", kind="file")
            finally:
                globals()["_save_artifact_registry"] = _orig_save
            assert _fe.get("registered") is False and "落盘登记写入失败" in _err.getvalue(), _err.getvalue()
            _empty_reg()

            # 自定义 --out 归属清单：只删插件实际写过的文件
            _custom = _tp / "custom_out"
            (_custom / "frames").mkdir(parents=True)
            (_custom / "manifest.json").write_text("user-manifest", encoding="utf-8")
            (_custom / "frames" / "user.png").write_bytes(b"user-png")
            (_custom / "user_notes.txt").write_text("notes", encoding="utf-8")
            _before = _output_snapshot(_custom)
            (_custom / "manifest.txt").write_text("plugin", encoding="utf-8")
            (_custom / "sheets").mkdir()
            (_custom / "sheets" / "sheet_001.png").write_bytes(b"plugin-png")
            (_custom / "transcript.json").write_text("[]", encoding="utf-8")
            _written = _record_written_files(_custom, _before)
            assert _written == {"manifest.txt", "sheets/sheet_001.png", "transcript.json"}, _written
            _owned = _load_owned_manifest(_custom)
            assert "manifest.json" not in _owned and "frames/user.png" not in _owned
            # 插件覆写了用户既有文件（同名冲突）也不把它据为己有；此前归插件的文件再次改写仍保留归属
            _b2 = _output_snapshot(_custom)
            (_custom / "manifest.json").write_text("plugin-overwrote", encoding="utf-8")
            (_custom / "manifest.txt").write_text("plugin-v2", encoding="utf-8")
            _w2 = _record_written_files(_custom, _b2)
            assert _w2 == {"manifest.txt"}, _w2
            assert "manifest.json" not in _load_owned_manifest(_custom)
            (_custom / "manifest.json").write_text("user-manifest", encoding="utf-8")
            register_artifact(_custom, category="output", kind="dir", command="frames")
            assert _is_managed_path(_custom) is False
            _rc, _jdry = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=True, outputs_only=True, paths=[str(_custom)]))
            _item = _jdry["removed_or_would_remove"][0]
            assert _rc == 0 and _item["files"] == 3 and _item["ownership_missing"] is False, _item
            assert (_custom / "manifest.json").exists() and (_custom / "manifest.txt").exists()
            _rc, _jcl = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_custom)]))
            assert _rc == 0, _jcl
            assert (_custom / "manifest.json").read_text(encoding="utf-8") == "user-manifest"
            assert (_custom / "frames" / "user.png").read_bytes() == b"user-png"
            assert (_custom / "user_notes.txt").exists()
            assert not (_custom / "manifest.txt").exists()
            assert not (_custom / "sheets" / "sheet_001.png").exists()
            assert not (_custom / "transcript.json").exists()
            assert not _owned_manifest_path(_custom).exists()
            assert _custom.exists()
            # 无归属清单的自定义目录视作外部目录：不删任何文件
            _foreign = _tp / "foreign_pwa"
            _foreign.mkdir()
            (_foreign / "manifest.json").write_text("pwa", encoding="utf-8")
            register_artifact(_foreign, category="output", kind="dir", command="frames")
            _rc, _jfor = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_foreign)]))
            assert _rc == 0 and (_foreign / "manifest.json").read_text(encoding="utf-8") == "pwa"
            assert _jfor["removed_or_would_remove"][0]["ownership_missing"] is True
            # 命令包装器：显式自定义 --out 结束后自动落归属清单
            _wrap_out = _tp / "wrapped_out"
            _wrap_out.mkdir()
            (_wrap_out / "keep.txt").write_text("u", encoding="utf-8")

            def _fake_impl(_args):
                (_wrap_out / "plugin.out").write_text("p", encoding="utf-8")
                return 0

            assert _run_tracked_command(argparse.Namespace(out=str(_wrap_out)), _fake_impl) == 0
            assert _load_owned_manifest(_wrap_out) == {"plugin.out"}
            assert any(e.get("path") == str(_wrap_out.resolve()) and e.get("kind") == "dir"
                       for e in _load_artifact_registry()["entries"])
            _empty_reg()

            # 空目录修剪止于输出根
            _parent = _tp / "user_parent"
            _out2 = _parent / "deep" / "out"
            (_out2 / "frames").mkdir(parents=True)
            _x = _out2 / "frames" / "x.png"
            _x.write_bytes(b"x")
            register_artifact(_x, category="output", kind="file", command="frame", root=_out2)
            _rc, _jp = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_x)]))
            assert _rc == 0 and not _x.exists() and not (_out2 / "frames").exists(), _jp
            assert _out2.exists() and (_parent / "deep").exists() and _parent.exists()
            _pstop = _tp / "prune_stop"
            (_pstop / "a" / "b" / "c").mkdir(parents=True)
            _prune_empty_dirs(_pstop / "a" / "b" / "c", _pstop)
            assert _pstop.exists() and not (_pstop / "a").exists()
            (_pstop / "d").mkdir()
            _prune_empty_dirs(_pstop / "d", None)
            assert (_pstop / "d").exists()

            # 自定义清理失败：点名文件、保留登记与剩余归属
            _empty_reg()
            _failroot = _tp / "fail_custom"
            _failroot.mkdir()
            (_failroot / "locked.txt").write_text("locked", encoding="utf-8")
            (_failroot / "ok.txt").write_text("ok", encoding="utf-8")
            (_failroot / "user.txt").write_text("user", encoding="utf-8")
            _save_owned_manifest(_failroot, {"locked.txt", "ok.txt"})
            register_artifact(_failroot, category="output", kind="dir", command="frames")
            _orig_unlink = Path.unlink

            def _fake_unlink(self, *a, **k):
                if self.name == "locked.txt":
                    raise PermissionError("simulated lock")
                return _orig_unlink(self, *a, **k)

            Path.unlink = _fake_unlink
            try:
                _rc, _jfail = _run_json(cmd_cleanup, _cleanup_ns(
                    dry_run=False, outputs_only=True, paths=[str(_failroot)]))
            finally:
                Path.unlink = _orig_unlink
            assert _rc == 1 and _jfail["errors"], _jfail
            assert "locked.txt" in _jfail["errors"][0]["error"]
            assert (_failroot / "locked.txt").exists() and (_failroot / "user.txt").exists()
            assert not (_failroot / "ok.txt").exists()
            assert "locked.txt" in _load_owned_manifest(_failroot)
            assert any(e["path"] == str(_failroot.resolve())
                       for e in _load_artifact_registry()["entries"])
            _rc, _jfail2 = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_failroot)]))
            assert _rc == 0 and not (_failroot / "locked.txt").exists()
            assert (_failroot / "user.txt").exists() and not _owned_manifest_path(_failroot).exists()
            assert not any(e["path"] == str(_failroot.resolve())
                           for e in _load_artifact_registry()["entries"])

            # cleanup 筛选：id / path / command / older-than / keep
            _empty_reg()
            _fset = _work / ".vlm-watch" / "filter_set"
            _fids = {}
            for _nm, _cmd in (("f1", "bili"), ("f2", "frames"), ("f3", "sharecard")):
                _fd = _fset / _nm
                _fd.mkdir(parents=True)
                (_fd / "data.bin").write_bytes(b"x")
                _fe = register_artifact(_fd, category="output", kind="dir", command=_cmd)
                _fids[_nm] = _fe["id"]
            _reg = _load_artifact_registry()
            _now = time.time()
            for _e in _reg["entries"]:
                _nm = Path(_e["path"]).name
                _ts = {"f1": _now - 3000, "f2": _now - 2000, "f3": _now - 100}[_nm]
                _e["created_at"] = _e["updated_at"] = _e["last_used_at"] = _ts
            _save_artifact_registry(_reg)
            assert _sel_paths(ids=[_fids["f2"]]) == {"f2"}
            assert _sel_paths(commands=["frames"]) == {"f2"}
            assert _sel_paths(older_than=1800) == {"f1", "f2"}
            assert _sel_paths(paths=[str(_fset)], keep=1) == {"f1", "f2"}
            assert _command_matches("bili-ro profile", ["bili"]) is False
            assert _command_matches("bili-ro profile", ["bili-ro"]) is True
            _ap8 = build_parser()
            _pa8 = _ap8.parse_args(["cleanup", "--older-than", "30m", "--keep", "2",
                                    "--command", "bili", "--id", "abc", "--path", "p", "--scan-dir", "d"])
            assert _pa8.older_than == 1800 and _pa8.keep == 2 and _pa8.commands == ["bili"]
            assert _pa8.ids == ["abc"] and _pa8.paths == ["p"] and _pa8.scan_dirs == ["d"]
            _rc, _jk = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_fset)], keep=1))
            assert _rc == 0 and (_fset / "f3" / "data.bin").exists(), _jk
            assert not (_fset / "f1").exists() and not (_fset / "f2").exists()
            _rc, _jk2 = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_fset)]))
            assert _rc == 0 and not _fset.exists() and not (_work / ".vlm-watch").exists()

            # 记住历史 cwd 根与 --scan-dir
            _empty_reg()
            _oldwd = _tp / "oldwd"
            _oldwd.mkdir()
            _oldleg = _oldwd / ".vlm-watch" / "untracked_old"
            _oldleg.mkdir(parents=True)
            (_oldleg / "manifest.json").write_text("old", encoding="utf-8")
            (_oldwd / "anchor.txt").write_text("anchor", encoding="utf-8")
            _os2.chdir(_oldwd)
            register_artifact(_oldwd / "anchor.txt", category="output", kind="file", command="frames")
            _os2.chdir(_work)
            _rc, _jhist = _run_json(cmd_files, argparse.Namespace(json=True, cmd="files", scan_dirs=[]))
            _hist_paths = {e["path"] for e in _jhist["entries"]}
            assert str(_oldleg.resolve()) in _hist_paths, _hist_paths
            _rc, _jhcl = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_oldleg)]))
            assert _rc == 0 and not _oldleg.exists(), _jhcl
            _manwd = _tp / "manualwd"
            _manleg = _manwd / ".vlm-watch" / "manual_legacy"
            _manleg.mkdir(parents=True)
            (_manleg / "manifest.json").write_text("manual", encoding="utf-8")
            _rc, _jman = _run_json(cmd_files, argparse.Namespace(
                json=True, cmd="files", scan_dirs=[str(_manwd)]))
            assert str(_manleg.resolve()) in {e["path"] for e in _jman["entries"]}
            _rc, _jmcl = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True, paths=[str(_manleg)], scan_dirs=[str(_manwd)]))
            assert _rc == 0 and not _manleg.exists(), _jmcl
            _empty_reg()

            # qr_login.lock 过期回收与清理
            _lp = _home / "qr_login.lock"
            _lp.mkdir()
            _old_t = time.time() - QR_LOCK_STALE_SEC - 30
            _os2.utime(_lp, (_old_t, _old_t))
            _t0 = time.time()
            with _qr_lock(timeout=2.0):
                _elapsed = time.time() - _t0
                assert _lp.is_dir()
            assert _elapsed < 1.5 and not _lp.exists(), _elapsed
            _lp.mkdir()
            with _dir_lock_path(_lp, timeout=0.1, stale_sec=15) as _acq:
                assert _acq is False
            assert _lp.is_dir()
            _lp.rmdir()
            _lp.mkdir()
            _os2.utime(_lp, (_old_t, _old_t))
            _rc, _jl = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=False, caches_only=True, paths=[str(_lp)]))
            assert _rc == 0 and not _lp.exists() and _ck.exists(), _jl

            # Cookie 临时文件移到 home/tmp、非 B 站 URL 分目录
            _ctmp = _write_cookie_temp_private({"cookie": "SESSDATA=dummy; bili_jct=x"})
            assert _ctmp.resolve().parent == (_home / "tmp").resolve()
            assert _ctmp.is_file() and _ctmp.read_text(encoding="utf-8").startswith("# Netscape")
            _ctmp.unlink()
            _hc_old = _home / "tmp" / "vlm_cookie_stale_test.txt"
            _hc_old.write_text("# old", encoding="utf-8")
            _old_t2 = time.time() - TEMP_STALE_SEC - 30
            _os2.utime(_hc_old, (_old_t2, _old_t2))
            _unt = {e["path"] for e in _scan_untracked_managed()}
            assert str(_hc_old.resolve()) in _unt
            _rc, _jc = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=False, caches_only=True, paths=[str(_hc_old)]))
            assert _rc == 0 and not _hc_old.exists(), _jc
            _yt_out = _tp / "yt_custom"
            _yt_out.mkdir()
            _seen11: dict = {}
            _orig_find, _orig_load = _find_ytdlp, load_bili_cookie
            _orig_run = _sub2.run

            def _fake_find():
                return "fake-yt-dlp"

            def _fake_run(cmd, capture_output=True, **kw):
                _seen11["cmd"] = cmd
                _cp = Path(cmd[cmd.index("--cookies") + 1])
                _seen11["cookie_path"] = _cp
                _seen11["cookie_exists"] = _cp.exists()
                _tmpl = Path(cmd[cmd.index("-o") + 1])
                _od = _tmpl.parent
                _od.mkdir(parents=True, exist_ok=True)
                _vp = _od / "video.mp4"
                _vp.write_bytes(b"fakevideo")

                class _R:
                    returncode = 0
                    stdout = str(_vp).encode()
                    stderr = b""
                return _R()

            globals()["_find_ytdlp"] = _fake_find
            globals()["load_bili_cookie"] = lambda: "SESSDATA=dummy"
            _sub2.run = _fake_run
            try:
                _vp = download_url("https://www.bilibili.com/video/BV1TEST", out=_yt_out,
                                   video_codec="hevc", audio_quality=64)
            finally:
                globals()["_find_ytdlp"] = _orig_find
                globals()["load_bili_cookie"] = _orig_load
                _sub2.run = _orig_run
            assert _os2.path.samefile(_vp, _yt_out / "video.mp4")
            assert any("[vcodec^=hev]" in str(x) for x in _seen11["cmd"])
            assert any("[format_id=30216]" in str(x) for x in _seen11["cmd"])
            assert _seen11["cookie_path"].resolve().parent == (_home / "tmp").resolve()
            assert not _is_under_path(_seen11["cookie_path"], _yt_out)
            assert _seen11["cookie_exists"] and not _seen11["cookie_path"].exists()
            assert not any(p.name.startswith(".ytdlp_cookies_") for p in _yt_out.iterdir())
            assert _parse_duration_sec("30m") == 1800 and _parse_duration_sec("7d") == 604800
            # B站下载默认 720P HEVC + 64K 音频，可选视频/音频档位
            _omh = _os2.environ.pop("VLM_WATCH_MAX_HEIGHT", None)
            try:
                assert _default_max_height() == 720
            finally:
                if _omh is not None:
                    _os2.environ["VLM_WATCH_MAX_HEIGHT"] = _omh
            _orig_api = _bili_api
            _seen_pl_params = []

            def _fake_playurl(url, params, cookie=None):
                _seen_pl_params.append(dict(params))
                return {"quality": 112, "accept_quality": [112, 64, 32], "dash": {
                    "video": [
                        {"height": 720, "width": 1280, "codecid": 7, "bandwidth": 297055, "id": 64},
                        {"height": 720, "width": 1280, "codecid": 12, "bandwidth": 198869, "id": 64},
                        {"height": 480, "width": 852, "codecid": 12, "bandwidth": 137426, "id": 32},
                        {"height": 480, "width": 852, "codecid": 7, "bandwidth": 155194, "id": 32},
                    ],
                    "audio": [
                        {"id": 30280, "bandwidth": 137959},
                        {"id": 30216, "bandwidth": 41803},
                        {"id": 30232, "bandwidth": 83267},
                    ],
                }}

            globals()["_bili_api"] = _fake_playurl
            try:
                _pl_def = bili_playurl({"bvid": "BV1TEST", "cid": 1})
                assert _pl_def["video"]["height"] == 720 and _pl_def["video"]["codecid"] == 12
                assert _pl_def["audio"]["id"] == 30216
                _pl_avc = bili_playurl({"bvid": "BV1TEST", "cid": 1}, 480, video_codec="avc", audio_quality=192)
                assert _pl_avc["video"]["height"] == 480 and _pl_avc["video"]["codecid"] == 7
                assert _pl_avc["audio"]["id"] == 30280
                _pl_fb = bili_playurl({"bvid": "BV1TEST", "cid": 1}, 720, video_codec="av1", audio_quality=132)
                assert _pl_fb["video"]["codecid"] == 12 and _pl_fb["audio"]["id"] == 30232

                def _fake_playurl_vertical(url, params, cookie=None):
                    return {"dash": {"video": [
                        {"height": 1280, "width": 720, "codecid": 12, "bandwidth": 517661, "id": 64},
                        {"height": 1280, "width": 720, "codecid": 7, "bandwidth": 1085226, "id": 64},
                        {"height": 640, "width": 360, "codecid": 12, "bandwidth": 164963, "id": 16},
                    ], "audio": [{"id": 30216, "bandwidth": 66612}]}}

                globals()["_bili_api"] = _fake_playurl_vertical
                _pl_v = bili_playurl({"bvid": "BV1VERT", "cid": 2})
                assert _pl_v["video"]["width"] == 720 and _pl_v["video"]["height"] == 1280
                assert _pl_v["video"]["codecid"] == 12
                # playurl 请求 1080P 上限且关闭 4K
                assert _seen_pl_params and all(p.get("qn") == 80 and p.get("fourk") == 0 for p in _seen_pl_params), _seen_pl_params

                def _fake_playurl_hd_only(url, params, cookie=None):
                    return {"dash": {"video": [
                        {"height": 2160, "width": 3840, "codecid": 12, "bandwidth": 9000000, "id": 125},
                        {"height": 1080, "width": 1920, "codecid": 12, "bandwidth": 3000000, "id": 80},
                    ], "audio": [{"id": 30216, "bandwidth": 41803}]}}

                globals()["_bili_api"] = _fake_playurl_hd_only
                _pl_1080 = bili_playurl({"bvid": "BV1HD", "cid": 3}, 1080)
                assert _pl_1080["video"]["height"] == 1080, _pl_1080
                try:
                    bili_playurl({"bvid": "BV1HD", "cid": 3}, 720)
                    raise AssertionError("无 ≤720P 流时应报错而不是回退 1080/2160")
                except RuntimeError as _e_cap:
                    assert "≤720P" in str(_e_cap), _e_cap
            finally:
                globals()["_bili_api"] = _orig_api
            # 全局高度上限 1080、固定档 720、仅自定义档可 1080、缓存键区分清晰度/编码/音频
            _omh2 = _os2.environ.pop("VLM_WATCH_MAX_HEIGHT", None)
            try:
                _os2.environ["VLM_WATCH_MAX_HEIGHT"] = "2160"
                assert _default_max_height() == 1080
                _os2.environ["VLM_WATCH_MAX_HEIGHT"] = "0"
                assert _default_max_height() == 720
            finally:
                _os2.environ.pop("VLM_WATCH_MAX_HEIGHT", None)
                if _omh2 is not None:
                    _os2.environ["VLM_WATCH_MAX_HEIGHT"] = _omh2
            _cap_fix, _err_fix = _tier_source_height_cap(argparse.Namespace(max_height=None), {"custom": False})
            assert _cap_fix == 720 and _err_fix is None
            _cap_fix2, _err_fix2 = _tier_source_height_cap(argparse.Namespace(max_height=1080), {"custom": False})
            assert _cap_fix2 == 0 and _err_fix2 and "720" in _err_fix2
            _cap_c1, _err_c1 = _tier_source_height_cap(argparse.Namespace(max_height=None), {"custom": True})
            assert _cap_c1 == 720 and _err_c1 is None
            _cap_c2, _err_c2 = _tier_source_height_cap(argparse.Namespace(max_height=1080), {"custom": True})
            assert _cap_c2 == 1080 and _err_c2 is None
            _cap_c3, _err_c3 = _tier_source_height_cap(argparse.Namespace(max_height=2160), {"custom": True})
            assert _cap_c3 == 0 and _err_c3 and "1080" in _err_c3
            assert _validate_cli_args(argparse.Namespace(cmd="bili", max_height=2160, preset="auto")) is not None
            assert _validate_cli_args(argparse.Namespace(cmd="bili", max_height=1080, preset="auto")) is None
            _cs1 = _bili_cache_stem({"bvid": "BV1C", "page": 1}, 720, "hevc", 64)
            _cs2 = _bili_cache_stem({"bvid": "BV1C", "page": 1}, 1080, "hevc", 64)
            _cs3 = _bili_cache_stem({"bvid": "BV1C", "page": 1}, 720, "avc", 64)
            assert _cs1 == "BV1C_p1_720p_hevc_64k" and _cs1 != _cs2 and _cs1 != _cs3, (_cs1, _cs2, _cs3)
            _u1 = _default_url_download_dir("https://example.com/v/1")
            _u2 = _default_url_download_dir("https://example.com/v/2")
            assert _u1 != _u2 and _u1.parent.name == "downloads" and ".vlm-watch" in _u1.parts

            # 头像缓存：同 UID 清理、TTL、配额与失效条目自动修剪
            _empty_reg()
            _avatars = _media_cache_root("avatars")
            if _avatars.exists():
                shutil.rmtree(_avatars, ignore_errors=True)
            _avatars.mkdir(parents=True)
            _a_old = _avatars / "5_oldhash.jpg"
            _a_old.write_bytes(b"old")
            register_artifact(_a_old, category="cache", kind="file", command="bili-ro profile")
            _a_new = _avatars / "5_newhash.jpg"
            _a_new.write_bytes(b"new")
            register_artifact(_a_new, category="cache", kind="file", command="bili-ro profile")
            assert not _a_old.exists() and _a_new.exists()
            assert not any(e["path"] == str(_a_old.resolve())
                           for e in _load_artifact_registry()["entries"])
            _a_exp = _avatars / "3_expired.jpg"
            _a_exp.write_bytes(b"expired")
            _old_av = time.time() - AVATAR_CACHE_TTL_SEC - 100
            _os2.utime(_a_exp, (_old_av, _old_av))
            _a_6 = _avatars / "6_keep.jpg"
            _a_6.write_bytes(b"keep")
            register_artifact(_a_6, category="cache", kind="file", command="bili-ro profile")
            assert not _a_exp.exists() and _a_6.exists()
            # 配额：临时把文件数上限压到 2，验证只保留最新
            if _avatars.exists():
                shutil.rmtree(_avatars, ignore_errors=True)
            _avatars.mkdir(parents=True)
            _empty_reg()
            _omf, _omb = AVATAR_CACHE_MAX_FILES, AVATAR_CACHE_MAX_BYTES
            globals()["AVATAR_CACHE_MAX_FILES"] = 2
            globals()["AVATAR_CACHE_MAX_BYTES"] = 10 ** 9
            try:
                _made = []
                for _uid in (10, 11, 12):
                    _ap = _avatars / f"{_uid}_x.jpg"
                    _ap.write_bytes(b"x")
                    _mt = time.time() - (30 if _uid == 10 else 20 if _uid == 11 else 0)
                    _os2.utime(_ap, (_mt, _mt))
                    _made.append(_ap)
                    register_artifact(_ap, category="cache", kind="file", command="bili-ro profile")
                assert not _made[0].exists() and _made[1].exists() and _made[2].exists()
            finally:
                globals()["AVATAR_CACHE_MAX_FILES"] = _omf
                globals()["AVATAR_CACHE_MAX_BYTES"] = _omb
            # files 自动修剪已不存在登记项
            _gone = _tp / "will_be_gone.png"
            _gone.write_bytes(b"x")
            register_artifact(_gone, category="output", kind="file", command="frame")
            _gone.unlink()
            _rc, _jpr = _run_json(cmd_files, argparse.Namespace(json=True, cmd="files", scan_dirs=[]))
            assert _rc == 0 and any(x["path"] == str(_gone.resolve()) for x in _jpr["pruned_missing"])
            assert not any(e["path"] == str(_gone.resolve()) for e in _jpr["entries"])
            # bili_ro.download_avatar：不同 URL 清旧头像；并发同头像临时文件唯一且不残留
            _orig_uo = _bro.urllib.request.urlopen

            class _Resp:
                headers = {"Content-Type": "image/jpeg"}

                def __init__(self, data, url=""):
                    self._data = data
                    self._url = url

                def read(self, n=-1):
                    return self._data if n < 0 else self._data[:n]

                def geturl(self):
                    return self._url

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

            _bro.urllib.request.urlopen = lambda req, timeout=15: _Resp(b"\xff\xd8fakejpg", req.full_url)
            try:
                _cl = _bro.BiliRO(version=PLUGIN_VERSION)
                _p1 = _cl.download_avatar("https://i0.hdslb.com/bfs/face/a.jpg", 98)
                _p2 = _cl.download_avatar("https://i0.hdslb.com/bfs/face/b.jpg", 98)
                assert not Path(_p1).exists() and Path(_p2).exists()
                assert len(list(_avatars.glob("98_*"))) == 1
                _errs: list = []
                _ths = []

                def _dl_worker():
                    try:
                        _bro.BiliRO(version=PLUGIN_VERSION).download_avatar(
                            "https://i0.hdslb.com/bfs/face/c.jpg", 97)
                    except Exception as _ex:
                        _errs.append(_ex)

                for _ in range(4):
                    _th = _thr2.Thread(target=_dl_worker)
                    _th.start()
                    _ths.append(_th)
                for _th in _ths:
                    _th.join(timeout=10)
                assert not _errs, _errs
                assert len(list(_avatars.glob("97_*"))) == 1
                assert not list(_avatars.glob("*.tmp"))
            finally:
                _bro.urllib.request.urlopen = _orig_uo
            _empty_reg()

            # ---- 旧式未登记遗留 + 缺路径跳过 + JSON schema + cookies 保护 ----
            _legacy = _work / ".vlm-watch" / "old_legacy"
            _legacy.mkdir(parents=True)
            (_legacy / "manifest.json").write_text("old", encoding="utf-8")
            _empty_reg()
            _save_artifact_registry({"entries": [{
                "id": "deadbeef00", "path": str(_tp / "nope"), "kind": "dir",
                "category": "output", "managed": True}], "updated_at": "", "cwd_roots": []})
            _rc, _jleg = _run_json(cmd_cleanup, _cleanup_ns(
                dry_run=False, outputs_only=True))
            assert _rc == 0 and not _legacy.exists() and _ck.exists(), _jleg
            assert len(_jleg["missing"]) == 1
            _empty_reg()
            _rc, _jf2 = _run_json(cmd_files, argparse.Namespace(json=True, cmd="files", scan_dirs=[]))
            assert _rc == 0 and _jf2["schema"] == ARTIFACT_SCHEMA and _jf2["ok"] is True
            assert any(Path(p["path"]).name == "cookies.json" for p in _jf2["protected"])
            assert _ck.exists()
        finally:
            _os2.chdir(_old_cwd)
            if _old_home is None:
                _os2.environ.pop("VLM_WATCH_HOME", None)
            else:
                _os2.environ["VLM_WATCH_HOME"] = _old_home
    # 省 token 优化（manifest/transcript 拆分、overview、字段筛选、紧凑 JSON、slim、参数早拒、LEAN）
    assert layout_for_count("overview", "calm", 9) == (3, 3, 266, 150)
    assert tokens_for_layout("overview", 3, 3, 266, 150) == 222
    tr22 = [{"start": 0, "end": 2, "text": "第一句测试台词"},
            {"start": 2, "end": 4, "text": "第二句测试台词"}]
    m22 = {"video": {"name": "v.mp4", "duration": 10, "width": 100, "height": 100, "fps": 30},
           "config": {"preset": "calm", "quality": "overview", "scan_fps": 12},
           "frames": [{"idx": 1, "t": 1.0, "kind": "cut", "score": 1, "sheet": 1, "row": 0, "col": 0,
                       "merged": [], "subtitle_updates": []}],
           "sheets": [{"id": 1, "file": "sheets/sheet_001.png", "frame_ids": [1], "cols": 1, "rows": 1,
                       "tokens_est": 100, "start": 1.0, "end": 1.0}],
           "subtitle_timeline": [], "transcript": tr22, "transcript_source": "bilibili-ai",
           "bilibili": {"meta": {"title": "T", "desc": "长" * 200}}}
    brief22 = render_manifest_txt(m22)
    full22 = render_manifest_txt(m22, "full")
    assert "第一句测试台词" not in brief22 and "transcript.txt" in brief22 and "bilibili-ai" in brief22, brief22
    assert "第一句测试台词" in full22 and "第二句测试台词" in full22, full22
    assert "s=1" in brief22 and "#1" in brief22 and "S1 r0c0" not in brief22 and "完整见 bili_meta.json" in brief22, brief22
    trtxt22 = render_transcript_txt(m22)
    assert "第一句测试台词" in trtxt22 and "第二句测试台词" in trtxt22 and "bilibili-ai" in trtxt22
    with tempfile.TemporaryDirectory(prefix="vlm_watch_selftest_") as _td22:
        _p22 = Path(_td22)
        save_manifest(_p22, m22)
        assert (_p22 / "manifest.json").exists() and (_p22 / "manifest.txt").exists()
        assert (_p22 / "transcript.txt").exists()
        assert "第一句测试台词" not in (_p22 / "manifest.txt").read_text(encoding="utf-8")
        assert "第一句测试台词" in (_p22 / "transcript.txt").read_text(encoding="utf-8")
        save_manifest(_p22, m22, "full")
        assert "第一句测试台词" in (_p22 / "manifest.txt").read_text(encoding="utf-8")
        m22_nosub = dict(m22, transcript=[])
        save_manifest(_p22, m22_nosub)
        assert not (_p22 / "transcript.txt").exists()
    _j22 = {"ok": True, "data": {"bvid": "BV1x", "title": "T", "owner": {"name": "U", "mid": 1}, "x": 1},
            "warnings": [], "missing": []}
    assert _project_fields(_j22, "ok,data.bvid,data.owner.name") == {
        "ok": True, "data": {"bvid": "BV1x", "owner": {"name": "U"}}}
    _lp = _lean_frames_payload({"ok": True, "out": "/tmp/o", "manifest": "/tmp/o/manifest.txt",
                                "tokens_est_total": 222, "gap_suppressed": 3, "band_semantics": "x",
                                "bilibili": {"bvid": "BV1", "title": "T", "desc": "long", "stat": {"view": 1}}})
    assert "gap_suppressed" not in _lp and "band_semantics" not in _lp and _lp["tokens_est_total"] == 222
    assert _lp["bilibili"] == {"bvid": "BV1", "title": "T"}
    _ap22 = build_parser()
    _a22 = _ap22.parse_args(["frames", "v.mp4"])
    assert _a22.max_frames is None and _a22.manifest is None and _a22.overview is False
    assert _a22.token_budget is None and _a22.compact is False and _a22.fields is None
    # LEAN 默认开启；--lean/--no-lean 任意位置可覆盖；VLM_WATCH_LEAN=0/false/no/off 退出
    assert _resolve_lean(None, None) is True and _resolve_lean(None, "") is True
    assert _resolve_lean(None, "1") is True and _resolve_lean(None, "on") is True
    assert _resolve_lean(None, "0") is False and _resolve_lean(None, "false") is False
    assert _resolve_lean(None, "no") is False and _resolve_lean(None, "OFF") is False
    assert _resolve_lean(False, "1") is False and _resolve_lean(True, "0") is True
    _rest22, _lf22 = _extract_lean_flags(["bili", "BV1xx", "--no-lean", "--json"])
    assert _rest22 == ["bili", "BV1xx", "--json"] and _lf22 is False
    _rest22b, _lf22b = _extract_lean_flags(["--lean", "frames", "v.mp4"])
    assert _rest22b == ["frames", "v.mp4"] and _lf22b is True
    assert _manifest_mode_arg(_a22, True) == "minimal" and _manifest_mode_arg(_a22, False) == "full"
    assert _manifest_mode_arg(argparse.Namespace(manifest="full"), True) == "full"
    assert _manifest_mode_arg(argparse.Namespace(manifest="brief"), False) == "brief"
    _a22b = _ap22.parse_args(["bili-ro", "video", "BV1xx", "--slim", "--compact",
                              "--fields", "ok,data.title"])
    assert _a22b.slim is True and _a22b.comments is None and _a22b.collections is None
    assert _a22b.compact is True and _a22b.fields == "ok,data.title"
    # --fields / --compact 自动隐含 --json（省略 --json 不再静默输出文本）
    _a22d = _ap22.parse_args(["bili", "BV1xx", "--fields", "ok,out"])
    assert _a22d.json is False and _a22d.fields == "ok,out"
    _apply_json_implied_args(_a22d)
    assert _a22d.json is True
    _a22e = _ap22.parse_args(["frames", "v.mp4", "--compact"])
    assert _a22e.json is False
    _apply_json_implied_args(_a22e)
    assert _a22e.json is True
    _a22f = _ap22.parse_args(["probe", "v.mp4"])
    _apply_json_implied_args(_a22f)
    assert _a22f.json is False
    _a22g = _ap22.parse_args(["bili-ro", "video", "BV1xx"])
    _apply_json_implied_args(_a22g)
    assert _a22g.json is False
    _a22c = _ap22.parse_args(["cookie", "qr-start"])
    assert _a22c.text_style == "none" and _a22c.qr_card_style == "plain"
    _a211 = _ap22.parse_args(["cookie", "qr-start", "--qr-card-style", "richmedia"])
    assert _a211.qr_card_style == "richmedia"
    # bili-ro bangumi / coins / likes 子命令与账本参数
    _a24b = _ap22.parse_args(["bili-ro", "bangumi", "--type", "cinema", "--status", "watching",
                              "--page", "2", "--page-size", "10", "--limit", "5", "--max-pages", "3",
                              "--full", "--compact", "--token-budget", "500"])
    assert _a24b.ro_cmd == "bangumi" and _a24b.type == "cinema" and _a24b.status == "watching"
    assert (_a24b.page, _a24b.page_size, _a24b.limit, _a24b.max_pages) == (2, 10, 5, 3)
    assert _a24b.full is True and _a24b.compact is True and _a24b.token_budget == 500
    _a24c = _ap22.parse_args(["bili-ro", "coins", "--limit", "3", "--full", "--fields", "ok,data.items"])
    assert _a24c.ro_cmd == "coins" and _a24c.limit == 3 and _a24c.full is True and _a24c.fields == "ok,data.items"
    _a24l = _ap22.parse_args(["bili-ro", "likes", "--uid", "2", "--limit", "4", "--reset-budget"])
    assert _a24l.ro_cmd == "likes" and _a24l.uid == "2" and _a24l.limit == 4 and _a24l.reset_budget is True
    # bili-ro upstat / followings / followers 子命令与账本参数
    _a25u = _ap22.parse_args(["bili-ro", "upstat", "--uid", "2", "--full", "--compact"])
    assert _a25u.ro_cmd == "upstat" and _a25u.uid == "2" and _a25u.full is True and _a25u.compact is True
    _a25f = _ap22.parse_args(["bili-ro", "followings", "--group", "all", "--sort", "frequent",
                              "--page", "2", "--page-size", "10", "--limit", "5", "--max-pages", "3",
                              "--full", "--token-budget", "600"])
    assert _a25f.ro_cmd == "followings" and _a25f.group == "all" and _a25f.sort == "frequent"
    assert (_a25f.page, _a25f.page_size, _a25f.limit, _a25f.max_pages) == (2, 10, 5, 3)
    assert _a25f.full is True and _a25f.token_budget == 600 and _a25f.ledger_dir is None
    _a25r = _ap22.parse_args(["bili-ro", "followers", "--uid", "2", "--limit", "3", "--fields", "ok,data.items"])
    assert _a25r.ro_cmd == "followers" and _a25r.uid == "2" and _a25r.limit == 3 and _a25r.fields == "ok,data.items"
    # bili-ro messages 消息中心子命令与账本参数
    _a26m = _ap22.parse_args(["bili-ro", "messages", "my", "--limit", "5", "--max-pages", "2",
                              "--talker-id", "100", "--dialog-type", "1", "--cursor", "123", "--full",
                              "--token-budget", "800"])
    assert _a26m.ro_cmd == "messages" and _a26m.section == "my" and _a26m.limit == 5 and _a26m.max_pages == 2
    assert _a26m.talker_id == "100" and _a26m.dialog_type == 1 and _a26m.cursor == "123"
    assert _a26m.full is True and _a26m.token_budget == 800 and _a26m.ledger_dir is None
    _a26l = _ap22.parse_args(["bili-ro", "messages", "like", "--limit", "10", "--fields", "ok,data.items"])
    assert _a26l.ro_cmd == "messages" and _a26l.section == "like" and _a26l.fields == "ok,data.items"
    assert _a26l.talker_id is None and _a26l.dialog_type == 1 and _a26l.full is False
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="scene", min_gap=1.0, scene_cut_gap=None))
    assert _validate_cli_args(argparse.Namespace(cmd="bili", preset="dense", min_gap=None, scene_cut_gap=0.4))
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="auto", min_gap=None, scene_cut_gap=0.4))
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="scene", min_gap=None, scene_cut_gap=0.4)) is None
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="dense", min_gap=0.8, scene_cut_gap=None)) is None
    assert _bro.resolve_video_options(argparse.Namespace(slim=True, comments=None, collections=None)) == (0, "off", True)
    assert _bro.resolve_video_options(argparse.Namespace(slim=False, comments=None, collections=None)) == (20, "auto", False)
    assert _bro.resolve_video_options(argparse.Namespace(slim=True, comments=5, collections="off")) == (5, "off", True)
    _fake_ro = _bro.BiliRO(version="test")
    _fake_ro._fetch_view = lambda bvid, aid, variant: ({
        "bvid": "BV1TEST", "aid": 1, "title": "T", "duration": 60, "pubdate": 0, "pic": "https://x",
        "desc": "D", "stat": {"reply": 5}, "owner": {"mid": 9, "name": "UP"},
        "pages": [{"page": 1, "cid": 11, "part": "P1", "duration": 60}]}, "view")
    _env22 = _fake_ro.video({"bvid": "BV1TEST"}, slim=True, comments=0, collections="off")
    assert _env22.get("slim") is True and _env22["data"].get("slim") is True
    assert all(k not in _env22["data"] for k in ("comments", "collection", "qualities", "pages", "staff"))
    assert _env22["data"]["pages_count"] == 1 and _env22["data"]["title"] == "T"
    # 端到端预算账本 / 经济网格与每帧成本 / 文本切片 / 总览信息量选帧 / 单帧裁剪限边 / minimal 清单
    assert estimate_text_tokens("中文ab") == 3 and estimate_text_tokens("") == 0
    assert estimate_image_tokens(798, 450) == 222 and estimate_image_tokens(640, 360) == 155
    assert estimate_image_tokens(1920, 1080) == 1224 and estimate_image_tokens(1280, 720) == 578
    assert estimate_image_tokens(3840, 2160) == 4838
    assert DEFAULT_SINGLE_MAX_EDGE == 1280 and DEFAULT_SINGLE_CROP_MAX_EDGE == 1568
    _old_scale = os.environ.get("VLM_WATCH_IMAGE_ESTIMATE_SCALE")
    os.environ["VLM_WATCH_IMAGE_ESTIMATE_SCALE"] = "1.1"
    try:
        assert image_estimate_scale() == 1.1 and estimate_image_tokens(798, 450) == 244
    finally:
        if _old_scale is None:
            os.environ.pop("VLM_WATCH_IMAGE_ESTIMATE_SCALE", None)
        else:
            os.environ["VLM_WATCH_IMAGE_ESTIMATE_SCALE"] = _old_scale
    assert auto_quality_for({"ratio": 0.6, "heavy": True}, True, None,
                            {"mean": 40, "active_ratio": 0.9})[0] == "eco"
    assert auto_quality_for({"ratio": 0.0, "heavy": False}, True, None,
                            {"mean": 35, "active_ratio": 0.6})[0] == "standard"
    assert auto_quality_for({"ratio": 0.0, "heavy": False}, True, None,
                            {"mean": 12, "active_ratio": 0.3})[0] == "low"
    assert auto_quality_for({"ratio": 0.0, "heavy": False}, True, None,
                            {"mean": 2, "active_ratio": 0.0})[0] == "eco"
    assert auto_quality_for({"ratio": 0.0, "heavy": False}, False, None,
                            {"mean": 2, "active_ratio": 0.0})[0] == "low"
    assert quality_cost_per_frame("eco") < quality_cost_per_frame("overview") < quality_cost_per_frame("high")
    assert quality_for_tokens_per_frame(25)[0] == "overview"
    assert quality_for_tokens_per_frame(14)[0] == "eco" and quality_for_tokens_per_frame(5)[0] == "eco"
    assert layout_for_count("eco", "normal", 16)[:2] == (4, 4)
    assert tokens_for_layout("eco", 4, 4, 199, 112) == 222
    assert tokens_for_layout("standard", 3, 2, 350, 300) == 392
    assert default_max_frames_for_quality("eco") == 80 and default_max_frames_for_quality("low") == 16
    assert default_max_frames_for_quality("standard") == 12 and default_max_frames_for_quality("high") == 12
    assert default_max_frames_for_quality("ultra") == 8 and default_max_frames_for_quality("overview") == 9
    assert default_max_frames_for_quality("high", "scene") == 2 and default_max_frames_for_quality("eco", "scene") == 5
    assert _json_text({"ok": True, "budget_remaining": 12}, compact=True, fields="ok") == '{"ok":true,"budget_remaining":12}'
    assert _json_text({"ok": True, "budget_remaining": None}, compact=True, fields="ok") == '{"ok":true}'
    assert _json_text({"ok": True, "budget_remaining": None, "budget_expired": True}, compact=True, fields="ok") == '{"ok":true,"budget_expired":true}'
    assert tile_font_size(150) == 16 and tile_font_size(450) == 36
    _led23 = _new_budget_ledger(500)
    _ledger_record(_led23, "frames", 100, 50, extra={"frames": 1})
    assert _ledger_remaining(_led23) == 350 and _led23["spent_total"] == 150
    _ledger_record(_led23, "zoom", 30, 20)
    assert _ledger_remaining(_led23) == 300 and len(_led23["operations"]) == 2
    with tempfile.TemporaryDirectory(prefix="vlm_watch_selftest_") as _td23:
        _p23 = Path(_td23)
        _save_budget_ledger(_p23, _led23)
        _l23b = _load_budget_ledger(_p23)
        assert _l23b["spent_total"] == 200 and _ledger_remaining(_l23b) == 300
        assert _l23b["scope"] == BUDGET_SCOPE and _l23b["estimated"] is True and _l23b["budget_expires_at"]
    with tempfile.TemporaryDirectory(prefix="vlm_watch_selftest_") as _td32:
        _p32 = Path(_td32)
        # 独立命令单次预算：--fields 自动保留 budget_remaining；账本落盘不残留预算
        _rc32, _txt32, _obj32, _tok32, _rem32, _err32 = _ledger_json_output(
            {"ok": True, "data": {"x": 1}}, compact=True, fields="ok", ledger_dir=_p32,
            budget_arg=300, shared_budget=False, cmd="standalone")
        assert _rc32 == 0 and _err32 is None and "budget_remaining" in _txt32
        assert _obj32["scope"] == BUDGET_SCOPE and _obj32["estimated"] is True
        assert _rem32 is not None and 0 <= _rem32 < 300 and _obj32["budget_remaining"] == _rem32
        _saved32 = json.loads((_p32 / LEDGER_NAME).read_text(encoding="utf-8"))
        assert _saved32["budget"] is None and _saved32["remaining"] is None
        _rc32b, _txt32b, _obj32b, _tok32b, _rem32b, _err32b = _ledger_json_output(
            {"ok": True}, compact=True, ledger_dir=_p32, shared_budget=False, cmd="standalone2")
        assert _rc32b == 0 and _err32b is None and _rem32b is None and _obj32b["budget_remaining"] is None
        # 无预算时 --fields ok 不再附加 budget_remaining:null（如 {"ok":true} 约 4 tokens）
        _rc32bf, _txt32bf, _obj32bf, _tok32bf, _rem32bf, _err32bf = _ledger_json_output(
            {"ok": True}, compact=True, fields="ok", ledger_dir=_p32, shared_budget=False, cmd="standalone-fields")
        assert _rc32bf == 0 and _txt32bf == '{"ok":true}', _txt32bf
        # 共享账本：已有进行中预算时显式预算不静默重置（较小/相同报错；更大值提高总上限保留已花）
        _p32s = _p32 / "shared"
        _r1, _t1, _o1, _k1, _rem1, _e1 = _ledger_json_output(
            {"ok": True, "v": 1}, compact=True, ledger_dir=_p32s, budget_arg=300,
            shared_budget=True, cmd="a")
        _r2, _t2, _o2, _k2, _rem2, _e2 = _ledger_json_output(
            {"ok": True, "v": 2}, compact=True, ledger_dir=_p32s, shared_budget=True, cmd="b")
        assert _r1 == 0 and _r2 == 0 and _e1 is None and _e2 is None and _rem2 is not None and _rem2 < _rem1
        _spent_before = int(_load_budget_ledger(_p32s)["spent_total"])
        _conflict = None
        try:
            _ledger_json_output({"ok": True, "v": 3}, compact=True, ledger_dir=_p32s,
                                budget_arg=300, shared_budget=True, cmd="conflict")
        except BudgetCycleError as _e33:
            _conflict = str(_e33)
        assert _conflict and "已有进行中预算" in _conflict and "--reset-budget" in _conflict
        assert int(_load_budget_ledger(_p32s)["spent_total"]) == _spent_before
        _r4, _t4, _o4, _k4, _rem4, _e4 = _ledger_json_output(
            {"ok": True, "v": 4}, compact=True, ledger_dir=_p32s, budget_arg=600,
            shared_budget=True, cmd="topup")
        _led_top = _load_budget_ledger(_p32s)
        assert _r4 == 0 and _e4 is None and _led_top["budget"] == 600
        assert int(_led_top["spent_total"]) >= _spent_before and _rem4 is not None and _rem4 > _rem2
        _r5, _t5, _o5, _k5, _rem5, _e5 = _ledger_json_output(
            {"ok": True, "v": 1}, compact=True, ledger_dir=_p32s, budget_arg=300,
            reset_budget=True, shared_budget=True, cmd="reset")
        assert _r5 == 0 and _e5 is None and _rem5 == _rem1
        # TTL：记账滑动顺延；过期后输出 budget_expired + 提示行，预算置空
        _ttl_led = _new_budget_ledger(300)
        _ttl_led["budget_expires_at"] = time.time() + 100
        _old_exp = _ttl_led["budget_expires_at"]
        _ledger_record(_ttl_led, "touch", 10, 5)
        assert _ttl_led["budget_expires_at"] > _old_exp + 3600
        _exp32 = _new_budget_ledger(300)
        _exp32["budget_expires_at"] = time.time() - 1
        _save_budget_ledger(_p32s, _exp32)
        _lexp32 = _load_budget_ledger(_p32s)
        assert _lexp32["budget"] is None and _ledger_remaining(_lexp32) is None and _lexp32.get("budget_expired") is True
        _rexp, _texp, _oexp, _kexp, _remexp, _eexp = _ledger_json_output(
            {"ok": True}, compact=True, fields="ok", ledger_dir=_p32s, shared_budget=True, cmd="after-expire")
        assert _rexp == 0 and _eexp is None and _oexp.get("budget_expired") is True and _remexp is None
        assert "budget_expired" in _texp and "budget_remaining" not in _texp, _texp
        _saved_exp = json.loads((_p32s / LEDGER_NAME).read_text(encoding="utf-8"))
        assert "budget_expired" not in _saved_exp
        _lrst, _rrst = _ledger_load_for_command(_p32s, None, shared_budget=True, reset_budget=True)
        assert _rrst is None and _lrst["spent_total"] == 0
        # commit=False 只预检不落盘
        _p32p = _p32 / "preflight"
        _rp32, _tp32, _op32, _kp32, _rmp32, _ep32 = _ledger_json_output(
            {"ok": True, "data": "x" * 1000}, compact=True, ledger_dir=_p32p,
            budget_arg=1, shared_budget=True, commit=False, cmd="pre")
        assert _rp32 == 2 and _ep32 and not (_p32p / LEDGER_NAME).exists()
    _cands23 = [{"t": round(i * 1.0, 2), "kind": ("start" if i == 0 else ("cut" if i == 50 else "floor")),
                 "score": (40.0 if i == 50 else 0.0)} for i in range(100)]
    _info23 = information_sample_cands(_cands23, 9, duration=100.0)
    assert len(_info23) == 9 and _info23[0]["t"] == 0.0 and any(abs(c["t"] - 50.0) < 1e-6 for c in _info23), _info23
    _pf23, _ps23 = plan_sheets_meta(_cands23[:16], "eco", "normal", 1, 1)
    assert len(_pf23) == 16 and len(_ps23) == 1 and _ps23[0]["tokens_est"] == 222
    _pf23b, _ps23b = plan_sheets_meta(_cands23[:17], "eco", "normal", 1, 1)
    assert len(_pf23b) == 17 and len(_ps23b) == 2
    assert _parse_time_range_spec("01:00-02:00") == (60.0, 120.0)
    assert _parse_time_range_spec("70-150") == (70.0, 150.0)
    _tr23 = [{"start": 0, "end": 2, "text": "开场介绍"}, {"start": 3, "end": 5, "text": "这里是关键步骤"},
             {"start": 6, "end": 8, "text": "更多说明"}, {"start": 9, "end": 11, "text": "结尾总结"}]
    _selg = _slice_transcript_segs(_tr23, argparse.Namespace(grep="关键", around=None, window=30.0, range_spec=None))
    assert len(_selg) == 1 and _selg[0]["start"] == 3
    _sela = _slice_transcript_segs(_tr23, argparse.Namespace(grep=None, around="00:07", window=1.0, range_spec=None))
    assert len(_sela) == 1 and _sela[0]["start"] == 6
    _selr = _slice_transcript_segs(_tr23, argparse.Namespace(grep=None, around=None, window=30.0, range_spec="01-04"))
    assert len(_selr) == 2
    _sl23, _trunc23 = _transcript_slice_lines(_tr23, 12)
    assert _trunc23 and len(_sl23) == 1
    assert _range_times(0.0, 100.0, 2.0, 12)[0] == 0.0 and _range_times(0.0, 100.0, 2.0, 12)[-1] == 100.0
    assert len(_range_times(0.0, 100.0, 2.0, 12)) == 12
    _pc23 = _plan_single_frame(1920, 1080, "0.25,0.25,0.5,0.5", 0)
    assert (_pc23["crop_x"], _pc23["crop_y"], _pc23["width"], _pc23["height"]) == (480, 270, 960, 540), _pc23
    assert _pc23["tokens_est_image"] == 314
    _pe23 = _plan_single_frame(3840, 2160, None, 1568)
    assert (_pe23["width"], _pe23["height"]) == (1568, 882) and _pe23["tokens_est_image"] == 821, _pe23
    _pe1280 = _plan_single_frame(1920, 1080, None, 1280)
    assert (_pe1280["width"], _pe1280["height"]) == (1280, 720) and _pe1280["tokens_est_image"] == 578, _pe1280
    _pe0 = _plan_single_frame(3840, 2160, None, 0)
    assert (_pe0["width"], _pe0["height"]) == (3840, 2160)
    _min23 = render_manifest_txt(m22, "minimal")
    assert "# VLM Watch 清单（minimal）" in _min23 and "台词/字幕: 2 段" in _min23 and "#1 00:01.0" in _min23
    assert "拼图" not in _min23 and "第一句测试台词" not in _min23, _min23
    m23nt = dict(m22)
    m23nt["config"] = dict(m22["config"], include_danmaku=False, include_timeline=False,
                           merged_total=2, subtitle_updates_total=3)
    _br23 = render_manifest_txt(m23nt, "brief")
    assert "时间线未生成" in _br23 and "弹幕" not in _br23, _br23
    _ap23 = build_parser()
    _a23p = _ap23.parse_args(["frames", "v.mp4", "--profile", "qa", "--with-danmaku", "--dry-run", "--manifest", "minimal"])
    assert _a23p.profile == "qa" and _a23p.with_danmaku is True and _a23p.dry_run is True and _a23p.manifest == "minimal"
    _a23r = _ap23.parse_args(["range", "v.mp4", "--start", "0", "--end", "10", "--max-sheets", "2",
                              "--token-budget", "500", "--dry-run"])
    assert _a23r.max_sheets == 2 and _a23r.token_budget == 500 and _a23r.dry_run is True
    _a23f = _ap23.parse_args(["zoom", "v.mp4", "1", "--crop", "0.25,0.2,0.5,0.5", "--max-edge", "1280", "--dry-run"])
    assert _a23f.crop == "0.25,0.2,0.5,0.5" and _a23f.max_edge == 1280 and _a23f.dry_run is True
    _a23t = _ap23.parse_args(["transcript", "v.mp4", "--grep", "关键", "--around", "1:00", "--window", "10",
                              "--range", "00:50-01:10", "--max-chars", "300"])
    assert _a23t.grep == "关键" and _a23t.window == 10.0 and _a23t.range_spec == "00:50-01:10" and _a23t.max_chars == 300
    _a23e = _ap23.parse_args(["frame", "v.mp4", "1:00", "--estimate", "--max-edge", "0"])
    assert _a23e.dry_run is True and _a23e.max_edge == 0
    _a23rb = _ap23.parse_args(["files", "--reset-budget"])
    assert _a23rb.reset_budget is True and _a23rb.token_budget is None
    _a23r2 = _ap23.parse_args(["range", "v.mp4", "--start", "0", "--end", "10", "--reset-budget"])
    assert _a23r2.reset_budget is True
    _a23f2 = _ap23.parse_args(["zoom", "v.mp4", "1", "--reset-budget"])
    assert _a23f2.reset_budget is True
    _a23fr2 = _ap23.parse_args(["frames", "v.mp4", "--reset-budget"])
    assert _a23fr2.reset_budget is True
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="auto", min_gap=None, scene_cut_gap=None,
                                                 quality="high", profile=None, tokens_per_frame=20))
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="auto", min_gap=None, scene_cut_gap=None,
                                                 quality="high", profile="summary", tokens_per_frame=None))
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="auto", min_gap=None, scene_cut_gap=None,
                                                 quality="auto", profile="qa", tokens_per_frame=20))
    assert _validate_cli_args(argparse.Namespace(cmd="frames", preset="auto", min_gap=None, scene_cut_gap=None,
                                                 quality="auto", profile="qa", tokens_per_frame=None)) is None
    assert _validate_cli_args(argparse.Namespace(cmd="transcript", window=-1, max_chars=10))
    assert _validate_cli_args(argparse.Namespace(cmd="transcript", window=30, max_chars=-1))
    _ver_path = Path(__file__).resolve().parents[3] / "VERSION"
    if (Path(__file__).resolve().parents[3] / "plugin.json").is_file() and _ver_path.is_file():
        assert PLUGIN_VERSION == _ver_path.read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", PLUGIN_VERSION)
    _root_help = build_parser().format_help()
    assert "_qr-daemon" not in _root_help and "==SUPPRESS==" not in _root_help
    _ap_b12 = build_parser()
    _a12d = _ap_b12.parse_args(["bili", "BV1TEST"])
    assert _a12d.max_height is None and _a12d.video_codec == "hevc" and _a12d.audio_quality == 64
    _a12o = _ap_b12.parse_args(["bili", "BV1TEST", "--resolution", "480", "--video-codec", "avc", "--audio-quality", "132"])
    assert _a12o.max_height == 480 and _a12o.video_codec == "avc" and _a12o.audio_quality == 132
    _a12h = _ap_b12.parse_args(["bili", "BV1TEST", "--max-height", "1080"])
    assert _a12h.max_height == 1080
    _ap29 = build_parser()
    _a29s = _ap29.parse_args(["bili-ro", "search", "编程", "--type", "video", "--from", "2026-01-01",
                              "--to", "2026-12-31", "--min-duration", "1:00", "--max-duration", "600",
                              "--order", "click", "--limit", "10"])
    assert _a29s.date_from == "2026-01-01" and _a29s.date_to == "2026-12-31", _a29s
    assert _a29s.min_duration == "1:00" and _a29s.max_duration == "600" and _a29s.order == "click"
    _a29op = _ap29.parse_args(["bili-ro", "opus", "1282024399080259608", "--images", "1,3-4",
                               "--comments", "5", "--comment-sort", "time"])
    assert _a29op.images == "1,3-4" and _a29op.comments == 5 and _a29op.comment_sort == "time"
    _a29ar = _ap29.parse_args(["bili-ro", "article", "cv12345", "--images", "all", "--max-chars", "0"])
    assert _a29ar.images == "all" and _a29ar.max_chars == 0
    _a29h = _ap29.parse_args(["bili-ro", "hot", "--limit", "5"])
    assert _a29h.limit == 5
    _a29r = _ap29.parse_args(["bili-ro", "recommend", "--fresh-idx", "3", "--limit", "8"])
    assert _a29r.fresh_idx == 3 and _a29r.limit == 8
    _a29rel = _ap29.parse_args(["bili-ro", "related", "BV1TEST00009", "--limit", "5"])
    assert _a29rel.target == "BV1TEST00009" and _a29rel.limit == 5
    _a29v = _ap29.parse_args(["bili-ro", "video", "BV1TEST00009", "--cover-out", "cover.jpg", "--no-cover"])
    assert _a29v.cover_out == "cover.jpg" and _a29v.no_cover is True
    _a210v = _ap29.parse_args(["bili-ro", "video", "BV1TEST00009", "--comment-media-out", "dir",
                               "--no-comment-media", "--gif-frames", "4"])
    assert _a210v.comment_media_out == "dir" and _a210v.no_comment_media is True and _a210v.gif_frames == 4
    for _a210c in (["opus", "123"], ["article", "cv12345"], ["comment-replies", "BV1TEST00009", "--rpid", "1"]):
        _a210p = _ap29.parse_args(["bili-ro", *_a210c, "--no-comment-media", "--gif-frames", "2"])
        assert _a210p.no_comment_media is True and _a210p.gif_frames == 2, _a210p
    # Token 比例 / 档位表 / 解锁阈值 / 补帧计划 / 文字稿预算与轮转 / 自定义放行与确认
    assert _text_token_units(" ") == 0.25 and _text_token_units("中") == 0.9
    assert _text_token_units("，") == 1.0 and _text_token_units("a") == 0.25 and _text_token_units("7") == 0.3
    assert _text_token_units("!") == 0.75 and _text_token_units("😀") == 1.5
    assert estimate_text_tokens("") == 0 and estimate_text_tokens("你好") == 2
    assert estimate_text_tokens("a b") == 1 and estimate_text_tokens("123") == 1
    assert estimate_text_tokens("中文，a1") == 4 and estimate_text_tokens("😀") == 2
    assert TIER_TABLE["minimum"]["pages"] == 0 and TIER_TABLE["minimum"]["text_chars"] == 512
    assert TIER_TABLE["low"]["pages"] == 1 and TIER_TABLE["low"]["text_chars"] == 512
    assert TIER_TABLE["medium"]["pages"] == 3 and TIER_TABLE["medium"]["text_chars"] == 1024
    assert TIER_TABLE["high"]["pages"] == 6 and TIER_TABLE["high"]["text_chars"] == 1024
    assert TIER_TABLE["max"]["pages"] == 9 and TIER_TABLE["max"]["text_chars"] == 1024
    assert all(TIER_TABLE[t]["landscape"] == (2, 2) and TIER_TABLE[t]["portrait"] == (3, 3) for t in TIER_TABLE)

    def _tier_ns(**kw):
        base = dict(tier=None, sheets=None, grid=None, sheet_size=None, text_budget=None,
                    sample_interval=None, range_spec=None, confirm_tier=False, confirm_advanced=False)
        base.update(kw)
        return argparse.Namespace(**base)

    _c = _tier_resolve_config(_tier_ns(), portrait=False)
    assert _c["tier"] == "low" and (_c["cols"], _c["rows"], _c["pages"]) == (2, 2, 1) and _c["text_budget"] == 512 and _c["sample_interval"] == 5.0
    _c = _tier_resolve_config(_tier_ns(tier="低"), portrait=True)
    assert _c["tier"] == "low" and (_c["cols"], _c["rows"], _c["pages"]) == (3, 3, 1)
    _c = _tier_resolve_config(_tier_ns(tier="中"), portrait=False)
    assert _c["tier"] == "medium" and _c["pages"] == 3 and _c["text_budget"] == 1024
    _c = _tier_resolve_config(_tier_ns(tier="high"), portrait=False)
    assert _c["tier"] == "high" and _c["pages"] == 6 and _c["text_budget"] == 1024
    _c = _tier_resolve_config(_tier_ns(tier="max"), portrait=True)
    assert _c["tier"] == "max" and _c["pages"] == 9 and _c["text_budget"] == 1024
    _c = _tier_resolve_config(_tier_ns(sheets=2), portrait=False)
    assert _c["custom"] and _c["pages"] == 2 and _c["blocked"] is None
    _c = _tier_resolve_config(_tier_ns(tier="custom", sheets=12, grid="3x3", sheet_size="1080p",
                                       text_budget=2048, sample_interval=30), portrait=False)
    assert _c["blocked"] is None and not _c["advanced_reasons"] and (_c["cols"], _c["rows"]) == (3, 3)
    _c = _tier_resolve_config(_tier_ns(tier="custom", sheets=13, grid="4x3", sheet_size="2160p",
                                       text_budget=2049, sample_interval=0.5), portrait=False)
    assert _c["blocked"]["code"] == "advanced_confirmation_required" and len(_c["blocked"]["reasons"]) == 5, _c
    _c = _tier_resolve_config(_tier_ns(tier="custom", sheets=13, grid="4x3", sheet_size="2160p",
                                       text_budget=2049, sample_interval=0.5, confirm_advanced=True), portrait=False)
    assert _c["blocked"] is None and len(_c["advanced_reasons"]) == 5 and _c["pages"] == 13
    for _bad in (dict(tier="low", sheets=2), dict(tier="custom", sheets=-1), dict(tier="custom", grid="0x2"),
                 dict(tier="custom", grid="abc"), dict(tier="custom", sheet_size="0x1080"),
                 dict(tier="custom", text_budget=-1), dict(tier="custom", sample_interval=0),
                 dict(tier="custom", sample_interval=float("nan"))):
        try:
            _tier_resolve_config(_tier_ns(**_bad), portrait=False)
            raise AssertionError(f"应拒绝非法配置: {_bad}")
        except TierConfigError:
            pass
    assert _tier_parse_grid(" 3 × 2 ") == (3, 2) and _tier_parse_sheet_size("1080p") == ("p", 1080)
    assert _tier_parse_sheet_size("1920x1080") == ("wxh", (1920, 1080))
    assert _tier_sheet_dims(("p", 1080), False) == (1920, 1080) and _tier_sheet_dims(("p", 1080), True) == (1080, 1920)
    assert _tier_sheet_dims(("p", 720), False) == (1280, 720)
    for _dur, _port, _exp in ((20, False, "low"), (20.01, False, "medium"), (60, False, "medium"),
                              (60.01, False, "high"), (120, False, "high"), (120.01, False, "max"),
                              (45, True, "low"), (45.01, True, "medium"), (135, True, "medium"),
                              (135.01, True, "high"), (270, True, "high"), (270.01, True, "max")):
        assert _tier_max_feasible(_dur, _port)[0] == _exp, (_dur, _port, _tier_max_feasible(_dur, _port))
    assert _tier_fixed_unlock_hint("low", 1.0, False) is None
    assert _tier_fixed_unlock_hint("minimum", 1.0, False) is None
    assert _tier_fixed_unlock_hint("medium", 30.0, False) is None
    _h = _tier_fixed_unlock_hint("high", 30.0, False)
    assert _h and _h["code"] == "tier_locked" and _h["max_feasible_tier"] == "medium" and _h["estimated_frames"] == 24
    assert "--confirm-tier" in _h["hint"]
    assert _tier_fixed_unlock_hint("medium", 20.0, False)["code"] == "tier_locked"
    assert _tier_fixed_unlock_hint("max", 120.0, False)["max_feasible_tier"] == "high"
    assert _tier_fixed_unlock_hint("high", 120.0, False) is None
    _pt, _st = _tier_plan_times(0, 30, 5, 12)
    assert len(_pt) == 12 and _st["base_count"] == 6 and _st["fill_count"] == 6 and not _st["reduced"], _st
    assert [x["t"] for x in _pt] == sorted(x["t"] for x in _pt) and len({x["t"] for x in _pt}) == 12
    assert sum(1 for x in _pt if x["kind"] == "fill") == 6 and all(0 <= x["t"] <= 30 for x in _pt)
    _pt5, _st5 = _tier_plan_times(0, 30, 5, 5)
    assert len(_pt5) == 5 and _st5["fill_count"] == 0 and all(x["kind"] == "sample" for x in _pt5)
    _pt2, _st2 = _tier_plan_times(10, 12, 5, 9)
    assert len(_pt2) == 9 and _st2["fill_count"] == 8 and all(10 <= x["t"] <= 12 for x in _pt2), (_pt2, _st2)
    _pt1, _st1 = _tier_plan_times(10, 11, 5, 12)
    assert _st1["reduced"] and len(_pt1) < 12 and len({x["t"] for x in _pt1}) == len(_pt1), (_pt1, _st1)
    assert all(10 <= x["t"] <= 11 for x in _pt1)
    assert _tier_adaptive_grid(3, 2, 2, 16 / 9) == (3, 1) and _tier_adaptive_grid(1, 2, 2, 16 / 9) == (1, 1)
    assert _tier_adaptive_grid(5, 3, 3, 16 / 9) != (3, 3)  # 末页不足时不保留黑格
    assert _tier_partial_tile_dims(3, 1, 1920, 1080, False) == (640, 360)
    assert _tier_partial_tile_dims(3, 1, 1080, 1920, True) == (360, 640)
    assert _tier_partial_tile_dims(2, 4, 1080, 1920, True) == (270, 480)

    _meta_t = {"title": "测试标题", "bvid": "BV1TEST", "owner_name": "测试UP", "owner_uid": "12345",
               "pubdate": 1766361600, "view": 1000, "stat_danmaku": 12, "like": 100, "coin": 20,
               "favorite": 30, "share": 4, "reply": 5, "desc": "测试简介", "tags": ["标签A", "标签B"]}
    _comments_t = [{"name": f"用户{i}", "uid": 100 + i, "content": f"评论内容{i}"} for i in range(1, 7)]
    _dm_t = [{"t": 9.7, "mode": 1, "color": 16777215, "text": "VIP弹幕", "dmid": "1", "vip_colorful": True},
             {"t": 9.8, "mode": 5, "color": 16777215, "text": "顶部固定弹幕", "dmid": "2"},
             {"t": 9.9, "mode": 1, "color": 16711680, "text": "红色弹幕", "dmid": "3"},
             {"t": 10.0, "mode": 1, "color": 16777215, "text": "白色不要", "dmid": "4"},
             {"t": 100.0, "mode": 1, "color": 255, "text": "远处不要", "dmid": "5"}]
    _frames_t = [{"t": 10.0, "kind": "sample"}]
    _dc = _tier_danmaku_candidates(_dm_t, _frames_t)
    assert [c["text"] for c in _dc] == ["VIP弹幕", "顶部固定弹幕", "红色弹幕"], _dc
    assert _dc[0]["vip"] and _dc[1]["pinned"] and not _dc[0]["pinned"]
    _r = build_tier_summary_text(_meta_t, "v", _frames_t, _dm_t, 2000, comments=_comments_t)
    _txt = _r["text"]
    assert _r["stats"]["comments_included"] == 6 and _r["stats"]["danmaku_included"] == 3
    assert _r["stats"]["danmaku_candidates"] == 3 and _r["stats"]["comments_candidates"] == 6
    assert _txt.index("评论 @用户1") < _txt.index("评论 @用户3") < _txt.index("VIP弹幕") < _txt.index("评论 @用户4"), _txt
    assert _txt.index("VIP弹幕") < _txt.index("顶部固定弹幕") < _txt.index("红色弹幕")
    assert "白色不要" not in _txt and "远处不要" not in _txt and len(_txt) <= 2000
    _r_cold = build_tier_summary_text(_meta_t, "v", [], [], 2000)
    assert "额外内容: 无（评论 0 条、弹幕 0 条）" in _r_cold["text"] and _r_cold["stats"]["extra_status"] == "none_noted"
    _r_zero = build_tier_summary_text(_meta_t, "v", _frames_t, _dm_t, 0, comments=_comments_t)
    assert _r_zero["text"] == "" and _r_zero["stats"]["extra_status"] == "budget_zero"
    _meta_long = dict(_meta_t, desc="很长的简介内容" * 8, tags=["标签一", "标签二", "标签三"])
    _r_full = build_tier_summary_text(_meta_long, "v", [], [], 5000)
    _full_mand = _r_full["stats"]["mandatory_chars"]
    _r_desc = build_tier_summary_text(dict(_meta_long, tags=[]), "v", [], [], 5000)
    _desc_mand = _r_desc["stats"]["mandatory_chars"]
    _r_noroom = build_tier_summary_text(_meta_long, "v", [], [], _full_mand, comments=_comments_t)
    assert _r_noroom["stats"]["mandatory_chars"] == _full_mand and _r_noroom["stats"]["comments_included"] == 0
    assert _r_noroom["stats"]["extra_status"] == "skipped" and "额外内容: 无" not in _r_noroom["text"]
    _r_tagdrop = build_tier_summary_text(_meta_long, "v", [], [], _desc_mand, comments=_comments_t)
    assert _r_tagdrop["stats"]["tags_dropped"] and not _r_tagdrop["stats"]["desc_truncated"]
    assert "标签:" not in _r_tagdrop["text"] and "简介:" in _r_tagdrop["text"] and _r_tagdrop["stats"]["extra_status"] == "skipped"
    assert len(_r_tagdrop["text"]) <= _desc_mand
    _r_cut = build_tier_summary_text(_meta_long, "v", [], [], _desc_mand - 5, comments=_comments_t)
    assert _r_cut["stats"]["desc_truncated"] and _r_cut["stats"]["tags_dropped"] and len(_r_cut["text"]) <= _desc_mand - 5
    assert _r_cut["stats"]["comments_included"] == 0 and "标签:" not in _r_cut["text"]
    _r_over = build_tier_summary_text(_meta_long, "v", [], [], 60, comments=_comments_t)
    assert _r_over["stats"]["text_over_budget"] and _r_over["stats"]["comments_included"] == 0
    assert len(_r_over["text"]) > 60 and "标题:" in _r_over["text"] and "简介:" not in _r_over["text"] and "标签:" not in _r_over["text"]
    _orig_api = globals()["_bili_api"]
    try:
        def _fake_api(url, params=None, cookie=None):
            return {"replies": [
                {"rpid": 1, "like": 5, "content": {"message": "纯文本"}, "member": {"mid": 1, "uname": "甲"}},
                {"rpid": 2, "like": 99, "content": {"message": "带图", "pictures": [{"img_src": "x"}]}, "member": {"mid": 2, "uname": "乙"}},
                {"rpid": 3, "like": 10, "content": {"message": " 多  空格\n换行 "}, "member": {"mid": 3, "uname": "丙"}},
            ]}
        globals()["_bili_api"] = _fake_api
        _hc = bili_fetch_hot_comments(1, limit=10)
    finally:
        globals()["_bili_api"] = _orig_api
    assert [c["rpid"] for c in _hc] == [3, 1] and _hc[0]["content"] == "多 空格 换行", _hc
    _ap213 = build_parser()
    _d213 = _ap213.parse_args(["bili", "BV1TEST"])
    assert _d213.tier is None and _is_tier_mode(_d213), _d213
    assert not _is_tier_mode(_ap213.parse_args(["bili", "BV1TEST", "--profile", "qa"]))
    assert _is_tier_mode(_ap213.parse_args(["bili", "BV1TEST", "--tier", "high"]))
    _h213 = _ap213.parse_args(["frames", "v.mp4", "--tier", "custom", "--sheets", "2", "--grid", "2x2",
                               "--sheet-size", "720p", "--text-budget", "600", "--sample-interval", "5",
                               "--range", "00:00:10-00:00:20", "--confirm-tier", "--confirm-advanced"])
    assert _h213.tier == "custom" and _h213.sheets == 2 and _h213.grid == "2x2" and _h213.range_spec == "00:00:10-00:00:20"
    assert _h213.confirm_tier and _h213.confirm_advanced and _h213.sample_interval == 5.0
    assert SUMMARY_DEFAULT_BUDGET == 1200
    # 统一缓存目录 / 原始数据共享 / 目录级登记 / 配额 / comments_raw
    assert _ap213.parse_args(["bili", "BV1TEST", "--refresh-data"]).refresh_data is True
    _old_h215 = _os2.environ.get("VLM_WATCH_HOME")
    _old_q215 = _os2.environ.get("VLM_WATCH_CACHE_MAX_MB")
    _old_cwd215 = os.getcwd()
    try:
        _td215 = tempfile.mkdtemp(prefix="vlm_watch_selftest_")
        _os2.environ["VLM_WATCH_HOME"] = _td215
        _os2.environ.pop("VLM_WATCH_CACHE_MAX_MB", None)
        os.chdir(_td215)
        _h215 = Path(_td215)
        if _h215:
            _rd = bili_raw_cache_dir("BV1TEST", 1)
            assert _rd.resolve() == (_h215 / "cache" / "bili" / "BV1TEST_p1").resolve(), _rd
            _rm = {"bvid": "BV1TEST", "aid": 1, "cid": 2, "page": 1, "pages": 2,
                   "url": "https://www.bilibili.com/video/BV1TEST?p=1", "start_sec": None}
            _bili_raw_write_meta(_rm)
            _rm2 = _bili_raw_read_meta("BV1TEST", 1)
            assert _rm2 and _rm2["cid"] == 2 and _bili_raw_read_meta("BV1TEST", 2) is None
            _rm3 = _bili_refresh_loaded_meta(_rm2, "BV1TEST?t=12", 12.0)
            assert _rm3["start_sec"] == 12.0 and "t=12" in _rm3["url"]
            _out215 = _h215 / "out_p2"
            _out215.mkdir()
            (_out215 / "manifest.json").write_text(json.dumps({"mode": "tier", "bilibili": {"bvid": "BV1TEST", "page": 2}}), encoding="utf-8")
            assert _bili_out_page_hint(_out215, {"bvid": "BV1TEST", "page": None}) == 2
            # 目录级登记：逐文件写缓存只登记到唯一缓存根
            _cf = _h215 / "cache" / "media" / "comments" / "BV1" / "1" / "a.jpg"
            _cf.parent.mkdir(parents=True)
            _cf.write_bytes(b"x")
            register_artifact(_cf, category="cache", kind="file", command="bili")
            _re215 = _load_artifact_registry()["entries"]
            assert any(e["path"] == str((_h215 / "cache" / "media").resolve()) and e["category"] == "cache" for e in _re215), _re215
            # 旧逐文件登记自动折叠为目录条目
            _oldf = _h215 / "comments" / "BV2" / "a.jpg"
            _oldf.parent.mkdir(parents=True)
            _oldf.write_bytes(b"y")
            _save_artifact_registry({"entries": [{"id": _artifact_id(_oldf), "path": str(_oldf), "kind": "file",
                                                   "category": "cache", "managed": True, "created_at": 1,
                                                   "updated_at": 2, "last_used_at": 2, "last_command": "old"}],
                                     "cwd_roots": []})
            _re215b = _load_artifact_registry()["entries"]
            assert len(_re215b) == 1 and _re215b[0]["path"] == str((_h215 / "comments").resolve()) and _re215b[0]["kind"] == "dir", _re215b
            # 配额 LRU：保护当前文件
            _vdir = _h215 / "cache" / "videos"
            _vdir.mkdir(parents=True)
            _f_old = _vdir / "old.mp4"; _f_old.write_bytes(b"a" * 800); _os2.utime(_f_old, (100, 100))
            _f_keep = _vdir / "keep.mp4"; _f_keep.write_bytes(b"b" * 800); _os2.utime(_f_keep, (200, 200))
            _os2.environ["VLM_WATCH_CACHE_MAX_MB"] = str(1700 / (1024 * 1024))
            _q215 = enforce_cache_quota(protect={str(_f_keep)})
            assert _q215["enabled"] and _q215["removed_files"] == 1 and not _f_old.exists() and _f_keep.exists(), _q215
            _os2.environ.pop("VLM_WATCH_CACHE_MAX_MB", None)
            # comments_raw：保留带图标记缓存，采样输出过滤，二次命中不请求 API
            _orig_raw215 = globals()["_bili_api"]
            _calls215 = []
            try:
                def _fake_raw215(url, params=None, cookie=None):
                    _calls215.append(url)
                    return {"replies": [
                        {"rpid": 1, "like": 9, "content": {"message": "纯文本"}, "member": {"mid": 1, "uname": "甲"}},
                        {"rpid": 2, "like": 99, "content": {"message": "带图", "pictures": [{"img_src": "x"}]}, "member": {"mid": 2, "uname": "乙"}},
                    ]}
                globals()["_bili_api"] = _fake_raw215
                _cmd1, _src1 = bili_load_hot_comments(1, _rd, limit=10)
                _cmd2, _src2 = bili_load_hot_comments(1, _rd, limit=10)
            finally:
                globals()["_bili_api"] = _orig_raw215
            assert _src1 == "api" and _src2 == "cache" and len(_calls215) == 1
            assert [c["rpid"] for c in _cmd1] == [1] and [c["rpid"] for c in _cmd2] == [1]
            _raw215 = json.loads((_rd / "comments_raw.json").read_text(encoding="utf-8"))
            assert len(_raw215["replies"]) == 2 and any(r["has_picture"] for r in _raw215["replies"])
            # 档位字幕读取（共享 subtitle.srt）
            _srt215 = _rd / "subtitle.srt"
            _srt215.write_text("1\n00:00:00,000 --> 00:00:02,000\n共享字幕\n", encoding="utf-8")
            _segs215, _tsrc215 = _tier_bili_transcript({"subtitle": {"available": True, "file": str(_srt215)}}, None, None, _out215)
            assert _tsrc215 == "bilibili-ai" and _segs215 and "共享字幕" in _segs215[0]["text"]
            # mcp-runs 默认输出按 cache 归类
            _mo = _h215 / "mcp-runs" / "BV1TEST_p1"; _mo.mkdir(parents=True)
            _me = register_artifact(_mo, category="output", kind="dir", command="bili")
            assert _me["category"] == "cache", _me
    finally:
        os.chdir(_old_cwd215)
        if _old_h215 is None:
            _os2.environ.pop("VLM_WATCH_HOME", None)
        else:
            _os2.environ["VLM_WATCH_HOME"] = _old_h215
        if _old_q215 is None:
            _os2.environ.pop("VLM_WATCH_CACHE_MAX_MB", None)
        else:
            _os2.environ["VLM_WATCH_CACHE_MAX_MB"] = _old_q215
        shutil.rmtree(_td215, ignore_errors=True)
    _missing = _tool_missing_message("ffmpeg")
    assert "winget install Gyan.FFmpeg" in _missing and "VLM_WATCH_FFMPEG" in _missing
    # 内置视觉描述模块（mock HTTP，不接触真实 LM Studio / 不联网）
    _vision.selftest()
    print("selftest OK")
    return 0


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #

def _nonneg_float(raw: str) -> float:
    """argparse 类型：非负有限秒数（0 表示关闭对应约束）。"""
    try:
        v = float(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"需要非负数字（秒），收到: {raw!r}")
    if not math.isfinite(v) or v < 0:
        raise argparse.ArgumentTypeError(f"需要 ≥0 的有限秒数，收到: {raw!r}")
    return v


def _validate_cli_args(args) -> str | None:
    """解析参数后立即拒绝必然不生效的组合，避免白跑扫描+拼图。"""
    cmd = getattr(args, "cmd", None)
    if cmd == "transcript":
        if getattr(args, "window", None) is not None and float(args.window) < 0:
            return "--window 不能为负数（表示 --around 前后各多少秒）"
        if getattr(args, "max_chars", None) is not None and int(args.max_chars) < 0:
            return "--max-chars 不能为负数（0=不限制）"
        return None
    if cmd not in ("frames", "bili"):
        return None
    mh = getattr(args, "max_height", None)
    if mh is not None:
        if int(mh) <= 0:
            return "--resolution/--max-height 必须 > 0（常用 360/480/720/1080）"
        if int(mh) > MAX_SOURCE_HEIGHT:
            return (f"--resolution {mh} 超过最高清晰度 1080P：本插件不下载 4K/8K；"
                    f"请改用 360/480/720/1080（固定档最高 720P，1080P 仅自定义档）")
    preset = getattr(args, "preset", "auto")
    min_gap = getattr(args, "min_gap", None)
    scene_gap = getattr(args, "scene_cut_gap", None)
    if preset == "scene" and min_gap is not None:
        return (f"--min-gap {min_gap:g} 不适用于 --preset scene（scene 请改用 --scene-cut-gap，"
                f"例: --preset scene --scene-cut-gap {scene_gap if scene_gap is not None else 0.4:g}）")
    if preset != "scene" and scene_gap is not None:
        return (f"--scene-cut-gap {scene_gap:g} 仅适用于 --preset scene（当前 --preset {preset} 请改用 --min-gap，"
                f"例: --preset {preset} --min-gap {min_gap if min_gap is not None else 0.8:g}）")
    quality = getattr(args, "quality", "auto")
    profile = getattr(args, "profile", None)
    tpf = getattr(args, "tokens_per_frame", None)
    if tpf is not None:
        if float(tpf) <= 0:
            return "--tokens-per-frame 必须 > 0（如 25≈overview/eco 多帧小格）"
        if quality not in (None, "auto"):
            return (f"--tokens-per-frame {tpf:g} 会自动选画质，不能同时指定 --quality {quality}；"
                    f"去掉 --quality 或改用 --profile summary|qa|detail")
        if profile:
            return (f"--tokens-per-frame 与 --profile {profile} 都会决定画质/帧数，请二选一；"
                    f"直接只写 --tokens-per-frame {tpf:g} 即可")
    if profile == "summary" and quality not in (None, "auto", "overview"):
        return f"--profile summary 使用 overview 总览画质，不能同时指定 --quality {quality}"
    return None


def _add_oversample_args(sp: argparse.ArgumentParser) -> None:
    """防过采样三个阈值（默认值可按视频类型覆盖）。"""
    sp.add_argument("--min-gap", type=_nonneg_float, default=None, metavar="SEC",
                    help="非 scene 预设相邻保留帧最小间隔秒数，默认 0.8；0=关闭该约束；scene 预设不生效")
    sp.add_argument("--scene-cut-gap", type=_nonneg_float, default=None, metavar="SEC",
                    help="scene 预设相邻切点（含 start 帧）最小间隔秒数，默认 0.4；0=关闭；非 scene 预设不生效")
    sp.add_argument("--flash-max-sec", type=_nonneg_float, default=None, metavar="SEC",
                    help="短时纯白/纯色闪光帧过滤的最大持续秒数，默认 0.4；0=关闭过滤")


def _run_tracked_command(args, impl) -> int:
    """对显式 --out 的自定义目录，在命令结束后记录本次实际写入/改写的文件。"""
    if getattr(args, "dry_run", False):
        return impl(args)  # dry-run 不写归属清单/登记表
    raw_out = getattr(args, "out", None)
    out_root: Path | None = None
    if raw_out:
        try:
            out_root = Path(str(raw_out)).expanduser().resolve()
        except Exception:
            out_root = None
    before = None
    if out_root is not None and not _is_managed_path(out_root):
        before = _output_snapshot(out_root)
    try:
        return impl(args)
    finally:
        if before is not None and out_root is not None:
            try:
                added = _record_written_files(out_root, before)
                if (added or _owned_manifest_path(out_root).is_file()) and not _is_managed_path(out_root):
                    # frame/zoom 等只登记单个文件的命令，也需要登记自定义输出根，清理时才能一并删除归属文件与清单
                    register_artifact(out_root, category="output", kind="dir",
                                      command=getattr(args, "cmd", None), root=out_root)
            except Exception as e:
                print(f"警告：输出归属清单写入失败（{out_root}）：{type(e).__name__}: {e}",
                      file=sys.stderr)


def cmd_frames(args) -> int:
    return _run_tracked_command(args, _cmd_frames_impl)


def cmd_transcript(args) -> int:
    return _run_tracked_command(args, _cmd_transcript_impl)


def cmd_range(args) -> int:
    return _run_tracked_command(args, _cmd_range_impl)


def cmd_bili(args) -> int:
    return _run_tracked_command(args, _cmd_bili_impl)


def cmd_frame(args) -> int:
    return _run_tracked_command(args, _cmd_frame_impl)


def cmd_zoom(args) -> int:
    return _run_tracked_command(args, _cmd_zoom_impl)


def cmd_sharecard(args) -> int:
    return _run_tracked_command(args, _cmd_sharecard_impl)


def _add_json_fmt_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--compact", action="store_true",
                    help="紧凑单行 JSON（省 token；省略 --json 时自动启用；默认开启，--no-lean 关闭后可用本参数显式开启）")
    sp.add_argument("--fields", metavar="PATHS",
                    help="逗号分隔点路径筛选 JSON 字段，如 ok,data.bvid,data.title,data.stat（省略 --json 时自动启用）")


def _add_budget_profile_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--profile", choices=["summary", "qa", "detail"], default=None,
                    help=f"省心档位：summary=最多 9 帧/1 张总览且默认总预算 {SUMMARY_DEFAULT_BUDGET}；qa=eco 经济网格最多 32 帧；detail=dense+high 最多 24 帧")
    sp.add_argument("--tokens-per-frame", type=float, default=None, metavar="N",
                    help="目标 tokens/帧（如 25≈overview/eco 多帧小格；自动选画质，不能用显式 --quality 同时指定）")
    sp.add_argument("--with-danmaku", action="store_true",
                    help="清单/摘要包含弹幕摘要（LEAN 默认不含；用户问弹幕时再加）")
    sp.add_argument("--with-timeline", action="store_true",
                    help="清单包含字幕变化时间线（LEAN 默认不含；问字幕细节/时间线时再加）")
    sp.add_argument("--dry-run", "--estimate", dest="dry_run", action="store_true",
                    help="只预估帧数/拼图/图像+文本 tokens 与是否超预算，不出图、不写清单/账本")
    sp.add_argument("--reset-budget", action="store_true",
                    help="确认开启新预算周期：清空同目录已花额度（已有进行中预算且显式传 --token-budget 时必须；不传预算重跑默认新任务）")


def _add_tier_args(sp: argparse.ArgumentParser) -> None:
    """视频解读档位参数（frames/bili 共用；不传时默认 low 档）。"""
    sp.add_argument("--tier", metavar="TIER",
                    help="档位：minimum/min(最低，0图+512字)、low(默认 低：横2×2×1/竖3×3×1 +512字)、medium/mid(中：3张+1024字)、high(高：6张+1024字)、max(最高：9张+1024字)、custom(自定义)")
    sp.add_argument("--sheets", type=int, default=None, metavar="N",
                    help="[custom] 拼图张数（0=纯文本；自动放行 ≤12，>12 需 --confirm-advanced，无硬拒绝上限）")
    sp.add_argument("--grid", metavar="CxR",
                    help="[custom] 每张拼图网格 列x行，如 3x3、2x2；行列 ≤3 自动放行，>3×3 需 --confirm-advanced")
    sp.add_argument("--sheet-size", metavar="SIZE",
                    help="[custom] 拼图画布尺寸：1080p(默认)/720p 或 WxH（如 1920x1080、1080x1920）；不超过 1080P 自动放行，超出需 --confirm-advanced")
    sp.add_argument("--text-budget", type=int, default=None, metavar="N",
                    help="结构化文字稿字数预算（默认随档位：512/1024；custom 自动放行 0–2048 字，>2048 需 --confirm-advanced）")
    sp.add_argument("--sample-interval", type=float, default=None, metavar="SEC",
                    help="[custom] 基础采样间隔秒数（默认 5；自动放行 1–30s，超出需 --confirm-advanced）")
    sp.add_argument("--range", dest="range_spec", metavar="START-END",
                    help="只采样该时间段（视频内绝对时间）：01:10-02:30、1:10-2:30 或 70-150；超片尾截断并标 range_clamped")
    sp.add_argument("--confirm-tier", action="store_true",
                    help="确认强制使用未解锁的固定档（按 5 秒/帧估算不足时；会自动加密补帧）")
    sp.add_argument("--confirm-advanced", action="store_true",
                    help="确认自定义进阶参数（>12 张、>3×3、>1080P、>2048字、采样间隔超 1–30s 等；不设硬拒绝上限）")
    sp.add_argument("--refresh-data", action="store_true",
                    help="忽略共享原始缓存，强制刷新 B站元数据/热评并重取采样帧所在分段的 VIP 弹幕")


def _add_vision_args(sp: argparse.ArgumentParser) -> None:
    """可选内置视觉描述（拼图 → 文字）参数；仅 bili/frames。默认 off，不改变旧输出。"""
    sp.add_argument("--vision-backend", choices=list(_vision.VISION_BACKENDS), default=None, metavar="BACKEND",
                    help="内置视觉描述后端（默认 off，可用 VLM_WATCH_VISION_BACKEND 或 config.json 的 vision.backend 设置）："
                         "off 关闭；auto 先探测 LM Studio 管理接口，非 LM Studio 端点回退 openai；"
                         "lmstudio 仅用当前已加载 VLM；openai 调用任意 OpenAI 兼容视觉端点")
    sp.add_argument("--vision-base-url", default=None, metavar="URL",
                    help="视觉服务地址（默认 http://127.0.0.1:1234；也可设 VLM_WATCH_VISION_BASE_URL / config.json vision.base_url）")
    sp.add_argument("--vision-model", default=None, metavar="ID",
                    help="视觉模型 id：不填时 lmstudio/auto 自动使用唯一已加载 VLM；有多个已加载 VLM 时必须显式指定；"
                         "openai 后端必填（空字符串视为未指定，不覆盖下层非空值）")
    sp.add_argument("--vision-max-tokens", type=_nonneg_int_arg, default=None, metavar="N",
                    help="视觉描述最大生成词元数（默认 1536；思考模型正文为空时会提高上限并重试一次）")
    sp.add_argument("--vision-timeout", type=_nonneg_float, default=None, metavar="SEC",
                    help="单次视觉请求超时秒数（默认 120）")
    sp.add_argument("--vision-max-sheets", type=_nonneg_int_arg, default=None, metavar="N",
                    help="最多描述拼图张数（默认 4，与 MCP 回传图片上限一致；超出会明确标明未描述）")


def _add_comment_media_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--no-comment-media", action="store_true",
                    help="不下载评论图片/GIF，只保留 pictures 元数据（省网络/磁盘）")
    sp.add_argument("--comment-media-out", metavar="DIR",
                    help="评论图片/GIF 保存目录（其下按 <rpid>/ 建子目录；指定后存为产物；默认缓存 ~/.vlm-watch/cache/media/comments/<内容ID>/）")
    sp.add_argument("--gif-frames", type=int, default=6, metavar="N",
                    help="GIF 抽帧拼图最多帧数（默认 6，限制 1–12；拼图 PNG 为 1x1/2列/3列网格）")


def _add_ledger_args(sp: argparse.ArgumentParser, *, reset_help: bool = True) -> None:
    sp.add_argument("--ledger-dir", metavar="DIR",
                    help="账本目录（默认：视频/分享卡用 --out 工作目录；其他用 VLM_WATCH_LEDGER_DIR 或 ~/.vlm-watch）")
    sp.add_argument("--token-budget", type=_nonneg_int_arg, default=None, metavar="N",
                    help=("命令产物预算（图像+输出文本估算值；独立命令默认单次生效不残留，"
                          "仅显式 --ledger-dir/VLM_WATCH_LEDGER_DIR/任务 --out 才跨命令共享；"
                          "共享账本已有进行中预算时，更大的新值提高总上限并保留已花，较小/相同值报错，"
                          "需 --reset-budget 才开新周期；不传沿用剩余，2 小时滑动 TTL）"
                          if reset_help else
                          "命令产物预算（共享账本已有预算时：更大值提高总上限并保留已花额度，较小/相同值报错，--reset-budget 开新周期）"))
    sp.add_argument("--reset-budget", action="store_true",
                    help="清空账本预算与已花额度（不清操作历史）；可与 --token-budget 同用")


def _add_single_frame_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--max-edge", type=_nonneg_int_arg, default=None, metavar="PX",
                    help="单帧最长边上限（像素；LEAN 默认 1280，带 --crop 时 1568；--no-lean 默认源分辨率；0=不限制）")
    sp.add_argument("--crop", metavar="X,Y,W,H",
                    help="先裁剪再放大：像素坐标，或四个 0-1 比例（如 0.25,0.2,0.5,0.5）；小字区域裁剪后更清晰也更省 token")
    sp.add_argument("--token-budget", type=_nonneg_int_arg, default=None, metavar="N",
                    help="命令产物预算（图像+输出尺寸估算值；已有进行中预算时更大值提高总上限并保留已花额度，较小/相同值报错；2 小时无操作过期，记账顺延）")
    sp.add_argument("--reset-budget", action="store_true",
                    help="确认开启新预算周期：清空同目录已花额度（可与 --token-budget 同用）")
    sp.add_argument("--dry-run", "--estimate", dest="dry_run", action="store_true",
                    help="只预估输出尺寸与图像/文本 tokens，不抽帧、不记账本")


def _add_manifest_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--manifest", choices=["minimal", "brief", "full"], default=None,
                    help="manifest.txt 模式：LEAN 默认 minimal；--no-lean 默认 full（内联台词）")
    sp.add_argument("--overview", action="store_true",
                    help="总览模式：calm + 信息量优先选 9 帧/1 张 3×3 总览（长视频 LEAN 自动启用；预算≤300 自动）")
    sp.add_argument("--token-budget", type=_nonneg_int_arg, default=None, metavar="N",
                    help="命令产物预算（图像+清单/摘要文本估算值；写入 budget_ledger.json，2 小时内后续 range/zoom/frame 累计并自动降档；非端到端）")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="vlm_watch.py", description="AI看B站（vlm-watch）· B站/本地视频抽帧拼图、结构化文字稿与只读查询",
        epilog="省 token 默认开启（LEAN）；关闭用 --no-lean 或 VLM_WATCH_LEAN=0。"
               "环境变量示例（PowerShell）：$env:VLM_WATCH_LEAN='0'; python vlm_watch.py frames ...；"
               "macOS/Linux：VLM_WATCH_LEAN=0 python vlm_watch.py frames ...（每条新进程需重新设置）；"
               "单命令可完整详情用 --full（bili-ro video/sharecard）。")
    ap.add_argument("--version", action="version", version=f"AI看B站 (vlm-watch) {PLUGIN_VERSION}")
    lg = ap.add_mutually_exclusive_group()
    lg.add_argument("--lean", action="store_true", dest="lean_flag",
                    help="强制启用省 token 默认（默认已开启；可覆盖 VLM_WATCH_LEAN=0；可放在子命令任意位置）")
    lg.add_argument("--no-lean", action="store_false", dest="lean_flag",
                    help="关闭省 token 默认（完整 JSON/详情、manifest 默认 full、长视频不自动总览；可放在子命令任意位置）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="探测视频元信息")
    p.add_argument("video")
    p.add_argument("--json", action="store_true")
    _add_json_fmt_args(p)
    p.set_defaults(func=cmd_probe)

    f = sub.add_parser("frames", help="扫描 + 自适应选帧 + 抽帧 + 拼图 + 字幕/ASR + manifest")
    f.add_argument("video", help="本地视频 / B站链接或BV号 / 其它链接")
    f.add_argument("--out", help="输出工作目录（默认 ./.vlm-watch/<名字>-<id>）")
    f.add_argument("--preset", choices=["auto"] + list(PRESETS), default="auto",
                   help="auto(默认)：<5分钟 dense / 5–15分钟 normal / ≥15分钟 calm")
    f.add_argument("--quality", choices=["auto"] + list(QUALITY), default="auto",
                   help="auto(默认)：LEAN 用 eco 经济网格(4×4=16帧/张)，高文本也少帧定位；--no-lean 恢复 high/low")
    f.add_argument("--max-frames", type=int, default=None,
                   help="最多保留帧数（默认按画质：eco 80 / low 16 / standard 12 / high 12 / ultra 8；"
                        "overview 9；scene 按每帧成本封顶；profile summary 9 / qa 32 / detail 24；显式传值覆盖默认档位上限，最高 80）")
    f.add_argument("--scan-fps", type=float, default=SCAN_FPS_DEFAULT)
    _add_oversample_args(f)
    _add_manifest_args(f)
    _add_budget_profile_args(f)
    _add_tier_args(f)
    _add_vision_args(f)
    f.add_argument("--asr", choices=["auto", "off"], default="auto",
                   help="无字幕时：auto=导出音轨并在有 whisper/faster-whisper 时自动转写；off=关闭")
    f.add_argument("--asr-model", help="ASR 模型名（默认 env VLM_WATCH_ASR_MODEL 或 small）")
    f.add_argument("--json", action="store_true")
    _add_json_fmt_args(f)
    f.set_defaults(func=cmd_frames)

    t = sub.add_parser("transcript", help="字幕优先的台词时间码提取；无字幕时本地 ASR 兜底/导出音轨")
    t.add_argument("video")
    t.add_argument("--out")
    t.add_argument("--asr", choices=["auto", "off"], default="auto")
    t.add_argument("--asr-model")
    t.add_argument("--grep", help="只输出包含关键词的台词（不区分大小写；已有 manifest 时直接读缓存，不重跑提取）")
    t.add_argument("--around", metavar="TS", help="只看某个时间点附近（如 1:23 或 83.5），配合 --window")
    t.add_argument("--window", type=float, default=30.0, metavar="SEC", help="--around 的前后范围（秒，默认 30）")
    t.add_argument("--range", dest="range_spec", metavar="A-B", help="只看某时间段（如 01:10-02:30 或 70-150）")
    t.add_argument("--max-chars", type=int, default=1200, metavar="N",
                   help="切片输出最大字符数（默认 1200；0=不限制；完整全文始终在 transcript.txt）")
    _add_ledger_args(t)
    t.set_defaults(func=cmd_transcript)

    r = sub.add_parser("range", help="指定时段按密度补看（追加 sheet 到 manifest；按帧数自适应网格；计入任务预算）")
    r.add_argument("video")
    r.add_argument("--start", type=float, required=True)
    r.add_argument("--end", type=float, required=True)
    r.add_argument("--out", help="工作目录：必须指向已由 frames/bili 生成 manifest.json 的同一目录；换新目录会报“还没有清单”，需先在该目录运行 frames/bili")
    r.add_argument("--density", choices=list(RANGE_STEP), default="dense")
    r.add_argument("--quality", choices=["auto"] + list(QUALITY),
                   help="auto(默认)=继承清单画质（overview 则改 eco）；预算受限时自动降为 eco")
    r.add_argument("--max-frames", type=int, default=None, help="最多新增帧数（默认 12；超上限时整段范围均匀抽样）")
    r.add_argument("--max-sheets", type=int, default=None, help="最多新增拼图张数（按当前画质换算帧数上限）")
    r.add_argument("--token-budget", type=_nonneg_int_arg, default=None, metavar="N",
                   help="命令产物预算（已有进行中预算时：更大值提高总上限并保留已花额度，较小/相同值报错；--reset-budget 开新周期；不传则沿用剩余预算，2 小时无操作过期，记账顺延）")
    r.add_argument("--reset-budget", action="store_true",
                   help="确认开启新预算周期：清空同目录已花额度（可与 --token-budget 同用）")
    r.add_argument("--dry-run", "--estimate", dest="dry_run", action="store_true",
                   help="只预估新增帧数/拼图/图像+文本 tokens，不出图、不写清单/账本")
    r.set_defaults(func=cmd_range)

    fr = sub.add_parser("frame", help="抽取指定时间点的单帧 PNG（支持 --crop 裁剪与 --max-edge 限边；看清小字/表格）")
    fr.add_argument("video", help="本地视频 / B站链接或BV号")
    fr.add_argument("time", help="时间点：秒 83.5 / mm:ss 1:23.5 / hh:mm:ss 1:02:03.4")
    fr.add_argument("--out", help="输出目录（PNG 存到 <out>/frames/；缺省 ./.vlm-watch/frames/）")
    _add_single_frame_args(fr)
    fr.add_argument("--json", action="store_true")
    _add_json_fmt_args(fr)
    fr.set_defaults(func=cmd_frame)

    z = sub.add_parser("zoom", help="按清单里的帧号抽取单帧 PNG（支持 --crop 裁剪与 --max-edge 限边）")
    z.add_argument("video", help="本地视频 / B站链接或BV号")
    z.add_argument("frame", help="帧号（如 12 或 #12，对应 manifest 帧清单）")
    z.add_argument("--out", help="bili/frames 的工作目录（内含 manifest.json）")
    _add_single_frame_args(z)
    z.add_argument("--json", action="store_true")
    _add_json_fmt_args(z)
    z.set_defaults(func=cmd_zoom)

    b = sub.add_parser("bili", help="B站一站式：元数据+弹幕+字幕+直连下载+自适应选帧拼图+清单")
    b.add_argument("target", help="B站链接 / BV号 / av号（支持 b23.tv 短链、?p=N 分P、?t=秒 精准空降点）")
    b.add_argument("--out", help="输出工作目录（默认 ./.vlm-watch/<BV号>_p<分P>）")
    b.add_argument("--preset", choices=["auto"] + list(PRESETS), default="auto",
                   help="auto(默认)：<5分钟 dense / 5–15分钟 normal / ≥15分钟 calm")
    b.add_argument("--quality", choices=["auto"] + list(QUALITY), default="auto",
                   help="auto(默认)：LEAN 用 eco 经济网格(4×4=16帧/张)；--no-lean 恢复 high/low")
    b.add_argument("--max-frames", type=int, default=None,
                   help="最多保留帧数（默认按画质：eco 80 / low 16 / standard 12 / high 12 / ultra 8；"
                        "overview 9；scene 按每帧成本封顶；profile summary 9 / qa 32 / detail 24；显式传值覆盖默认档位上限，最高 80）")
    b.add_argument("--scan-fps", type=float, default=SCAN_FPS_DEFAULT)
    _add_oversample_args(b)
    _add_manifest_args(b)
    _add_budget_profile_args(b)
    _add_tier_args(b)
    _add_vision_args(b)
    b.add_argument("--resolution", "--max-height", dest="max_height", type=int, default=None,
                   metavar="HEIGHT",
                   help="视频分辨率上限，按短边算（默认 720；固定档最高 720P，仅自定义档可用到 1080P；"
                        "全局最高 1080P，不下载 4K/8K；竖屏 720P=720x1280；旧扫描模式登录+高文本自动升 1080）")
    b.add_argument("--video-codec", choices=["hevc", "avc", "av1"], default=DEFAULT_VIDEO_CODEC,
                   help="视频编码优先（默认 hevc：同分辨率体积比 avc 小；缺失时按 hevc→av1→avc 回退）")
    b.add_argument("--audio-quality", type=int, choices=sorted(AUDIO_QUALITY_IDS), default=DEFAULT_AUDIO_QUALITY,
                   help="音频档位（默认 64K；可选 64/132/192K，对应 B站流 30216/30232/30280；缺失时按带宽回退）")
    b.add_argument("--asr", choices=["auto", "off"], default="auto",
                   help="无字幕时：auto=导出音轨并在有 whisper/faster-whisper 时自动转写；off=关闭")
    b.add_argument("--asr-model", help="ASR 模型名（默认 env VLM_WATCH_ASR_MODEL 或 small）")
    b.add_argument("--json", action="store_true")
    _add_json_fmt_args(b)
    b.set_defaults(func=cmd_bili)

    # ---- bili-ro：B站只读查询（账号资料 / 投稿 / 收藏夹 / 搜索 / 视频详情 / 评论回复） ---- #
    ro = sub.add_parser(
        "bili-ro", help="B站只读查询（不改账号；输出统一 JSON）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "bili-ro 子命令分组（查看单命令参数：vlm_watch.py bili-ro <子命令> --help）：\n"
            "  账号      profile, upstat, followings, followers\n"
            "  投稿      posts\n"
            "  收藏追番  favorites, bangumi\n"
            "  互动      coins, likes\n"
            "  消息      messages\n"
            "  搜索推荐  hot, search, recommend, related\n"
            "  视频图文  video, opus, article, comment-replies\n"
        ))
    ro_sub = ro.add_subparsers(dest="ro_cmd", required=True, metavar="<子命令>")

    rp = ro_sub.add_parser("profile", description="账号资料：头像/UID/名称/签名/性别/大会员/等级经验条/硬币")
    rp.add_argument("--uid", help="目标 UID；缺省=插件登录账号")
    rp.add_argument("--out", help="头像保存路径或目录（默认 ~/.vlm-watch/cache/media/avatars/）")
    rp.add_argument("--variant", choices=["auto", "nav", "space", "card"], default="auto",
                    help="资料接口变体：auto=nav+space+card 聚合，可强制单源对比")
    rp.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rp)
    rp.set_defaults(func=cmd_bili_ro)

    rpo = ro_sub.add_parser("posts", description="账号/指定 UID 在日期范围内的视频/图文/音频/动态投稿")
    rpo.add_argument("--uid", help="目标 UID；缺省=插件登录账号")
    rpo.add_argument("--from", dest="date_from", help="起始日期 YYYY-MM-DD（含当天，UTC+8）")
    rpo.add_argument("--to", dest="date_to", help="结束日期 YYYY-MM-DD（含当天，UTC+8）")
    rpo.add_argument("--types", default="video,opus,audio,dynamic",
                     help="投稿类型，逗号分隔：video,opus,audio,dynamic（默认全部）")
    rpo.add_argument("--limit", type=int, default=100, help="每类最多返回条数（默认 100）")
    rpo.add_argument("--max-pages", type=int, default=10, help="每类最多翻页数（默认 10）")
    rpo.add_argument("--video-variant", choices=["auto", "wbi", "legacy"], default="auto",
                     help="视频投稿接口变体")
    rpo.add_argument("--dynamic-variant", choices=["auto", "web", "desktop"], default="auto",
                     help="动态接口变体")
    rpo.add_argument("--opus-variant", choices=["auto", "dynamic", "opus"], default="auto",
                     help="图文变体：auto/dynamic=动态流提取带发布时间；opus=图文 feed+detail 补时间")
    rpo.add_argument("--audio-variant", choices=["auto", "legacy", "dynamic", "none"], default="auto",
                     help="音频投稿变体（legacy 接口可能无数据；dynamic 从动态提取）")
    rpo.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rpo)
    rpo.set_defaults(func=cmd_bili_ro)

    rf = ro_sub.add_parser("favorites", description="收藏夹数量/列表/指定收藏夹及其内容")
    rf.add_argument("--uid", help="目标 UID；缺省=插件登录账号")
    rf.add_argument("--folder", help="收藏夹 ID（media_id）；给出时查询该收藏夹信息与内容")
    rf.add_argument("--variant", choices=["auto", "created", "collected", "both"], default="auto",
                    help="列表范围：created=创建的收藏夹，collected=收藏的收藏夹，both=两者")
    rf.add_argument("--content-variant", choices=["auto", "list", "ids"], default="auto",
                    help="收藏内容接口变体：list=resource/list；ids=resource/ids+infos 两步")
    rf.add_argument("--limit", type=int, default=50, help="收藏内容最多返回条数（默认 50）")
    rf.add_argument("--max-pages", type=int, default=3, help="内容最多翻页数（默认 3）")
    rf.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rf)
    rf.set_defaults(func=cmd_bili_ro)

    rbg = ro_sub.add_parser("bangumi", description="登录账号/指定 UID 的订阅追番或追剧列表：状态筛选、翻页、评分/进度/最新一集")
    rbg.add_argument("--uid", help="目标 UID；缺省=插件登录账号（查他人仅公开列表可见）")
    rbg.add_argument("--type", choices=["bangumi", "cinema", "1", "2"], default="bangumi",
                     help="订阅类型：bangumi/1=追番（番剧/国创），cinema/2=追剧（影视）；默认 bangumi")
    rbg.add_argument("--status", choices=["all", "want", "watching", "watched", "0", "1", "2", "3"], default="all",
                     help="订阅状态：all/0=全部，want/1=想看，watching/2=在看，watched/3=看过（默认 all）")
    rbg.add_argument("--page", type=int, default=1, help="起始页码（从 1 开始，默认 1）")
    rbg.add_argument("--page-size", type=int, default=20, help="每页条数（默认 20，B站上限 30）")
    rbg.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，上限 200）")
    rbg.add_argument("--max-pages", type=int, default=10, help="最多翻页数（默认 10，上限 20）")
    rbg.add_argument("--full", action="store_true", help="附带更多字段（地区/标签/简介/系列/完整统计等）")
    rbg.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rbg)
    rbg.set_defaults(func=cmd_bili_ro)

    rco = ro_sub.add_parser("coins", description="登录账号/指定 UID 最近投币的视频（含投币时间与投币数；接口固定最近列表不支持翻页）")
    rco.add_argument("--uid", help="目标 UID；缺省=插件登录账号（查他人仅公开时可见）")
    rco.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，上限 100；本地截断）")
    rco.add_argument("--full", action="store_true", help="附带简介/分区/完整统计/封面与短链等更多字段")
    rco.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rco)
    rco.set_defaults(func=cmd_bili_ro)

    rlk = ro_sub.add_parser("likes", description="登录账号/指定 UID 最近点赞的视频（接口不返回点赞时间；接口固定最近列表不支持翻页）")
    rlk.add_argument("--uid", help="目标 UID；缺省=插件登录账号（查他人仅公开时可见）")
    rlk.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，上限 100；本地截断）")
    rlk.add_argument("--full", action="store_true", help="附带简介/分区/完整统计/封面与短链等更多字段")
    rlk.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rlk)
    rlk.set_defaults(func=cmd_bili_ro)

    rup = ro_sub.add_parser("upstat", description="指定 UID 空间播放数/专栏阅读/获赞数（需登录 Cookie）")
    rup.add_argument("--uid", help="目标 UID；缺省=插件登录账号")
    rup.add_argument("--full", action="store_true", help="附带原始 archive/article 与字段来源")
    rup.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rup)
    rup.set_defaults(func=cmd_bili_ro)

    rfo = ro_sub.add_parser("followings", description="关注列表：全部关注/特别关注/悄悄关注/默认分组；本人全部关注支持最近关注/最常访问")
    rfo.add_argument("--uid", help="目标 UID；缺省=插件登录账号（特别关注/悄悄关注/默认分组仅当前登录账号可查）")
    rfo.add_argument("--group", choices=["all", "special", "whisper", "default"], default="all",
                     help="分组：all=全部关注（默认），special=特别关注，whisper=悄悄关注，default=默认分组")
    rfo.add_argument("--sort", choices=["recent", "frequent"], default=None,
                     help="仅 --group all 且本人有效：recent=最近关注（默认），frequent=最常访问")
    rfo.add_argument("--page", type=int, default=1, help="起始页码（从 1 开始，默认 1）")
    rfo.add_argument("--page-size", type=int, default=20, help="每页条数（默认 20，上限 50）")
    rfo.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，上限 500）")
    rfo.add_argument("--max-pages", type=int, default=10, help="最多翻页数（默认 10，上限 50）")
    rfo.add_argument("--full", action="store_true", help="附带头像/认证/会员/互关属性/关注时间/分组等字段")
    rfo.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rfo)
    rfo.set_defaults(func=cmd_bili_ro)

    rfr = ro_sub.add_parser("followers", description="粉丝列表：昵称/UID/签名与翻页；指定账号隐藏粉丝列表时返回隐私错误")
    rfr.add_argument("--uid", help="目标 UID；缺省=插件登录账号")
    rfr.add_argument("--page", type=int, default=1, help="起始页码（从 1 开始，默认 1）")
    rfr.add_argument("--page-size", type=int, default=20, help="每页条数（默认 20，上限 50）")
    rfr.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，上限 500）")
    rfr.add_argument("--max-pages", type=int, default=10, help="最多翻页数（默认 10，上限 50）")
    rfr.add_argument("--full", action="store_true", help="附带头像/认证/会员/互关属性/关注时间/分组等字段")
    rfr.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rfr)
    rfr.set_defaults(func=cmd_bili_ro)

    rm = ro_sub.add_parser("messages", description="消息中心：我的消息（会话/聊天记录）、回复我的、@我的、收到的赞、系统通知、未读统计（只读，不标已读）")
    rm.add_argument("section", choices=["my", "reply", "at", "like", "system", "unread"],
                    help="my=我的消息（会话列表；带 --talker-id 查聊天记录），reply=回复我的，at=@我的，like=收到的赞，system=系统通知，unread=未读统计")
    rm.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，上限 100）")
    rm.add_argument("--max-pages", type=int, default=3, help="最多翻页数（默认 3，上限 20）")
    rm.add_argument("--cursor", help="翻页游标：原样传入上一次返回的 data.next_cursor")
    rm.add_argument("--talker-id", help="仅 messages my：会话对象 UID；给出时读取与 TA 的私信聊天记录")
    rm.add_argument("--dialog-type", type=int, choices=[1, 2], default=1,
                    help="仅 messages my --talker-id：1=单聊（默认），2=粉丝团")
    rm.add_argument("--full", action="store_true", help="附带原始字段/更多上下文（头像、完整目标 URI/native_uri、原始条目等）")
    rm.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rm)
    _add_ledger_args(rm)
    rm.set_defaults(func=cmd_bili_ro)

    rs = ro_sub.add_parser("search", description="搜索账号 UID/名称、视频（可按日期/总时长筛选并与排序叠加；可扩展专栏/直播/番剧）")
    rs.add_argument("keyword", help="搜索关键词")
    rs.add_argument("--type", choices=["user", "video", "article", "live", "bangumi", "all"], default="all",
                    help="搜索类型（默认 all = 账号+视频）")
    rs.add_argument("--page", type=int, default=1)
    rs.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，上限 50）")
    rs.add_argument("--variant", choices=["auto", "wbi", "plain"], default="auto", help="搜索接口变体")
    rs.add_argument("--order", choices=["totalrank", "click", "pubdate", "dm", "stow", "scores"],
                    help="视频排序（仅 video）：totalrank 综合 / pubdate 最新 / stow 最多收藏 走 B站原生；"
                         "click 最多播放 / dm 最多弹幕 / scores 最多评论 因 B站原生接口会按标签全站热稿排序导致关键词漂移，"
                         "改为取 totalrank 相关结果池本地重排（最多约 3–5 页候选，叠加筛选时最多 8 页）")
    rs.add_argument("--from", dest="date_from", help="视频发布日期下限 YYYY-MM-DD（含当天，UTC+8；仅 video/all 的视频段）")
    rs.add_argument("--to", dest="date_to", help="视频发布日期上限 YYYY-MM-DD（含当天，UTC+8；仅 video/all 的视频段）")
    rs.add_argument("--min-duration", help="视频总时长下限（秒 / mm:ss / hh:mm:ss，如 60、1:30；仅 video/all）")
    rs.add_argument("--max-duration", help="视频总时长上限（秒 / mm:ss / hh:mm:ss，如 600、10:00；仅 video/all）")
    rs.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rs)
    rs.set_defaults(func=cmd_bili_ro)

    rh = ro_sub.add_parser("hot", description="B站热搜榜：热搜词/热度/搜索链接")
    rh.add_argument("--limit", type=int, default=10, help="返回条数（默认 10，1–50）")
    rh.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rh)
    rh.set_defaults(func=cmd_bili_ro)

    rrc = ro_sub.add_parser("recommend", description="首页推荐视频流（登录后个性化；递增 --fresh-idx 可刷下一批，供 AI 自己刷视频）")
    rrc.add_argument("--limit", type=int, default=12, help="最多返回视频数（默认 12，1–20）")
    rrc.add_argument("--fresh-idx", type=int, default=1, help="刷新批次序号（从 1 开始；每次刷下一批递增）")
    rrc.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rrc)
    rrc.set_defaults(func=cmd_bili_ro)

    rrel = ro_sub.add_parser("related", description="指定视频的相关推荐（最多约 40 条；用于顺着推荐继续刷视频）")
    rrel.add_argument("target", help="B站链接 / BV号 / av号（支持 ?p=N）")
    rrel.add_argument("--limit", type=int, default=20, help="最多返回条数（默认 20，1–40）")
    rrel.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rrel)
    rrel.set_defaults(func=cmd_bili_ro)

    rv = ro_sub.add_parser("video", description="视频详情/清晰度/时长/播放弹幕评论/投稿日期/创作团队/合集/简介/标签/封面/一级与预览二级评论")
    rv.add_argument("target", help="B站链接 / BV号 / av号（支持 ?p=N 分P）")
    rv.add_argument("--page", type=int, help="分P序号（缺省取链接 p=，否则 1）")
    rv.add_argument("--comments", type=int, default=None,
                    help="一级评论条数（LEAN 默认且未传 --full 时为 0；--full 或 --no-lean 默认 20；0=不取）")
    rv.add_argument("--comment-variant", choices=["auto", "legacy", "main", "wbi_main"], default="auto",
                    help="评论接口变体")
    rv.add_argument("--comment-sort", choices=["hot", "time", "replies"], default="hot", help="评论排序")
    rv.add_argument("--view-variant", choices=["auto", "view", "view_wbi"], default="auto", help="视频详情接口变体")
    rv.add_argument("--playurl-variant", choices=["auto", "plain", "wbi"], default="auto", help="清晰度接口变体")
    rv.add_argument("--collections", choices=["auto", "all", "ugc", "creator", "off"], default=None,
                    help="合集查询范围：ugc_season / 创作者合集与系列 / 全部 / 关闭（LEAN 默认且未传 --full 时为 off；--full 或 --no-lean 默认 auto）")
    rv.add_argument("--collection-variant", choices=["auto", "seasons_series", "home_seasons_series"], default="auto",
                    help="创作者合集接口变体")
    rv.add_argument("--cover-out", help="封面保存路径或目录（默认缓存 ~/.vlm-watch/cache/media/covers/<BV>.<ext>）")
    rv.add_argument("--no-cover", action="store_true", help="不下载封面，只返回 cover URL（省网络/磁盘）")
    _add_comment_media_args(rv)
    rvs = rv.add_mutually_exclusive_group()
    rvs.add_argument("--slim", action="store_true",
                     help="精简详情：跳过清晰度/合集/评论/分P列表（comments 默认 0、collections 默认 off）")
    rvs.add_argument("--full", action="store_true",
                     help="取完整详情（关闭 LEAN/slim 默认；默认 LEAN 下需完整评论/合集/清晰度时用；--no-lean 亦可）")
    rv.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rv)
    rv.set_defaults(func=cmd_bili_ro)

    rop = ro_sub.add_parser("opus", description="浏览指定动态图文（opus）：作者/标题/正文/统计/图片/评论；默认看前 3 张图，--images 单选或多选")
    rop.add_argument("target", help="B站图文链接（bilibili.com/opus/<id>、t.bilibili.com/<id>）或纯数字 ID")
    rop.add_argument("--images", help="要看的图片序号：默认前 3 张；单张如 2，多选如 1,3,5 或 2-4；all=全部")
    rop.add_argument("--out", help="图片输出目录（默认 ~/.vlm-watch/cache/media/opus/<id>/ 缓存；指定后存为产物）")
    rop.add_argument("--comments", type=int, default=10, help="评论条数（默认 10，上限 100；0=不取）")
    rop.add_argument("--comment-sort", choices=["hot", "time"], default="hot", help="评论排序：hot=最热（默认），time=最新")
    rop.add_argument("--max-chars", type=int, default=4000, help="正文最大输出字符数（默认 4000；0=不限制）")
    _add_comment_media_args(rop)
    rop.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rop)
    rop.set_defaults(func=cmd_bili_ro)

    rar = ro_sub.add_parser("article", description="浏览指定专栏长文（read/cv）：标题/作者/正文/统计/标签/图片/评论；默认看前 3 张图，--images 单选或多选")
    rar.add_argument("target", help="B站专栏链接（bilibili.com/read/cv<id>、read.bilibili.com）或 cv<id> / 纯数字 ID")
    rar.add_argument("--images", help="要看的图片序号：默认前 3 张；单张如 2，多选如 1,3,5 或 2-4；all=全部")
    rar.add_argument("--out", help="图片输出目录（默认 ~/.vlm-watch/cache/media/article/<id>/ 缓存；指定后存为产物）")
    rar.add_argument("--comments", type=int, default=10, help="评论条数（默认 10，上限 100；0=不取）")
    rar.add_argument("--comment-sort", choices=["hot", "time"], default="hot", help="评论排序：hot=最热（默认），time=最新")
    rar.add_argument("--max-chars", type=int, default=4000, help="正文最大输出字符数（默认 4000；0=不限制）")
    _add_comment_media_args(rar)
    rar.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rar)
    rar.set_defaults(func=cmd_bili_ro)

    rc = ro_sub.add_parser("comment-replies", description="获取指定评论及其下的全部回复（翻页）")
    rc.add_argument("target", help="B站链接 / BV号 / av号")
    rc.add_argument("--rpid", required=True, help="评论 rpid（从 video 命令的 comments.items[].rpid 获取）")
    rc.add_argument("--max-pages", type=int, default=50, help="最多翻页数（默认 50，尽量取全部回复）")
    rc.add_argument("--limit", type=int, default=1000, help="最多回复条数（默认 1000）")
    rc.add_argument("--variant", choices=["auto", "legacy"], default="auto",
                    help="回复接口变体（B站仅有 legacy 稳定可用）")
    _add_comment_media_args(rc)
    rc.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON）")
    _add_json_fmt_args(rc)
    _add_ledger_args(rc)
    rc.set_defaults(func=cmd_bili_ro)
    for _p in (rp, rpo, rf, rbg, rco, rlk, rup, rfo, rfr, rs, rh, rrc, rrel, rv, rop, rar):
        _add_ledger_args(_p)

    # ---- sharecard：B站图片分享卡片一条龙（离线 QR 解码 → 链接解析 → 视频详情/封面） ---- #
    sc = sub.add_parser("sharecard", help="B站图片分享卡片一条龙：离线解码二维码→解析短链→视频详情/封面（可 --title 兜底搜索）")
    sc.add_argument("image", help="本地图片路径（B站分享截图/卡片，PNG/JPG/WebP 等；含二维码）")
    sc.add_argument("--out", help="输出目录（默认 ./.vlm-watch/sharecards/<BV号>；写 sharecard.json 与封面 cover.*）")
    sc.add_argument("--comments", type=int, default=None,
                    help="附带一级评论条数（LEAN 默认且未传 --full 时为 0；--full 或 --no-lean 默认 20；0=不取评论）")
    sc.add_argument("--collections", choices=["auto", "all", "ugc", "creator", "off"], default=None,
                    help="合集查询范围（默认 off=不查以保持快速；auto/all/ugc/creator 同 bili-ro video）")
    scs = sc.add_mutually_exclusive_group()
    scs.add_argument("--slim", action="store_true", help="精简视频详情（跳过清晰度/合集/评论/分P列表）")
    scs.add_argument("--full", action="store_true",
                     help="取完整视频详情（关闭 LEAN/slim 默认；默认 LEAN 下用；--no-lean 亦可）")
    sc.add_argument("--title", help="兜底：卡片上的视频标题（二维码无法解码/无法解析时用标题搜索 B站视频）")
    sc.add_argument("--up", help="兜底：卡片上的 UP 主名称（与 --title 搭配提高匹配准确度）")
    sc.add_argument("--json", action="store_true", help="输出 JSON（始终为 JSON，兼容统一习惯）")
    _add_json_fmt_args(sc)
    _add_ledger_args(sc)
    sc.set_defaults(func=cmd_sharecard)

    c = sub.add_parser("cookie", help="管理 B站 Cookie（set/status/clear/from-browser/qr-start/qr-wait/qr-status/qr-cancel）")
    c.add_argument("action", choices=["set", "status", "clear", "from-browser", "qr-start", "qr-wait", "qr-status", "qr-cancel"])
    c.add_argument("value", nargs="?", help="cookie set 的值：Cookie 字符串 / @文件 / - 从 stdin 读取")
    c.add_argument("--browser", choices=["auto", "chrome", "edge", "quark", "brave", "chromium", "firefox"],
                   default="auto")
    c.add_argument("--profile", help="浏览器配置目录名（如 Default / Profile 1）")
    c.add_argument("--out", help="qr-start 的二维码 PNG 输出路径或目录（默认 ~/.vlm-watch/qr_login_<id>.png）")
    c.add_argument("--text-style", choices=["unicode", "ascii", "none"], default="none",
                   help="qr-start 的文本二维码成品样式：none=只返回图片（默认，省 token）；unicode=方块半字符，ascii=纯ASCII")
    c.add_argument("--qr-card-style", choices=["plain", "markdown", "richmedia"], default="plain",
                   help="qr-start 的 qr_card 输出样式：plain=PNG 绝对路径（默认，通用）；markdown=Markdown 图片；richmedia=富媒体卡片（宿主支持时）")
    c.add_argument("--timeout", type=float, default=175.0, help="qr-wait 最长等待秒数（默认 175，B站二维码约 180 秒有效）")
    c.add_argument("--json", action="store_true", help="qr-* 动作输出 JSON（不含 Cookie / qrcode_key）")
    c.set_defaults(func=cmd_cookie)

    d = sub.add_parser("_qr-daemon", help=argparse.SUPPRESS)
    d.add_argument("--state", required=True, help=argparse.SUPPRESS)
    d.set_defaults(func=cmd_qr_daemon)

    fl = sub.add_parser("files", aliases=["artifacts"],
                        help="查看插件登记的落盘产物、缓存与受保护登录文件（含旧式未登记遗留目录）")
    fl.add_argument("--json", action="store_true")
    _add_json_fmt_args(fl)
    _add_ledger_args(fl)
    fl.add_argument("--scan-dir", dest="scan_dirs", action="append", default=[],
                    help="额外扫描指定目录下的 .vlm-watch（可重复；已有历史 cwd 根会自动扫描）")
    fl.set_defaults(func=cmd_files)

    cl = sub.add_parser("cleanup", aliases=["clean"],
                        help="清理插件登记的产物/缓存（保护 cookies.json 与活跃扫码文件）")
    cg = cl.add_mutually_exclusive_group()
    cg.add_argument("--outputs-only", action="store_true", help="只清理 output（工作目录/单帧/分享卡）")
    cg.add_argument("--caches-only", action="store_true", help="只清理 cache/temp（头像缓存、扫码残留、超龄临时目录）")
    cl.add_argument("--id", dest="ids", action="append", default=[],
                    help="只清理指定条目 id（可重复或逗号分隔）")
    cl.add_argument("--path", dest="paths", action="append", default=[],
                    help="只清理指定路径或其目录前缀下的条目（可重复）")
    cl.add_argument("--command", dest="commands", action="append", default=[],
                    help="只清理最近由指定命令创建的条目（如 bili / frames / sharecard / bili-ro profile；可重复）")
    cl.add_argument("--older-than", type=_duration_arg, default=None,
                    help="只清理最近使用时间早于该时长的条目（如 30m / 12h / 7d）")
    cl.add_argument("--keep", type=_nonneg_int_arg, default=None,
                    help="按最近使用时间从新到旧保留前 N 项，只清理其余项")
    cl.add_argument("--scan-dir", dest="scan_dirs", action="append", default=[],
                    help="额外扫描指定目录下的 .vlm-watch（可重复）")
    cl.add_argument("--dry-run", "-n", action="store_true", help="只列出将删除的项，不实际删除")
    cl.add_argument("--json", action="store_true")
    _add_json_fmt_args(cl)
    _add_ledger_args(cl)
    cl.set_defaults(func=cmd_cleanup)

    s = sub.add_parser("selftest", help="运行内置自检")
    s.set_defaults(func=lambda a: selftest())

    # 内部守护进程不向用户展示：隐藏子命令条目并从 usage 的 choices 中移除（仍可正常解析）
    sub._choices_actions[:] = [a for a in sub._choices_actions
                               if not str(getattr(a, "dest", "")).startswith("_")]
    sub.metavar = "{" + ",".join(n for n in sub.choices if not n.startswith("_")) + "}"

    return ap


def _command_label(args) -> str:
    c = str(getattr(args, "cmd", "") or "")
    if c == "bili-ro":
        return f"bili-ro {getattr(args, 'ro_cmd', '') or ''}".strip()
    if c == "cookie":
        return f"cookie {getattr(args, 'action', '') or ''}".strip()
    return c


def main(argv: list[str] | None = None) -> int:
    global _ACTIVE_COMMAND, _LEAN_CLI_OVERRIDE
    setup_stdout()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    clean_argv, lean_flag = _extract_lean_flags(raw_argv)
    prev_override = _LEAN_CLI_OVERRIDE
    _LEAN_CLI_OVERRIDE = lean_flag
    try:
        args = build_parser().parse_args(clean_argv)
        _apply_json_implied_args(args)
        _ACTIVE_COMMAND = _command_label(args)
        return args.func(args)
    except BudgetCycleError as e:
        print(f"ERROR: {e}")
        return 2
    except ToolMissingError as e:
        print(f"ERROR: {e}")
        return 2
    finally:
        _LEAN_CLI_OVERRIDE = prev_override


if __name__ == "__main__":
    sys.exit(main())
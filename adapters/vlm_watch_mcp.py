#!/usr/bin/env python3
"""vlm-watch 的通用 stdio MCP 适配器（Python 标准库，无第三方依赖）。

把 vlm-watch 的 Python CLI 包装成 MCP Server，供 LM Studio、Claude Desktop、
Cursor 等支持 mcpServers 的宿主通过 `command` + `args` 启动。

配置示例（LM Studio 的 ~/.lmstudio/mcp.json）：

    {
      "mcpServers": {
        "vlm-watch": {
          "command": "python",
          "args": ["/绝对路径/vlm-watch/adapters/vlm_watch_mcp.py"],
          "env": {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        }
      }
    }

Windows 建议 command 写完整 python.exe 路径。需要本机已有 `ffmpeg`/`ffprobe`。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills" / "vlm-watch" / "scripts" / "vlm_watch.py"
VERSION_FILE = ROOT / "VERSION"
try:
    VERSION = VERSION_FILE.read_text(encoding="utf-8").strip() or "0.0.0"
except OSError:
    VERSION = "0.0.0"

BILI_RO_SUBCOMMANDS = [
    "profile", "upstat", "followings", "followers", "posts",
    "favorites", "bangumi", "coins", "likes", "messages",
    "hot", "search", "recommend", "related", "video",
    "opus", "article", "comment-replies",
]

MAX_TEXT_CHARS = 60000
MAX_IMAGES = 4

VISION_PROPS: dict[str, Any] = {
    "vision": {
        "type": "string", "enum": ["off", "auto", "lmstudio", "openai"],
        "description": "可选内置视觉描述（默认 off，不改变旧输出）：off 关闭；auto 先探测 LM Studio 已加载 VLM，非 LM Studio 端点回退 openai；lmstudio 仅用已加载 VLM；openai 用任意 OpenAI 兼容视觉端点。显式传 off 可覆盖环境变量/配置文件关闭本次视觉调用。",
    },
    "vision_base_url": {
        "type": "string",
        "description": "视觉服务地址，默认 http://127.0.0.1:1234；可指向任意 OpenAI 兼容端点。",
    },
    "vision_model": {
        "type": "string",
        "description": "视觉模型 id：lmstudio/auto 下不填则自动使用唯一已加载 VLM，多于一个时必须显式指定；openai 后端必填。",
    },
    "vision_max_tokens": {
        "type": "integer", "minimum": 1,
        "description": "视觉描述最大生成词元数，默认 1536。",
    },
    "vision_timeout": {
        "type": "number", "exclusiveMinimum": 0,
        "description": "单次视觉请求超时秒数，默认 120。",
    },
    "vision_max_sheets": {
        "type": "integer", "minimum": 1,
        "description": "最多描述拼图张数，默认 4（与回传图片上限一致）；超出会标记未描述。",
    },
}


def _watch_home() -> Path:
    """与 CLI 一致的数据根（尊重 VLM_WATCH_HOME）。"""
    return Path(os.environ.get("VLM_WATCH_HOME") or (Path.home() / ".vlm-watch")).expanduser()


def _out_dir(target: str) -> Path:
    """默认输出目录按 BV/分P 稳定复用（不再每次调用加时间戳），避免 mcp-runs 无限累积。"""
    base = Path(os.environ.get("VLM_WATCH_MCP_OUT", str(_watch_home() / "mcp-runs"))).expanduser()
    m = re.search(r"BV[0-9A-Za-z]{10}", target)
    if m:
        bv = m.group(0)
        pm = re.search(r"[?&]p=(\d+)", target)
        try:
            page = max(1, int(pm.group(1))) if pm else 1
        except ValueError:
            page = 1
        slug = f"{bv}_p{page}"
    else:
        safe = re.sub(r"[^0-9A-Za-z._-]+", "_", target).strip("_")[-32:] or "media"
        slug = f"{safe}-{hashlib.sha1(target.encode('utf-8', 'replace')).hexdigest()[:8]}"
    out = base / slug
    out.mkdir(parents=True, exist_ok=True)
    return out


def _run_cli(args: list[str], timeout: int = 900) -> tuple[int, str, str]:
    if not CLI.exists():
        return 1, "", f"vlm_watch.py not found: {CLI}"
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    kwargs: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout,
        "env": env,
        "cwd": str(Path.home()),
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run([sys.executable, str(CLI), *args], **kwargs)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", f"vlm_watch.py timeout after {timeout}s: {' '.join(args[:4])}"
    except Exception as exc:  # noqa: BLE001
        return 1, "", f"failed to run vlm_watch.py: {exc}"


def _collect_sheets(obj: Any, acc: list[str]) -> None:
    """从 CLI JSON 里收集拼图 PNG；只接受实际存在的文件。"""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in ("sheets", "sheet") and isinstance(value, list):
                for item in value:
                    path = item.get("file") if isinstance(item, dict) else item
                    if isinstance(path, str) and path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                        if os.path.isfile(path) and path not in acc:
                            acc.append(path)
            else:
                _collect_sheets(value, acc)
    elif isinstance(obj, list):
        for item in obj:
            _collect_sheets(item, acc)


def _vision_text_prefix(parsed: Any) -> str:
    """有 vision 结果时生成供主模型直接阅读的纯文本摘要（含 summary 与每张 description）。"""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("vision"), dict):
        return ""
    v = parsed["vision"]
    lines = [
        f"[vision] ok={str(bool(v.get('ok'))).lower()} backend={v.get('backend')} "
        f"model={v.get('model') or '未指定'} elapsed_sec={v.get('elapsed_sec')}"
    ]
    if v.get("error"):
        lines.append(f"error: {v.get('error')}")
    summary_text = str(v.get("summary") or "")
    if summary_text:
        lines.append(f"summary: {summary_text}")
    # summary 已包含各张拼图描述；仅在描述/错误未出现在 summary 时补列，避免重复占 token
    for s in v.get("sheets") or []:
        if not isinstance(s, dict):
            continue
        desc = str(s.get("description") or "").strip()
        if desc and desc not in summary_text:
            lines.append(f"[{s.get('id')}] {desc}")
        elif not desc and s.get("error") and str(s.get("error")) not in summary_text:
            lines.append(f"[{s.get('id')}] 未描述: {s.get('error')}")
    return "\n".join(lines)


def _mcp_result(returncode: int, stdout: str, stderr: str, include_images: bool = False) -> dict[str, Any]:
    text = stdout.strip()
    parsed: Any = None
    if text:
        try:
            parsed = json.loads(text.splitlines()[0])
            if isinstance(parsed, (dict, list)):
                text = json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))
        except Exception:  # noqa: BLE001
            parsed = None
    if parsed is not None:
        vision_text = _vision_text_prefix(parsed)
        if vision_text:
            text = vision_text + "\n\n[raw-json]\n" + text
    if not text and stderr.strip():
        text = stderr.strip()
    if stderr.strip() and returncode != 0:
        text = (text + "\n[stderr]\n" + stderr.strip()).strip()
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + f"\n...[truncated {len(text) - MAX_TEXT_CHARS} chars]"

    content: list[dict[str, Any]] = []
    if text:
        content.append({"type": "text", "text": text})
    if include_images and parsed is not None:
        sheets: list[str] = []
        _collect_sheets(parsed, sheets)
        for path in sheets[:MAX_IMAGES]:
            try:
                raw = Path(path).read_bytes()
                if len(raw) > 8 * 1024 * 1024:
                    continue
                mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
                content.append({
                    "type": "image",
                    "data": base64.b64encode(raw).decode("ascii"),
                    "mimeType": mime,
                })
            except OSError:
                continue
    if not content:
        content.append({"type": "text", "text": "(no output)"})
    return {"content": content, "isError": returncode != 0}


def _arg(args: dict[str, Any], key: str) -> Any:
    value = args.get(key)
    return value


def _bool(args: dict[str, Any], key: str) -> bool:
    value = args.get(key)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _append_tier_args(cmd: list[str], args: dict[str, Any]) -> None:
    """档位模式参数；未传时由 CLI 默认走 low 档。"""
    tier = str(_arg(args, "tier") or "").strip().lower()
    if tier in ("minimum", "low", "medium", "high", "max", "custom"):
        cmd += ["--tier", tier]
    for key, flag in (("sheets", "--sheets"), ("text_budget", "--text-budget")):
        value = _arg(args, key)
        if value is not None and str(value).strip() != "":
            try:
                cmd += [flag, str(int(value))]
            except (TypeError, ValueError):
                pass
    for key, flag in (("grid", "--grid"), ("sheet_size", "--sheet-size"), ("sample_interval", "--sample-interval"), ("range", "--range")):
        value = str(_arg(args, key) or "").strip()
        if value:
            cmd += [flag, value]
    if _bool(args, "confirm_tier"):
        cmd.append("--confirm-tier")
    if _bool(args, "confirm_advanced"):
        cmd.append("--confirm-advanced")
    if _bool(args, "refresh_data"):
        cmd.append("--refresh-data")


def _append_vision_args(cmd: list[str], args: dict[str, Any]) -> None:
    """可选内置视觉描述参数；默认不传任何 flag（由 CLI 读取环境变量/配置文件，默认 off）。"""
    backend = _arg(args, "vision")
    if backend is not None and str(backend).strip() != "":
        cmd += ["--vision-backend", str(backend).strip()]
    for key, flag in (("vision_base_url", "--vision-base-url"), ("vision_model", "--vision-model")):
        val = _arg(args, key)
        if val is not None and str(val).strip() != "":
            cmd += [flag, str(val).strip()]
    for key, flag, conv in (
        ("vision_max_tokens", "--vision-max-tokens", int),
        ("vision_timeout", "--vision-timeout", float),
        ("vision_max_sheets", "--vision-max-sheets", int),
    ):
        val = _arg(args, key)
        if val is not None and str(val).strip() != "":
            try:
                num = conv(val)
            except (TypeError, ValueError):
                num = str(val).strip()  # 交给 CLI argparse 给出清晰错误
            cmd += [flag, str(num)]


def _call_bili(args: dict[str, Any]) -> dict[str, Any]:
    target = str(_arg(args, "target") or "").strip()
    if not target:
        return {"content": [{"type": "text", "text": "missing required argument: target"}], "isError": True}
    out = str(_arg(args, "out") or "").strip() or str(_out_dir(target))
    cmd = ["bili", target, "--out", out, "--json"]
    _append_tier_args(cmd, args)
    _append_vision_args(cmd, args)
    profile = str(_arg(args, "profile") or "").strip()
    if profile in ("summary", "qa", "detail"):
        cmd += ["--profile", profile]
    command = str(_arg(args, "command") or "bili").strip()
    if command not in ("bili", "frames"):
        command = "bili"
    cmd[0] = command
    if command == "bili":
        resolution = _arg(args, "resolution")
        if resolution is not None and str(resolution).strip() != "":
            cmd += ["--resolution", str(int(resolution))]
        video_codec = str(_arg(args, "video_codec") or "").strip().lower()
        if video_codec in ("hevc", "avc", "av1"):
            cmd += ["--video-codec", video_codec]
        audio_quality = _arg(args, "audio_quality")
        if audio_quality is not None and str(audio_quality).strip() != "":
            cmd += ["--audio-quality", str(int(audio_quality))]
    rc, stdout, stderr = _run_cli(cmd)
    return _mcp_result(rc, stdout, stderr, include_images=_bool(args, "images") if "images" in args else True)


def _call_frames(args: dict[str, Any]) -> dict[str, Any]:
    video = str(_arg(args, "video") or "").strip()
    if not video:
        return {"content": [{"type": "text", "text": "missing required argument: video"}], "isError": True}
    out = str(_arg(args, "out") or "").strip() or str(_out_dir(video))
    cmd = ["frames", video, "--out", out, "--json"]
    _append_tier_args(cmd, args)
    _append_vision_args(cmd, args)
    profile = str(_arg(args, "profile") or "").strip()
    if profile in ("summary", "qa", "detail"):
        cmd += ["--profile", profile]
    rc, stdout, stderr = _run_cli(cmd)
    return _mcp_result(rc, stdout, stderr, include_images=_bool(args, "images") if "images" in args else True)


def _call_hot(args: dict[str, Any]) -> dict[str, Any]:
    limit = _arg(args, "limit")
    try:
        limit_n = int(limit) if limit is not None and str(limit).strip() != "" else 5
    except (TypeError, ValueError):
        limit_n = 5
    limit_n = max(1, min(50, limit_n))
    rc, stdout, stderr = _run_cli(["bili-ro", "hot", "--limit", str(limit_n), "--json"])
    return _mcp_result(rc, stdout, stderr)


def _call_search(args: dict[str, Any]) -> dict[str, Any]:
    keyword = str(_arg(args, "keyword") or "").strip()
    if not keyword:
        return {"content": [{"type": "text", "text": "missing required argument: keyword"}], "isError": True}
    cmd = ["bili-ro", "search", keyword, "--json"]
    stype = str(_arg(args, "type") or "video").strip()
    if stype not in ("user", "video", "article", "live", "bangumi", "all"):
        stype = "video"
    cmd += ["--type", stype]
    limit = _arg(args, "limit")
    try:
        limit_n = int(limit) if limit is not None and str(limit).strip() != "" else 5
    except (TypeError, ValueError):
        limit_n = 5
    cmd += ["--limit", str(max(1, min(50, limit_n)))]
    order = str(_arg(args, "order") or "").strip()
    if stype == "video" and order in ("totalrank", "click", "pubdate", "dm", "stow", "scores"):
        cmd += ["--order", order]
    for src, flag in (("date_from", "--from"), ("date_to", "--to"),
                      ("min_duration", "--min-duration"), ("max_duration", "--max-duration")):
        val = str(_arg(args, src) or "").strip()
        if val:
            cmd += [flag, val]
    rc, stdout, stderr = _run_cli(cmd)
    return _mcp_result(rc, stdout, stderr)


def _call_video(args: dict[str, Any]) -> dict[str, Any]:
    target = str(_arg(args, "target") or "").strip()
    if not target:
        return {"content": [{"type": "text", "text": "missing required argument: target"}], "isError": True}
    cmd = ["bili-ro", "video", target, "--json"]
    comments = _arg(args, "comments")
    if comments is not None and str(comments).strip() != "":
        cmd += ["--comments", str(max(0, min(100, int(comments))))]
    if _bool(args, "full"):
        cmd += ["--full"]
    if _bool(args, "no_cover"):
        cmd += ["--no-cover"]
    if _bool(args, "no_comment_media"):
        cmd += ["--no-comment-media"]
    rc, stdout, stderr = _run_cli(cmd)
    return _mcp_result(rc, stdout, stderr)


def _text_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _with_hint(result: dict[str, Any], hint: str) -> dict[str, Any]:
    content = result.get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                item["text"] = (str(item.get("text") or "") + "\n[hint] " + hint).strip()
                break
    return result


def _parse_cli_json(stdout: str) -> Any:
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        return json.loads(text.splitlines()[0])
    except Exception:  # noqa: BLE001
        return None


def _fav_folders_from_payload(obj: Any) -> list[dict[str, Any]]:
    data = obj.get("data") if isinstance(obj, dict) and isinstance(obj.get("data"), dict) else {}
    folders: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add_list(items: Any, scope: str) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict) or item.get("id") is None:
                continue
            fid = str(item.get("id"))
            if fid in seen:
                continue
            seen.add(fid)
            folders.append({
                "id": fid,
                "title": str(item.get("title") or "").strip(),
                "media_count": item.get("media_count"),
                "scope": scope,
            })

    for key in ("created", "collected"):
        sec = data.get(key)
        if isinstance(sec, dict):
            add_list(sec.get("folders"), key)
    add_list(data.get("folders"), str(data.get("scope") or "created"))
    return folders


def _norm_fav_title(title: Any) -> str:
    return re.sub(r"\s+", "", str(title or "")).casefold()


def _resolve_favorites_folder(folder: str, uid: str, variant: str) -> tuple[str | None, dict[str, Any] | None]:
    raw = folder.strip()
    if raw.isdigit() and int(raw) > 0:
        return raw, None
    scope = variant if variant in ("created", "collected") else "both"
    cmd = ["bili-ro", "favorites", "--variant", scope, "--json"]
    if uid:
        cmd += ["--uid", uid]
    rc, stdout, stderr = _run_cli(cmd)
    if rc != 0:
        return None, _mcp_result(rc, stdout, stderr)
    folders = _fav_folders_from_payload(_parse_cli_json(stdout))
    if not folders:
        return None, _text_error(
            "未找到可用收藏夹（可能未登录、对方未公开，或收藏夹为空）。"
            "请先调用 bili_ro_favorites() 列出收藏夹，再传 media_id。"
        )
    exact = [f for f in folders if f["title"] == raw]
    if len(exact) == 1:
        return exact[0]["id"], None
    wanted = _norm_fav_title(raw)
    matches = [f for f in folders if _norm_fav_title(f["title"]) == wanted]
    if len(matches) == 1:
        return matches[0]["id"], None
    if len(matches) > 1:
        lines = [f'- {f["title"]} (media_id={f["id"]}, scope={f["scope"]})' for f in matches]
        return None, _text_error(
            "有多个同名收藏夹，请改用 media_id 调用 bili_ro_favorites(folder=\"<media_id>\")：\n" + "\n".join(lines)
        )
    titles = [f'{f["title"]} (media_id={f["id"]})' for f in folders[:30]]
    return None, _text_error(
        f'未找到标题匹配「{raw}」的收藏夹。可用收藏夹：\n- ' + "\n- ".join(titles)
        + ("\n- ...（仅显示前 30 个）" if len(folders) > 30 else "")
    )


def _call_favorites(args: dict[str, Any]) -> dict[str, Any]:
    folder = str(_arg(args, "folder") or "").strip()
    uid = str(_arg(args, "uid") or "").strip()
    variant = str(_arg(args, "variant") or "auto").strip().lower()
    if variant not in ("auto", "created", "collected", "both"):
        variant = "auto"
    content_variant = str(_arg(args, "content_variant") or "auto").strip().lower()
    if content_variant not in ("auto", "list", "ids"):
        content_variant = "auto"
    try:
        limit = int(_arg(args, "limit")) if _arg(args, "limit") is not None and str(_arg(args, "limit")).strip() != "" else 50
    except (TypeError, ValueError):
        limit = 50
    try:
        max_pages = int(_arg(args, "max_pages")) if _arg(args, "max_pages") is not None and str(_arg(args, "max_pages")).strip() != "" else 3
    except (TypeError, ValueError):
        max_pages = 3
    limit = max(1, min(500, limit))
    max_pages = max(1, min(50, max_pages))

    base = ["bili-ro", "favorites"]
    if uid:
        base += ["--uid", uid]
    if not folder:
        cmd = base + ["--variant", variant, "--json"]
        rc, stdout, stderr = _run_cli(cmd)
        return _mcp_result(rc, stdout, stderr)
    fid, error_result = _resolve_favorites_folder(folder, uid, variant)
    if error_result is not None:
        return error_result
    assert fid is not None
    cmd = base + [
        "--folder", fid,
        "--content-variant", content_variant,
        "--limit", str(limit),
        "--max-pages", str(max_pages),
        "--json",
    ]
    rc, stdout, stderr = _run_cli(cmd)
    return _mcp_result(rc, stdout, stderr)


def _call_ro(args: dict[str, Any]) -> dict[str, Any]:
    sub = str(_arg(args, "subcommand") or "").strip()
    if sub not in BILI_RO_SUBCOMMANDS:
        return {
            "content": [{"type": "text", "text": f"invalid subcommand: {sub}. allowed: {', '.join(BILI_RO_SUBCOMMANDS)}"}],
            "isError": True,
        }
    extra = args.get("args") or []
    if isinstance(extra, str):
        extra = [extra]
    if not isinstance(extra, list):
        extra = []
    clean = [str(x) for x in extra if str(x) != ""]
    cmd = ["bili-ro", sub, *clean]
    if "--json" not in clean and not any(x.startswith("--fields") for x in clean):
        cmd.append("--json")
    rc, stdout, stderr = _run_cli(cmd)
    result = _mcp_result(rc, stdout, stderr)
    if rc != 0 and sub == "favorites":
        result = _with_hint(
            result,
            '收藏夹内容优先用 bili_ro_favorites(folder="<收藏夹标题>")；'
            '若用 bili_ro，args 必须是 ["--folder","<media_id>"]，不能传标题或位置参数。',
        )
    elif rc != 0:
        result = _with_hint(result, "子命令参数不同；不确定时先查可用工具，优先用对应专用 bili_ro_* 工具。")
    return result


def _call_sharecard(args: dict[str, Any]) -> dict[str, Any]:
    image = str(_arg(args, "image") or "").strip()
    if not image:
        return {"content": [{"type": "text", "text": "missing required argument: image"}], "isError": True}
    cmd = ["sharecard", image, "--json"]
    out = str(_arg(args, "out") or "").strip()
    if out:
        cmd += ["--out", out]
    for key in ("title", "up"):
        val = str(_arg(args, key) or "").strip()
        if val:
            cmd += [f"--{key}", val]
    rc, stdout, stderr = _run_cli(cmd)
    return _mcp_result(rc, stdout, stderr)


def _call_cookie_status(_args: dict[str, Any]) -> dict[str, Any]:
    rc, stdout, stderr = _run_cli(["cookie", "status", "--json"])
    return _mcp_result(rc, stdout, stderr)


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


TOOLS: list[dict[str, Any]] = [
    {
        "name": "vlm_watch_bili",
        "description": "看B站视频：生成带时间码拼图与结构化文字稿 summary.txt，返回 JSON（含 sheets 拼图路径与 summary_text）并回传拼图图像。默认 low 档；共享缓存复用；tier=medium/high/max 未解锁返回 tier_locked，确认后带 confirm_tier=true；自定义进阶参数需 confirm_advanced=true。可选内置视觉描述（vision=auto/lmstudio/openai，默认 off）：把拼图转成文字写入 vision 与文本内容块，供收不到图片像素的宿主只读文字回答画面；失败仅 vision.ok=false，不影响原视频结果。",
        "inputSchema": _schema({
            "target": {"type": "string", "description": "BV号或B站视频链接（如 BV1xx... 或 https://www.bilibili.com/video/BV...）"},
            "tier": {"type": "string", "enum": ["minimum", "low", "medium", "high", "max", "custom"], "description": "档位，默认 low：最低/低出1张拼图+512字；中3张/高6张/最高9张+1024字（需时长解锁）；custom 用下方自定义参数"},
            "sheets": {"type": "integer", "description": "自定义档拼图张数（0=纯文字稿；自动放行≤12，超出需 confirm_advanced）"},
            "grid": {"type": "string", "description": "自定义档网格 列x行，如 2x2、3x3（自动放行≤3x3）"},
            "sheet_size": {"type": "string", "description": "自定义档画布，如 1080p/720p/1920x1080（自动放行≤1080P）"},
            "text_budget": {"type": "integer", "description": "自定义档文字稿字数上限（0-2048 自动放行）"},
            "sample_interval": {"type": "number", "description": "自定义档基础采样间隔秒（默认5，自动放行1-30）"},
            "range": {"type": "string", "description": "只采样该时间段，如 01:10-02:30 或 70-150（视频绝对时间）"},
            "confirm_tier": {"type": "boolean", "description": "用户已确认超出可用档位时传 true（--confirm-tier）"},
            "confirm_advanced": {"type": "boolean", "description": "用户已确认自定义进阶参数时传 true（--confirm-advanced）"},
            "refresh_data": {"type": "boolean", "description": "忽略共享原始缓存，强制刷新 B站元数据/热评与采样分段 VIP 弹幕"},
            "profile": {"type": "string", "enum": ["summary", "qa", "detail"], "description": "旧版 v2.12 扫描模式（可选；与 tier/自定义参数互斥）"},
            "resolution": {"type": "integer", "enum": [360, 480, 720, 1080], "description": "B站源视频分辨率上限（按短边算）：固定档最高 720（默认 720），仅 tier=custom 可用 1080；全局不抓 4K/8K"},
            "video_codec": {"type": "string", "enum": ["hevc", "avc", "av1"], "description": "B站视频编码优先，默认 hevc（同分辨率体积小于 avc）"},
            "audio_quality": {"type": "integer", "enum": [64, 132, 192], "description": "B站音频档位（K），默认 64"},
            "out": {"type": "string", "description": "可选输出目录；省略则稳定复用 ~/.vlm-watch/mcp-runs/<BV>_p<page>/（同一视频同目录，不再加时间戳）"},
            "images": {"type": "boolean", "description": "是否把拼图 PNG 作为 MCP 图像内容回传，默认 true"},
            **VISION_PROPS,
        }, ["target"]),
    },
    {
        "name": "vlm_watch_frames",
        "description": "看本地视频或直链视频：抽帧生成带时间码拼图与结构化文字稿 summary.txt，返回 JSON 并回传拼图图像。video 为本地文件绝对路径或可下载链接。默认 low 档；tier/自定义/range 与 vlm_watch_bili 相同，锁定/进阶确认规则一致；可选 vision 内置视觉描述（默认 off）。",
        "inputSchema": _schema({
            "video": {"type": "string", "description": "本地视频绝对路径或 URL"},
            "tier": {"type": "string", "enum": ["minimum", "low", "medium", "high", "max", "custom"], "description": "档位，默认 low；custom 用下方自定义参数"},
            "sheets": {"type": "integer", "description": "自定义档拼图张数（0=纯文字稿）"},
            "grid": {"type": "string", "description": "自定义档网格 列x行，如 2x2、3x3"},
            "sheet_size": {"type": "string", "description": "自定义档画布，如 1080p/720p/1920x1080"},
            "text_budget": {"type": "integer", "description": "自定义档文字稿字数上限"},
            "sample_interval": {"type": "number", "description": "自定义档基础采样间隔秒（默认5）"},
            "range": {"type": "string", "description": "只采样该时间段，如 01:10-02:30 或 70-150"},
            "confirm_tier": {"type": "boolean", "description": "用户已确认超出可用档位时传 true"},
            "confirm_advanced": {"type": "boolean", "description": "用户已确认自定义进阶参数时传 true"},
            "refresh_data": {"type": "boolean", "description": "忽略共享原始缓存强制刷新（仅 B站视频有效）"},
            "profile": {"type": "string", "enum": ["summary", "qa", "detail"], "description": "旧版 v2.12 扫描模式（可选；与 tier/自定义参数互斥）"},
            "out": {"type": "string", "description": "可选输出目录"},
            "images": {"type": "boolean", "description": "是否回传拼图图像，默认 true"},
            **VISION_PROPS,
        }, ["video"]),
    },
    {
        "name": "bili_ro_hot",
        "description": "B站热搜榜（只读）。返回 rank/keyword/heat_score/url。",
        "inputSchema": _schema({
            "limit": {"type": "integer", "description": "返回条数，默认 5，范围 1-50"},
        }),
    },
    {
        "name": "bili_ro_search",
        "description": "B站搜索（只读）：搜视频/账号/专栏/直播/番剧；视频可叠加日期范围、总时长范围与排序。",
        "inputSchema": _schema({
            "keyword": {"type": "string", "description": "搜索关键词"},
            "type": {"type": "string", "enum": ["video", "user", "article", "live", "bangumi", "all"], "description": "类型，默认 video"},
            "limit": {"type": "integer", "description": "返回条数，默认 5，范围 1-50"},
            "order": {"type": "string", "enum": ["totalrank", "click", "pubdate", "dm", "stow", "scores"], "description": "视频排序：综合/最多播放/最新/最多弹幕/最多收藏/最多评论"},
            "date_from": {"type": "string", "description": "发布日期下限 YYYY-MM-DD（含当天，UTC+8）"},
            "date_to": {"type": "string", "description": "发布日期上限 YYYY-MM-DD（含当天，UTC+8）"},
            "min_duration": {"type": "string", "description": "视频总时长下限（秒或 mm:ss / hh:mm:ss）"},
            "max_duration": {"type": "string", "description": "视频总时长上限（秒或 mm:ss / hh:mm:ss）"},
        }, ["keyword"]),
    },
    {
        "name": "bili_ro_video",
        "description": "B站视频详情（只读）：标题/UP/播放数据/标签/封面/简介/合集/评论及评论图片GIF元数据。",
        "inputSchema": _schema({
            "target": {"type": "string", "description": "BV号/av号/B站链接"},
            "comments": {"type": "integer", "description": "一级评论条数，默认 0，范围 0-100"},
            "full": {"type": "boolean", "description": "是否取完整详情（关闭 LEAN）"},
            "no_cover": {"type": "boolean", "description": "是否跳过封面下载"},
            "no_comment_media": {"type": "boolean", "description": "是否跳过评论图片/GIF下载"},
        }, ["target"]),
    },
    {
        "name": "bili_ro_favorites",
        "description": "B站收藏夹（只读）：省略 folder 列出收藏夹；传 folder（标题或 media_id）获取指定收藏夹内容。标题支持忽略空格/大小写，匹配失败会返回可用收藏夹列表。",
        "inputSchema": _schema({
            "folder": {"type": "string", "description": "收藏夹标题（如 收藏夹名称）或 media_id；省略则列出收藏夹"},
            "uid": {"type": "string", "description": "可选：目标用户 UID；省略=当前登录账号"},
            "variant": {"type": "string", "enum": ["auto", "created", "collected", "both"], "description": "仅列表模式：created 自己创建（默认）/collected 收藏的/both 两者"},
            "content_variant": {"type": "string", "enum": ["auto", "list", "ids"], "description": "内容获取方式，默认 auto"},
            "limit": {"type": "integer", "description": "最多返回条目数，默认 50，范围 1-500"},
            "max_pages": {"type": "integer", "description": "最多翻页数，默认 3，范围 1-50"},
        }),
    },
    {
        "name": "bili_ro",
        "description": "B站只读查询通用入口（只发白名单 GET，不写账号数据）。各子命令参数不同：messages 可传 args=['my']；video 可传 args=['BV1...','--slim']；查指定收藏夹优先用 bili_ro_favorites，或用 args=['--folder','<media_id>']。",
        "inputSchema": _schema({
            "subcommand": {"type": "string", "enum": BILI_RO_SUBCOMMANDS, "description": "bili-ro 子命令"},
            "args": {"type": "array", "items": {"type": "string"}, "description": "该子命令的附加参数数组（不是所有子命令都支持 --slim）"},
        }, ["subcommand"]),
    },
    {
        "name": "vlm_watch_sharecard",
        "description": "解析B站分享卡截图（含二维码），返回对应视频信息。image 为本地截图绝对路径。",
        "inputSchema": _schema({
            "image": {"type": "string", "description": "本地图片路径（PNG/JPG/WebP）"},
            "title": {"type": "string", "description": "可选：卡片标题，二维码无法解码时兜底搜索"},
            "up": {"type": "string", "description": "可选：UP主名称，与 title 搭配"},
            "out": {"type": "string", "description": "可选输出目录"},
        }, ["image"]),
    },
    {
        "name": "vlm_watch_cookie_status",
        "description": "查看B站登录态是否可用（只返回状态，不回显 Cookie）。",
        "inputSchema": _schema({}),
    },
]

HANDLERS = {
    "vlm_watch_bili": _call_bili,
    "vlm_watch_frames": _call_frames,
    "bili_ro_hot": _call_hot,
    "bili_ro_search": _call_search,
    "bili_ro_video": _call_video,
    "bili_ro_favorites": _call_favorites,
    "bili_ro": _call_ro,
    "vlm_watch_sharecard": _call_sharecard,
    "vlm_watch_cookie_status": _call_cookie_status,
}


def _handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    if msg_id is None:
        # notification
        return None
    try:
        if method == "initialize":
            proto = params.get("protocolVersion") or "2025-06-18"
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "vlm-watch", "version": VERSION},
                "instructions": "AI看B站（vlm-watch）MCP：看B站视频用 vlm_watch_bili（默认低档，可传 tier/range/sheets/grid/text_budget/confirm_tier/confirm_advanced；可选 vision=auto/lmstudio/openai 开启内置视觉描述，默认 off，把拼图转成文字供只读文本的模型使用）；看本地/直链视频用 vlm_watch_frames（同样支持 vision）。收藏夹列表/内容用 bili_ro_favorites(folder=\"<收藏夹标题>\")（标题或 media_id，省略 folder 列收藏夹）；热搜 bili_ro_hot；搜索 bili_ro_search；视频详情 bili_ro_video；其他只读查询用 bili_ro，各子命令参数不同。只读，不修改账号数据，不返回 Cookie。",
            }}
        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"resources": []}}
        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"prompts": []}}
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments") or {}
            handler = HANDLERS.get(name)
            if not handler:
                return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32602, "message": f"unknown tool: {name}"}}
            if not isinstance(arguments, dict):
                arguments = {}
            result = handler(arguments)
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as exc:  # noqa: BLE001
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32603, "message": f"internal error: {exc}"}}


def _write(msg: dict[str, Any]) -> None:
    data = json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def main() -> int:
    if not CLI.exists():
        print(f"vlm_watch.py not found: {CLI}", file=sys.stderr)
        return 1
    stdin = sys.stdin.buffer
    while True:
        line = stdin.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue
        try:
            if stripped.lower().startswith(b"content-length:"):
                try:
                    length = int(stripped.split(b":", 1)[1].strip())
                except ValueError:
                    continue
                while True:
                    header = stdin.readline()
                    if header in (b"\r\n", b"\n", b""):
                        break
                body = stdin.read(length)
                msg = json.loads(body.decode("utf-8"))
            else:
                msg = json.loads(stripped.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"bad JSON-RPC input: {exc}", file=sys.stderr)
            continue
        if isinstance(msg, list):
            responses = [r for m in msg if isinstance(m, dict) for r in [_handle_message(m)] if r is not None]
            for resp in responses:
                _write(resp)
        elif isinstance(msg, dict):
            resp = _handle_message(msg)
            if resp is not None:
                _write(resp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
#!/usr/bin/env python3
"""vlm-watch 的可选内置视觉描述（拼图 → 文字）。

默认 backend=off，不联网、不新增输出字段。
显式开启后复用本地已加载的 VLM（视觉语言模型），或任意 OpenAI 兼容视觉端点，
把每张拼图转成中文文字描述，供收不到图片像素的宿主只读文字使用。

纯 Python 标准库实现；不修改原拼图文件；不记录 API key、Cookie、base64 图片。
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any

VISION_BACKENDS = ("off", "auto", "lmstudio", "openai")
DEFAULT_BACKEND = "off"
DEFAULT_BASE_URL = "http://127.0.0.1:1234"
DEFAULT_MODEL = ""
DEFAULT_MAX_TOKENS = 1536
DEFAULT_TIMEOUT = 120.0
DEFAULT_MAX_SHEETS = 4

ENV_KEYS = {
    "backend": "VLM_WATCH_VISION_BACKEND",
    "base_url": "VLM_WATCH_VISION_BASE_URL",
    "model": "VLM_WATCH_VISION_MODEL",
    "max_tokens": "VLM_WATCH_VISION_MAX_TOKENS",
    "timeout": "VLM_WATCH_VISION_TIMEOUT",
    "max_sheets": "VLM_WATCH_VISION_MAX_SHEETS",
}
ENV_API_KEY = "VLM_WATCH_VISION_API_KEY"
ENV_CONFIG = "VLM_WATCH_CONFIG"
ENV_HOME = "VLM_WATCH_HOME"

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGE_EDGE = 1024
MODELS_PROBE_TIMEOUT_MAX = 15.0
MAX_RESPONSE_BYTES = 16 * 1024 * 1024


class VisionError(Exception):
    """可降级的视觉描述错误；message 会脱敏后写入 vision.error。"""

    def __init__(self, code: str, message: str, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def config_path(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    raw = str(env.get(ENV_CONFIG) or "").strip()
    if raw:
        return Path(raw).expanduser()
    home = str(env.get(ENV_HOME) or "").strip()
    root = Path(home).expanduser() if home else (Path.home() / ".vlm-watch")
    return root / "config.json"


def _nonempty(value: Any) -> bool:
    return value is not None and str(value).strip() != ""


def _pick_value(key: str, env_key: str, explicit: dict[str, Any], env: dict[str, str],
                file_cfg: dict[str, Any]) -> tuple[Any, str]:
    """单字段逐层覆盖：显式参数 > 环境变量 > 配置文件 > 默认值。

    空字符串（典型是 model=""）视为“未指定/自动”，不覆盖下层非空值。
    """
    if key in explicit and _nonempty(explicit.get(key)):
        return explicit.get(key), "explicit"
    ev = env.get(env_key)
    if _nonempty(ev):
        return ev, "env"
    fv = file_cfg.get(key)
    if _nonempty(fv):
        return fv, "config"
    return None, "default"


def _parse_positive_int(raw: Any, name: str) -> int:
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        raise VisionError("invalid_config", f"{name} 必须是正整数，收到: {raw!r}")
    if val <= 0:
        raise VisionError("invalid_config", f"{name} 必须 > 0，收到: {raw!r}")
    return val


def _parse_positive_float(raw: Any, name: str) -> float:
    try:
        val = float(str(raw).strip())
    except (TypeError, ValueError):
        raise VisionError("invalid_config", f"{name} 必须是正数，收到: {raw!r}")
    if not (val > 0) or val != val or val in (float("inf"), float("-inf")):
        raise VisionError("invalid_config", f"{name} 必须是有限正数，收到: {raw!r}")
    return val


def resolve_config(explicit: dict[str, Any] | None = None,
                   env: dict[str, str] | None = None) -> dict[str, Any]:
    """解析并校验视觉描述配置；不在返回值之外记录/打印 API key。"""
    explicit = dict(explicit or {})
    env = os.environ if env is None else env
    cfg: dict[str, Any] = {
        "backend": DEFAULT_BACKEND,
        "requested_backend": DEFAULT_BACKEND,
        "base_url": DEFAULT_BASE_URL,
        "model": DEFAULT_MODEL,
        "max_tokens": DEFAULT_MAX_TOKENS,
        "timeout": float(DEFAULT_TIMEOUT),
        "max_sheets": DEFAULT_MAX_SHEETS,
        "api_key": str(env.get(ENV_API_KEY) or ""),
        "config_path": str(config_path(env)),
        "_config_error": None,
        "_notice": None,
        "_explicit_off": False,
    }

    explicit_backend_raw = explicit.get("backend")
    explicit_backend = str(explicit_backend_raw).strip().lower() if _nonempty(explicit_backend_raw) else ""
    cfg["_explicit_off"] = explicit_backend == "off"

    # 读配置文件（只有顶层 "vision" 段属于本功能）
    file_cfg: dict[str, Any] = {}
    path = config_path(env)
    if path.exists():
        try:
            raw_text = path.read_text(encoding="utf-8")
            parsed = json.loads(raw_text) if raw_text.strip() else {}
            if not isinstance(parsed, dict):
                cfg["_config_error"] = ("invalid_config", f"配置文件顶层必须是 JSON 对象: {path}")
            else:
                vc = parsed.get("vision")
                if vc is not None and not isinstance(vc, dict):
                    cfg["_config_error"] = ("invalid_config", f"配置文件 vision 段必须是对象: {path}")
                elif isinstance(vc, dict):
                    file_cfg = vc
        except Exception as exc:  # noqa: BLE001
            cfg["_config_error"] = ("invalid_config", f"读取配置文件失败: {path}: {type(exc).__name__}: {exc}")

    raw_backend, _src = _pick_value("backend", ENV_KEYS["backend"], explicit, env, file_cfg)
    backend_raw_for_report = str(raw_backend).strip().lower() if _nonempty(raw_backend) else DEFAULT_BACKEND
    cfg["requested_backend"] = backend_raw_for_report

    # 配置文件损坏：若本次并未开启视觉（后端仍为 off 且没有显式调优参数）则完全忽略
    has_tuning = any(
        _nonempty(explicit.get(k)) for k in ("base_url", "model", "max_tokens", "timeout", "max_sheets")
    )
    if cfg["_config_error"] and backend_raw_for_report == "off" and not has_tuning:
        return cfg

    if _nonempty(raw_backend):
        backend = str(raw_backend).strip().lower()
    else:
        backend = DEFAULT_BACKEND
    if backend not in VISION_BACKENDS:
        cfg["_notice"] = ("invalid_vision_backend",
                          f"未知 vision backend: {raw_backend!r}（可选: {', '.join(VISION_BACKENDS)}）")
        cfg["backend"] = backend
        return cfg
    cfg["backend"] = backend

    # 逐字段解析（即使某字段失败也尽量给出当前 backend，便于错误对象展示）
    raw, _ = _pick_value("base_url", ENV_KEYS["base_url"], explicit, env, file_cfg)
    base_url = str(raw).strip() if _nonempty(raw) else DEFAULT_BASE_URL
    base_url = base_url.rstrip("/")
    if base_url.endswith("/v1"):
        base_url = base_url[:-3]
    cfg["base_url"] = base_url
    u = urllib.parse.urlsplit(base_url)
    if u.scheme not in ("http", "https") or not u.netloc:
        cfg["_notice"] = ("invalid_vision_base_url", f"vision base_url 必须是 http(s) URL，收到: {base_url!r}")
        return cfg

    raw, _ = _pick_value("model", ENV_KEYS["model"], explicit, env, file_cfg)
    cfg["model"] = str(raw).strip() if _nonempty(raw) else DEFAULT_MODEL

    try:
        raw, _ = _pick_value("max_tokens", ENV_KEYS["max_tokens"], explicit, env, file_cfg)
        cfg["max_tokens"] = _parse_positive_int(raw, "max_tokens") if raw is not None else DEFAULT_MAX_TOKENS
        raw, _ = _pick_value("timeout", ENV_KEYS["timeout"], explicit, env, file_cfg)
        cfg["timeout"] = _parse_positive_float(raw, "timeout") if raw is not None else float(DEFAULT_TIMEOUT)
        raw, _ = _pick_value("max_sheets", ENV_KEYS["max_sheets"], explicit, env, file_cfg)
        cfg["max_sheets"] = _parse_positive_int(raw, "max_sheets") if raw is not None else DEFAULT_MAX_SHEETS
    except VisionError as exc:
        cfg["_notice"] = (exc.code, exc.message)
        return cfg

    if cfg["_config_error"] and backend != "off":
        cfg["_notice"] = cfg["_config_error"]

    # 只传了调优参数、但最终后端仍是 off：明确提示，不静默忽略
    if backend == "off" and has_tuning and not cfg["_explicit_off"] and cfg["_notice"] is None:
        cfg["_notice"] = (
            "vision_off",
            "视觉描述未开启：请设置 --vision-backend auto|lmstudio|openai（或 VLM_WATCH_VISION_BACKEND / config.json vision.backend）；"
            "单独的 vision-* 调优参数不会自动开启视觉调用。",
        )
    return cfg


def _redact(text: Any, cfg: dict[str, Any]) -> str:
    s = str(text)
    key = str(cfg.get("api_key") or "")
    if key:
        s = s.replace(key, "***")
    return s


def _result_base(cfg: dict[str, Any]) -> dict[str, Any]:
    """构造不包含 api_key 的公开结果骨架。"""
    return {
        "requested": True,
        "ok": False,
        "backend": str(cfg.get("backend") or "off"),
        "base_url": str(cfg.get("base_url") or ""),
        "model": str(cfg.get("model") or "") or None,
        "model_state": None,
        "sheets": [],
        "summary": "",
        "elapsed_sec": 0.0,
        "error": None,
    }


def _error_result(cfg: dict[str, Any], code: str, message: str, *, started: float,
                  model: str | None = None, model_state: str | None = None,
                  sheets: list[dict[str, Any]] | None = None, summary: str = "") -> dict[str, Any]:
    res = _result_base(cfg)
    if model is not None:
        res["model"] = model
    res["model_state"] = model_state
    res["sheets"] = sheets or []
    res["summary"] = summary
    res["elapsed_sec"] = round(max(0.0, time.time() - started), 2)
    res["error"] = _redact(f"{code}: {message}", cfg)
    res["error_code"] = code
    return res


# --------------------------------------------------------------------------- #
# HTTP（纯标准库；本机回环地址绕过系统代理）
# --------------------------------------------------------------------------- #

def _is_loopback(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1", "0.0.0.0")


def _open(req: urllib.request.Request, timeout: float):
    if _is_loopback(req.full_url):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def _http_request(url: str, *, method: str = "GET", payload: dict[str, Any] | None = None,
                  timeout: float, cfg: dict[str, Any]) -> tuple[int, str]:
    """返回 (HTTP 状态码, 原始文本)；连接失败/超时抛 VisionError。"""
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    key = str(cfg.get("api_key") or "")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _open(req, timeout) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            body = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise VisionError("response_too_large", f"视觉服务响应超过 {MAX_RESPONSE_BYTES} 字节")
            return status, body.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(MAX_RESPONSE_BYTES)
            text = body.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            text = ""
        return int(exc.code), text
    except VisionError:
        raise
    except (socket.timeout, TimeoutError):
        raise VisionError("timeout", f"请求超时（{timeout:g}s）：{url}")
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise VisionError("timeout", f"请求超时（{timeout:g}s）：{url}")
        if _is_loopback(url):
            raise VisionError("connect_failed",
                              f"无法连接 {cfg.get('base_url')}，请确认 LM Studio 本地服务器已开启（{reason}）")
        raise VisionError("connect_failed", f"无法连接 {url}（{reason}）")
    except Exception as exc:  # noqa: BLE001
        raise VisionError("request_failed", f"请求失败：{type(exc).__name__}: {exc}")


def _short_body(text: str, cfg: dict[str, Any], limit: int = 300) -> str:
    raw = _redact(text or "", cfg)
    raw = " ".join(raw.split())
    if len(raw) > limit:
        raw = raw[:limit] + "…"
    return raw


def _error_from_body(status: int, body: str, cfg: dict[str, Any]) -> str:
    """尽量从 OpenAI/LM Studio 错误体提取人类可读信息，不泄露 key/图片数据。"""
    msg = ""
    try:
        obj = json.loads(body or "{}")
        if isinstance(obj, dict):
            err = obj.get("error")
            if isinstance(err, dict):
                msg = str(err.get("message") or err.get("type") or "")
            elif err:
                msg = str(err)
            msg = msg or str(obj.get("message") or "")
    except Exception:  # noqa: BLE001
        msg = _short_body(body, cfg)
    msg = _redact(msg.strip(), cfg)
    if len(msg) > 300:
        msg = msg[:300] + "…"
    return f"HTTP {status}" + (f": {msg}" if msg else "")


def _models_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/api/v0/models"


def _chat_url(base_url: str) -> str:
    return base_url.rstrip("/") + "/v1/chat/completions"


def _probe_lmstudio(cfg: dict[str, Any]) -> tuple[int, dict[str, Any] | None, str]:
    timeout = min(float(cfg["timeout"]), MODELS_PROBE_TIMEOUT_MAX)
    status, text = _http_request(_models_url(cfg["base_url"]), timeout=timeout, cfg=cfg)
    if status != 200:
        return status, None, text
    try:
        data = json.loads(text or "{}")
    except Exception:  # noqa: BLE001
        raise VisionError("invalid_models_response", f"LM Studio 管理接口返回的不是合法 JSON: {_short_body(text, cfg)}")
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return status, data, text
    if isinstance(data, list):
        return status, {"data": data}, text
    raise VisionError("invalid_models_response", "LM Studio 管理接口响应缺少 data 列表")


def _select_loaded_vlm(payload: dict[str, Any], wanted_model: str) -> str:
    models = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        raise VisionError("invalid_models_response", "LM Studio /api/v0/models 响应缺少 data 列表")
    loaded: list[dict[str, Any]] = []
    for item in models:
        if isinstance(item, dict) and str(item.get("state") or "").strip().lower() == "loaded":
            loaded.append(item)
    loaded_vlm = [m for m in loaded if str(m.get("type") or "").strip().lower() == "vlm"]
    vlm_ids = [str(m.get("id")) for m in loaded_vlm if _nonempty(m.get("id"))]
    loaded_ids = [str(m.get("id")) for m in loaded if _nonempty(m.get("id"))]
    wanted = str(wanted_model or "").strip()

    if wanted:
        if wanted in vlm_ids:
            return wanted
        if not vlm_ids:
            cur = ", ".join(loaded_ids) if loaded_ids else "无"
            raise VisionError(
                "no_loaded_vlm",
                f"LM Studio 没有已加载的视觉模型（state=loaded 且 type=vlm）；当前已加载模型: {cur}。"
                f"不会自动加载或切换模型，请先在 LM Studio 加载视觉模型。",
            )
        raise VisionError(
            "model_not_loaded_vlm",
            f"vision_model {wanted!r} 不在已加载 VLM 候选中（不会使用未加载/非视觉模型）。"
            f"已加载 VLM 候选: {', '.join(vlm_ids)}",
        )

    if not vlm_ids:
        cur = ", ".join(loaded_ids) if loaded_ids else "无"
        raise VisionError(
            "no_loaded_vlm",
            f"LM Studio 没有已加载的视觉模型（state=loaded 且 type=vlm）；当前已加载模型: {cur}。"
            f"不会自动加载、切换或选择未加载模型，请先在 LM Studio 加载视觉模型。",
        )
    if len(vlm_ids) > 1:
        raise VisionError(
            "ambiguous_loaded_vlm",
            f"LM Studio 有多个已加载 VLM，必须显式配置 vision_model / --vision-model 指定其中一个。候选: {', '.join(vlm_ids)}",
        )
    return vlm_ids[0]


def _resolve_backend(cfg: dict[str, Any]) -> tuple[str, str, str | None]:
    """返回 (实际后端, 模型 id, model_state)；失败抛 VisionError。"""
    requested = str(cfg["backend"]).lower()
    if requested == "openai":
        model = str(cfg.get("model") or "").strip()
        if not model:
            raise VisionError("model_required", "openai 后端必须显式配置 vision_model / --vision-model")
        return "openai", model, "configured"

    if requested == "lmstudio":
        status, payload, body = _probe_lmstudio(cfg)
        if status in (404, 405):
            raise VisionError("management_api_absent",
                              f"LM Studio 管理接口不存在（HTTP {status}）：{_models_url(cfg['base_url'])}；"
                              f"请确认 base_url 指向 LM Studio（或改用 openai 后端连接其他 OpenAI 兼容端点）")
        if status != 200 or payload is None:
            raise VisionError(f"http_{status}", f"LM Studio 管理接口返回 {_error_from_body(status, body, cfg)}")
        model = _select_loaded_vlm(payload, str(cfg.get("model") or ""))
        return "lmstudio", model, "loaded"

    # auto：先按 LM Studio 管理接口探测；只有 404/405 才回退 openai；连接失败/超时绝不回退
    status, payload, body = _probe_lmstudio(cfg)
    if status in (404, 405):
        model = str(cfg.get("model") or "").strip()
        if not model:
            raise VisionError(
                "model_required",
                f"auto 探测到该端点没有 LM Studio 管理接口（HTTP {status}），已回退到 OpenAI 兼容后端；"
                f"此时必须显式配置 vision_model / --vision-model",
            )
        return "openai", model, "configured"
    if status != 200 or payload is None:
        raise VisionError(f"http_{status}", f"LM Studio 管理接口返回 {_error_from_body(status, body, cfg)}")
    model = _select_loaded_vlm(payload, str(cfg.get("model") or ""))
    return "lmstudio", model, "loaded"


# --------------------------------------------------------------------------- #
# 图片读取 / 纯标准库 PNG 缩放（不修改原文件）
# --------------------------------------------------------------------------- #

def _png_size(raw: bytes) -> tuple[int, int]:
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    width, height = struct.unpack(">II", raw[16:24])
    if width <= 0 or height <= 0:
        raise ValueError("invalid PNG size")
    return int(width), int(height)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def _encode_rgb_png(width: int, height: int, rgb: bytes) -> bytes:
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", zlib.compress(raw, 6)) + _png_chunk(b"IEND", b""))


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png_rgb(raw: bytes) -> tuple[int, int, int, bytes]:
    """只解码 8-bit RGB/RGBA、非隔行 PNG；其余类型抛 ValueError（调用方回退发原图）。"""
    pos = 8
    width = height = 0
    bit_depth = color_type = interlace = -1
    idat: list[bytes] = []
    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos:pos + 4])[0]
        tag = raw[pos + 4:pos + 8]
        data = raw[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type, _comp, _flt, interlace = struct.unpack(">IIBBBBB", data[:13])
        elif tag == b"IDAT":
            idat.append(data)
        elif tag == b"IEND":
            break
    if bit_depth != 8 or color_type not in (2, 6) or interlace != 0 or width <= 0 or height <= 0:
        raise ValueError("unsupported PNG format")
    ch = 3 if color_type == 2 else 4
    stride = width * ch
    data_raw = zlib.decompress(b"".join(idat))
    if len(data_raw) < height * (stride + 1):
        raise ValueError("truncated PNG")
    if all(data_raw[y * (stride + 1)] == 0 for y in range(height)):
        pixels = b"".join(data_raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)] for y in range(height))
        return width, height, ch, pixels
    prev = bytearray(stride)
    out = bytearray()
    for y in range(height):
        off = y * (stride + 1)
        ft = data_raw[off]
        line = bytearray(data_raw[off + 1:off + 1 + stride])
        if ft == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                left = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                left = line[i - ch] if i >= ch else 0
                up = prev[i]
                up_left = prev[i - ch] if i >= ch else 0
                line[i] = (line[i] + _paeth(left, up, up_left)) & 0xFF
        elif ft != 0:
            raise ValueError("unsupported PNG filter")
        out.extend(line)
        prev = line
    return width, height, ch, bytes(out)


def _downscale_png(raw: bytes, max_edge: int) -> tuple[bytes, int, int, int]:
    """纯标准库最近邻缩放并重编码 RGB PNG；返回 (bytes, width, height, original_bytes)。"""
    width, height, ch, pixels = _decode_png_rgb(raw)
    scale = float(max_edge) / float(max(width, height))
    nw = max(1, int(round(width * scale)))
    nh = max(1, int(round(height * scale)))
    if nw >= width and nh >= height:
        return raw, width, height, len(raw)
    xs = [min(width - 1, int((x + 0.5) * width / nw)) for x in range(nw)]
    src_stride = width * ch
    out = bytearray(nw * nh * 3)
    for y in range(nh):
        sy = min(height - 1, int((y + 0.5) * height / nh))
        row = pixels[sy * src_stride:(sy + 1) * src_stride]
        row_off = y * nw * 3
        for x, sx in enumerate(xs):
            p = sx * ch
            d = row_off + x * 3
            if ch == 3:
                out[d:d + 3] = row[p:p + 3]
            else:
                out[d] = row[p]
                out[d + 2] = row[p + 2]
    return _encode_rgb_png(nw, nh, bytes(out)), nw, nh, len(raw)


def _prepare_image(path: Path, cfg: dict[str, Any]) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise VisionError("image_read_failed", f"读取拼图失败: {path}: {exc}")
    original_bytes = len(raw)
    try:
        w, h = _png_size(raw)
    except Exception:  # noqa: BLE001
        w = h = 0
    sent = raw
    sent_w, sent_h = w, h
    mime = "image/png"
    resized = False
    preprocess_error = None
    if (original_bytes > MAX_IMAGE_BYTES or max(w, h) > MAX_IMAGE_EDGE) and w and h:
        try:
            sent, sent_w, sent_h, _ = _downscale_png(raw, MAX_IMAGE_EDGE)
            resized = (sent is not raw)
        except Exception as exc:  # noqa: BLE001
            preprocess_error = f"{type(exc).__name__}: {exc}"
            sent = raw
            sent_w, sent_h = w, h
    image_info = {
        "original_width": w,
        "original_height": h,
        "original_bytes": original_bytes,
        "sent_width": sent_w,
        "sent_height": sent_h,
        "sent_mime": mime,
        "sent_bytes": len(sent),
        "resized": bool(resized),
    }
    if preprocess_error:
        image_info["preprocess_error"] = preprocess_error
    return {"bytes": sent, "mime": mime, "info": image_info}


# --------------------------------------------------------------------------- #
# 提示词与单张描述
# --------------------------------------------------------------------------- #

def _fmt_ts(sec: Any) -> str:
    try:
        t = max(0.0, float(sec))
    except (TypeError, ValueError):
        return "?"
    m = int(t // 60)
    s = t - m * 60
    return f"{m:02d}:{s:04.1f}"


def build_prompt(sheet: dict[str, Any], frames: list[dict[str, Any]] | None = None,
                 *, tier: str = "", layout: str = "") -> str:
    """只带中性拼图元数据，不带 B站标题/评论/弹幕/简介。"""
    cols = int(sheet.get("cols") or 0)
    rows = int(sheet.get("rows") or 0)
    fid_list = list(sheet.get("frame_ids") or [])
    by_id = {f.get("idx"): f for f in (frames or []) if isinstance(f, dict) and f.get("idx") is not None}
    lines = [
        f"你是一个只做画面转写的视觉描述器。这是一张视频抽帧拼图：{cols}列×{rows}行，共{len(fid_list)}格，按从左到右、从上到下排布。",
        "拼图元数据：",
        f"- 档位: {tier or '未知'}；布局: {layout or '未知'}；时间范围: {_fmt_ts(sheet.get('start'))}–{_fmt_ts(sheet.get('end'))}",
        "- 每格左上角烧有帧号和时间码；格内标有“补”的是补帧（用于补足抽样的补充帧）。",
        "- 各格帧表：",
    ]
    for pos, fid in enumerate(fid_list):
        r, c = divmod(pos, max(1, cols))
        fr = by_id.get(fid) or {}
        kind = "补帧" if (fr.get("kind") == "fill" or fr.get("fill") or fr.get("supplement")) else "采样帧"
        t = fr.get("t", sheet.get("start") if pos == 0 else sheet.get("end"))
        lines.append(f"  格{pos + 1}（第{r + 1}行第{c + 1}列）：#{fid} {_fmt_ts(t)}，{kind}")
    lines += [
        "任务：用中文简洁输出，不要输出分析过程或思考过程。",
        "1. 首段总述必须包括：几列×几行共几格；带“补”标记的格数及对应格号/帧号（如“带‘补’：格1、格3…，共N格”；没有写0格）；衣物/袖子颜色（必须写出，不可省略：用常见基础色名如粉色、紫色、蓝色、白色；浅色或介于两色之间时必须写“主色+偏色”两种，如“粉色偏淡紫”，不要只写“淡紫”）。",
        "2. 逐格一行，格式“格N（补）：主体/外貌、动作/表情、手部或互动；可见文字/水印及位置；背景具体物品”。标“补”的格子必须带“（补）”；不必抄帧号和时间码；连续格子背景相同时可写“背景同上”，但首次出现背景时要写出看到的具体物品（玩偶、摆件、盆栽、置物架等）。",
        "3. 只依据画面实际可见内容，不确定写“不确定”，不要猜测视频标题、剧情或上下文。",
    ]
    return "\n".join(lines)


def _extract_content(message: dict[str, Any]) -> str:
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("type") in (None, "text", "output_text"):
                    parts.append(str(item.get("text") or item.get("content") or ""))
        return "".join(parts).strip()
    return ""


def _call_chat(cfg: dict[str, Any], model: str, prompt: str, image_bytes: bytes,
               mime: str, max_tokens: int, *, disable_reasoning: bool = False) -> tuple[str, dict[str, Any]]:
    data_url = f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": int(max_tokens),
        "stream": False,
        "messages": [
            {"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_url}},
            ]},
        ],
    }
    if disable_reasoning:
        # LM Studio 0.4.x 支持 reasoning_effort="none" 直接关闭思考过程，避免思考词元占满正文额度/拖慢耗时
        payload["reasoning_effort"] = "none"
    chat_url = _chat_url(cfg["base_url"])
    status, text = _http_request(chat_url, method="POST", payload=payload,
                                 timeout=float(cfg["timeout"]), cfg=cfg)
    if disable_reasoning and status in (400, 422):
        # 兼容不支持 reasoning_effort 的 LM Studio / 兼容层：去掉该字段再试一次
        payload.pop("reasoning_effort", None)
        status, text = _http_request(chat_url, method="POST", payload=payload,
                                     timeout=float(cfg["timeout"]), cfg=cfg)
    if status != 200:
        raise VisionError(f"http_{status}", f"视觉请求失败：{_error_from_body(status, text, cfg)}", status=status)
    try:
        obj = json.loads(text or "{}")
    except Exception:  # noqa: BLE001
        raise VisionError("invalid_response", f"视觉服务返回的不是合法 JSON: {_short_body(text, cfg)}")
    choices = obj.get("choices") if isinstance(obj, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise VisionError("invalid_response", "视觉服务响应缺少 choices")
    choice = choices[0]
    msg = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    content = _extract_content(msg)
    usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
    reasoning_tokens = None
    details = usage.get("completion_tokens_details")
    if isinstance(details, dict):
        reasoning_tokens = details.get("reasoning_tokens")
    meta = {
        "finish_reason": choice.get("finish_reason"),
        "reasoning_present": bool(msg.get("reasoning_content") or msg.get("reasoning") or reasoning_tokens),
        "reasoning_tokens": reasoning_tokens,
        "usage": {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens") if k in usage} or None,
    }
    return content, meta


def describe_one_sheet(cfg: dict[str, Any], model: str, model_state: str | None, actual_backend: str,
                       sheet: dict[str, Any], out_dir: Path, frames: list[dict[str, Any]] | None,
                       *, tier: str = "", layout: str = "") -> dict[str, Any]:
    t0 = time.time()
    sid = sheet.get("id")
    raw_file = str(sheet.get("file") or "")
    fp = Path(raw_file)
    if not fp.is_absolute():
        fp = Path(out_dir) / fp
    fp = fp.expanduser().resolve()
    entry: dict[str, Any] = {
        "id": sid if sid is not None else fp.stem,
        "file": str(fp),
        "description": "",
        "elapsed_sec": 0.0,
        "error": None,
    }
    try:
        prepared = _prepare_image(fp, cfg)
        entry["image"] = prepared["info"]
        prompt = build_prompt(sheet, frames, tier=tier, layout=layout)
        max_tokens = int(cfg["max_tokens"])
        use_no_thinking = (actual_backend == "lmstudio")
        try:
            content, meta = _call_chat(cfg, model, prompt, prepared["bytes"], prepared["mime"], max_tokens,
                                       disable_reasoning=use_no_thinking)
        except VisionError:
            raise
        effective_max_tokens = max_tokens
        if not content:
            # Qwen3.8 等思考模型可能先耗尽 max_tokens 只输出 reasoning；重试一次并追加 /no_think
            retry_tokens = min(max(max_tokens * 2, 3072), 4096)
            if retry_tokens <= max_tokens:
                retry_tokens = max_tokens + 1024
            effective_max_tokens = retry_tokens
            retry_prompt = prompt + "\n/no_think\n请直接输出最终中文画面描述，不要输出思考过程。"
            content, meta = _call_chat(cfg, model, retry_prompt, prepared["bytes"], prepared["mime"], retry_tokens,
                                       disable_reasoning=use_no_thinking)
            if not content:
                detail = f"（finish_reason={meta.get('finish_reason') or '?'}"
                if meta.get("reasoning_tokens") is not None:
                    detail += f", reasoning_tokens={meta.get('reasoning_tokens')}"
                detail += "）"
                raise VisionError(
                    "empty_content",
                    f"视觉模型返回空正文，已提高 max_tokens 到 {retry_tokens} 并追加 /no_think 重试一次仍为空{detail}；"
                    f"可继续提高 --vision-max-tokens 或降低拼图尺寸后重试",
                )
        desc = " ".join(content.strip().split()) if "\n" not in content else content.strip()
        if not desc:
            raise VisionError("empty_content", "视觉模型返回空正文")
        entry["description"] = desc
        entry["attempts"] = 2 if effective_max_tokens != max_tokens else 1
        entry["max_tokens_effective"] = effective_max_tokens
        if meta.get("usage"):
            entry["usage"] = meta["usage"]
        entry["backend"] = actual_backend
        entry["model_state"] = model_state
    except VisionError as exc:
        entry["error"] = _redact(f"{exc.code}: {exc.message}", cfg)
        entry["error_code"] = exc.code
    except Exception as exc:  # noqa: BLE001
        entry["error"] = _redact(f"vision_failed: {type(exc).__name__}: {exc}", cfg)
        entry["error_code"] = "vision_failed"
    entry["elapsed_sec"] = round(max(0.0, time.time() - t0), 2)
    return entry


def describe_sheets(sheets: list[dict[str, Any]], *, out_dir: Path,
                    frames: list[dict[str, Any]] | None = None,
                    tier: str = "", layout: str = "",
                    explicit: dict[str, Any] | None = None,
                    env: dict[str, str] | None = None,
                    dry_run: bool = False) -> dict[str, Any] | None:
    """对拼图列表执行视觉描述；返回 vision 对象。

    默认（backend=off 且没有只传调优参数）返回 None，调用方不应增加任何输出字段。
    """
    started = time.time()
    cfg = resolve_config(explicit, env)

    if cfg["backend"] == "off":
        if cfg["_explicit_off"]:
            return None
        if cfg.get("_notice"):
            code, message = cfg["_notice"]
            return _error_result(cfg, code, message, started=started, summary="")
        return None

    if dry_run:
        return _error_result(cfg, "dry_run_skipped", "dry-run 模式不发起视觉请求、不写 vision 文件",
                             started=started, summary="")

    if cfg.get("_notice"):
        code, message = cfg["_notice"]
        return _error_result(cfg, code, message, started=started, summary="")

    try:
        actual_backend, model, model_state = _resolve_backend(cfg)
    except VisionError as exc:
        return _error_result(cfg, exc.code, exc.message, started=started, summary="")

    all_sheets = list(sheets or [])
    if not all_sheets:
        return _error_result(cfg, "no_sheets", "本次没有可描述的拼图（纯文本档或未生成拼图）",
                             started=started, model=model, model_state=model_state, summary="")

    limit = int(cfg["max_sheets"])
    to_process = all_sheets[:limit]
    skipped = all_sheets[limit:]
    entries: list[dict[str, Any]] = []
    fatal_stop: str | None = None
    for sheet in to_process:
        raw_file = str(sheet.get("file") or "")
        fp = Path(raw_file)
        if not fp.is_absolute():
            fp = Path(out_dir) / fp
        fp = fp.expanduser().resolve()
        if fatal_stop:
            entries.append({
                "id": sheet.get("id"), "file": str(fp), "description": "", "elapsed_sec": 0.0,
                "error": _redact(f"skipped_after_error: 前一次请求失败（{fatal_stop}）", cfg),
                "error_code": "skipped_after_error",
            })
            continue
        entry = describe_one_sheet(cfg, model, model_state, actual_backend, sheet, Path(out_dir),
                                   frames, tier=tier, layout=layout)
        entries.append(entry)
        if entry.get("error_code") in ("connect_failed", "timeout"):
            fatal_stop = str(entry.get("error") or entry.get("error_code"))
    for sheet in skipped:
        raw_file = str(sheet.get("file") or "")
        fp = Path(raw_file)
        if not fp.is_absolute():
            fp = Path(out_dir) / fp
        fp = fp.expanduser().resolve()
        entries.append({
            "id": sheet.get("id"), "file": str(fp), "description": "", "elapsed_sec": 0.0,
            "error": f"skipped:max_sheets（max_sheets={limit}，超出上限未描述）",
            "error_code": "skipped_max_sheets",
        })

    processed = [e for e in entries if e.get("error_code") != "skipped_max_sheets"]
    failures = [e for e in processed if e.get("error")]
    successes = [e for e in processed if e.get("description") and not e.get("error")]

    summary_parts: list[str] = []
    for e in processed:
        if e.get("description"):
            summary_parts.append(f"[{e['id']}] {e['description']}")
        elif e.get("error"):
            summary_parts.append(f"[{e['id']}] 未描述（{e['error']}）")
    if skipped:
        summary_parts.append(f"另有 {len(skipped)} 张拼图超过 max_sheets={limit}，未描述")
    summary = "\n".join(summary_parts)

    ok = bool(processed) and not failures
    err_msg = None
    err_code = None
    if not processed:
        err_code, err_msg = "no_sheets_processed", "没有处理任何拼图"
    elif failures:
        err_code = "partial_failure" if successes else "all_sheets_failed"
        err_msg = "；".join(f"{e['id']}: {e.get('error')}" for e in failures)
    res = _result_base(cfg)
    res.update({
        "ok": ok,
        "backend": actual_backend,
        "base_url": cfg["base_url"],
        "model": model,
        "model_state": model_state,
        "sheets": entries,
        "summary": summary,
        "elapsed_sec": round(max(0.0, time.time() - started), 2),
        "error": _redact(f"{err_code}: {err_msg}", cfg) if err_msg else None,
        "total_sheets": len(all_sheets),
        "processed_sheets": len(processed),
        "skipped_sheets": len(skipped),
    })
    if err_code:
        res["error_code"] = err_code
    return res


def format_vision_text(vision: dict[str, Any] | None) -> str:
    """把 vision 对象渲染为人类/主模型可读的纯文本（用于 vision.txt 与文本输出）。"""
    if not isinstance(vision, dict):
        return ""
    lines = [f"画面描述（vision，后端 {vision.get('backend')}，模型 {vision.get('model') or '未指定'}，"
             f"耗时 {vision.get('elapsed_sec', 0)}s）："]
    if vision.get("ok") is not True:
        lines.append(f"状态: 失败（{vision.get('error') or '未知错误'}）")
    if vision.get("summary"):
        lines.append(str(vision["summary"]))
    summary_text = str(vision.get("summary") or "")
    # summary 已包含各张拼图的描述；只有未出现在 summary 中的描述/错误才补列，避免重复占 token
    for s in vision.get("sheets") or []:
        if not isinstance(s, dict):
            continue
        desc = str(s.get("description") or "").strip()
        err = str(s.get("error") or "").strip()
        if desc and desc not in summary_text:
            lines.append(f"[{s.get('id')} | {s.get('file')} | {s.get('elapsed_sec', 0)}s]")
            lines.append(desc)
        elif err and err not in summary_text and err != str(vision.get("error") or ""):
            lines.append(f"[{s.get('id')}] 失败：{err}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 自检（纯标准库 mock HTTP 服务；不接触真实 LM Studio）
# --------------------------------------------------------------------------- #

def selftest() -> None:
    import tempfile
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    # 配置优先级 / 空 model / 显式 off
    with tempfile.TemporaryDirectory(prefix="vlm_vision_cfg_") as td:
        td_p = Path(td)
        cfg_file = td_p / "config.json"
        cfg_file.write_text(json.dumps({"vision": {
            "backend": "openai", "base_url": "http://127.0.0.1:9999",
            "model": "file-model", "max_tokens": 2048, "timeout": 33, "max_sheets": 2,
        }}), encoding="utf-8")
        env = {"VLM_WATCH_CONFIG": str(cfg_file), "VLM_WATCH_HOME": str(td_p)}
        c = resolve_config({}, env)
        assert c["backend"] == "openai" and c["base_url"] == "http://127.0.0.1:9999"
        assert c["model"] == "file-model" and c["max_tokens"] == 2048 and c["max_sheets"] == 2
        c = resolve_config({"backend": "off", "max_sheets": 1}, env)
        assert c["backend"] == "off" and c["_explicit_off"] and c["max_sheets"] == 1, c
        c = resolve_config({"model": ""}, env)
        assert c["model"] == "file-model", c  # 空字符串不覆盖下层非空值
        c = resolve_config({"model": "cli-model", "timeout": "5"}, env)
        assert c["model"] == "cli-model" and c["timeout"] == 5.0, c
        env2 = {**env, "VLM_WATCH_VISION_BACKEND": "lmstudio", "VLM_WATCH_VISION_MODEL": "env-model",
                "VLM_WATCH_VISION_MAX_SHEETS": "3"}
        c = resolve_config({"model": ""}, env2)
        assert c["backend"] == "lmstudio" and c["model"] == "env-model" and c["max_sheets"] == 3, c
        c = resolve_config({"backend": "off"}, env2)
        assert c["backend"] == "off" and c["_explicit_off"], c
        c = resolve_config({"model": "only-tuning"}, {"VLM_WATCH_CONFIG": str(td_p / "none.json")})
        assert c["backend"] == "off" and c["_notice"] and c["_notice"][0] == "vision_off", c
        assert resolve_config(None, {"VLM_WATCH_CONFIG": str(td_p / "none.json")})["backend"] == "off"
        # API key 只从环境变量读取，且不进公开结果
        env3 = {**env, "VLM_WATCH_VISION_API_KEY": "sk-secret-test"}
        c = resolve_config({"backend": "openai", "model": "m"}, env3)
        assert c["api_key"] == "sk-secret-test"
        r = _error_result(c, "http_500", "bad key sk-secret-test", started=time.time())
        assert "sk-secret-test" not in json.dumps(r, ensure_ascii=False) and "api_key" not in r

    # PNG 缩放
    w0, h0 = 320, 180
    raw_rgb = bytes((x * 7 + y * 3) % 256 for y in range(h0) for x in range(w0 * 3))
    png = _encode_rgb_png(w0, h0, raw_rgb)
    assert _png_size(png) == (w0, h0)
    small_png, nw, nh, _ = _downscale_png(png, 160)
    assert (nw, nh) == (160, 90) and _png_size(small_png) == (160, 90)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"

    # mock HTTP 服务
    state: dict[str, Any] = {
        "models_status": 200,
        "models": [{"id": "vlm-one", "type": "vlm", "state": "loaded"}],
        "chat_status": 200,
        "chat_content": "描述正文",
        "chat_sequence": None,
        "requests": [],
        "sleep": 0.0,
        "error_body": "",
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # noqa: A003
            return

        def _send(self, status: int, obj: Any):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass  # 超时用例会主动断开连接

        def do_GET(self):  # noqa: N802
            if self.path == "/api/v0/models":
                if state["models_status"] != 200:
                    self._send(state["models_status"], {"error": {"message": state["error_body"] or "no management api"}})
                else:
                    self._send(200, {"data": state["models"]})
            else:
                self._send(404, {"error": {"message": "not found"}})

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length)
            try:
                payload = json.loads(body.decode("utf-8"))
            except Exception:  # noqa: BLE001
                payload = {}
            state["requests"].append({"path": self.path, "payload": payload,
                                      "auth": self.headers.get("Authorization")})
            if state["sleep"]:
                time.sleep(state["sleep"])
            if state["chat_status"] != 200:
                self._send(state["chat_status"], {"error": {"message": state["error_body"] or "server error"}})
                return
            seq = state["chat_sequence"]
            if seq:
                idx = min(len([r for r in state["requests"] if r["path"].endswith("/v1/chat/completions")]) - 1, len(seq) - 1)
                item = seq[idx]
            else:
                item = {"content": state["chat_content"]}
            msg = {"role": "assistant", "content": item.get("content", "")}
            if item.get("reasoning_content"):
                msg["reasoning_content"] = item["reasoning_content"]
            self._send(200, {"choices": [{"message": msg, "finish_reason": item.get("finish_reason", "stop")}],
                             "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                                       "completion_tokens_details": {"reasoning_tokens": item.get("reasoning_tokens", 0)}}})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with tempfile.TemporaryDirectory(prefix="vlm_vision_test_") as td:
            td_p = Path(td)
            sheet_p = td_p / "sheets" / "sheet_001.png"
            sheet_p.parent.mkdir(parents=True)
            sheet_p.write_bytes(png)
            sheet_p2 = td_p / "sheets" / "sheet_002.png"
            sheet_p2.write_bytes(png)
            sheets = [
                {"id": 1, "file": "sheets/sheet_001.png", "start": 0.0, "end": 4.0, "cols": 2, "rows": 2,
                 "frame_ids": [1, 2, 3, 4]},
                {"id": 2, "file": "sheets/sheet_002.png", "start": 5.0, "end": 9.0, "cols": 2, "rows": 2,
                 "frame_ids": [5, 6, 7, 8]},
            ]
            frames = [{"idx": i, "t": float(i), "kind": "fill" if i == 2 else "sample"} for i in range(1, 9)]
            env_mock = {"VLM_WATCH_CONFIG": str(td_p / "no-config.json"), "VLM_WATCH_HOME": str(td_p)}
            base_explicit = {"backend": "lmstudio", "base_url": base, "max_sheets": 1, "timeout": 2}

            # 默认 off：返回 None
            assert describe_sheets(sheets, out_dir=td_p, frames=frames, env=env_mock) is None

            # 单个 loaded VLM 自动选择 + 请求结构 + 最多 1 张跳过第 2 张
            state["requests"].clear()
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, tier="low", layout="landscape", explicit=base_explicit, env=env_mock)
            assert res and res["ok"] and res["backend"] == "lmstudio" and res["model"] == "vlm-one", res
            assert res["model_state"] == "loaded" and res["processed_sheets"] == 1 and res["skipped_sheets"] == 1
            assert res["sheets"][0]["description"] == "描述正文"
            assert res["sheets"][1]["error_code"] == "skipped_max_sheets"
            req = state["requests"][-1]
            assert req["path"] == "/v1/chat/completions" and req["payload"]["model"] == "vlm-one"
            parts = req["payload"]["messages"][0]["content"]
            prompt_text = parts[0]["text"]
            assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
            assert "补帧" in prompt_text and "第1行第1列" in prompt_text and "#2" in prompt_text
            for forbidden in ("视频标题", "弹幕", "热评", "评论"):
                assert forbidden not in prompt_text.replace("不要猜测视频标题", ""), forbidden
            assert len(res["summary"]) > 0 and res["sheets"][0]["image"]["sent_width"] == 320

            # 多 loaded VLM 未指定 -> 报错列候选；指定匹配 -> 成功
            state["models"] = [{"id": "vlm-one", "type": "vlm", "state": "loaded"},
                               {"id": "vlm-two", "type": "vlm", "state": "loaded"},
                               {"id": "llm-only", "type": "llm", "state": "loaded"}]
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, explicit=base_explicit, env=env_mock)
            assert res and not res["ok"] and res["error_code"] == "ambiguous_loaded_vlm"
            assert "vlm-one" in res["error"] and "vlm-two" in res["error"]
            res = describe_sheets(sheets, out_dir=td_p, frames=frames,
                                  explicit={**base_explicit, "model": "vlm-two"}, env=env_mock)
            assert res and res["ok"] and res["model"] == "vlm-two", res

            # 0 loaded / 只加载非视觉 -> 报错不选 not-loaded
            state["models"] = [{"id": "vlm-not-loaded", "type": "vlm", "state": "not-loaded"},
                               {"id": "llm-only", "type": "llm", "state": "loaded"}]
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, explicit=base_explicit, env=env_mock)
            assert res and not res["ok"] and res["error_code"] == "no_loaded_vlm" and "llm-only" in res["error"]
            res = describe_sheets(sheets, out_dir=td_p, frames=frames,
                                  explicit={**base_explicit, "model": "vlm-not-loaded"}, env=env_mock)
            assert res and not res["ok"] and res["error_code"] == "no_loaded_vlm"

            # 管理接口 404 + auto：无 model 报错；有 model 走 openai
            state["models"] = [{"id": "vlm-one", "type": "vlm", "state": "loaded"}]
            state["models_status"] = 404
            state["requests"].clear()
            auto_args = {"backend": "auto", "base_url": base, "max_sheets": 1, "timeout": 2}
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, explicit=auto_args, env=env_mock)
            assert res and not res["ok"] and res["error_code"] == "model_required", res
            res = describe_sheets(sheets, out_dir=td_p, frames=frames,
                                  explicit={**auto_args, "model": "remote-vlm"}, env=env_mock)
            assert res and res["ok"] and res["backend"] == "openai" and res["model"] == "remote-vlm", res
            assert res["model_state"] == "configured"

            # lmstudio 管理接口 404 -> 报错，不回退 openai
            res = describe_sheets(sheets, out_dir=td_p, frames=frames,
                                  explicit={"backend": "lmstudio", "base_url": base, "model": "x", "max_sheets": 1, "timeout": 2},
                                  env=env_mock)
            assert res and not res["ok"] and res["error_code"] == "management_api_absent", res
            state["models_status"] = 200

            # 空正文：首次只回 reasoning -> 第二次自动 retry（max_tokens 提高且 prompt 含 /no_think）
            state["chat_sequence"] = [
                {"content": "", "reasoning_content": "思考中...", "finish_reason": "length", "reasoning_tokens": 1536},
                {"content": "重试后的描述", "finish_reason": "stop"},
            ]
            state["requests"].clear()
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, explicit=base_explicit, env=env_mock)
            assert res and res["ok"] and res["sheets"][0]["description"] == "重试后的描述", res
            assert res["sheets"][0]["attempts"] == 2 and res["sheets"][0]["max_tokens_effective"] == 3072
            chat_reqs = [r for r in state["requests"] if r["path"].endswith("/v1/chat/completions")]
            assert len(chat_reqs) == 2 and "/no_think" not in chat_reqs[0]["payload"]["messages"][0]["content"][0]["text"]
            assert "/no_think" in chat_reqs[1]["payload"]["messages"][0]["content"][0]["text"]
            assert chat_reqs[1]["payload"]["max_tokens"] == 3072

            # 重试后仍空 -> empty_content
            state["chat_sequence"] = [{"content": "", "reasoning_content": "still thinking"}]
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, explicit=base_explicit, env=env_mock)
            assert res and not res["ok"] and res["error_code"] in ("all_sheets_failed", "partial_failure")
            assert res["sheets"][0]["error_code"] == "empty_content"
            state["chat_sequence"] = None

            # HTTP 500 + key 不回显
            state["chat_status"] = 500
            state["error_body"] = "boom sk-secret-test"
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, explicit=base_explicit,
                                  env={**env_mock, "VLM_WATCH_VISION_API_KEY": "sk-secret-test"})
            assert res and not res["ok"] and res["sheets"][0]["error_code"] == "http_500"
            assert "sk-secret-test" not in json.dumps(res, ensure_ascii=False)
            assert state["requests"][-1]["auth"] == "Bearer sk-secret-test"
            state["chat_status"] = 200

            # timeout
            state["sleep"] = 0.7
            res = describe_sheets(sheets, out_dir=td_p, frames=frames,
                                  explicit={**base_explicit, "timeout": 0.15}, env=env_mock)
            assert res and not res["ok"] and res["sheets"][0]["error_code"] == "timeout", res
            state["sleep"] = 0.0

            # 连接失败/超时（未监听端口）不静默回退到 openai
            dead_port = 1
            state["requests"].clear()
            res = describe_sheets(sheets, out_dir=td_p, frames=frames,
                                  explicit={"backend": "auto", "base_url": f"http://127.0.0.1:{dead_port}",
                                            "model": "m", "max_sheets": 1, "timeout": 0.3}, env=env_mock)
            assert res and not res["ok"] and res["error_code"] in ("connect_failed", "timeout"), res
            assert not [r for r in state["requests"] if r["path"].endswith("/v1/chat/completions")]

            # 纯文本档没有拼图
            res = describe_sheets([], out_dir=td_p, frames=[], explicit=base_explicit, env=env_mock)
            assert res and not res["ok"] and res["error_code"] == "no_sheets", res

            # dry-run 不发请求
            state["requests"].clear()
            res = describe_sheets(sheets, out_dir=td_p, frames=frames, explicit=base_explicit, env=env_mock, dry_run=True)
            assert res and not res["ok"] and res["error_code"] == "dry_run_skipped" and not state["requests"]
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        selftest()
        print("vision_desc selftest OK")
    else:
        print("usage: vision_desc.py selftest")
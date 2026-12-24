#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bili_share.py — 「AI看B站」B站图片分享卡片解析层（纯 Python 标准库 + ffmpeg/ffprobe）。

能力：
- 从 B站图片分享截图（如「保存图片至相册 / 打开哔哩哔哩观看视频」卡片）中，
  离线识别并解码二维码（纯 Python QR 解码：定位图案 → 仿射采样 → 格式信息 →
  反掩码 → 反交织 → Reed-Solomon 纠错 → 分段解析）；
- 从二维码内容提取 URL / BV / av，解析 b23.tv / bili2233.cn 等短链；
- 识别是否为 B站分享卡，并分类目标类型（video / bangumi / live / space / dynamic /
  article / favorites / bilibili_page / unknown）；
- 供 vlm_watch.py `sharecard` 子命令一条龙调用 bili_ro 获取视频详情并保存封面。

设计原则与插件一致：纯标准库，不依赖 PIL / OpenCV / pyzbar；图像解码走 ffmpeg
（与视频预处理共用依赖）。文本层面（标题/UP主/播放数）若二维码无法解码，可由上层
视觉模型读图后通过 `sharecard --title ... --up ...` 走 B站搜索兜底。
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PLUGIN_NAME = "AI看B站"
SHARE_SCHEMA = "ai-bilibili-sharecard/1"
FALLBACK_TEXT = "无法获取或为空"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
BILI_REFERER = "https://www.bilibili.com/"

SHORT_HOSTS = frozenset({"b23.tv", "bili2233.cn", "bili22.cn", "bili33.cn"})
BILI_HOST_SUFFIXES = (
    "bilibili.com", "b23.tv", "bili2233.cn", "bili22.cn", "bili33.cn", "bilibili.tv",
)


class ShareCardError(Exception):
    """图片分享卡解析错误（带可读 code 供 JSON envelope 使用）。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message}


# --------------------------------------------------------------------------- #
# 纯标准库 QR 解码器（字节 / 字母数字 / 数字模式；ECC L/M/Q/H；版本 1–40；RS 纠错）
# --------------------------------------------------------------------------- #

# Reed-Solomon：每块纠错码字数 [ECC 级别 L, M, Q, H][版本 1..40]（下标 0 占位 -1）
ECC_PER_BLOCK = (
    (-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28),
    (-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
)
NUM_BLOCKS = (
    (-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25),
    (-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49),
    (-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68),
    (-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81),
)
ECC_BITS_TO_LEVEL = {1: "L", 0: "M", 3: "Q", 2: "H"}
ECC_LEVEL_TO_INDEX = {"L": 0, "M": 1, "Q": 2, "H": 3}
# 注意：与 bili_qr.py 编码器一致——掩码在 fn(x, y) == 0 时翻转
MASKS = (
    lambda x, y: (x + y) % 2,
    lambda x, y: y % 2,
    lambda x, y: x % 3,
    lambda x, y: (x + y) % 3,
    lambda x, y: (x // 3 + y // 2) % 2,
    lambda x, y: x * y % 2 + x * y % 3,
    lambda x, y: (x * y % 2 + x * y % 3) % 2,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2,
)

# GF(256) 表（本原多项式 0x11D）
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _gf_div(a: int, b: int) -> int:
    if a == 0:
        return 0
    if b == 0:
        raise ZeroDivisionError("GF(256) division by zero")
    return _GF_EXP[(_GF_LOG[a] - _GF_LOG[b]) % 255]


def _gf_pow(a: int, n: int) -> int:
    if n == 0:
        return 1
    if a == 0:
        return 0
    return _GF_EXP[(_GF_LOG[a] * n) % 255]


def _num_raw_data_modules(ver: int) -> int:
    result = (16 * ver + 128) * ver + 64
    if ver >= 2:
        numalign = ver // 7 + 2
        result -= (25 * numalign - 10) * numalign - 55
        if ver >= 7:
            result -= 36
    return result


def _alignment_positions(version: int, size: int) -> list[int]:
    if version == 1:
        return []
    numalign = version // 7 + 2
    step = ((version * 8 + numalign * 3 + 5) // (numalign * 4 - 4)) * 2
    return [6] + sorted(size - 7 - i * step for i in range(numalign - 1))


def _function_mask(size: int, version: int) -> list[list[bool]]:
    """标记功能模块（定位/校正/时序/格式/版本/暗模块），用于跳过数据读取与反掩码。"""
    fm = [[False] * size for _ in range(size)]
    for x0, y0 in ((0, 0), (size - 8, 0), (0, size - 8)):
        for y in range(y0, min(y0 + 8, size)):
            row = fm[y]
            for x in range(x0, min(x0 + 8, size)):
                row[x] = True
    for i in range(size):
        fm[6][i] = True
        fm[i][6] = True
    pos = _alignment_positions(version, size)
    for i, cx in enumerate(pos):
        for j, cy in enumerate(pos):
            if (i, j) in ((0, 0), (0, len(pos) - 1), (len(pos) - 1, 0)):
                continue
            for dy in range(-2, 3):
                row = fm[cy + dy]
                for dx in range(-2, 3):
                    row[cx + dx] = True
    # 格式信息（两份）与固定暗模块
    for i in range(0, 6):
        fm[i][8] = True
    fm[7][8] = fm[8][8] = fm[8][7] = True
    for i in range(9, 15):
        fm[8][14 - i] = True
    for i in range(0, 8):
        fm[8][size - 1 - i] = True
    for i in range(8, 15):
        fm[size - 15 + i][8] = True
    fm[size - 8][8] = True
    if version >= 7:
        for i in range(18):
            a = size - 11 + i % 3
            b = i // 3
            fm[b][a] = True
            fm[a][b] = True
    return fm


def _decode_format(mat: list[list[bool]]) -> tuple[int, int, int]:
    """读两份格式信息（BCH(15,5) 去掩码后找最近合法码字）。返回 (汉明距离, ecc_bits, mask)。"""
    size = len(mat)

    def bit1(i: int) -> bool:
        if i <= 5:
            return mat[i][8]
        if i == 6:
            return mat[7][8]
        if i == 7:
            return mat[8][8]
        if i == 8:
            return mat[8][7]
        return mat[8][14 - i]

    def bit2(i: int) -> bool:
        if i <= 7:
            return mat[8][size - 1 - i]
        return mat[size - 15 + i][8]

    v1 = v2 = 0
    for i in range(15):
        if bit1(i):
            v1 |= 1 << i
        if bit2(i):
            v2 |= 1 << i
    best = (99, 0, 0)
    for ecc_bits in range(4):
        for mask in range(8):
            data = (ecc_bits << 3) | mask
            rem = data
            for _ in range(10):
                rem = (rem << 1) ^ ((rem >> 9) * 0x537)
            code = ((data << 10) | rem) ^ 0x5412
            for v in (v1, v2):
                d = bin(code ^ v).count("1")
                if d < best[0]:
                    best = (d, ecc_bits, mask)
    return best


def _rs_correct(codeword: bytearray, nsym: int) -> bytearray | None:
    """Reed-Solomon 纠错（最多 nsym//2 个符号错误）。成功返回纠正后的码字，失败返回 None。"""
    n = len(codeword)
    if nsym <= 0 or n <= nsym:
        return bytearray(codeword)
    # 伴随式 S_j = C(α^j)
    synd = [0] * nsym
    for j in range(nsym):
        a = _GF_EXP[j % 255]
        v = 0
        for b in codeword:
            v = _gf_mul(v, a) ^ b
        synd[j] = v
    if not any(synd):
        return bytearray(codeword)
    # Berlekamp–Massey：求错误定位多项式 Λ(x)
    C = [1] + [0] * nsym
    B = [1] + [0] * nsym
    L = 0
    m = 1
    b = 1
    for nn in range(nsym):
        d = synd[nn]
        for i in range(1, L + 1):
            d ^= _gf_mul(C[i], synd[nn - i])
        if d == 0:
            m += 1
        elif 2 * L <= nn:
            T = C[:]
            coef = _gf_div(d, b)
            for i in range(nsym + 1 - m):
                C[i + m] ^= _gf_mul(coef, B[i])
            L = nn + 1 - L
            B = T
            b = d
            m = 1
        else:
            coef = _gf_div(d, b)
            for i in range(nsym + 1 - m):
                C[i + m] ^= _gf_mul(coef, B[i])
            m += 1
    if L == 0 or L > nsym // 2:
        return None
    locator = C[:L + 1]

    def eval_poly(poly: list[int], x: int) -> int:
        v = 0
        for coef in reversed(poly):
            v = _gf_mul(v, x) ^ coef
        return v

    # Chien 搜索错误位置（p 为码字下标，从最高次项开始）
    err_pos: list[tuple[int, int]] = []  # (p, X)
    for p in range(n):
        X = _GF_EXP[(n - 1 - p) % 255]
        Xinv = _GF_EXP[(255 - _GF_LOG[X]) % 255]
        if eval_poly(locator, Xinv) == 0:
            err_pos.append((p, X))
    if len(err_pos) != L:
        return None
    # 错误估值多项式 Ω(x) = S(x)·Λ(x) mod x^nsym
    omega = [0] * nsym
    for i, ci in enumerate(locator):
        if ci == 0:
            continue
        for j in range(nsym - i):
            omega[i + j] ^= _gf_mul(ci, synd[j])
    out = bytearray(codeword)
    for p, X in err_pos:
        Xinv = _GF_EXP[(255 - _GF_LOG[X]) % 255]
        num = eval_poly(omega, Xinv)
        den = 0
        for i in range(1, len(locator), 2):
            den ^= _gf_mul(locator[i], _gf_pow(Xinv, i - 1))
        if den == 0:
            return None
        out[p] ^= _gf_mul(X, _gf_div(num, den))
    # 校验纠错后伴随式全零
    for j in range(nsym):
        a = _GF_EXP[j % 255]
        v = 0
        for b in out:
            v = _gf_mul(v, a) ^ b
        if v != 0:
            return None
    return out


def _parse_segments(data: bytes, version: int) -> str:
    """解析 QR 数据段。遇到未知模式/非法 ECI/计数越界直接抛错返回空串，
    不再把截断/损坏的数据当合法 payload 返回（避免封面图案误识别出二进制乱码）。"""
    pos = 0
    total = len(data) * 8

    def read(n: int) -> int:
        nonlocal pos
        if pos + n > total:
            raise ValueError("out of bits")
        v = 0
        for _ in range(n):
            v = (v << 1) | ((data[pos >> 3] >> (7 - (pos & 7))) & 1)
            pos += 1
        return v

    buf = bytearray()
    try:
        while pos + 4 <= total:
            mode = read(4)
            if mode == 0:
                break
            if mode == 4:  # 字节模式
                cci = 8 if version <= 9 else 16
                cnt = read(cci)
                if cnt > total // 8 + 1:
                    raise ValueError("bad byte count")
                for _ in range(cnt):
                    buf.append(read(8))
            elif mode == 2:  # 字母数字模式
                cci = 9 if version <= 9 else 11
                cnt = read(cci)
                table = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
                while cnt >= 2:
                    v = read(11)
                    if v // 45 >= len(table) or v % 45 >= len(table):
                        raise ValueError("bad alnum")
                    buf.extend(table[v // 45].encode())
                    buf.extend(table[v % 45].encode())
                    cnt -= 2
                if cnt == 1:
                    idx = read(6)
                    if idx >= len(table):
                        raise ValueError("bad alnum")
                    buf.extend(table[idx].encode())
            elif mode == 1:  # 数字模式
                cci = 10 if version <= 9 else 12
                cnt = read(cci)
                while cnt >= 3:
                    val = read(10)
                    if val > 999:
                        raise ValueError("bad numeric")
                    buf.extend(f"{val:03d}".encode())
                    cnt -= 3
                if cnt == 2:
                    val = read(7)
                    if val > 99:
                        raise ValueError("bad numeric")
                    buf.extend(f"{val:02d}".encode())
                elif cnt == 1:
                    val = read(4)
                    if val > 9:
                        raise ValueError("bad numeric")
                    buf.extend(f"{val:01d}".encode())
            elif mode == 7:  # ECI：跳过指定位数
                b0 = read(8)
                if b0 & 0x80 == 0:
                    pass
                elif b0 & 0xC0 == 0x80:
                    read(8)
                elif b0 & 0xE0 == 0xC0:
                    read(16)
                else:
                    raise ValueError("bad eci")
            else:
                raise ValueError(f"unknown mode {mode}")
    except Exception:
        return ""
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            return buf.decode(enc)
        except Exception:
            pass
    return ""


def decode_qr_matrix(mat: list[list[bool]]) -> tuple[str | None, dict]:
    """直接从二值模块矩阵解码 QR。返回 (payload 或 None, info)。"""
    size = len(mat)
    version = (size - 17) // 4
    if size < 21 or size > 177 or version < 1 or version > 40:
        return None, {"error": f"bad qr size {size}"}
    dist, ecc_bits, mask = _decode_format(mat)
    info = {"version": version, "size": size, "format_dist": dist, "mask": mask,
            "ecc": ECC_BITS_TO_LEVEL.get(ecc_bits, "M")}
    if dist > 3:
        return None, info
    fm = _function_mask(size, version)
    fn = MASKS[mask]
    rawcw = _num_raw_data_modules(version) // 8
    bits: list[int] = []
    for right in range(size - 1, 0, -2):
        if right <= 6:
            right -= 1
        for vert in range(size):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = (size - 1 - vert) if upward else vert
                if not fm[y][x] and len(bits) < rawcw * 8:
                    val = bool(mat[y][x])
                    if not fn(x, y):
                        val = not val
                    bits.append(1 if val else 0)
    cw = bytearray()
    for i in range(0, len(bits) - 7, 8):
        b = 0
        for k in range(8):
            b = (b << 1) | bits[i + k]
        cw.append(b)
    li = ECC_LEVEL_TO_INDEX[info["ecc"]]
    nb = NUM_BLOCKS[li][version]
    ecclen = ECC_PER_BLOCK[li][version]
    numshort = nb - len(cw) % nb
    shortlen = len(cw) // nb
    blocks = [bytearray() for _ in range(nb)]
    idx = 0
    skip_round = shortlen - ecclen  # 短块在 ECC 前插 1 个对齐占位，交织时跳过该轮
    for i in range(shortlen + 1):
        for j in range(nb):
            if i == skip_round and j < numshort:
                continue
            if idx < len(cw):
                blocks[j].append(cw[idx])
                idx += 1
    corrected_blocks = []
    rs_errors = 0
    rs_failed = 0
    for blk in blocks:
        fixed = _rs_correct(blk, ecclen)
        if fixed is None:
            # 任一块 RS 纠错失败即视为解码失败；不再把未纠错的原始块当数据拼接
            # （否则封面图案会被误解码成二进制乱码 payload / 反色伪二维码）。
            rs_failed += 1
            continue
        if fixed != blk:
            rs_errors += 1
        corrected_blocks.append(fixed[:len(fixed) - ecclen])
    info["rs_blocks_corrected"] = rs_errors
    info["rs_blocks_failed"] = rs_failed
    if rs_failed:
        info["error"] = f"RS 纠错失败 {rs_failed}/{len(blocks)} 块"
        return None, info
    data = b"".join(bytes(b) for b in corrected_blocks)
    payload = _parse_segments(data, version)
    return (payload if payload else None), info


def _payload_reject_reason(payload: str, info: dict) -> str | None:
    """过滤低置信/非文本 QR payload（控制字符、乱码、格式位严重损坏且无纠错证据）。"""
    if not payload or len(payload) < 2:
        return "payload_too_short"
    ctrl = 0
    printable = 0
    for ch in payload:
        o = ord(ch)
        if (o < 32 and ch not in "\t\n\r") or o == 127 or 0x80 <= o <= 0x9F:
            ctrl += 1
        if ch.isprintable():
            printable += 1
    if ctrl:
        return "control_chars"
    if printable / float(len(payload)) < 0.98:
        return "non_printable"
    try:
        dist = int(info.get("format_dist", 0))
        corrected = int(info.get("rs_blocks_corrected", 0))
    except Exception:
        dist, corrected = 0, 0
    if dist >= 3 and corrected == 0:
        return "low_confidence_format"
    return None


def _payload_preview(payload: str, limit: int = 32) -> str:
    """给被过滤的 QR 候选生成可读的 ASCII 预览（不输出原始二进制控制字符）。"""
    out: list[str] = []
    for ch in (payload or "")[:limit]:
        o = ord(ch)
        out.append(ch if 32 <= o < 127 else f"\\x{o:02x}")
    return "".join(out)


# ---- 图像层：ffmpeg → 灰度 → 二值化 → 定位图案 → 仿射采样 ---- #

def _tool_cmd(name: str) -> str:
    """优先使用 VLM_WATCH_FFMPEG/VLM_WATCH_FFPROBE（若设置且存在），其次在 PATH 中查找。"""
    env = os.environ.get("VLM_WATCH_" + name.upper())
    if env and Path(env).exists():
        return env
    return shutil.which(name) or name


def _run_tool(cmd: list[str]) -> bytes:
    try:
        p = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as e:
        raise ShareCardError(
            "ffmpeg_missing",
            "未找到 ffmpeg/ffprobe。请先安装 FFmpeg 并确保 ffmpeg、ffprobe 在 PATH 中"
            "（Windows: winget install Gyan.FFmpeg；macOS: brew install ffmpeg；"
            "Ubuntu/Debian: sudo apt install ffmpeg），或设置 VLM_WATCH_FFMPEG / "
            "VLM_WATCH_FFPROBE 指向可执行文件。",
        ) from e
    if p.returncode != 0:
        msg = (p.stderr or b"").decode("utf-8", "replace").strip()[:300]
        raise ShareCardError("image_decode_failed", f"{cmd[0]} 读取图片失败: {msg or 'exit ' + str(p.returncode)}")
    return p.stdout


def load_gray(image: str | Path) -> tuple[bytes, int, int]:
    """用 ffprobe/ffmpeg 把任意图片（PNG/JPG/WebP 等）转为 8 位灰度原始像素。"""
    path = str(Path(image).expanduser().resolve())
    if not Path(path).is_file():
        raise ShareCardError("file_not_found", f"图片不存在: {path}")
    info = _run_tool(
        [_tool_cmd("ffprobe"), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", path]
    ).decode("utf-8", "replace").strip().splitlines()[0].strip().split(",")
    try:
        w, h = int(info[0]), int(info[1])
    except Exception as e:
        raise ShareCardError("image_decode_failed", f"无法读取图片尺寸: {info!r}") from e
    raw = _run_tool([_tool_cmd("ffmpeg"), "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "gray", "-"])
    if len(raw) != w * h:
        raise ShareCardError("image_decode_failed", f"灰度转换尺寸异常: {len(raw)} != {w}x{h}")
    return raw, w, h


def _otsu_threshold(gray: bytes) -> int:
    hist = [0] * 256
    for v in gray:
        hist[v] += 1
    total = len(gray)
    sum_all = sum(i * hist[i] for i in range(256))
    w_b = 0
    sum_b = 0
    best_var = -1.0
    best_t = 128
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best_var:
            best_var = var
            best_t = t
    return best_t


def _binarize(gray: bytes, w: int, h: int, threshold: int, invert: bool = False) -> list[bytearray]:
    res = []
    for y in range(h):
        row = gray[y * w:(y + 1) * w]
        if invert:
            res.append(bytearray(1 if v > threshold else 0 for v in row))
        else:
            res.append(bytearray(1 if v <= threshold else 0 for v in row))
    return res


def _ratio_ok(runs: list[int], unit: float) -> bool:
    """定位图案五段黑/白/黑/白/黑宽度比应为 1:1:3:1:1。"""
    return (
        abs(runs[0] - unit) <= unit * 0.65
        and abs(runs[1] - unit) <= unit * 0.65
        and abs(runs[2] - 3 * unit) <= unit * 1.3
        and abs(runs[3] - unit) <= unit * 0.65
        and abs(runs[4] - unit) <= unit * 0.65
    )


def _vertical_finder(binimg: list[bytearray], x: int, y: int, h: int):
    col = [binimg[yy][x] for yy in range(h)]
    if col[y] != 1:
        return None, None
    y0 = y
    while y0 - 1 >= 0 and col[y0 - 1] == 1:
        y0 -= 1
    y1 = y
    while y1 + 1 < h and col[y1 + 1] == 1:
        y1 += 1
    center_len = y1 - y0 + 1
    above = []
    cur = y0 - 1
    for want_val in (0, 1):
        if cur < 0 or col[cur] != want_val:
            return None, None
        n = 0
        while cur >= 0 and col[cur] == want_val:
            n += 1
            cur -= 1
        above.append(n)
    below = []
    cur = y1 + 1
    for want_val in (0, 1):
        if cur >= h or col[cur] != want_val:
            return None, None
        n = 0
        while cur < h and col[cur] == want_val:
            n += 1
            cur += 1
        below.append(n)
    lens = [above[1], above[0], center_len, below[0], below[1]]
    total = sum(lens)
    unit = total / 7.0
    if unit < 1.0 or not _ratio_ok(lens, unit):
        return None, None
    return y0 + center_len / 2.0, unit


def _find_finder_clusters(binimg: list[bytearray], w: int, h: int) -> list[tuple[float, float, float, int]]:
    """扫描全图找 1:1:3:1:1 定位图案候选并按位置聚类（返回 (cx, cy, module, hits)）。"""
    cands: list[tuple[float, float, float]] = []
    for y in range(h):
        row = binimg[y]
        runs = []
        x = 0
        while x < w:
            v = row[x]
            x2 = x + 1
            while x2 < w and row[x2] == v:
                x2 += 1
            runs.append((v, x, x2 - x))
            x = x2
        for i in range(len(runs) - 4):
            a, b, c, d, e = runs[i:i + 5]
            if not (a[0] == 1 and b[0] == 0 and c[0] == 1 and d[0] == 0 and e[0] == 1):
                continue
            lens = [a[2], b[2], c[2], d[2], e[2]]
            total = sum(lens)
            unit = total / 7.0
            if unit < 1.0 or not _ratio_ok(lens, unit):
                continue
            cx = c[1] + c[2] / 2.0
            xi = int(round(cx))
            if not (0 <= xi < w):
                continue
            cy, m2 = _vertical_finder(binimg, xi, y, h)
            if cy is None:
                continue
            cands.append((cx, cy, (unit + m2) / 2.0))
    clusters: list[list[float]] = []  # [sumx, sumy, summ, count]
    for cx, cy, m in cands:
        placed = False
        for cl in clusters:
            mx = cl[0] / cl[3]
            my = cl[1] / cl[3]
            mm = cl[2] / cl[3]
            if abs(cx - mx) <= max(2.0, mm * 2.0) and abs(cy - my) <= max(2.0, mm * 2.0):
                cl[0] += cx
                cl[1] += cy
                cl[2] += m
                cl[3] += 1
                placed = True
                break
        if not placed:
            clusters.append([cx, cy, m, 1])
    res = [(c[0] / c[3], c[1] / c[3], c[2] / c[3], int(c[3])) for c in clusters]
    res.sort(key=lambda t: -t[3])
    return res


def _sample_matrix(binimg: list[bytearray], w: int, h: int,
                   tl: tuple[float, float, float], tr: tuple[float, float, float],
                   bl: tuple[float, float, float], size: int) -> list[list[bool]]:
    """按三定位图案中心仿射映射到 N×N 模块并采样（中心 + 四方向多数投票）。"""
    x1, y1 = tl[0], tl[1]
    x2, y2 = tr[0], tr[1]
    x3, y3 = bl[0], bl[1]
    span = float(size - 7)
    ux, uy = (x2 - x1) / span, (y2 - y1) / span
    vx, vy = (x3 - x1) / span, (y3 - y1) / span
    mat = [[False] * size for _ in range(size)]
    for yy in range(size):
        v = yy + 0.5
        for xx in range(size):
            u = xx + 0.5
            fx = x1 + (u - 3.5) * ux + (v - 3.5) * vx
            fy = y1 + (u - 3.5) * uy + (v - 3.5) * vy
            ox, oy = 0.22 * ux, 0.22 * uy
            px, py = 0.22 * vx, 0.22 * vy
            dark = 0
            total = 0
            for sx, sy in ((0, 0), (ox, oy), (-ox, -oy), (px, py), (-px, -py)):
                ix = int(round(fx + sx))
                iy = int(round(fy + sy))
                if 0 <= ix < w and 0 <= iy < h:
                    total += 1
                    dark += binimg[iy][ix]
            mat[yy][xx] = dark * 2 >= max(1, total)
    return mat


def _decode_binary(binimg: list[bytearray], w: int, h: int) -> list[tuple[str, dict]]:
    """从二值图定位所有可能的三个定位图案并尝试解码。返回 [(payload, info)]。"""
    clusters = _find_finder_clusters(binimg, w, h)
    if len(clusters) < 3:
        return []
    # 过滤掉噪声（只保留命中次数较高的候选）
    top = clusters[:8]
    geo_triples: list[tuple[float, tuple, tuple, tuple]] = []
    for i in range(len(top)):
        for j in range(i + 1, len(top)):
            for k in range(j + 1, len(top)):
                trips = [top[i], top[j], top[k]]
                mods = [t[2] for t in trips]
                if max(mods) / max(1e-6, min(mods)) > 1.4:
                    continue
                for vi in range(3):
                    a = trips[vi]
                    b = trips[(vi + 1) % 3]
                    c = trips[(vi + 2) % 3]
                    ab = (b[0] - a[0], b[1] - a[1])
                    ac = (c[0] - a[0], c[1] - a[1])
                    la = math.hypot(*ab)
                    lc = math.hypot(*ac)
                    if la < 8 or lc < 8:
                        continue
                    dot = (ab[0] * ac[0] + ab[1] * ac[1]) / (la * lc)
                    if abs(dot) > 0.25:
                        continue
                    if abs(la - lc) / max(la, lc) > 0.25:
                        continue
                    # 用叉积判断 TR/BL（对任意旋转保持手性）
                    cross = ab[0] * ac[1] - ab[1] * ac[0]
                    if cross > 0:
                        tl, tr, bl = a, b, c
                    else:
                        tl, tr, bl = a, c, b
                    # 评分：命中数 + 边长（越接近正方形越高）
                    score = a[3] + b[3] + c[3] + (la + lc) / 10.0
                    geo_triples.append((score, tl, tr, bl))
                    break
    geo_triples.sort(key=lambda t: -t[0])
    results: list[tuple[str, dict]] = []
    seen: set[str] = set()
    for _, tl, tr, bl in geo_triples[:10]:
        m = (tl[2] + tr[2] + bl[2]) / 3.0
        d1 = math.hypot(tr[0] - tl[0], tr[1] - tl[1])
        d2 = math.hypot(bl[0] - tl[0], bl[1] - tl[1])
        n_est = (d1 + d2) / 2.0 / m + 7.0
        v_est_f = (n_est - 17.0) / 4.0
        v_est = int(round(v_est_f))
        order = sorted(range(1, 41), key=lambda v: abs(v - v_est_f))[:5]
        best = None
        for ver in order:
            size = 17 + 4 * ver
            mat = _sample_matrix(binimg, w, h, tl, tr, bl, size)
            payload, info = decode_qr_matrix(mat)
            if payload is None:
                continue
            score = info.get("format_dist", 99) * 100 + abs(ver - v_est_f)
            if best is None or score < best[0]:
                best = (score, payload, info)
        if best is not None:
            _, payload, info = best
            if payload not in seen:
                seen.add(payload)
                info = dict(info)
                info["n_est"] = round(n_est, 2)
                info["module_px"] = round(m, 3)
                info["bbox"] = [
                    int(round(min(tl[0], tr[0], bl[0]) - 3.5 * m)),
                    int(round(min(tl[1], tr[1], bl[1]) - 3.5 * m)),
                    int(round(max(tl[0], tr[0], bl[0]) + 3.5 * m)),
                    int(round(max(tl[1], tr[1], bl[1]) + 3.5 * m)),
                ]
                results.append((payload, info))
        if len(results) >= 3:
            break
    return results


def _qr_confidence(info: dict) -> str:
    try:
        dist = int(info.get("format_dist", 0))
        corrected = int(info.get("rs_blocks_corrected", 0))
    except Exception:
        return "low"
    if dist == 0:
        return "high"
    if dist <= 1 or corrected > 0:
        return "medium"
    return "low"


def decode_qr_image(image: str | Path) -> dict:
    """解码图片中的二维码。返回 {image, image_size, qr:[{payload, version, ecc, confidence, ...}],
    rejected:[{payload_preview, reason, ...}]}。RS 失败/乱码/低置信候选不再进入 qr_payloads。"""
    path = str(Path(image).expanduser().resolve())
    gray, w, h = load_gray(path)
    otsu = _otsu_threshold(gray)
    thresholds = [otsu, 128, 96, 160]
    # 去重并限制极端阈值
    seen_t: list[int] = []
    for t in thresholds:
        t = max(32, min(220, int(t)))
        if t not in seen_t:
            seen_t.append(t)
    found: dict[str, dict] = {}
    rejected: list[dict] = []
    seen_rej: set[tuple] = set()
    for t in seen_t:
        for invert in (False, True):
            binimg = _binarize(gray, w, h, t, invert=invert)
            for payload, info in _decode_binary(binimg, w, h):
                if not payload:
                    continue
                reason = _payload_reject_reason(payload, info)
                if reason:
                    rkey = (payload[:64], reason)
                    if rkey not in seen_rej and len(rejected) < 8:
                        seen_rej.add(rkey)
                        rejected.append({
                            "payload_preview": _payload_preview(payload),
                            "reason": reason,
                            "version": info.get("version"),
                            "ecc": info.get("ecc"),
                            "format_dist": info.get("format_dist"),
                            "rs_blocks_corrected": info.get("rs_blocks_corrected"),
                            "rs_blocks_failed": info.get("rs_blocks_failed"),
                            "inverted": invert,
                        })
                    continue
                if payload not in found:
                    info = dict(info)
                    info["threshold"] = t
                    info["inverted"] = invert
                    info["confidence"] = _qr_confidence(info)
                    found[payload] = info
        if found:
            # 若已命中 B站链接则无需尝试更多阈值；否则继续尝试
            if any(isinstance(p, str) and ("b23.tv" in p or "bilibili" in p.lower() or "bili2233" in p)
                   for p in found):
                break
    qr = [{"payload": p, **info} for p, info in found.items()]
    return {"image": path, "image_size": [w, h], "otsu_threshold": otsu, "qr": qr,
            "rejected": rejected, "rejected_count": len(rejected)}


# --------------------------------------------------------------------------- #
# 链接解析与分享卡识别
# --------------------------------------------------------------------------- #

_BV_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
_AV_RE = re.compile(r"(?:/video/av|^av)(\d+)", re.I)


def extract_url_from_payload(payload: str) -> str | None:
    """从二维码内容提取 URL / BV / av；不是链接时返回 None。"""
    s = (payload or "").strip()
    if not s:
        return None
    m = re.search(r"https?://[^\s\"'<>，。；）)]+", s)
    if m:
        return m.group(0).rstrip(".,);]\"'")
    m = re.search(r"(?:^|[\s(])((?:www\.|m\.)?(?:bilibili\.com|b23\.tv|bili2233\.cn|bili22\.cn|bili33\.cn)/[^\s\"'<>，。；）)]*)", s, re.I)
    if m:
        return "https://" + m.group(1).rstrip(".,);]\"'")
    if _BV_RE.fullmatch(s) or re.fullmatch(r"av\d+", s, re.I):
        return s
    return None


def _host_of(url: str) -> str:
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def is_bili_url(url: str) -> bool:
    s = (url or "").strip()
    if not s:
        return False
    if _BV_RE.fullmatch(s) or re.fullmatch(r"av\d+", s, re.I):
        return True
    host = _host_of(s if "://" in s else "https://" + s)
    return any(host == d or host.endswith("." + d) for d in BILI_HOST_SUFFIXES)


def resolve_short_url(url: str, timeout: int = 15) -> str:
    """解析 b23.tv / bili2233.cn 等短链，返回最终 URL（不读取大响应体）。"""
    host = _host_of(url) if "://" in url else _host_of("https://" + url)
    if host not in SHORT_HOSTS:
        return url
    if "://" not in url:
        url = "https://" + url
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Referer": BILI_REFERER, "Accept": "*/*",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            final = r.geturl()
            if _BV_RE.search(final):
                return final
            # 少数短链返回 HTML 中转页：只读一小段找 BV / 视频链接
            try:
                body = r.read(65536).decode("utf-8", "replace")
            except Exception:
                body = ""
            mb = _BV_RE.search(body)
            if mb:
                return f"https://www.bilibili.com/video/{mb.group(1)}"
            return final
    except urllib.error.HTTPError as e:
        if e.geturl() and _BV_RE.search(e.geturl()):
            return e.geturl()
        raise ShareCardError("url_resolve_failed", f"短链解析失败: HTTP {e.code} {url}") from e
    except Exception as e:
        raise ShareCardError("url_resolve_failed", f"短链解析失败: {type(e).__name__}: {e}") from e


def classify_bili_url(url: str) -> dict:
    """分类 B站链接。返回 {url, url_type, target, bvid, aid, page, ...}。"""
    raw = (url or "").strip()
    if _BV_RE.fullmatch(raw) or re.fullmatch(r"av\d+", raw, re.I):
        s = raw
        page = None
    else:
        s = raw if "://" in raw else "https://" + raw
        m = re.search(r"[?&]p=(\d+)", s)
        page = int(m.group(1)) if m else None
    mb = _BV_RE.search(s)
    if mb:
        return {"url": s, "url_type": "video", "target": mb.group(1),
                "bvid": mb.group(1), "aid": None, "page": page}
    ma = _AV_RE.search(s)
    if ma:
        return {"url": s, "url_type": "video", "target": f"av{ma.group(1)}",
                "bvid": None, "aid": int(ma.group(1)), "page": page}
    u = urllib.parse.urlparse(s)
    host = (u.hostname or "").lower()
    path = u.path or ""
    if "/bangumi/play/" in path:
        m = re.search(r"/bangumi/play/((?:ep|ss)\d+)", path)
        if m:
            return {"url": s, "url_type": "bangumi", "target": m.group(1),
                    "bvid": None, "aid": None, "page": None}
    if host == "live.bilibili.com":
        m = re.match(r"/(?:h5/)?(\d+)", path)
        return {"url": s, "url_type": "live", "target": m.group(1) if m else None,
                "bvid": None, "aid": None, "page": None}
    if host == "space.bilibili.com":
        m = re.match(r"/(\d+)", path)
        uid = m.group(1) if m else None
        if "favlist" in path:
            q = urllib.parse.parse_qs(u.query)
            return {"url": s, "url_type": "favorites", "target": uid,
                    "uid": uid, "folder": (q.get("fid") or [None])[0],
                    "bvid": None, "aid": None, "page": None}
        return {"url": s, "url_type": "space", "target": uid, "uid": uid,
                "bvid": None, "aid": None, "page": None}
    if host == "t.bilibili.com" or "/opus/" in path or "/dynamic/" in path:
        m = re.search(r"/(?:opus|dynamic)/(\d+)", path) or re.match(r"/(\d+)", path)
        return {"url": s, "url_type": "dynamic", "target": m.group(1) if m else None,
                "bvid": None, "aid": None, "page": None}
    if "/read/" in path:
        m = re.search(r"(cv\d+)", path, re.I)
        return {"url": s, "url_type": "article", "target": m.group(1) if m else None,
                "bvid": None, "aid": None, "page": None}
    if host == "bilibili.com" or host.endswith(".bilibili.com"):
        return {"url": s, "url_type": "bilibili_page", "target": s,
                "bvid": None, "aid": None, "page": None}
    return {"url": s, "url_type": "unknown", "target": None,
            "bvid": None, "aid": None, "page": None}


def inspect_share_image(image: str | Path) -> dict:
    """识别 B站图片分享卡片：解码二维码 → 提取链接 → 解析短链 → 分类目标。

    返回 dict：image / image_size / qr / qr_payloads / is_bilibili_share_card /
    primary（最优先的 B站目标分类，可为 None）/ warnings。
    """
    info = decode_qr_image(image)
    warnings: list[str] = []
    payloads = [q["payload"] for q in info["qr"]]
    candidates: list[dict] = []
    for p in payloads:
        u = extract_url_from_payload(p)
        if not u:
            continue
        if not is_bili_url(u):
            warnings.append(f"二维码内容不是 B站链接: {u[:120]}")
            continue
        resolved = u
        host = _host_of(u if "://" in u else "https://" + u)
        if host in SHORT_HOSTS:
            try:
                resolved = resolve_short_url(u)
            except ShareCardError as e:
                warnings.append(e.message)
                candidates.append({"url": u, "resolved_url": None, "url_type": "short_link",
                                   "target": None, "bvid": None, "aid": None, "page": None,
                                   "resolve_error": e.code})
                continue
        cls = classify_bili_url(resolved)
        cls["resolved_url"] = resolved
        candidates.append(cls)
    # 优先视频，其次其它 B站类型
    primary = None
    for pref in ("video", "bangumi", "live", "space", "dynamic", "article", "favorites",
                 "short_link", "bilibili_page", "unknown"):
        for c in candidates:
            if c.get("url_type") == pref:
                primary = c
                break
        if primary:
            break
    return {
        "image": info["image"],
        "image_size": info["image_size"],
        "qr": info["qr"],
        "qr_payloads": payloads,
        "rejected_qr": info.get("rejected") or [],
        "rejected_qr_count": int(info.get("rejected_count") or 0),
        "is_bilibili_share_card": bool(candidates),
        "primary": primary,
        "candidates": candidates,
        "warnings": warnings,
    }


def guess_image_ext(data: bytes, url: str = "") -> str:
    """按魔数判断图片扩展名（封面下载落盘用）。"""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    path = urllib.parse.urlparse(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    return ".jpg"


def normalize_match_text(s: str | None) -> str:
    """标题/UP 名相似度比较用的归一化：去空白与标点、统一小写。"""
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", s, flags=re.UNICODE).lower()


def score_video_candidates(items: list[dict], title: str, up: str | None = None) -> list[dict]:
    """给 bili-ro search 视频候选按标题相似度 + UP 主匹配打分（降序）。

    返回 [{item, score, title_sim, up_match}]；用于二维码不可用时的读图标题兜底。
    """
    try:
        from difflib import SequenceMatcher
    except Exception:  # pragma: no cover
        SequenceMatcher = None  # type: ignore
    t_norm = normalize_match_text(title)
    u_norm = normalize_match_text(up) if up else ""
    scored = []
    for item in items or []:
        c_norm = normalize_match_text(item.get("title"))
        if SequenceMatcher is not None and t_norm and c_norm:
            title_sim = SequenceMatcher(None, t_norm, c_norm).ratio()
        else:
            title_sim = 0.0
        author_norm = normalize_match_text(item.get("author"))
        up_match = bool(u_norm and author_norm and
                        (u_norm == author_norm or u_norm in author_norm or author_norm in u_norm))
        score = title_sim + (0.35 if up_match else 0.0)
        scored.append({"item": item, "score": round(score, 4),
                       "title_sim": round(title_sim, 4), "up_match": up_match})
    scored.sort(key=lambda x: -x["score"])
    return scored


# --------------------------------------------------------------------------- #
# 自检（纯函数，不联网；含编码→解码回环、RS 纠错、URL 分类）
# --------------------------------------------------------------------------- #

def selftest() -> None:
    from bili_qr import encode_qr_matrix, _rs_divisor, _rs_remainder

    # 1) 矩阵回环：短载荷（v2，ECC M，8 位计数）与长载荷（≥v10，ECC M，16 位计数）
    for payload in (b"https://b23.tv/TEST01",
                    b"https://www.bilibili.com/video/BV1TEST00010/?p=1&share_source=copy_web&vd_source=" + b"x" * 90):
        mat = encode_qr_matrix(payload)
        out, info = decode_qr_matrix(mat)
        assert out == payload.decode(), (len(payload), len(mat), info, out)
        assert info.get("rs_blocks_failed") == 0, info
    # 版本边界与版本信息回环（v1 上限 14、v2 上限 26、v9 上限 180、v10 起 16 位计数）
    for length in (1, 14, 15, 26, 27, 42, 122, 180, 181, 213, 331):
        payload = bytes((i * 37 + length) % 251 for i in range(length))
        mat = encode_qr_matrix(payload)
        out, info = decode_qr_matrix(mat)
        assert out == payload.decode("latin-1"), (length, len(mat), info)
        assert info.get("rs_blocks_failed") == 0, (length, info)
    # RS 纠错失败的二维码必须判失败（不能把未纠错块拼成乱码 payload）
    mat0 = encode_qr_matrix(b"https://b23.tv/TEST01")
    badmat = [row[:] for row in mat0]
    fm0 = _function_mask(len(badmat), (len(badmat) - 17) // 4)
    for y0 in range(len(badmat)):
        for x0 in range(len(badmat)):
            if not fm0[y0][x0] and ((x0 * 7 + y0 * 3) % 2 == 0):
                badmat[y0][x0] = not badmat[y0][x0]
    out_bad, info_bad = decode_qr_matrix(badmat)
    assert out_bad is None and info_bad.get("rs_blocks_failed", 0) >= 1, (out_bad, info_bad)
    assert _payload_reject_reason("https://b23.tv/TEST01", {"format_dist": 0}) is None
    assert _payload_reject_reason("h\x0f\xde\xad垃圾数据", {"format_dist": 1}) == "control_chars"
    assert _payload_reject_reason("普通文本", {"format_dist": 3, "rs_blocks_corrected": 0}) == "low_confidence_format"
    assert _parse_segments(b"\xff" * 5, 4) == ""
    # 2) 图像层回环：把矩阵渲染成带静区的放大二值图 → 定位图案 → 仿射采样 → 解码
    payload = b"https://b23.tv/TEST01"
    mat = encode_qr_matrix(payload)
    N = len(mat)
    scale, border = 5, 4
    W = H = (N + 2 * border) * scale
    img = [bytearray(W) for _ in range(H)]
    for y in range(H):
        my = y // scale - border
        for x in range(W):
            mx = x // scale - border
            if 0 <= mx < N and 0 <= my < N and mat[my][mx]:
                img[y][x] = 1
    found = _decode_binary(img, W, H)
    assert found and found[0][0] == payload.decode(), found
    # 3) RS 纠错：构造合法码字，篡改 3 个符号后应能完全恢复
    data = bytes(range(1, 29))
    ecc = 16
    rem = _rs_remainder(data, _rs_divisor(ecc))
    cw = bytearray(data + rem)
    bad = bytearray(cw)
    for pos, val in ((0, 0xFF), (10, 0x00), (len(cw) - 1, 0xAB)):
        bad[pos] ^= val
    fixed = _rs_correct(bad, ecc)
    assert fixed == cw, (fixed, cw)
    # 4) QR 内容提取与 URL 分类
    assert extract_url_from_payload("https://b23.tv/TEST01") == "https://b23.tv/TEST01"
    assert extract_url_from_payload("BV1TEST00010") == "BV1TEST00010"
    assert extract_url_from_payload("hello world") is None
    c = classify_bili_url("https://www.bilibili.com/video/BV1TEST00010/?p=2&share_source=copy")
    assert c["url_type"] == "video" and c["bvid"] == "BV1TEST00010" and c["page"] == 2, c
    c = classify_bili_url("https://space.bilibili.com/12345678")
    assert c["url_type"] == "space" and c["uid"] == "12345678", c
    c = classify_bili_url("https://live.bilibili.com/12345?broadcast_type=0")
    assert c["url_type"] == "live" and c["target"] == "12345", c
    c = classify_bili_url("https://www.bilibili.com/bangumi/play/ep12345")
    assert c["url_type"] == "bangumi" and c["target"] == "ep12345", c
    c = classify_bili_url("https://t.bilibili.com/123456789")
    assert c["url_type"] == "dynamic" and c["target"] == "123456789", c
    assert is_bili_url("https://b23.tv/abc") and is_bili_url("BV1TEST00010")
    assert not is_bili_url("https://example.com/video/BV1TEST00010")
    # 5) 标题兜底匹配
    scored = score_video_candidates([
        {"bvid": "BV1TEST00011", "title": "示例视频标题甲", "author": "示例UP主甲"},
        {"bvid": "BV1TEST00012", "title": "示例视频标题乙", "author": "示例UP主乙"},
    ], "示例视频标题甲", "示例UP主甲")
    assert scored[0]["item"]["bvid"] == "BV1TEST00011" and scored[0]["title_sim"] == 1.0 and scored[0]["up_match"], scored



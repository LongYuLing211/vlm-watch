#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent pure-Python QR Code encoder for Bilibili login QR images.

Implements byte-mode encoding with error-correction level M (ISO/IEC 18004),
supporting versions 1-40. Uses only the Python standard library and contains
no third-party code.
"""
from __future__ import annotations

# Error-correction level M parameters, indexed by QR version (index 0 unused).
_ECC_CODEWORDS = (
    -1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26,
    26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28,
)
_ECC_BLOCKS = (
    -1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18,
    20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49,
)

# GF(256) tables for the QR Reed-Solomon code (primitive polynomial 0x11D).
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_value = 1
for _index in range(255):
    _GF_EXP[_index] = _value
    _GF_LOG[_value] = _index
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11D
for _index in range(255, 512):
    _GF_EXP[_index] = _GF_EXP[_index - 255]
del _value, _index


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_divisor(degree: int) -> bytes:
    """Return generator polynomial coefficients (high to low, monic term omitted)."""
    if degree < 1:
        raise ValueError("Reed-Solomon degree must be positive")
    # Coefficients are kept low-to-high while multiplying (x + alpha^i).
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i % 255]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= _gf_mul(coef, root)
            nxt[j + 1] ^= coef
        poly = nxt
    return bytes(poly[-2::-1])


def _rs_remainder(data: bytes, divisor: bytes) -> bytes:
    """Compute the Reed-Solomon remainder of data modulo divisor."""
    degree = len(divisor)
    if degree == 0:
        raise ValueError("Reed-Solomon divisor must not be empty")
    rem = bytearray(degree)
    for byte in data:
        factor = byte ^ rem[0]
        for k in range(1, degree):
            rem[k - 1] = rem[k]
        rem[-1] = 0
        if factor:
            for k in range(degree):
                rem[k] ^= _gf_mul(divisor[k], factor)
    return bytes(rem)


def _raw_data_modules(version: int) -> int:
    """Number of data modules available before error correction."""
    count = (16 * version + 128) * version + 64
    if version >= 2:
        align = version // 7 + 2
        count -= (25 * align - 10) * align - 55
        if version >= 7:
            count -= 36
    return count


def _alignment_centers(version: int) -> list[int]:
    """Row/column centers of alignment patterns for a version."""
    if version == 1:
        return []
    size = 17 + 4 * version
    count = version // 7 + 2
    step = ((version * 8 + count * 3 + 5) // (count * 4 - 4)) * 2
    positions = [size - 7]
    for _ in range(count - 2):
        positions.append(positions[-1] - step)
    positions.append(6)
    positions.sort()
    return positions


def _format_word(mask: int) -> int:
    """15-bit format information for ECC level M and the given mask."""
    shifted = mask << 10  # ECC M indicator bits are 00, followed by the 3-bit mask.
    rem = shifted
    for bit in range(14, 9, -1):
        if (rem >> bit) & 1:
            rem ^= 0x537 << (bit - 10)
    return (shifted | rem) ^ 0x5412


def _version_word(version: int) -> int:
    """18-bit version information for versions 7 and above."""
    shifted = version << 12
    rem = shifted
    for bit in range(17, 11, -1):
        if (rem >> bit) & 1:
            rem ^= 0x1F25 << (bit - 12)
    return shifted | rem


def _write_format(modules: list[list[bool]], fixed: list[list[bool]] | None,
                  size: int, mask: int) -> None:
    word = _format_word(mask)
    positions: list[tuple[int, int, int]] = []
    for i in range(6):
        positions.append((8, i, i))
    positions.append((8, 7, 6))
    positions.append((8, 8, 7))
    positions.append((7, 8, 8))
    for i in range(9, 15):
        positions.append((14 - i, 8, i))
    for i in range(8):
        positions.append((size - 1 - i, 8, i))
    for i in range(8, 15):
        positions.append((8, size - 15 + i, i))
    for x, y, bit_index in positions:
        dark = bool((word >> bit_index) & 1)
        modules[y][x] = dark
        if fixed is not None:
            fixed[y][x] = True
    # The dark module is always present above the lower-left finder pattern.
    modules[size - 8][8] = True
    if fixed is not None:
        fixed[size - 8][8] = True


def _write_version(modules: list[list[bool]], fixed: list[list[bool]],
                   size: int, version: int) -> None:
    if version < 7:
        return
    word = _version_word(version)
    for i in range(18):
        a = size - 11 + i % 3
        b = i // 3
        dark = bool((word >> i) & 1)
        modules[b][a] = dark
        modules[a][b] = dark
        fixed[b][a] = True
        fixed[a][b] = True


def _make_layout(version: int) -> tuple[list[list[bool]], list[list[bool]]]:
    size = 17 + 4 * version
    modules = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put_function(x: int, y: int, dark: bool) -> None:
        modules[y][x] = dark
        fixed[y][x] = True

    # Timing patterns (drawn before finder patterns so finders override them).
    for i in range(size):
        put_function(6, i, i % 2 == 0)
        put_function(i, 6, i % 2 == 0)

    # Finder patterns and their white separators.
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    distance = max(abs(dx), abs(dy))
                    put_function(x, y, distance in (0, 1, 3))

    # Alignment patterns, excluding the three finder-pattern corners.
    centers = _alignment_centers(version)
    if centers:
        last = len(centers) - 1
        for i, cx in enumerate(centers):
            for j, cy in enumerate(centers):
                if (i, j) in ((0, 0), (last, 0), (0, last)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        put_function(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)

    # Reserve format and version areas and mark them as function modules.
    _write_format(modules, fixed, size, 0)
    _write_version(modules, fixed, size, version)
    return modules, fixed


def _place_data(modules: list[list[bool]], fixed: list[list[bool]],
                codewords: bytes) -> None:
    size = len(modules)
    total_bits = len(codewords) * 8
    bit_index = 0
    for right in range(size - 1, 0, -2):
        col = right - 1 if right <= 6 else right  # skip the vertical timing column
        upward = ((col + 1) & 2) == 0
        for step in range(size):
            y = size - 1 - step if upward else step
            for j in (0, 1):
                x = col - j
                if fixed[y][x]:
                    continue
                if bit_index < total_bits:
                    byte = codewords[bit_index >> 3]
                    modules[y][x] = bool((byte >> (7 - (bit_index & 7))) & 1)
                    bit_index += 1
    if bit_index != total_bits:
        raise RuntimeError(f"QR data placement mismatch: {bit_index} != {total_bits}")


def _mask_hit(mask: int, x: int, y: int) -> bool:
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return ((x // 3) + (y // 2)) % 2 == 0
    if mask == 5:
        return ((x * y) % 2 + (x * y) % 3) == 0
    if mask == 6:
        return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    return ((x + y) % 2 + (x * y) % 3) % 2 == 0


def _penalty(modules: list[list[bool]]) -> int:
    size = len(modules)
    score = 0
    lines: list[list[bool]] = list(modules)
    lines.extend([[modules[y][x] for y in range(size)] for x in range(size)])

    # Rule 1: runs of five or more modules of the same color.
    for line in lines:
        run = 1
        for i in range(1, size):
            if line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run = 1
        if run >= 5:
            score += run - 2

    # Rule 2: 2x2 blocks of the same color.
    for y in range(size - 1):
        row = modules[y]
        below = modules[y + 1]
        for x in range(size - 1):
            if row[x] == row[x + 1] == below[x] == below[x + 1]:
                score += 3

    # Rule 3: finder-like 1:1:3:1:1 patterns with four light modules on a side.
    pattern_a = (True, False, True, True, True, False, True, False, False, False, False)
    pattern_b = (False, False, False, False, True, False, True, True, True, False, True)
    for line in lines:
        for pos in range(size - 10):
            window = tuple(line[pos:pos + 11])
            if window == pattern_a:
                score += 40
            if window == pattern_b:
                score += 40

    # Rule 4: imbalance of dark and light modules.
    dark = sum(1 for row in modules for cell in row if cell)
    total = size * size
    score += (abs(dark * 20 - total * 10) // total) * 10
    return score


def _apply_mask(modules: list[list[bool]], fixed: list[list[bool]], mask: int) -> None:
    size = len(modules)
    for y in range(size):
        for x in range(size):
            if not fixed[y][x] and _mask_hit(mask, x, y):
                modules[y][x] = not modules[y][x]


def encode_qr_matrix(data: bytes) -> list[list[bool]]:
    """Encode bytes into a QR Code matrix (rows of booleans, True = dark), ECC M."""
    payload = bytes(data)
    version = None
    for candidate in range(1, 41):
        count_bits = 8 if candidate <= 9 else 16
        needed_bits = 4 + count_bits + len(payload) * 8
        data_codewords = _raw_data_modules(candidate) // 8 - _ECC_CODEWORDS[candidate] * _ECC_BLOCKS[candidate]
        if needed_bits <= data_codewords * 8:
            version = candidate
            break
    if version is None:
        raise ValueError("QR payload too long")

    count_bits = 8 if version <= 9 else 16
    data_codewords = _raw_data_modules(version) // 8 - _ECC_CODEWORDS[version] * _ECC_BLOCKS[version]
    capacity_bits = data_codewords * 8

    bits: list[int] = []

    def append_bits(value: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((value >> shift) & 1)

    append_bits(0b0100, 4)  # byte mode
    append_bits(len(payload), count_bits)
    for byte in payload:
        append_bits(byte, 8)
    bits.extend([0] * min(4, capacity_bits - len(bits)))
    while len(bits) % 8:
        bits.append(0)

    data_bytes = bytearray()
    for offset in range(0, len(bits), 8):
        value = 0
        for bit in bits[offset:offset + 8]:
            value = (value << 1) | bit
        data_bytes.append(value)
    pad = 0xEC
    while len(data_bytes) < data_codewords:
        data_bytes.append(pad)
        pad ^= 0xEC ^ 0x11

    total_codewords = _raw_data_modules(version) // 8
    num_blocks = _ECC_BLOCKS[version]
    ecc_len = _ECC_CODEWORDS[version]
    short_data_len = total_codewords // num_blocks - ecc_len
    short_blocks = num_blocks - total_codewords % num_blocks
    divisor = _rs_divisor(ecc_len)
    data_blocks: list[bytearray] = []
    ecc_blocks: list[bytes] = []
    offset = 0
    for index in range(num_blocks):
        length = short_data_len + (0 if index < short_blocks else 1)
        block = data_bytes[offset:offset + length]
        offset += length
        data_blocks.append(block)
        ecc_blocks.append(_rs_remainder(bytes(block), divisor))
    if offset != len(data_bytes):
        raise RuntimeError("QR data block split mismatch")

    codewords = bytearray()
    for position in range(max(len(block) for block in data_blocks)):
        for block in data_blocks:
            if position < len(block):
                codewords.append(block[position])
    for position in range(ecc_len):
        for ecc in ecc_blocks:
            codewords.append(ecc[position])

    modules, fixed = _make_layout(version)
    _place_data(modules, fixed, bytes(codewords))

    best_mask = 0
    best_score: int | None = None
    size = len(modules)
    for mask in range(8):
        trial = [row[:] for row in modules]
        _apply_mask(trial, fixed, mask)
        _write_format(trial, None, size, mask)
        score = _penalty(trial)
        if best_score is None or score < best_score:
            best_score = score
            best_mask = mask
    _apply_mask(modules, fixed, best_mask)
    _write_format(modules, None, size, best_mask)
    return modules
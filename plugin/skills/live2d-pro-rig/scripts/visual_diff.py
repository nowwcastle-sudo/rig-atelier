"""Pure-stdlib PNG RGBA decoder and automated pixel QA analyzer for Live2D frames."""
from __future__ import annotations

import argparse
import json
import math
import os
import stat
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

try:
    import numpy as _np
except ImportError:  # pragma: no cover - optional acceleration only
    _np = None

MAX_PNG_BYTES = 100 * 1024 * 1024
MAX_PNG_DIM = 16384
MAX_PNG_PIXELS = 67_108_864  # 64 MP
MIN_JUMP_DIFF = 0.02
MIN_CENTROID_PX = 4.0

_LEGAL_BIT_DEPTHS: dict[int, set[int]] = {
    0: {1, 2, 4, 8, 16},
    2: {8, 16},
    3: {1, 2, 4, 8},
    4: {8, 16},
    6: {8, 16},
}
_SAMPLES_PER_PIXEL: dict[int, int] = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


class VisualDiffError(ValueError):
    """Raised on invalid input path, argument, PNG format, or dimension mismatch."""


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junc = getattr(path, "is_junction", None)
    if callable(is_junc) and is_junc():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    if sys.platform == "win32" or os.name == "nt":
        reparse_tag = getattr(st, "st_reparse_tag", 0)
        mount_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
        symlink_tag = getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C)
        if reparse_tag in (mount_tag, symlink_tag):
            return True
        if not callable(is_junc) and reparse_tag == 0:
            reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
            return bool(getattr(st, "st_file_attributes", 0) & reparse_attr)
    return False


def validate_input_path(raw_path: str | Path) -> Path:
    """Validate that an input leaf path exists, is a regular file, and is not a symlink/junction."""
    if isinstance(raw_path, str):
        if not raw_path or "\x00" in raw_path:
            raise VisualDiffError(f"Invalid input path: {raw_path!r}")
        anchor = Path(raw_path).anchor
        if len(raw_path) > len(anchor) and raw_path.endswith(("/", "\\")):
            raise VisualDiffError(f"Input path must be a regular file, not a directory path: {raw_path}")
    path = Path(raw_path)
    if _is_link_or_junction(path):
        raise VisualDiffError(f"Rejected symlink or junction path: {raw_path}")
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise VisualDiffError(f"Cannot access input file {raw_path}: {exc}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise VisualDiffError(f"Input path is not a regular file: {raw_path}")
    if st.st_size > MAX_PNG_BYTES:
        raise VisualDiffError(f"PNG file exceeds {MAX_PNG_BYTES} byte limit: {raw_path}")
    return path.resolve()


def _unfilter_scanlines(
    raw: bytes,
    width: int,
    height: int,
    spp: int,
    bit_depth: int,
) -> list[bytes]:
    bpp_bytes = max(1, (spp * bit_depth + 7) // 8)
    row_bytes = (width * spp * bit_depth + 7) // 8
    stride = 1 + row_bytes
    if len(raw) != height * stride:
        raise VisualDiffError("Decompressed PNG stream length mismatch")

    prior = bytes(row_bytes)
    rows: list[bytes] = []
    pos = 0
    for _ in range(height):
        flt = raw[pos]
        scan = raw[pos + 1 : pos + stride]
        pos += stride
        if flt == 0:
            recon = bytearray(scan)
        elif flt == 1:
            recon = bytearray(row_bytes)
            for i in range(row_bytes):
                left = recon[i - bpp_bytes] if i >= bpp_bytes else 0
                recon[i] = (scan[i] + left) & 0xFF
        elif flt == 2:
            recon = bytearray(row_bytes)
            for i in range(row_bytes):
                recon[i] = (scan[i] + prior[i]) & 0xFF
        elif flt == 3:
            recon = bytearray(row_bytes)
            for i in range(row_bytes):
                left = recon[i - bpp_bytes] if i >= bpp_bytes else 0
                recon[i] = (scan[i] + ((left + prior[i]) >> 1)) & 0xFF
        elif flt == 4:
            recon = bytearray(row_bytes)
            for i in range(row_bytes):
                a = recon[i - bpp_bytes] if i >= bpp_bytes else 0
                b = prior[i]
                c = prior[i - bpp_bytes] if i >= bpp_bytes else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                recon[i] = (scan[i] + pr) & 0xFF
        else:
            raise VisualDiffError(f"Unsupported PNG filter mode: {flt}")
        row_immutable = bytes(recon)
        rows.append(row_immutable)
        prior = row_immutable
    return rows


def _extract_subbyte_samples(row: bytes, width: int, bit_depth: int) -> list[int]:
    mask = (1 << bit_depth) - 1
    samples: list[int] = []
    for byte_val in row:
        for shift in range(8 - bit_depth, -1, -bit_depth):
            samples.append((byte_val >> shift) & mask)
            if len(samples) == width:
                return samples
    return samples[:width]


def _rows_to_rgba(
    rows: list[bytes],
    width: int,
    height: int,
    color_type: int,
    bit_depth: int,
    plte: bytes | None,
    trns: bytes | None,
) -> bytes:
    if color_type == 6 and bit_depth == 8:
        return b"".join(rows)

    out = bytearray(width * height * 4)
    out_idx = 0

    if color_type == 0:
        trns_gray = struct.unpack(">H", trns)[0] if trns is not None else None
        if bit_depth < 8:
            scale = 255 // ((1 << bit_depth) - 1)
            for row in rows:
                for sample in _extract_subbyte_samples(row, width, bit_depth):
                    v = sample * scale
                    a = 0 if (trns_gray is not None and sample == trns_gray) else 255
                    out[out_idx : out_idx + 4] = bytes((v, v, v, a))
                    out_idx += 4
        elif bit_depth == 8:
            for row in rows:
                for sample in row:
                    a = 0 if (trns_gray is not None and sample == trns_gray) else 255
                    out[out_idx : out_idx + 4] = bytes((sample, sample, sample, a))
                    out_idx += 4
        else:
            for row in rows:
                for x in range(0, width * 2, 2):
                    sample = (row[x] << 8) | row[x + 1]
                    v = sample >> 8
                    a = 0 if (trns_gray is not None and sample == trns_gray) else 255
                    out[out_idx : out_idx + 4] = bytes((v, v, v, a))
                    out_idx += 4
        return bytes(out)

    if color_type == 2:
        trns_rgb = struct.unpack(">HHH", trns) if trns is not None else None
        if bit_depth == 8:
            for row in rows:
                for x in range(0, width * 3, 3):
                    r, g, b = row[x], row[x + 1], row[x + 2]
                    a = 0 if (trns_rgb is not None and (r, g, b) == trns_rgb) else 255
                    out[out_idx : out_idx + 4] = bytes((r, g, b, a))
                    out_idx += 4
        else:
            for row in rows:
                for x in range(0, width * 6, 6):
                    r16, g16, b16 = struct.unpack_from(">HHH", row, x)
                    a = 0 if (trns_rgb is not None and (r16, g16, b16) == trns_rgb) else 255
                    out[out_idx : out_idx + 4] = bytes((r16 >> 8, g16 >> 8, b16 >> 8, a))
                    out_idx += 4
        return bytes(out)

    if color_type == 3:
        assert plte is not None
        palette_len = len(plte) // 3
        palette_rgba = [
            bytes((
                plte[i * 3],
                plte[i * 3 + 1],
                plte[i * 3 + 2],
                trns[i] if (trns is not None and i < len(trns)) else 255,
            ))
            for i in range(palette_len)
        ]
        for row in rows:
            indices = (
                list(row[:width])
                if bit_depth == 8
                else _extract_subbyte_samples(row, width, bit_depth)
            )
            for idx in indices:
                if idx >= palette_len:
                    raise VisualDiffError(f"Indexed PNG palette index out of range: {idx}")
                out[out_idx : out_idx + 4] = palette_rgba[idx]
                out_idx += 4
        return bytes(out)

    if color_type == 4:
        if bit_depth == 8:
            for row in rows:
                for x in range(0, width * 2, 2):
                    g, a = row[x], row[x + 1]
                    out[out_idx : out_idx + 4] = bytes((g, g, g, a))
                    out_idx += 4
        else:
            for row in rows:
                for x in range(0, width * 4, 4):
                    g = row[x]
                    a = row[x + 2]
                    out[out_idx : out_idx + 4] = bytes((g, g, g, a))
                    out_idx += 4
        return bytes(out)

    # color_type == 6, bit_depth == 16
    for row in rows:
        for x in range(0, width * 8, 8):
            out[out_idx : out_idx + 4] = bytes((row[x], row[x + 2], row[x + 4], row[x + 6]))
            out_idx += 4
    return bytes(out)


def decode_png_rgba(path: str | Path) -> tuple[int, int, bytes]:
    """Pure-stdlib PNG decoder returning (width, height, 8-bit RGBA bytes)."""
    safe_path = validate_input_path(path)
    try:
        data = safe_path.read_bytes()
    except OSError as exc:
        raise VisualDiffError(f"Failed to read PNG {safe_path}: {exc}") from exc

    if len(data) < 8 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise VisualDiffError(f"Not a valid PNG signature: {safe_path}")

    pos = 8
    ihdr_seen = False
    iend_seen = False
    idat_started = False
    idat_finished = False
    width = 0
    height = 0
    bit_depth = 0
    color_type = 0
    plte: bytes | None = None
    trns: bytes | None = None
    idat_chunks: list[bytes] = []

    while pos < len(data):
        if pos + 8 > len(data):
            raise VisualDiffError("Truncated PNG chunk header")
        length, chunk_type = struct.unpack_from(">I4s", data, pos)
        pos += 8
        if pos + length + 4 > len(data):
            raise VisualDiffError(f"Truncated PNG chunk payload for {chunk_type!r}")
        chunk_data = data[pos : pos + length]
        pos += length
        expected_crc = struct.unpack_from(">I", data, pos)[0]
        pos += 4
        actual_crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise VisualDiffError(f"PNG CRC mismatch in chunk {chunk_type!r}")

        if not ihdr_seen:
            if chunk_type != b"IHDR" or length != 13:
                raise VisualDiffError("PNG must start with valid 13-byte IHDR chunk")
            width, height, bit_depth, color_type, comp, flt_m, interlace = struct.unpack(
                ">IIBBBBB", chunk_data
            )
            if width == 0 or height == 0:
                raise VisualDiffError("PNG width and height must be positive")
            if width > MAX_PNG_DIM or height > MAX_PNG_DIM:
                raise VisualDiffError(f"PNG dimension exceeds {MAX_PNG_DIM} limit: {width}x{height}")
            if width * height > MAX_PNG_PIXELS:
                raise VisualDiffError(
                    f"PNG pixel count exceeds {MAX_PNG_PIXELS} limit: {width * height}"
                )
            if color_type not in _LEGAL_BIT_DEPTHS or bit_depth not in _LEGAL_BIT_DEPTHS[color_type]:
                raise VisualDiffError(
                    f"Unsupported PNG color_type={color_type}, bit_depth={bit_depth}"
                )
            if comp != 0 or flt_m != 0:
                raise VisualDiffError(f"Unsupported PNG compression={comp} or filter={flt_m}")
            if interlace != 0:
                raise VisualDiffError(f"Interlaced PNG (interlace={interlace}) is not supported")
            ihdr_seen = True
            continue

        if chunk_type == b"IHDR":
            raise VisualDiffError("Duplicate IHDR chunk")
        if chunk_type == b"PLTE":
            if idat_started or plte is not None:
                raise VisualDiffError("Invalid PLTE chunk placement or duplicate PLTE")
            if length == 0 or length % 3 != 0 or length > 256 * 3:
                raise VisualDiffError(f"Invalid PLTE length: {length}")
            plte = chunk_data
        elif chunk_type == b"tRNS":
            if idat_started or trns is not None:
                raise VisualDiffError("Invalid tRNS chunk placement or duplicate tRNS")
            if color_type == 0:
                if length != 2:
                    raise VisualDiffError(f"Invalid tRNS length {length} for grayscale PNG")
            elif color_type == 2:
                if length != 6:
                    raise VisualDiffError(f"Invalid tRNS length {length} for RGB PNG")
            elif color_type == 3:
                if plte is None:
                    raise VisualDiffError("tRNS appears before PLTE in indexed PNG")
                if length == 0 or length > len(plte) // 3:
                    raise VisualDiffError(f"Invalid tRNS length {length} for indexed PNG")
            else:
                raise VisualDiffError(f"tRNS is illegal for color_type={color_type}")
            trns = chunk_data
        elif chunk_type == b"IDAT":
            if idat_finished:
                raise VisualDiffError("Non-contiguous IDAT chunks in PNG")
            idat_started = True
            idat_chunks.append(chunk_data)
        elif chunk_type == b"IEND":
            if length != 0:
                raise VisualDiffError("Non-empty IEND chunk")
            iend_seen = True
            break
        else:
            if idat_started:
                idat_finished = True

    if not ihdr_seen or not iend_seen or not idat_chunks:
        raise VisualDiffError(f"Incomplete PNG structure (missing IHDR/IDAT/IEND): {safe_path}")
    if color_type == 3 and plte is None:
        raise VisualDiffError("Indexed PNG missing required PLTE chunk")

    spp = _SAMPLES_PER_PIXEL[color_type]
    row_bytes = (width * spp * bit_depth + 7) // 8
    expected_raw = height * (1 + row_bytes)

    decomp = zlib.decompressobj()
    parts: list[bytes] = []
    total = 0
    try:
        for chunk in idat_chunks:
            remaining = expected_raw - total
            if remaining == 0:
                if decomp.eof:
                    if chunk:
                        raise VisualDiffError("Extra PNG IDAT data after zlib stream end")
                    continue
                extra = decomp.decompress(chunk, 1)
                if extra or decomp.unconsumed_tail:
                    raise VisualDiffError("PNG IDAT exceeds expected decompressed size (bomb)")
            else:
                part = decomp.decompress(chunk, remaining)
                total += len(part)
                parts.append(part)
                if decomp.unconsumed_tail:
                    extra = decomp.decompress(decomp.unconsumed_tail, 1)
                    if extra or decomp.unconsumed_tail:
                        raise VisualDiffError("PNG IDAT exceeds expected decompressed size (bomb)")
        if not decomp.eof:
            tail = decomp.flush()
            total += len(tail)
            parts.append(tail)
    except zlib.error as exc:
        raise VisualDiffError(f"Corrupt PNG zlib stream: {exc}") from exc

    if not decomp.eof or total != expected_raw:
        raise VisualDiffError(
            f"Truncated or mismatched PNG IDAT stream ({total} != {expected_raw})"
        )

    raw = b"".join(parts)
    rows = _unfilter_scanlines(raw, width, height, spp, bit_depth)
    rgba = _rows_to_rgba(rows, width, height, color_type, bit_depth, plte, trns)
    return width, height, rgba


def _mean_abs_rgba_diff(a: bytes, b: bytes) -> float:
    if _np is not None:
        arr_a = _np.frombuffer(a, dtype=_np.uint8).astype(_np.int16)
        arr_b = _np.frombuffer(b, dtype=_np.uint8).astype(_np.int16)
        return float(_np.abs(arr_a - arr_b).sum()) / (len(a) * 255.0)
    total = sum(abs(x - y) for x, y in zip(a, b))
    return total / (len(a) * 255.0)


def _alpha_centroid(rgba: bytes, width: int, height: int) -> tuple[float, float] | None:
    if _np is not None:
        alpha = _np.frombuffer(rgba, dtype=_np.uint8)[3::4].reshape((height, width)).astype(_np.float64)
        total_alpha = float(alpha.sum())
        if total_alpha <= 0.0:
            return None
        xs = _np.arange(width, dtype=_np.float64)
        ys = _np.arange(height, dtype=_np.float64)
        cx = float((alpha.sum(axis=0) * xs).sum()) / total_alpha
        cy = float((alpha.sum(axis=1) * ys).sum()) / total_alpha
        return cx, cy

    total_alpha = 0
    sum_x = 0
    sum_y = 0
    idx = 3
    for y in range(height):
        row_alpha = 0
        row_x = 0
        for x in range(width):
            a = rgba[idx]
            idx += 4
            if a:
                row_alpha += a
                row_x += x * a
        if row_alpha:
            total_alpha += row_alpha
            sum_x += row_x
            sum_y += y * row_alpha
    if total_alpha == 0:
        return None
    return sum_x / total_alpha, sum_y / total_alpha


def _symmetry_score(neutral: bytes, left: bytes, right: bytes, width: int, height: int) -> float:
    if _np is not None:
        n_arr = _np.frombuffer(neutral, dtype=_np.uint8).reshape((height, width, 4)).astype(_np.int16)
        l_arr = _np.frombuffer(left, dtype=_np.uint8).reshape((height, width, 4)).astype(_np.int16)
        r_arr = _np.frombuffer(right, dtype=_np.uint8).reshape((height, width, 4)).astype(_np.int16)
        delta_l = _np.abs(l_arr - n_arr)
        delta_r = _np.abs(r_arr - n_arr)[:, ::-1, :]
        denom = int((delta_l + delta_r).sum())
        if denom == 0:
            return 0.0
        num = int(_np.abs(delta_l - delta_r).sum())
        return num / denom

    num = 0
    denom = 0
    row_stride = width * 4
    for y in range(height):
        row_off = y * row_stride
        for x in range(width):
            li = row_off + x * 4
            ri = row_off + (width - 1 - x) * 4
            for c in range(4):
                dl = abs(left[li + c] - neutral[li + c])
                dr = abs(right[ri + c] - neutral[ri + c])
                num += abs(dl - dr)
                denom += dl + dr
    return 0.0 if denom == 0 else num / denom


def _count_alpha_tears(
    neutral: bytes,
    frame: bytes,
    width: int,
    height: int,
    alpha_threshold: int,
) -> int:
    if _np is not None:
        n_a = _np.frombuffer(neutral, dtype=_np.uint8)[3::4].reshape((height, width))
        f_a = _np.frombuffer(frame, dtype=_np.uint8)[3::4].reshape((height, width))
        hole = (f_a <= alpha_threshold) & (n_a > alpha_threshold)
        if not bool(hole.any()):
            return 0
        padded = _np.zeros((height + 2, width + 2), dtype=_np.uint8)
        padded[1:-1, 1:-1] = f_a
        left_ok = padded[1:-1, :-2] >= 200
        right_ok = padded[1:-1, 2:] >= 200
        top_ok = padded[:-2, 1:-1] >= 200
        bot_ok = padded[2:, 1:-1] >= 200
        cardinal_count = (
            left_ok.astype(_np.uint8)
            + right_ok.astype(_np.uint8)
            + top_ok.astype(_np.uint8)
            + bot_ok.astype(_np.uint8)
        )
        bridged = (left_ok & right_ok) | (top_ok & bot_ok) | (cardinal_count >= 3)
        return int((hole & bridged).sum())

    n_alpha = neutral[3::4]
    f_alpha = frame[3::4]
    tears = 0
    for y in range(height):
        row_off = y * width
        for x in range(width):
            idx = row_off + x
            if f_alpha[idx] <= alpha_threshold and n_alpha[idx] > alpha_threshold:
                l_ok = (f_alpha[idx - 1] >= 200) if x > 0 else False
                r_ok = (f_alpha[idx + 1] >= 200) if x + 1 < width else False
                t_ok = (f_alpha[idx - width] >= 200) if y > 0 else False
                b_ok = (f_alpha[idx + width] >= 200) if y + 1 < height else False
                if (l_ok and r_ok) or (t_ok and b_ok) or ((l_ok + r_ok + t_ok + b_ok) >= 3):
                    tears += 1
    return tears


def _median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def analyze(
    *,
    neutral: str | Path | None = None,
    left: str | Path | None = None,
    right: str | Path | None = None,
    frames: list[str | Path] | None = None,
    alpha_threshold: int = 16,
    freeze_threshold: float = 0.001,
    jump_factor: float = 3.0,
    asymmetry_threshold: float = 0.15,
    tear_min_pixels: int = 4,
) -> dict[str, Any]:
    """Run pixel QA checks across PNG inputs and return a structured report dict."""
    frame_list = list(frames or [])

    if not (0 <= alpha_threshold <= 255):
        raise VisualDiffError(f"--alpha-threshold must be in [0, 255], got {alpha_threshold}")
    if not math.isfinite(freeze_threshold) or freeze_threshold < 0.0:
        raise VisualDiffError(f"--freeze-threshold must be finite and >= 0, got {freeze_threshold}")
    if not math.isfinite(jump_factor) or jump_factor <= 0.0:
        raise VisualDiffError(f"--jump-factor must be finite and > 0, got {jump_factor}")
    if not math.isfinite(asymmetry_threshold) or asymmetry_threshold < 0.0:
        raise VisualDiffError(
            f"--asymmetry-threshold must be finite and >= 0, got {asymmetry_threshold}"
        )
    if tear_min_pixels < 1:
        raise VisualDiffError(f"--tear-min-pixels must be >= 1, got {tear_min_pixels}")

    if (left is None) ^ (right is None):
        raise VisualDiffError("--left and --right must be supplied together as a pair")

    total_inputs = (1 if neutral is not None else 0) + (2 if left is not None else 0) + len(frame_list)
    if total_inputs < 2:
        raise VisualDiffError("At least 2 PNG images are required")

    if left is not None and neutral is None and not frame_list:
        raise VisualDiffError("A neutral reference (--neutral or --frames[0]) is required with --left/--right")

    dims: tuple[int, int] | None = None

    def load_image(role: str, raw_path: str | Path) -> tuple[str, bytes]:
        nonlocal dims
        w, h, rgba = decode_png_rgba(raw_path)
        if dims is None:
            dims = (w, h)
        elif (w, h) != dims:
            raise VisualDiffError(
                f"Dimension mismatch for {role} ({raw_path}): {w}x{h} != {dims[0]}x{dims[1]}"
            )
        return str(raw_path), rgba

    neutral_entry: tuple[str, bytes] | None = (
        load_image("neutral", neutral) if neutral is not None else None
    )
    left_entry: tuple[str, bytes] | None = (
        load_image("left", left) if left is not None else None
    )
    right_entry: tuple[str, bytes] | None = (
        load_image("right", right) if right is not None else None
    )
    frame_entries: list[tuple[str, bytes]] = [
        load_image(f"frame[{idx}]", fp) for idx, fp in enumerate(frame_list)
    ]

    assert dims is not None
    width, height = dims

    warnings: list[dict[str, Any]] = []
    frozen_frames: list[dict[str, Any]] = []
    jump_anomalies: list[dict[str, Any]] = []
    alpha_tears: list[dict[str, Any]] = []

    def check_frozen(label_a: str, path_a: str, bytes_a: bytes, label_b: str, path_b: str, bytes_b: bytes) -> None:
        diff = _mean_abs_rgba_diff(bytes_a, bytes_b)
        if diff <= freeze_threshold:
            entry = {
                "pair": [label_a, label_b],
                "files": [path_a, path_b],
                "mean_abs_diff": round(diff, 6),
                "threshold": freeze_threshold,
            }
            frozen_frames.append(entry)
            warnings.append({"code": "frozen_frame", **entry})

    # 1. Frozen frames: consecutive frames, and left/right vs neutral (or neutral vs single frame)
    for idx in range(len(frame_entries) - 1):
        pa, ba = frame_entries[idx]
        pb, bb = frame_entries[idx + 1]
        check_frozen(f"frame[{idx}]", pa, ba, f"frame[{idx + 1}]", pb, bb)

    if neutral_entry is not None and len(frame_entries) == 1 and left_entry is None:
        pn, bn = neutral_entry
        pf, bf = frame_entries[0]
        check_frozen("neutral", pn, bn, "frame[0]", pf, bf)

    neutral_ref = neutral_entry if neutral_entry is not None else (frame_entries[0] if frame_entries else None)
    if left_entry is not None and right_entry is not None and neutral_ref is not None:
        pn, bn = neutral_ref
        pl, bl = left_entry
        pr, br = right_entry
        check_frozen("neutral", pn, bn, "left", pl, bl)
        check_frozen("neutral", pn, bn, "right", pr, br)

    # 2. Silhouette jump anomalies (>= 3 sequential frames)
    if len(frame_entries) >= 3:
        diffs: list[float] = []
        shifts: list[float] = []
        centroids = [_alpha_centroid(ba, width, height) for _, ba in frame_entries]
        for idx in range(len(frame_entries) - 1):
            _, ba = frame_entries[idx]
            _, bb = frame_entries[idx + 1]
            diffs.append(_mean_abs_rgba_diff(ba, bb))
            ca = centroids[idx]
            cb = centroids[idx + 1]
            if ca is not None and cb is not None:
                shifts.append(math.hypot(cb[0] - ca[0], cb[1] - ca[1]))
            else:
                shifts.append(0.0)

        diff_thresh = max(MIN_JUMP_DIFF, jump_factor * _median(diffs))
        shift_thresh = max(MIN_CENTROID_PX, jump_factor * _median(shifts))
        for idx, (d_val, c_val) in enumerate(zip(diffs, shifts)):
            reasons: list[str] = []
            if d_val > diff_thresh:
                reasons.append("diff_spike")
            if c_val > shift_thresh:
                reasons.append("centroid_spike")
            if reasons:
                entry = {
                    "step": idx,
                    "pair": [f"frame[{idx}]", f"frame[{idx + 1}]"],
                    "files": [frame_entries[idx][0], frame_entries[idx + 1][0]],
                    "mean_abs_diff": round(d_val, 6),
                    "diff_threshold": round(diff_thresh, 6),
                    "centroid_shift_px": round(c_val, 4),
                    "centroid_threshold_px": round(shift_thresh, 4),
                    "reasons": reasons,
                }
                jump_anomalies.append(entry)
                warnings.append({"code": "jump_anomaly", **entry})

    # 3. L/R Symmetry Deviation
    symmetry_report: dict[str, Any] | None = None
    if left_entry is not None and right_entry is not None and neutral_ref is not None:
        pn, bn = neutral_ref
        pl, bl = left_entry
        pr, br = right_entry
        asym = _symmetry_score(bn, bl, br, width, height)
        asym_warn = asym > asymmetry_threshold
        symmetry_report = {
            "neutral": pn,
            "left": pl,
            "right": pr,
            "asymmetry_score": round(asym, 6),
            "threshold": asymmetry_threshold,
            "asymmetry_warning": asym_warn,
        }
        if asym_warn:
            warnings.append({"code": "asymmetry_warning", **symmetry_report})

    # 4. Alpha tears / cracks compared to neutral_ref
    if neutral_ref is not None:
        _, bn = neutral_ref
        candidates: list[tuple[str, str, bytes]] = []
        if left_entry is not None:
            candidates.append(("left", left_entry[0], left_entry[1]))
        if right_entry is not None:
            candidates.append(("right", right_entry[0], right_entry[1]))
        start_idx = 0 if neutral_entry is not None else 1
        for idx in range(start_idx, len(frame_entries)):
            pf, bf = frame_entries[idx]
            candidates.append((f"frame[{idx}]", pf, bf))

        for label, fpath, fbytes in candidates:
            tears = _count_alpha_tears(bn, fbytes, width, height, alpha_threshold)
            if tears >= tear_min_pixels:
                entry = {
                    "frame": label,
                    "file": fpath,
                    "tear_pixels": tears,
                    "threshold": tear_min_pixels,
                }
                alpha_tears.append(entry)
                warnings.append({"code": "alpha_tear", **entry})

    return {
        "ok": len(warnings) == 0,
        "dimensions": [width, height],
        "frames_analyzed": total_inputs,
        "frozen_frames": frozen_frames,
        "jump_anomalies": jump_anomalies,
        "symmetry": symmetry_report,
        "alpha_tears": alpha_tears,
        "warnings": warnings,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Automated pixel QA analyzer for rendered Live2D PNG frames."
    )
    parser.add_argument("--neutral", help="Path to neutral baseline PNG.")
    parser.add_argument("--left", help="Path to left-side pose PNG (requires --right).")
    parser.add_argument("--right", help="Path to right-side pose PNG (requires --left).")
    parser.add_argument("--frames", nargs="+", default=[], help="Sequential frame PNG paths.")
    parser.add_argument(
        "--alpha-threshold",
        type=int,
        default=16,
        help="Max alpha (0..255) treated as transparent hole for tear detection (default: 16).",
    )
    parser.add_argument(
        "--freeze-threshold",
        type=float,
        default=0.001,
        help="Max normalized mean abs RGBA diff flagged as frozen (default: 0.001).",
    )
    parser.add_argument(
        "--jump-factor",
        type=float,
        default=3.0,
        help="Multiplier over median step diff/centroid shift for jump detection (default: 3.0).",
    )
    parser.add_argument(
        "--asymmetry-threshold",
        type=float,
        default=0.15,
        help="Max L1 L/R delta asymmetry ratio before warning (default: 0.15).",
    )
    parser.add_argument(
        "--tear-min-pixels",
        type=int,
        default=4,
        help="Minimum bridged alpha-hole pixels to flag an alpha tear (default: 4).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any QA anomaly or warning is detected.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        report = analyze(
            neutral=args.neutral,
            left=args.left,
            right=args.right,
            frames=args.frames,
            alpha_threshold=args.alpha_threshold,
            freeze_threshold=args.freeze_threshold,
            jump_factor=args.jump_factor,
            asymmetry_threshold=args.asymmetry_threshold,
            tear_min_pixels=args.tear_min_pixels,
        )
    except VisualDiffError as exc:
        err_report = {
            "ok": False,
            "dimensions": None,
            "frames_analyzed": 0,
            "frozen_frames": [],
            "jump_anomalies": [],
            "symmetry": None,
            "alpha_tears": [],
            "warnings": [],
            "errors": [str(exc)],
        }
        print(json.dumps(err_report, ensure_ascii=True, allow_nan=False, indent=2))
        return 2

    print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
    if args.strict and report["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

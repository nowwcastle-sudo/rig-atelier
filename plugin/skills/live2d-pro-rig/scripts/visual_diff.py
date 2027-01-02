"""Pure-stdlib PNG RGBA decoder and automated pixel QA analyzer for Live2D frames."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import mmap
import os
import re
import shutil
import stat
import struct
import sys
import time
import tempfile
import zlib
from contextlib import ExitStack
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
import _common

try:
    import numpy as _np
except ImportError:  # pragma: no cover - optional acceleration only
    _np = None

MAX_PNG_BYTES = 100 * 1024 * 1024
MAX_PNG_DIM = 16384
MAX_PNG_PIXELS = 67_108_864
# Preserve original pixels without keeping entire long sequences on the Python heap.
MAX_RESIDENT_RGBA_BYTES = 256 * 1024 * 1024
RGBA_DISK_RESERVE_BYTES = 64 * 1024 * 1024
MIN_JUMP_DIFF = 0.02
MIN_CENTROID_PX = 4.0
CORE_ASYMMETRY_CEILING = 0.18
ROI_DRIFT_CEILINGS: dict[str, float] = {
    "eye_left": 0.025,
    "eye_right": 0.025,
    "mouth": 0.035,
    "jaw": 0.045,
}
CORE_ROI_NAMES = ("eye_left", "eye_right", "mouth", "jaw")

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


_is_link_or_junction = _common.is_link_or_junction


def validate_input_path(raw_path: str | Path) -> Path:
    """Validate that an input leaf path exists, is a regular file, and is not a broken/dir symlink or junction."""
    if isinstance(raw_path, str):
        if not raw_path or "\x00" in raw_path:
            raise VisualDiffError(f"Invalid input path: {raw_path!r}")
        anchor = Path(raw_path).anchor
        if len(raw_path) > len(anchor) and raw_path.endswith(("/", "\\")):
            raise VisualDiffError(f"Input path must be a regular file, not a directory path: {raw_path}")
    path = Path(raw_path)
    err, size = _common.classify_leaf(path, allow_valid_symlink=True)
    if err in ("junction", "symlink", "broken_symlink", "dir_symlink"):
        raise VisualDiffError(f"Rejected broken/directory symlink or junction path: {raw_path}")
    if err in ("not_found", "io_error"):
        raise VisualDiffError(f"Cannot access input file {raw_path}")
    if err is not None:
        raise VisualDiffError(f"Input path is not a regular file: {raw_path}")
    if size > MAX_PNG_BYTES:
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


Box = tuple[int, int, int, int]


def _clamp_box(raw: Any, width: int, height: int) -> Box | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        x0, y0, x1, y1 = (int(round(float(v))) for v in raw)
    except (TypeError, ValueError):
        return None
    cx0 = max(0, min(width, min(x0, x1)))
    cx1 = max(0, min(width, max(x0, x1)))
    cy0 = max(0, min(height, min(y0, y1)))
    cy1 = max(0, min(height, max(y0, y1)))
    if cx1 - cx0 < 2 or cy1 - cy0 < 2:
        return None
    return cx0, cy0, cx1, cy1


def _parse_box_arg(spec: str, width: int, height: int) -> Box:
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 4:
        raise VisualDiffError(f"Invalid --asymmetric-box '{spec}'; expected x0,y0,x1,y1")
    box = _clamp_box(parts, width, height)
    if box is None:
        raise VisualDiffError(f"--asymmetric-box '{spec}' is empty or outside {width}x{height} canvas")
    return box


def _load_profile_json(path: Path) -> dict[str, Any]:
    err, size = _common.classify_leaf(path, allow_valid_symlink=True)
    if err is not None or size > 4 * 1024 * 1024:
        raise VisualDiffError(f"Invalid or inaccessible profile JSON: {path}")
    try:
        doc = json.loads(
            path.read_text("utf-8-sig"),
            object_pairs_hook=_common.unique,
            parse_constant=_common.finite,
            parse_float=_common.finite,
        )
    except (OSError, ValueError) as exc:
        raise VisualDiffError(f"Failed to parse profile JSON {path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise VisualDiffError("Profile JSON root must be an object")
    return doc


def _extract_psd_anatomy(psd_path: Path, width: int, height: int) -> dict[str, Any]:
    import psd_preflight

    res = psd_preflight.analyze_psd(psd_path)
    if res["errors"]:
        raise VisualDiffError(f"PSD parse failed ({psd_path}): {res['errors'][0]['message']}")
    pw, ph = res["canvas"]
    sx = width / pw if pw > 0 else 1.0
    sy = height / ph if ph > 0 else 1.0
    eye_boxes: list[Box] = []
    mouth_boxes: list[Box] = []
    jaw_boxes: list[Box] = []

    for layer in res["layers"]:
        if layer.get("kind") != "layer":
            continue
        lw, lh = layer.get("size", [0, 0])
        if lw <= 0 or lh <= 0:
            continue
        lx0, ly0, lx1, ly1 = layer["bounds"]
        scaled = _clamp_box([lx0 * sx, ly0 * sy, lx1 * sx, ly1 * sy], width, height)
        if scaled is None:
            continue
        name = layer["name"]
        if re.search(r"(?i)(brow)|눈썹", name):
            continue
        if re.search(r"(?i)(eye|iris|pupil)|눈|동공", name):
            eye_boxes.append(scaled)
        elif re.search(r"(?i)(mouth|lip)|입", name):
            mouth_boxes.append(scaled)
        elif re.search(r"(?i)(jaw|chin)|턱", name):
            jaw_boxes.append(scaled)

    def _union(boxes: list[Box]) -> Box:
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))

    rois: dict[str, Box] = {}
    centroids: dict[str, list[float]] | None = None
    if len(eye_boxes) >= 2:
        mid_guess = sum(0.5 * (b[0] + b[2]) for b in eye_boxes) / len(eye_boxes)
        left_grp = [b for b in eye_boxes if 0.5 * (b[0] + b[2]) <= mid_guess]
        right_grp = [b for b in eye_boxes if 0.5 * (b[0] + b[2]) > mid_guess]
        if left_grp and right_grp:
            el = _union(left_grp)
            er = _union(right_grp)
            rois["eye_left"] = el
            rois["eye_right"] = er
            centroids = {
                "left": [0.5 * (el[0] + el[2]), 0.5 * (el[1] + el[3])],
                "right": [0.5 * (er[0] + er[2]), 0.5 * (er[1] + er[3])],
            }
    if mouth_boxes:
        rois["mouth"] = _union(mouth_boxes)
    if jaw_boxes:
        rois["jaw"] = _union(jaw_boxes)
    return {"rois": rois, "eye_centroids": centroids}


def _resolve_anatomy(
    width: int,
    height: int,
    *,
    profile: dict[str, Any] | None,
    psd_info: dict[str, Any] | None,
    force_rois: bool,
) -> tuple[float, str, float, dict[str, Box], list[Box]]:
    rois: dict[str, Box] = {}
    asym_boxes: list[Box] = []
    eye_pair: tuple[tuple[float, float], tuple[float, float]] | None = None
    iod_source = "canvas_fallback"

    if psd_info:
        for k, b in psd_info.get("rois", {}).items():
            cb = _clamp_box(b, width, height)
            if cb is not None:
                rois[k] = cb
        ec = psd_info.get("eye_centroids")
        if isinstance(ec, dict) and isinstance(ec.get("left"), (list, tuple)) and isinstance(ec.get("right"), (list, tuple)):
            lx, ly = float(ec["left"][0]), float(ec["left"][1])
            rx, ry = float(ec["right"][0]), float(ec["right"][1])
            if math.hypot(rx - lx, ry - ly) >= 2.0:
                eye_pair = ((lx, ly), (rx, ry))
                iod_source = "psd"

    if profile:
        raw_rois = profile.get("facial_rois")
        if isinstance(raw_rois, dict):
            for k in CORE_ROI_NAMES:
                if k in raw_rois:
                    cb = _clamp_box(raw_rois[k], width, height)
                    if cb is not None:
                        rois[k] = cb
        for akey in ("asymmetric_regions", "asymmetric_parts"):
            raw_asym = profile.get(akey)
            if isinstance(raw_asym, list):
                for item in raw_asym:
                    box_val = item.get("bounds") if isinstance(item, dict) else item
                    cb = _clamp_box(box_val, width, height)
                    if cb is not None and cb not in asym_boxes:
                        asym_boxes.append(cb)
        pec = profile.get("eye_centroids")
        prof_pair: tuple[tuple[float, float], tuple[float, float]] | None = None
        if isinstance(pec, dict) and isinstance(pec.get("left"), (list, tuple)) and isinstance(pec.get("right"), (list, tuple)) and len(pec["left"]) == 2 and len(pec["right"]) == 2:
            lx, ly = float(pec["left"][0]), float(pec["left"][1])
            rx, ry = float(pec["right"][0]), float(pec["right"][1])
            if math.hypot(rx - lx, ry - ly) >= 2.0:
                prof_pair = ((lx, ly), (rx, ry))
        elif "eye_left" in rois and "eye_right" in rois and isinstance(raw_rois, dict) and "eye_left" in raw_rois and "eye_right" in raw_rois:
            el, er = rois["eye_left"], rois["eye_right"]
            lx, ly = 0.5 * (el[0] + el[2]), 0.5 * (el[1] + el[3])
            rx, ry = 0.5 * (er[0] + er[2]), 0.5 * (er[1] + er[3])
            if math.hypot(rx - lx, ry - ly) >= 2.0:
                prof_pair = ((lx, ly), (rx, ry))
        if prof_pair is not None:
            eye_pair = prof_pair
            iod_source = "profile"

    if eye_pair is not None:
        (lx, ly), (rx, ry) = eye_pair
        if lx > rx:
            (lx, ly), (rx, ry) = (rx, ry), (lx, ly)
        iod = math.hypot(rx - lx, ry - ly)
        x_mid = 0.5 * (lx + rx)
        eye_y = 0.5 * (ly + ry)
    else:
        iod = max(4.0, 0.25 * min(width, height))
        x_mid = width / 2.0
        eye_y = 0.38 * height
        lx, rx = x_mid - 0.5 * iod, x_mid + 0.5 * iod

    if profile and isinstance(profile.get("x_mid"), (int, float)) and math.isfinite(profile["x_mid"]):
        xm = float(profile["x_mid"])
        if 0.0 < xm < width:
            x_mid = xm

    if force_rois or rois or asym_boxes or min(width, height) >= 96:
        defaults: dict[str, list[float]] = {
            "eye_left": [lx - 0.35 * iod, eye_y - 0.25 * iod, lx + 0.35 * iod, eye_y + 0.25 * iod],
            "eye_right": [rx - 0.35 * iod, eye_y - 0.25 * iod, rx + 0.35 * iod, eye_y + 0.25 * iod],
            "mouth": [x_mid - 0.40 * iod, eye_y + 0.45 * iod, x_mid + 0.40 * iod, eye_y + 0.85 * iod],
            "jaw": [x_mid - 0.55 * iod, eye_y + 0.85 * iod, x_mid + 0.55 * iod, eye_y + 1.25 * iod],
        }
        for name, raw_b in defaults.items():
            if name not in rois:
                cb = _clamp_box(raw_b, width, height)
                if cb is not None:
                    rois[name] = cb

    return iod, iod_source, x_mid, rois, asym_boxes


def _roi_mean_abs_diff(a: bytes, b: bytes, width: int, box: Box) -> float:
    x0, y0, x1, y1 = box
    denom = (x1 - x0) * (y1 - y0) * 4 * 255.0
    if denom <= 0:
        return 0.0
    if _np is not None:
        aa = _np.frombuffer(a, dtype=_np.uint8).reshape((-1, width, 4))[y0:y1, x0:x1].astype(_np.int64)
        bb = _np.frombuffer(b, dtype=_np.uint8).reshape((-1, width, 4))[y0:y1, x0:x1].astype(_np.int64)
        return int(_np.abs(aa - bb).sum()) / denom
    total = 0
    stride = width * 4
    c0, c1 = x0 * 4, x1 * 4
    for y in range(y0, y1):
        off = y * stride
        ra = a[off + c0 : off + c1]
        rb = b[off + c0 : off + c1]
        total += sum(abs(u - v) for u, v in zip(ra, rb))
    return total / denom


def _roi_contrast_centroid(rgba: bytes, bg: tuple[int, int, int, int], width: int, box: Box) -> tuple[float, float] | None:
    x0, y0, x1, y1 = box
    br, bg_g, bb, ba = bg
    if _np is not None:
        sub = _np.frombuffer(rgba, dtype=_np.uint8).reshape((-1, width, 4))[y0:y1, x0:x1].astype(_np.int64)
        w = (
            _np.abs(sub[:, :, 0] - br)
            + _np.abs(sub[:, :, 1] - bg_g)
            + _np.abs(sub[:, :, 2] - bb)
            + _np.abs(sub[:, :, 3] - ba)
        )
        sum_w = int(w.sum())
        if sum_w == 0:
            return None
        xs = _np.arange(x0, x1, dtype=_np.int64)
        ys = _np.arange(y0, y1, dtype=_np.int64)
        sum_wx = int((w.sum(axis=0) * xs).sum())
        sum_wy = int((w.sum(axis=1) * ys).sum())
        return sum_wx / sum_w, sum_wy / sum_w

    sum_w = 0
    sum_wx = 0
    sum_wy = 0
    stride = width * 4
    for y in range(y0, y1):
        off = y * stride + x0 * 4
        row_w = 0
        row_wx = 0
        for x in range(x0, x1):
            w = (
                abs(rgba[off] - br)
                + abs(rgba[off + 1] - bg_g)
                + abs(rgba[off + 2] - bb)
                + abs(rgba[off + 3] - ba)
            )
            off += 4
            if w:
                row_w += w
                row_wx += x * w
        if row_w:
            sum_w += row_w
            sum_wx += row_wx
            sum_wy += y * row_w
    if sum_w == 0:
        return None
    return sum_wx / sum_w, sum_wy / sum_w


def _box_overlap_ratio(inner: Box, outer: Box) -> float:
    ix0, iy0 = max(inner[0], outer[0]), max(inner[1], outer[1])
    ix1, iy1 = min(inner[2], outer[2]), min(inner[3], outer[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return ((ix1 - ix0) * (iy1 - iy0)) / area if area > 0 else 0.0


def _detect_patched_eye(neutral: bytes, width: int, height: int, x_mid: float, rois: dict[str, Box], asym_boxes: list[Box]) -> str | None:
    if not asym_boxes or "eye_left" not in rois or "eye_right" not in rois:
        return None
    el_cov = any(_box_overlap_ratio(rois["eye_left"], ab) >= 0.5 for ab in asym_boxes)
    er_cov = any(_box_overlap_ratio(rois["eye_right"], ab) >= 0.5 for ab in asym_boxes)
    if el_cov == er_cov:
        return None
    cand = "eye_left" if el_cov else "eye_right"
    x0, y0, x1, y1 = rois[cand]
    diff_sum = 0
    cnt = 0
    stride = width * 4
    for y in range(y0, y1):
        off = y * stride
        for x in range(x0, x1):
            mx = int(math.floor(2.0 * x_mid - 1.0 - x + 0.5))
            if 0 <= mx < width:
                li, ri = off + x * 4, off + mx * 4
                diff_sum += (
                    abs(neutral[li] - neutral[ri])
                    + abs(neutral[li + 1] - neutral[ri + 1])
                    + abs(neutral[li + 2] - neutral[ri + 2])
                    + abs(neutral[li + 3] - neutral[ri + 3])
                )
                cnt += 4
    if cnt > 0 and (diff_sum / (cnt * 255.0)) >= 0.15:
        return cand
    return None


def _spatial_symmetry_and_drift(
    neutral: bytes,
    left: bytes,
    right: bytes,
    width: int,
    height: int,
    x_mid: float,
    iod: float,
    rois: dict[str, Box],
    asym_boxes: list[Box],
    patched_eye: str | None,
) -> tuple[float, float | None, dict[str, float]]:
    if x_mid == width / 2.0 and not asym_boxes and not rois:
        return _symmetry_score(neutral, left, right, width, height), None, {}

    active_core = [b for k, b in rois.items() if k != patched_eye]
    mirror_cols = [int(math.floor(2.0 * x_mid - 1.0 - x + 0.5)) for x in range(width)]
    roi_groups: list[tuple[str, list[Box]]] = []
    if patched_eye is None and ("eye_left" in rois or "eye_right" in rois):
        roi_groups.append(("eye", [rois[k] for k in ("eye_left", "eye_right") if k in rois]))
    if "mouth" in rois:
        roi_groups.append(("mouth", [rois["mouth"]]))
    if "jaw" in rois:
        roi_groups.append(("jaw", [rois["jaw"]]))

    if _np is not None:
        mx_arr = _np.array(mirror_cols, dtype=_np.int64)
        valid_x = (mx_arr >= 0) & (mx_arr < width)
        if not bool(valid_x.any()):
            return 0.0, (0.0 if active_core else None), {}
        safe_mx = _np.where(valid_x, mx_arr, 0)
        n_arr = _np.frombuffer(neutral, dtype=_np.uint8).reshape((height, width, 4)).astype(_np.int64)
        l_arr = _np.frombuffer(left, dtype=_np.uint8).reshape((height, width, 4)).astype(_np.int64)
        r_arr = _np.frombuffer(right, dtype=_np.uint8).reshape((height, width, 4)).astype(_np.int64)
        dl = _np.abs(l_arr - n_arr)
        dr = _np.abs(r_arr[:, safe_mx, :] - n_arr[:, safe_mx, :])

        def _boxes_mask(boxes: list[Box]) -> Any:
            m = _np.zeros((height, width), dtype=_np.bool_)
            for bx0, by0, bx1, by1 in boxes:
                m[by0:by1, bx0:bx1] = True
            return (m | m[:, safe_mx]) & valid_x[None, :]

        core_mask = _boxes_mask(active_core) if active_core else _np.zeros((height, width), dtype=_np.bool_)
        asym_mask = (_boxes_mask(asym_boxes) & (~core_mask)) if asym_boxes else _np.zeros((height, width), dtype=_np.bool_)
        outer_keep = valid_x[None, :] & (~asym_mask)

        diff_sum = (dl + dr).sum(axis=2)
        diff_abs = _np.abs(dl - dr).sum(axis=2)
        o_denom = int(diff_sum[outer_keep].sum())
        o_score = 0.0 if o_denom == 0 else int(diff_abs[outer_keep].sum()) / o_denom

        c_score: float | None = None
        if active_core:
            c_denom = int(diff_sum[core_mask].sum())
            c_score = 0.0 if c_denom == 0 else int(diff_abs[core_mask].sum()) / c_denom

        drifts: dict[str, float] = {}
        dl_px = dl.sum(axis=2)
        dr_px = dr.sum(axis=2)
        xs = _np.arange(width, dtype=_np.int64)[None, :]
        ys = _np.arange(height, dtype=_np.int64)[:, None]
        for label, grp_boxes in roi_groups:
            rmask = _boxes_mask(grp_boxes)
            wl = _np.where(rmask, dl_px, 0)
            wr = _np.where(rmask, dr_px, 0)
            swl = int(wl.sum())
            swr = int(wr.sum())
            if max(swl, swr) < 255:
                drifts[label] = 0.0
            elif min(swl, swr) == 0:
                drifts[label] = 1.0
            else:
                clx, cly = int((wl * xs).sum()) / swl, int((wl * ys).sum()) / swl
                crx, cry = int((wr * xs).sum()) / swr, int((wr * ys).sum()) / swr
                drifts[label] = math.hypot(clx - crx, cly - cry) / iod
        return o_score, c_score, drifts

    def _in_any(x: int, y: int, boxes: list[Box]) -> bool:
        return any(bx0 <= x < bx1 and by0 <= y < by1 for bx0, by0, bx1, by1 in boxes)

    o_num = o_denom = c_num = c_denom = 0
    grp_acc: dict[str, list[int]] = {label: [0, 0, 0, 0, 0, 0] for label, _ in roi_groups}
    stride = width * 4
    for y in range(height):
        off = y * stride
        for x, mx in enumerate(mirror_cols):
            if not (0 <= mx < width):
                continue
            in_core = bool(active_core) and (_in_any(x, y, active_core) or _in_any(mx, y, active_core))
            in_asym = (not in_core) and bool(asym_boxes) and (_in_any(x, y, asym_boxes) or _in_any(mx, y, asym_boxes))
            li, ri = off + x * 4, off + mx * 4
            wl = wr = p_abs = 0
            for c in range(4):
                d_l = abs(left[li + c] - neutral[li + c])
                d_r = abs(right[ri + c] - neutral[ri + c])
                wl += d_l
                wr += d_r
                p_abs += abs(d_l - d_r)
            p_sum = wl + wr
            if not in_asym:
                o_num += p_abs
                o_denom += p_sum
            if in_core:
                c_num += p_abs
                c_denom += p_sum
            for label, grp_boxes in roi_groups:
                if _in_any(x, y, grp_boxes) or _in_any(mx, y, grp_boxes):
                    acc = grp_acc[label]
                    acc[0] += wl; acc[1] += x * wl; acc[2] += y * wl
                    acc[3] += wr; acc[4] += x * wr; acc[5] += y * wr

    o_score = 0.0 if o_denom == 0 else o_num / o_denom
    c_score = (0.0 if c_denom == 0 else c_num / c_denom) if active_core else None
    drifts = {}
    for label, _ in roi_groups:
        swl, swlx, swly, swr, swrx, swry = grp_acc[label]
        if max(swl, swr) < 255:
            drifts[label] = 0.0
        elif min(swl, swr) == 0:
            drifts[label] = 1.0
        else:
            drifts[label] = math.hypot(swlx / swl - swrx / swr, swly / swl - swry / swr) / iod
    return o_score, c_score, drifts


def _analyze_loaded(
    *,
    width: int,
    height: int,
    total_inputs: int,
    neutral_entry: tuple[str, bytes] | None,
    left_entry: tuple[str, bytes] | None,
    right_entry: tuple[str, bytes] | None,
    frame_entries: list[tuple[str, bytes]],
    alpha_threshold: int,
    freeze_threshold: float,
    jump_factor: float,
    asymmetry_threshold: float,
    tear_min_pixels: int,
    profile: dict[str, Any] | None = None,
    psd_info: dict[str, Any] | None = None,
    force_rois: bool = False,
) -> dict[str, Any]:
    if profile:
        thresholds = {
            "tear_min_pixels": tear_min_pixels,
            "freeze_threshold": freeze_threshold,
            "jump_factor": jump_factor,
            "asymmetry_threshold": asymmetry_threshold,
        }
        for key in thresholds:
            if key in profile:
                thresholds[key] = profile[key]
        tear_min_pixels = thresholds["tear_min_pixels"]
        freeze_threshold = thresholds["freeze_threshold"]
        jump_factor = thresholds["jump_factor"]
        asymmetry_threshold = thresholds["asymmetry_threshold"]
    if type(tear_min_pixels) is not int or tear_min_pixels < 1:
        raise VisualDiffError("tear_min_pixels must be an integer >= 1")
    for key, value, strictly_positive in (
        ("freeze_threshold", freeze_threshold, False),
        ("jump_factor", jump_factor, True),
        ("asymmetry_threshold", asymmetry_threshold, False),
    ):
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (strictly_positive and value == 0):
            raise VisualDiffError(f"{key} must be finite and {'> 0' if strictly_positive else '>= 0'}")

    iod, iod_source, x_mid, rois, asym_boxes = _resolve_anatomy(
        width,
        height,
        profile=profile,
        psd_info=psd_info,
        force_rois=force_rois,
    )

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
            warnings.append({
                "code": "frozen_frame",
                **entry,
                "craft_remediation": (
                    "Verify parameter keyforms and active ArtMesh deformer bindings along this pose step.\n"
                    "Re-export PNG frames or run cubism_pose.py --poses to confirm readback motion."
                ),
            })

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
                warnings.append({
                    "code": "jump_anomaly",
                    **entry,
                    "craft_remediation": (
                        "Inspect keyform interpolation curves and multi-axis corner synthesized poses for sudden vertex pops.\n"
                        "Smooth intermediate deformer divisions or adjust --jump-factor if motion is intentional."
                    ),
                })

    patched_eye = (
        _detect_patched_eye(neutral_ref[1], width, height, x_mid, rois, asym_boxes)
        if (neutral_ref is not None and rois)
        else None
    )

    symmetry_report: dict[str, Any] | None = None
    measured_drifts: dict[str, float] = {"eye": 0.0, "mouth": 0.0, "jaw": 0.0}
    core_asym_val: float | None = None
    if left_entry is not None and right_entry is not None and neutral_ref is not None:
        pn, bn = neutral_ref
        pl, bl = left_entry
        pr, br = right_entry
        asym, core_asym_val, sym_drifts = _spatial_symmetry_and_drift(
            bn, bl, br, width, height, x_mid, iod, rois, asym_boxes, patched_eye
        )
        asym_warn = asym > asymmetry_threshold
        symmetry_report = {
            "neutral": pn,
            "left": pl,
            "right": pr,
            "asymmetry_score": round(asym, 6),
            "threshold": asymmetry_threshold,
            "asymmetry_warning": asym_warn,
            "x_mid": round(x_mid, 4),
        }
        if core_asym_val is not None:
            core_ceil = min(asymmetry_threshold, CORE_ASYMMETRY_CEILING)
            symmetry_report["core_asymmetry_score"] = round(core_asym_val, 6)
            symmetry_report["core_ceiling"] = round(core_ceil, 6)
            if core_asym_val > core_ceil:
                warnings.append({
                    "code": "core_asymmetry_exceeded",
                    "core_asymmetry_score": round(core_asym_val, 6),
                    "ceiling": round(core_ceil, 6),
                    "craft_remediation": (
                        "Mirror-copy deformer weights across x_mid on core facial meshes (eyes, mouth, jaw).\n"
                        "Core facial ROIs are locked (<= 0.18); balance uneven L/R keyform magnitudes in Cubism."
                    ),
                })
        if asym_warn:
            warnings.append({
                "code": "asymmetry_warning",
                **symmetry_report,
                "craft_remediation": (
                    "Balance L/R keyform magnitudes around x_mid or mask intentional outer asymmetrical parts.\n"
                    "Run visual_diff.py --record-feedback false_positive --asymmetric-box x0,y0,x1,y1 for side-hair/props."
                ),
            })
        for rkey, rceil in (("eye", 0.025), ("mouth", 0.035), ("jaw", 0.045)):
            dval = sym_drifts.get(rkey, 0.0)
            measured_drifts[rkey] = max(measured_drifts[rkey], dval)
            if dval > rceil:
                warnings.append({
                    "code": "facial_roi_drift",
                    "roi": rkey,
                    "mode": "symmetry",
                    "drift_iod": round(dval, 6),
                    "ceiling_iod": rceil,
                    "craft_remediation": (
                        "Anchor eye/mouth/jaw parent warp deformers to the head surface within IOD drift ceilings.\n"
                        "Check 4-corner (AngleX x AngleY) synthesized keyforms for sliding facial layers."
                    ),
                })

    if rois:
        seq: list[tuple[str, bytes]] = []
        if neutral_entry is not None and frame_entries:
            seq = [neutral_entry, *frame_entries]
        elif len(frame_entries) >= 2:
            seq = list(frame_entries)

        if patched_eye is None and "eye_left" in rois and "eye_right" in rois and len(seq) >= 2:
            el_box, er_box = rois["eye_left"], rois["eye_right"]
            max_el = max(_roi_mean_abs_diff(seq[i][1], seq[i + 1][1], width, el_box) for i in range(len(seq) - 1))
            max_er = max(_roi_mean_abs_diff(seq[i][1], seq[i + 1][1], width, er_box) for i in range(len(seq) - 1))
            active_floor = max(0.005, 5.0 * freeze_threshold)
            if max(max_el, max_er) >= active_floor and min(max_el, max_er) <= freeze_threshold:
                frozen_side = "eye_left" if max_el <= freeze_threshold else "eye_right"
                warnings.append({
                    "code": "frozen_eye_roi",
                    "roi": frozen_side,
                    "eye_left_max_diff": round(max_el, 6),
                    "eye_right_max_diff": round(max_er, 6),
                    "threshold": freeze_threshold,
                    "craft_remediation": (
                        "Check ParamEyeLOpen/ParamEyeROpen binding parity; one eye ROI remained static while the opposite moved.\n"
                        "If the character wears an eyepatch, declare its bounding box via --asymmetric-box."
                    ),
                })

        if len(frame_entries) >= 3:
            first_bytes = frame_entries[0][1]
            for roi_name, box in rois.items():
                if roi_name == patched_eye:
                    continue
                x0, y0, _, _ = box
                bg_idx = (y0 * width + x0) * 4
                bg = (first_bytes[bg_idx], first_bytes[bg_idx + 1], first_bytes[bg_idx + 2], first_bytes[bg_idx + 3])
                r_centroids = [_roi_contrast_centroid(fb, bg, width, box) for _, fb in frame_entries]
                r_shifts_iod: list[float] = []
                r_diffs: list[float] = []
                for idx in range(len(frame_entries) - 1):
                    r_diffs.append(_roi_mean_abs_diff(frame_entries[idx][1], frame_entries[idx + 1][1], width, box))
                    ca, cb = r_centroids[idx], r_centroids[idx + 1]
                    if ca is not None and cb is not None:
                        r_shifts_iod.append(math.hypot(cb[0] - ca[0], cb[1] - ca[1]) / iod)
                    else:
                        r_shifts_iod.append(0.0)
                ceil_iod = ROI_DRIFT_CEILINGS[roi_name]
                med_shift = _median(r_shifts_iod)
                med_diff = _median(r_diffs)
                canon = "eye" if roi_name.startswith("eye") else roi_name
                for idx, (s_iod, d_roi) in enumerate(zip(r_shifts_iod, r_diffs)):
                    spike = (s_iod > ceil_iod and s_iod > jump_factor * max(med_shift, 1e-6)) or (
                        d_roi > max(0.01, jump_factor * med_diff) and s_iod > ceil_iod
                    )
                    if spike:
                        measured_drifts[canon] = max(measured_drifts[canon], s_iod)
                        warnings.append({
                            "code": "facial_roi_drift",
                            "roi": roi_name,
                            "mode": "sequence",
                            "step": idx,
                            "drift_iod": round(s_iod, 6),
                            "ceiling_iod": ceil_iod,
                            "craft_remediation": (
                                "Anchor eye/mouth/jaw parent warp deformers to the head surface within IOD drift ceilings.\n"
                                "Check 4-corner (AngleX x AngleY) synthesized keyforms for sliding facial layers."
                            ),
                        })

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
                warnings.append({
                    "code": "alpha_tear",
                    **entry,
                    "craft_remediation": (
                        "Extend under-layer skin/sclera overlap bleed or seal lip/eyelid seam vertices on form x open extremes.\n"
                        "Confirm clipping-mask base meshes fully cover exposed gaps across head turns."
                    ),
                })

    facial_summary: dict[str, Any] | None = None
    if rois:
        facial_summary = {
            "boxes": {k: list(v) for k, v in rois.items()},
            "asymmetric_regions": [list(b) for b in asym_boxes],
            "ceilings_iod": {"eye": 0.025, "mouth": 0.035, "jaw": 0.045, "core_asymmetry": CORE_ASYMMETRY_CEILING},
            "measured_drift_iod": {k: round(v, 6) for k, v in measured_drifts.items()},
        }

    return {
        "ok": len(warnings) == 0,
        "dimensions": [width, height],
        "iod": round(iod, 4),
        "iod_source": iod_source,
        "x_mid": round(x_mid, 4),
        "facial_rois": facial_summary,
        "frames_analyzed": total_inputs,
        "frozen_frames": frozen_frames,
        "jump_anomalies": jump_anomalies,
        "symmetry": symmetry_report,
        "alpha_tears": alpha_tears,
        "warnings": warnings,
    }


def _run_profile_self_test(
    ref_rgba: bytes,
    width: int,
    height: int,
    candidate_profile: dict[str, Any],
    psd_info: dict[str, Any] | None,
) -> dict[str, Any]:
    iod, _, _, rois, _ = _resolve_anatomy(
        width, height, profile=candidate_profile, psd_info=psd_info, force_rois=True
    )
    if not all(k in rois for k in CORE_ROI_NAMES):
        raise VisualDiffError("Profile self-test gate failed (missing core facial ROIs on canvas).")

    caught = 0
    details: dict[str, bool] = {"alpha_tear_4px": False, "frozen_eye_1sided": False, "facial_jump_3_5x": False}

    tear_buf = bytearray(ref_rgba)
    tear_placed = False
    search_boxes = [rois["mouth"], rois["jaw"], rois["eye_left"], rois["eye_right"], (0, 0, width, height)]
    for bx0, by0, bx1, by1 in search_boxes:
        if tear_placed:
            break
        for y in range(max(1, by0), min(height - 4, by1 - 3)):
            for x in range(max(1, bx0), min(width - 1, bx1 - 1)):
                if all(
                    ref_rgba[((y + dy) * width + x) * 4 + 3] >= 200
                    and ref_rgba[((y + dy) * width + (x - 1)) * 4 + 3] >= 200
                    and ref_rgba[((y + dy) * width + (x + 1)) * 4 + 3] >= 200
                    for dy in range(4)
                ):
                    for dy in range(4):
                        tear_buf[((y + dy) * width + x) * 4 + 3] = 0
                    tear_placed = True
                    break
            if tear_placed:
                break
    if tear_placed:
        rep_tear = _analyze_loaded(
            width=width, height=height, total_inputs=2,
            neutral_entry=("ref", ref_rgba), left_entry=None, right_entry=None,
            frame_entries=[("tear", bytes(tear_buf))],
            alpha_threshold=16, freeze_threshold=0.001, jump_factor=3.0,
            asymmetry_threshold=0.15, tear_min_pixels=4,
            profile=candidate_profile, psd_info=psd_info, force_rois=True,
        )
        if any(w["code"] == "alpha_tear" for w in rep_tear["warnings"]):
            caught += 1
            details["alpha_tear_4px"] = True

    el_x0, el_y0, el_x1, el_y1 = rois["eye_left"]
    eye_buf = bytearray(ref_rgba)
    for y in range(el_y0, el_y1):
        for x in range(el_x0, el_x1):
            idx = (y * width + x) * 4
            eye_buf[idx] = 255 - eye_buf[idx]
            eye_buf[idx + 1] = 255 - eye_buf[idx + 1]
            eye_buf[idx + 2] = 255 - eye_buf[idx + 2]
            eye_buf[idx + 3] = 255
    rep_eye = _analyze_loaded(
        width=width, height=height, total_inputs=2,
        neutral_entry=None, left_entry=None, right_entry=None,
        frame_entries=[("ref", ref_rgba), ("eye_frozen", bytes(eye_buf))],
        alpha_threshold=16, freeze_threshold=0.001, jump_factor=3.0,
        asymmetry_threshold=0.15, tear_min_pixels=4,
        profile=candidate_profile, psd_info=psd_info, force_rois=True,
    )
    if any(w["code"] == "frozen_eye_roi" for w in rep_eye["warnings"]):
        caught += 1
        details["frozen_eye_1sided"] = True

    mx0, my0, mx1, my1 = rois["mouth"]
    mw, mh = mx1 - mx0, my1 - my0
    if mw >= 8 and mh >= 3:
        bg_off = (my0 * width + mx0) * 4
        bg_px = bytes(ref_rgba[bg_off : bg_off + 4])
        fg_px = bytes(((bg_px[0] + 180) & 0xFF, (bg_px[1] + 150) & 0xFF, (bg_px[2] + 120) & 0xFF, 255))
        pw = max(1, min(12, (mw - 2) // 6))
        ph = max(1, min(12, max(1, (mh - 1) // 2)))
        step = max(1, min(2, max(1, (mw - 2) // 20)))
        min_jump = max(int(math.ceil(3.5 * step)) + 1, int(math.ceil(0.045 * iod)) + 1)
        max_avail = (mw - 1) - pw - 2 * step
        if max_avail >= min_jump:
            base_x = mx0 + 1
            xs_seq = [base_x, base_x + step, base_x + 2 * step, base_x + 2 * step + min_jump]
            g_frames: list[tuple[str, bytes]] = []
            for gi, gx in enumerate(xs_seq):
                gbuf = bytearray(ref_rgba)
                for y in range(my0, my1):
                    roff = y * width * 4
                    gbuf[roff + mx0 * 4 : roff + mx1 * 4] = bg_px * mw
                for y in range(my0 + 1, min(my1, my0 + 1 + ph)):
                    roff = y * width * 4
                    gbuf[roff + gx * 4 : roff + (gx + pw) * 4] = fg_px * pw
                g_frames.append((f"g{gi}", bytes(gbuf)))
            rep_jump = _analyze_loaded(
                width=width, height=height, total_inputs=4,
                neutral_entry=None, left_entry=None, right_entry=None,
                frame_entries=g_frames,
                alpha_threshold=16, freeze_threshold=0.001, jump_factor=3.0,
                asymmetry_threshold=0.15, tear_min_pixels=4,
                profile=candidate_profile, psd_info=psd_info, force_rois=True,
            )
            if any(w["code"] in ("facial_roi_drift", "jump_anomaly") for w in rep_jump["warnings"]):
                caught += 1
                details["facial_jump_3_5x"] = True

    if caught != 3:
        raise VisualDiffError(
            f"Two-sided profile self-test gate failed ({caught}/3 synthetic defects caught: {details}); refusing to save qa_profile.json."
        )
    return {"passed": True, "caught": 3, "total": 3, "details": details}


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
    profile: str | Path | dict[str, Any] | None = None,
    no_profile: bool = False,
    psd: str | Path | None = None,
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

    with ExitStack() as resources:
        dims: tuple[int, int] | None = None
        checked_spool_space = False

        def load_image(role: str, raw_path: str | Path) -> tuple[str, bytes]:
            nonlocal dims, checked_spool_space
            w, h, rgba = decode_png_rgba(raw_path)
            if dims is None:
                dims = (w, h)
            elif (w, h) != dims:
                raise VisualDiffError(
                    f"Dimension mismatch for {role} ({raw_path}): {w}x{h} != {dims[0]}x{dims[1]}"
                )
            if total_inputs * len(rgba) > MAX_RESIDENT_RGBA_BYTES:
                # Check storage once, before allocating the first mapped frame.
                try:
                    if not checked_spool_space:
                        need = total_inputs * len(rgba) + RGBA_DISK_RESERVE_BYTES
                        if shutil.disk_usage(tempfile.gettempdir()).free < need:
                            raise VisualDiffError("Not enough temporary storage for the decoded frame sequence")
                        checked_spool_space = True
                    # Mapping keeps exact pixels available without copying the entire sequence to the heap.
                    tmp = resources.enter_context(tempfile.TemporaryFile())
                    tmp.write(rgba)
                    tmp.flush()
                    mapped = resources.enter_context(mmap.mmap(tmp.fileno(), 0, access=mmap.ACCESS_READ))
                    view = memoryview(mapped)
                    resources.callback(view.release)
                    return str(raw_path), view
                except OSError as exc:
                    raise VisualDiffError("Could not allocate temporary decoded-frame storage") from exc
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

        ref_path_str = neutral_entry[0] if neutral_entry is not None else frame_entries[0][0]
        ws_root = Path(ref_path_str).resolve().parent

        profile_doc: dict[str, Any] | None = None
        if not no_profile:
            if isinstance(profile, dict):
                profile_doc = profile
            elif profile is not None:
                profile_doc = _load_profile_json(Path(profile))
            else:
                auto_prof = ws_root / ".rig-atelier" / "qa_profile.json"
                if auto_prof.is_file() and not _common.is_link_or_junction(auto_prof):
                    profile_doc = _load_profile_json(auto_prof)

        psd_info = _extract_psd_anatomy(Path(psd), width, height) if psd is not None else None

        return _analyze_loaded(
            width=width,
            height=height,
            total_inputs=total_inputs,
            neutral_entry=neutral_entry,
            left_entry=left_entry,
            right_entry=right_entry,
            frame_entries=frame_entries,
            alpha_threshold=alpha_threshold,
            freeze_threshold=freeze_threshold,
            jump_factor=jump_factor,
            asymmetry_threshold=asymmetry_threshold,
            tear_min_pixels=tear_min_pixels,
            profile=profile_doc,
            psd_info=psd_info,
            force_rois=bool(profile_doc is not None or psd_info is not None),
        )


def _rel_posix(path: Path, base: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(base.resolve()).as_posix()
    except ValueError:
        return resolved.name


def _record_feedback_and_save_profile(
    *,
    verdict: str,
    pose_id: str,
    pose_json_raw: str | None,
    asymmetric_boxes_raw: list[str],
    profile_arg: str | None,
    psd_arg: str | None,
    ref_path: Path,
    report: dict[str, Any],
) -> dict[str, Any]:
    if not pose_id or not pose_id.strip():
        raise VisualDiffError("--pose-id is required when --record-feedback is specified")
    w, h, ref_rgba = decode_png_rgba(ref_path)
    ws_root = ref_path.resolve().parent
    if profile_arg:
        prof_path = Path(profile_arg)
        if _common.is_link_or_junction(prof_path):
            raise VisualDiffError(f"Symlink or junction profile output target is not allowed: {prof_path}")
        ws_root = prof_path.resolve().parent.parent if prof_path.parent.name == ".rig-atelier" else prof_path.resolve().parent
    else:
        prof_path = ws_root / ".rig-atelier" / "qa_profile.json"

    existing: dict[str, Any] = {}
    if os.path.lexists(prof_path):
        if _common.is_link_or_junction(prof_path):
            raise VisualDiffError(f"Symlink or junction profile output target is not allowed: {prof_path}")
        existing = _load_profile_json(prof_path)

    psd_info = _extract_psd_anatomy(Path(psd_arg), w, h) if psd_arg else None
    iod, iod_source, x_mid, rois, asym_boxes = _resolve_anatomy(
        w, h, profile=existing or None, psd_info=psd_info, force_rois=True
    )
    for spec in asymmetric_boxes_raw:
        box = _parse_box_arg(spec, w, h)
        if box not in asym_boxes:
            asym_boxes.append(box)

    reg_poses: list[dict[str, Any]] = list(existing.get("regression_poses", [])) if isinstance(existing.get("regression_poses"), list) else []
    parsed_pose: dict[str, float] | None = None
    if pose_json_raw:
        try:
            p_source = Path(pose_json_raw).read_text("utf-8-sig") if os.path.isfile(pose_json_raw) else pose_json_raw
            raw_obj = json.loads(p_source, object_pairs_hook=_common.unique, parse_constant=_common.finite, parse_float=_common.finite)
        except (OSError, ValueError) as exc:
            raise VisualDiffError(f"Invalid --pose-json: {exc}") from exc
        if not isinstance(raw_obj, dict) or not raw_obj:
            raise VisualDiffError("--pose-json must be a non-empty JSON parameter map")
        parsed_pose = {}
        for k, v in raw_obj.items():
            if type(v) not in (int, float) or not math.isfinite(v):
                raise VisualDiffError(f"Non-finite parameter value for '{k}' in --pose-json")
            parsed_pose[str(k)] = float(v)
    if verdict == "false_pass" and parsed_pose is not None:
        reg_poses = [r for r in reg_poses if not (isinstance(r, dict) and r.get("pose_id") == pose_id)]
        reg_poses.append({"pose_id": pose_id, "pose": parsed_pose})

    el, er = rois["eye_left"], rois["eye_right"]
    candidate: dict[str, Any] = {
        **existing,
        "version": 1,
        "x_mid": round(x_mid, 4),
        "iod": round(iod, 4),
        "iod_source": "profile" if iod_source == "profile" else iod_source,
        "eye_centroids": existing.get("eye_centroids") or {
            "left": [round(0.5 * (el[0] + el[2]), 2), round(0.5 * (el[1] + el[3]), 2)],
            "right": [round(0.5 * (er[0] + er[2]), 2), round(0.5 * (er[1] + er[3]), 2)],
        },
        "facial_rois": {k: list(v) for k, v in rois.items()},
        "asymmetric_regions": [list(b) for b in asym_boxes],
        "regression_poses": reg_poses,
    }

    self_test = _run_profile_self_test(ref_rgba, w, h, candidate, psd_info)
    _common.ensure_state_dir(ws_root, explicit=True)
    try:
        _common.atomic_write_json(prof_path, candidate)
    except ValueError as exc:
        raise VisualDiffError(str(exc)) from exc

    ref_sha12 = hashlib.sha256(ref_path.read_bytes()).hexdigest()[:12]
    ledger_entry: dict[str, Any] = {
        "ts": round(time.time(), 3),
        "tool": "visual_diff",
        "verdict": verdict,
        "pose_id": pose_id,
        "ref": _rel_posix(ref_path, ws_root),
        "ref_sha12": ref_sha12,
        "warnings": [w_item["code"] for w_item in report["warnings"]],
        "self_test": "3/3",
    }
    _common.append_ledger(ws_root, ledger_entry, explicit=True, max_records=500)
    return {"profile_path": _rel_posix(prof_path, ws_root), "self_test": self_test}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Automated pixel QA analyzer for rendered Live2D PNG frames."
    )
    parser.add_argument("--neutral", help="Path to neutral baseline PNG.")
    parser.add_argument("--left", help="Path to left-side pose PNG (requires --right).")
    parser.add_argument("--right", help="Path to right-side pose PNG (requires --left).")
    parser.add_argument("--frames", nargs="+", default=[], help="Sequential frame PNG paths.")
    parser.add_argument("--psd", help="Optional character PSD for anatomical eye/mouth/jaw ROI & IOD bounds.")
    parser.add_argument("--profile", help="Optional qa_profile.json path.")
    parser.add_argument("--no-profile", action="store_true", help="Bypass auto-loaded or specified qa_profile.json.")
    parser.add_argument(
        "--record-feedback",
        choices=("true_defect", "false_positive", "false_pass"),
        help="Record QA outcome to .rig-atelier/qa_ledger.jsonl and calibrate qa_profile.json.",
    )
    parser.add_argument("--pose-id", help="Pose identifier for --record-feedback.")
    parser.add_argument("--pose-json", help="JSON pose map (or path) to pin on false_pass feedback.")
    parser.add_argument(
        "--asymmetric-box",
        action="append",
        default=[],
        help="Outer asymmetric region x0,y0,x1,y1 to mask from outer L/R symmetry (repeatable).",
    )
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
        prof_for_analyze = (
            None
            if (args.record_feedback and args.profile and not os.path.lexists(args.profile))
            else args.profile
        )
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
            profile=prof_for_analyze,
            no_profile=args.no_profile,
            psd=args.psd,
        )
        ref_raw = args.neutral if args.neutral is not None else args.frames[0]
        ref_path = Path(ref_raw)
        if args.record_feedback:
            fb = _record_feedback_and_save_profile(
                verdict=args.record_feedback,
                pose_id=args.pose_id or "",
                pose_json_raw=args.pose_json,
                asymmetric_boxes_raw=args.asymmetric_box,
                profile_arg=args.profile,
                psd_arg=args.psd,
                ref_path=ref_path,
                report=report,
            )
            report["feedback"] = fb
        else:
            ws_root = ref_path.resolve().parent
            if (ws_root / ".rig-atelier").is_dir():
                _common.append_ledger(
                    ws_root,
                    {
                        "ts": round(time.time(), 3),
                        "tool": "visual_diff",
                        "ref": _rel_posix(ref_path, ws_root),
                        "ref_sha12": hashlib.sha256(ref_path.read_bytes()).hexdigest()[:12],
                        "ok": report["ok"],
                        "warnings": [w_item["code"] for w_item in report["warnings"]],
                    },
                    explicit=False,
                    max_records=500,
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
            "craft_remediation": (
                "Supply >= 2 valid 8/16-bit PNGs with identical canvas dimensions and finite threshold flags.\n"
                "Use non-symlinked profile paths and ensure qa_profile.json passes the 3/3 synthetic defect self-test."
            ),
        }
        print(json.dumps(err_report, ensure_ascii=True, allow_nan=False, indent=2))
        return 2

    print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
    if args.strict and report["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

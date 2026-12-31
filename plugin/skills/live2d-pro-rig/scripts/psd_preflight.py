"""Pure-stdlib Live2D PSD binary preflight analyzer."""
from __future__ import annotations

import argparse
import json
import os
import re
import stat
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_CANVAS_DIM = 30000
MAX_PIXEL_BUDGET = 67_108_864
FORBIDDEN_NAME_CHARS = set('/\\:*?"<>|')
COLOR_MODES = {
    0: "Bitmap",
    1: "Grayscale",
    2: "Indexed",
    3: "RGB",
    4: "CMYK",
    7: "Multichannel",
    8: "Duotone",
    9: "Lab",
}

_SEP_PREFIX_RE = re.compile(r"^(L|R)([_\-. ].+)$")
_SEP_SUFFIX_RE = re.compile(r"^(.+[_\-. ])(L|R)$")
_SEP_INFIX_RE = re.compile(r"^(.+[_\-. ])(L|R)([_\-. ].+)$")
_SEP_WORD_RE = re.compile(r"(^|[_\-. ])(Left|Right|left|right|LEFT|RIGHT)(?=$|[_\-. ])")
_CAMEL_LR_RE = re.compile(r"(?<=[a-z0-9])(L|R)(?=$|[A-Z0-9_\-. ])")
_CAMEL_WORD_RE = re.compile(r"(?:^|(?<=[a-z0-9]))(Left|Right)(?=$|[A-Z0-9_\-. ])")
_ORPHAN_ROW_RE = re.compile(rb"(?<=\x00)[^\x00](?=\x00)")


class PreflightError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if is_junction is not None and is_junction():
        return True
    if os.name == "nt":
        try:
            st = os.lstat(path)
        except OSError:
            return False
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400):
            tag = getattr(st, "st_reparse_tag", 0)
            mount_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
            symlink_tag = getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C)
            if tag in (0, mount_tag, symlink_tag):
                return True
    return False


def _validate_input_path(path: Path) -> None:
    abs_path = Path(os.path.abspath(path))
    candidates = [abs_path, *abs_path.parents]
    if path != abs_path:
        candidates.append(path)
    for candidate in candidates:
        if sys.platform == "darwin" and str(candidate) in ("/var", "/tmp", "/etc"):
            continue
        if _is_link_or_junction(candidate):
            raise PreflightError("unsafe_path", f"Symlinks and NTFS junctions are not allowed: {candidate}")
    if not path.exists():
        raise PreflightError("file_not_found", f"Input PSD does not exist: {path}")
    if not path.is_file():
        raise PreflightError("not_regular_file", f"Input path is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise PreflightError(
            "file_too_large",
            f"PSD exceeds 512 MB cap ({size} > {MAX_FILE_BYTES} bytes).",
        )
    if size < 26:
        raise PreflightError("truncated_psd", "File is smaller than 26-byte PSD header.")


def _decode_pascal_name(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def _decode_packbits(payload: memoryview, width: int, height: int) -> bytes:
    header_bytes = height * 2
    if len(payload) < header_bytes:
        raise PreflightError("truncated_channel_data", "PackBits scanline byte-count table truncated.")
    row_counts = struct.unpack_from(f">{height}H", payload, 0)
    offset = header_bytes
    if offset + sum(row_counts) != len(payload):
        raise PreflightError("corrupt_channel_data", "PackBits scanline byte counts do not match payload length.")
    out = bytearray(width * height)
    out_pos = 0
    for row_len in row_counts:
        row_end = offset + row_len
        row_out = 0
        while offset < row_end:
            ctrl = payload[offset]
            offset += 1
            if ctrl == 128:
                continue
            if ctrl < 128:
                count = ctrl + 1
                if offset + count > row_end:
                    raise PreflightError("packbits_scanline_overrun", "PackBits literal run exceeds scanline data.")
                if row_out + count > width:
                    raise PreflightError("packbits_scanline_overrun", "PackBits literal run exceeds layer width.")
                out[out_pos + row_out : out_pos + row_out + count] = payload[offset : offset + count]
                offset += count
                row_out += count
            else:
                count = 257 - ctrl
                if offset >= row_end:
                    raise PreflightError("packbits_scanline_truncated", "PackBits repeat byte missing.")
                if row_out + count > width:
                    raise PreflightError("packbits_scanline_overrun", "PackBits repeat run exceeds layer width.")
                val = payload[offset]
                offset += 1
                out[out_pos + row_out : out_pos + row_out + count] = bytes([val]) * count
                row_out += count
        if row_out != width:
            raise PreflightError("packbits_scanline_underrun", "PackBits scanline decoded fewer pixels than width.")
        out_pos += width
    return bytes(out)


def _decode_zip(payload: memoryview, width: int, height: int, *, predicted: bool) -> bytes:
    expected = width * height
    decomp = zlib.decompressobj()
    try:
        raw = decomp.decompress(payload, expected)
    except zlib.error as exc:
        raise PreflightError("corrupt_zip_channel_data", f"ZIP channel decompression failed: {exc}") from exc
    if len(raw) != expected or decomp.unconsumed_tail or not decomp.eof or decomp.unused_data:
        raise PreflightError("corrupt_zip_channel_data", "ZIP channel stream length mismatch or trailing bytes.")
    if not predicted:
        return raw
    out = bytearray(raw)
    for y in range(height):
        start = y * width
        acc = 0
        for x in range(width):
            idx = start + x
            acc = (acc + out[idx]) & 0xFF
            out[idx] = acc
    return bytes(out)


def _decode_alpha_channel(ch_bytes: memoryview, width: int, height: int) -> bytes:
    if len(ch_bytes) < 2:
        raise PreflightError("invalid_channel_data", "Channel block missing 2-byte compression header.")
    comp = struct.unpack_from(">H", ch_bytes, 0)[0]
    payload = ch_bytes[2:]
    expected = width * height
    if comp == 0:
        if len(payload) != expected:
            raise PreflightError("corrupt_channel_data", "Raw channel length does not match layer dimensions.")
        return bytes(payload)
    if comp == 1:
        return _decode_packbits(payload, width, height)
    if comp == 2:
        return _decode_zip(payload, width, height, predicted=False)
    if comp == 3:
        return _decode_zip(payload, width, height, predicted=True)
    raise PreflightError("unsupported_channel_compression", f"Unsupported PSD channel compression: {comp}")


def _symmetry_counterparts(name: str) -> list[str]:
    flip_lr = {"L": "R", "R": "L"}
    flip_word = {
        "Left": "Right",
        "Right": "Left",
        "left": "right",
        "right": "left",
        "LEFT": "RIGHT",
        "RIGHT": "LEFT",
    }
    candidates: list[str] = []
    m = _SEP_PREFIX_RE.match(name)
    if m:
        candidates.append(flip_lr[m.group(1)] + m.group(2))
    m = _SEP_SUFFIX_RE.match(name)
    if m:
        candidates.append(m.group(1) + flip_lr[m.group(2)])
    m = _SEP_INFIX_RE.match(name)
    if m:
        candidates.append(m.group(1) + flip_lr[m.group(2)] + m.group(3))
    if _SEP_WORD_RE.search(name):
        candidates.append(_SEP_WORD_RE.sub(lambda g: g.group(1) + flip_word[g.group(2)], name))
    if _CAMEL_LR_RE.search(name):
        candidates.append(_CAMEL_LR_RE.sub(lambda g: flip_lr[g.group(1)], name))
    if _CAMEL_WORD_RE.search(name):
        candidates.append(_CAMEL_WORD_RE.sub(lambda g: flip_word[g.group(1)], name))
    return [c for c in dict.fromkeys(candidates) if c != name]


def _analyze_alpha_pixels(
    alpha: bytes,
    width: int,
    height: int,
    fringe_alpha_max: int,
) -> tuple[bool, int, int]:
    if alpha.count(0) == len(alpha):
        return True, 0, 0
    rows = [alpha[y * width : (y + 1) * width] for y in range(height)]
    orphan_count = 0
    fringe_count = 0
    fringe_re = (
        re.compile(b"[" + b"".join(re.escape(bytes([c])) for c in range(1, fringe_alpha_max + 1)) + b"]")
        if fringe_alpha_max >= 1
        else None
    )

    for y, row in enumerate(rows):
        if row.count(0) == width:
            continue
        above = rows[y - 1] if y > 0 else None
        below = rows[y + 1] if y + 1 < height else None

        padded = b"\x00" + row + b"\x00"
        for m in _ORPHAN_ROW_RE.finditer(padded):
            x = m.start() - 1
            x0 = max(0, x - 1)
            x1 = min(width, x + 2)
            if (above is None or all(b == 0 for b in above[x0:x1])) and (
                below is None or all(b == 0 for b in below[x0:x1])
            ):
                orphan_count += 1

        if fringe_re is not None:
            for m in fringe_re.finditer(row):
                x = m.start()
                x0 = max(0, x - 1)
                x1 = min(width, x + 2)
                has_core = (
                    (x > 0 and row[x - 1] >= 200)
                    or (x + 1 < width and row[x + 1] >= 200)
                    or (above is not None and any(b >= 200 for b in above[x0:x1]))
                    or (below is not None and any(b >= 200 for b in below[x0:x1]))
                )
                if not has_core:
                    fringe_count += 1

    return False, orphan_count, fringe_count


def _parse_psd_bytes(
    data: memoryview,
    *,
    fringe_alpha_max: int,
) -> tuple[int, int, int, int, int, list[dict[str, Any]]]:
    if len(data) < 26:
        raise PreflightError("truncated_psd", "File is smaller than 26-byte PSD header.")
    if bytes(data[0:4]) != b"8BPS":
        raise PreflightError("invalid_psd_signature", "Missing 8BPS file header signature.")
    version, _, channels, height, width, depth, color_mode = struct.unpack_from(">H6sHIIHH", data, 4)
    if version == 2:
        raise PreflightError("unsupported_psb_version", "PSB (version 2) is not supported; export standard 8-bit RGB PSD.")
    if version != 1:
        raise PreflightError("unsupported_psd_version", f"Unsupported PSD version: {version}")
    if not (1 <= channels <= 56):
        raise PreflightError("invalid_channel_count", f"Invalid PSD channel count: {channels}")
    if not (1 <= width <= MAX_CANVAS_DIM) or not (1 <= height <= MAX_CANVAS_DIM):
        raise PreflightError(
            "invalid_canvas_dimensions",
            f"Canvas dimensions {width}x{height} out of 1..{MAX_CANVAS_DIM} range.",
        )
    if width * height > MAX_PIXEL_BUDGET:
        raise PreflightError(
            "canvas_pixel_budget_exceeded",
            f"Canvas pixel count {width * height} exceeds {MAX_PIXEL_BUDGET} limit.",
        )
    if depth != 8:
        raise PreflightError("unsupported_bit_depth", f"Unsupported bit depth {depth}; Live2D requires 8-bit PSD.")
    if color_mode != 3:
        mode_name = COLOR_MODES.get(color_mode, str(color_mode))
        raise PreflightError(
            "unsupported_color_mode",
            f"Unsupported color mode {mode_name} ({color_mode}); Live2D requires RGB (3).",
        )

    pos = 26
    total_len = len(data)
    if pos + 4 > total_len:
        raise PreflightError("truncated_psd", "Truncated Color Mode Data section.")
    color_mode_len = struct.unpack_from(">I", data, pos)[0]
    pos += 4
    if pos + color_mode_len > total_len:
        raise PreflightError("truncated_psd", "Color Mode Data exceeds file size.")
    pos += color_mode_len

    if pos + 4 > total_len:
        raise PreflightError("truncated_psd", "Truncated Image Resources section.")
    resources_len = struct.unpack_from(">I", data, pos)[0]
    pos += 4
    if pos + resources_len > total_len:
        raise PreflightError("truncated_psd", "Image Resources exceed file size.")
    pos += resources_len

    if pos + 4 > total_len:
        raise PreflightError("truncated_psd", "Truncated Layer and Mask Information header.")
    layer_mask_info_len = struct.unpack_from(">I", data, pos)[0]
    pos += 4
    if layer_mask_info_len == 0:
        raise PreflightError("no_layers", "PSD contains 0 layers (layer_mask_info_len == 0).")
    if pos + layer_mask_info_len > total_len:
        raise PreflightError("truncated_psd", "Layer and Mask Information exceeds file size.")
    layer_mask_end = pos + layer_mask_info_len

    if pos + 4 > layer_mask_end:
        raise PreflightError("truncated_psd", "Truncated Layer Info length field.")
    layer_info_len = struct.unpack_from(">I", data, pos)[0]
    pos += 4
    if layer_info_len == 0:
        raise PreflightError("no_layers", "PSD contains 0 layers (layer_info_len == 0).")
    if pos + layer_info_len > layer_mask_end:
        raise PreflightError("truncated_psd", "Layer Info exceeds Layer and Mask Information section.")
    layer_info_end = pos + layer_info_len

    if pos + 2 > layer_info_end:
        raise PreflightError("truncated_psd", "Truncated layer count.")
    raw_layer_count = struct.unpack_from(">h", data, pos)[0]
    pos += 2
    layer_count = abs(raw_layer_count)
    if layer_count == 0:
        raise PreflightError("no_layers", "PSD contains 0 layers.")

    records: list[dict[str, Any]] = []
    for idx in range(layer_count):
        if pos + 18 > layer_info_end:
            raise PreflightError("truncated_psd", f"Truncated layer record header at index {idx}.")
        top, left, bottom, right, num_channels = struct.unpack_from(">iiiiH", data, pos)
        pos += 18
        if pos + num_channels * 6 > layer_info_end:
            raise PreflightError("truncated_psd", f"Truncated channel descriptors at layer {idx}.")
        ch_specs: list[tuple[int, int]] = []
        for _ in range(num_channels):
            ch_id, ch_len = struct.unpack_from(">hI", data, pos)
            pos += 6
            ch_specs.append((ch_id, ch_len))

        if pos + 16 > layer_info_end:
            raise PreflightError("truncated_psd", f"Truncated layer attributes at layer {idx}.")
        blend_sig = bytes(data[pos : pos + 4])
        if blend_sig != b"8BIM":
            raise PreflightError("invalid_layer_record", f"Invalid blend signature at layer {idx}.")
        opacity, clipping, flags, _ = struct.unpack_from(">BBBB", data, pos + 8)
        extra_len = struct.unpack_from(">I", data, pos + 12)[0]
        pos += 16
        if pos + extra_len > layer_info_end:
            raise PreflightError("truncated_psd", f"Layer extra data exceeds Layer Info at layer {idx}.")
        extra_end = pos + extra_len

        if pos + 4 > extra_end:
            raise PreflightError("corrupt_layer_extra_data", f"Missing mask length at layer {idx}.")
        mask_len = struct.unpack_from(">I", data, pos)[0]
        pos += 4
        if pos + mask_len > extra_end:
            raise PreflightError("corrupt_layer_extra_data", f"Mask data exceeds extra_end at layer {idx}.")
        pos += mask_len

        if pos + 4 > extra_end:
            raise PreflightError("corrupt_layer_extra_data", f"Missing blending ranges length at layer {idx}.")
        ranges_len = struct.unpack_from(">I", data, pos)[0]
        pos += 4
        if pos + ranges_len > extra_end:
            raise PreflightError("corrupt_layer_extra_data", f"Blending ranges exceed extra_end at layer {idx}.")
        pos += ranges_len

        if pos + 1 > extra_end:
            raise PreflightError("corrupt_layer_extra_data", f"Missing Pascal layer name at layer {idx}.")
        pascal_len = data[pos]
        padded_pascal_len = (1 + pascal_len + 3) & ~3
        if pos + padded_pascal_len > extra_end:
            raise PreflightError("corrupt_layer_extra_data", f"Pascal layer name exceeds extra_end at layer {idx}.")
        layer_name = _decode_pascal_name(bytes(data[pos + 1 : pos + 1 + pascal_len]))
        pos += padded_pascal_len

        divider_type: int | None = None
        while pos < extra_end:
            if extra_end - pos < 4 and all(b == 0 for b in data[pos:extra_end]):
                pos = extra_end
                break
            if pos + 12 > extra_end:
                raise PreflightError("truncated_tagged_block", f"Truncated tagged block header at layer {idx}.")
            sig = bytes(data[pos : pos + 4])
            if sig not in (b"8BIM", b"8B64"):
                raise PreflightError("invalid_tagged_block", f"Invalid tagged block signature at layer {idx}.")
            key = bytes(data[pos + 4 : pos + 8])
            blk_len = struct.unpack_from(">I", data, pos + 8)[0]
            blk_start = pos + 12
            if blk_start + blk_len > extra_end:
                raise PreflightError("truncated_tagged_block", f"Tagged block {key!r} exceeds extra_end at layer {idx}.")

            if key == b"luni":
                if blk_len < 4:
                    raise PreflightError("corrupt_tagged_block", f"Truncated luni block at layer {idx}.")
                u_count = struct.unpack_from(">I", data, blk_start)[0]
                if 4 + u_count * 2 > blk_len:
                    raise PreflightError("corrupt_tagged_block", f"luni string length exceeds block at layer {idx}.")
                raw_u16 = bytes(data[blk_start + 4 : blk_start + 4 + u_count * 2])
                layer_name = raw_u16.decode("utf-16-be", errors="replace").rstrip("\x00")
            elif key in (b"lsct", b"lsdk"):
                if blk_len < 4:
                    raise PreflightError("corrupt_tagged_block", f"Truncated {key!r} block at layer {idx}.")
                div_val = struct.unpack_from(">I", data, blk_start)[0]
                if div_val in (1, 2, 3):
                    divider_type = div_val

            pos2 = blk_start + ((blk_len + 1) & ~1)
            pos4 = blk_start + ((blk_len + 3) & ~3)
            if pos2 != pos4 and pos2 < extra_end and bytes(data[pos2 : pos2 + 4]) in (b"8BIM", b"8B64"):
                pos = pos2
            elif pos4 <= extra_end and (pos4 == extra_end or bytes(data[pos4 : pos4 + 4]) in (b"8BIM", b"8B64")):
                pos = pos4
            elif pos2 <= extra_end:
                pos = pos2
            else:
                raise PreflightError("truncated_tagged_block", f"Tagged block padding exceeds extra_end at layer {idx}.")

        records.append(
            {
                "index": idx,
                "name": layer_name,
                "top": top,
                "left": left,
                "bottom": bottom,
                "right": right,
                "width": right - left,
                "height": bottom - top,
                "opacity": opacity,
                "clipping": 1 if clipping else 0,
                "visible": not bool(flags & 0x02),
                "divider_type": divider_type,
                "is_divider": divider_type in (1, 2, 3),
                "ch_specs": ch_specs,
                "has_alpha": False,
                "is_empty": (right - left) <= 0 or (bottom - top) <= 0,
                "is_zero_alpha": False,
                "orphan_pixels": 0,
                "fringe_pixels": 0,
            }
        )

    for rec in records:
        lw = rec["width"]
        lh = rec["height"]
        for ch_id, ch_len in rec["ch_specs"]:
            if ch_len < 2:
                raise PreflightError("invalid_channel_data", f"Channel {ch_id} block smaller than 2 bytes.")
            if pos + ch_len > layer_info_end:
                raise PreflightError("truncated_channel_data", f"Channel {ch_id} data exceeds Layer Info.")
            ch_view = data[pos : pos + ch_len]
            pos += ch_len
            if not rec["is_divider"] and ch_id == -1 and lw > 0 and lh > 0:
                if lw > MAX_CANVAS_DIM or lh > MAX_CANVAS_DIM or lw * lh > MAX_PIXEL_BUDGET:
                    raise PreflightError(
                        "layer_pixel_budget_exceeded",
                        f"Layer '{rec['name']}' bounds {lw}x{lh} exceed pixel safety budget.",
                    )
                alpha = _decode_alpha_channel(ch_view, lw, lh)
                is_zero_alpha, orphan_count, fringe_count = _analyze_alpha_pixels(
                    alpha,
                    lw,
                    lh,
                    fringe_alpha_max,
                )
                rec["has_alpha"] = True
                rec["is_zero_alpha"] = is_zero_alpha
                rec["orphan_pixels"] = orphan_count
                rec["fringe_pixels"] = fringe_count

    return width, height, depth, color_mode, layer_count, records


def analyze_psd(
    path: Path,
    *,
    strict: bool = False,
    fringe_alpha_max: int = 16,
    min_orphan_pixels: int = 4,
    min_fringe_pixels: int = 16,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "file": str(path),
        "ok": False,
        "canvas": [0, 0],
        "depth": 0,
        "color_mode": 0,
        "layer_count": 0,
        "drawable_layers": 0,
        "groups": 0,
        "errors": [],
        "warnings": [],
        "layers": [],
    }

    if not (0 <= fringe_alpha_max < 200):
        report["errors"].append({"code": "invalid_argument", "message": "--fringe-alpha-max must be in 0..199."})
        return report
    if min_orphan_pixels < 1 or min_fringe_pixels < 1:
        report["errors"].append(
            {"code": "invalid_argument", "message": "--min-orphan-pixels and --min-fringe-pixels must be >= 1."}
        )
        return report

    try:
        _validate_input_path(path)
        raw = path.read_bytes()
        width, height, depth, color_mode, layer_count, records = _parse_psd_bytes(
            memoryview(raw),
            fringe_alpha_max=fringe_alpha_max,
        )
    except PreflightError as exc:
        report["errors"].append({"code": exc.code, "message": exc.message})
        return report
    except OSError as exc:
        report["errors"].append({"code": "io_error", "message": f"Failed to read PSD: {exc}"})
        return report

    report["canvas"] = [width, height]
    report["depth"] = depth
    report["color_mode"] = color_mode
    report["layer_count"] = layer_count
    report["drawable_layers"] = sum(1 for r in records if not r["is_divider"])
    report["groups"] = sum(1 for r in records if r["divider_type"] in (1, 2))

    warnings: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    drawable_names: set[str] = set()
    folder_names: set[str] = set()

    for rec in records:
        lw = rec["width"]
        lh = rec["height"]
        is_empty = rec["is_empty"]
        is_zero_alpha = rec["is_zero_alpha"]
        orphan_count = rec["orphan_pixels"]
        fringe_count = rec["fringe_pixels"]
        has_alpha = rec["has_alpha"]

        if rec["is_divider"]:
            kind = {1: "group_open", 2: "group_closed", 3: "group_end"}[rec["divider_type"]]
            if rec["divider_type"] in (1, 2) and rec["name"]:
                folder_names.add(rec["name"])
        else:
            kind = "layer"
            name = rec["name"]
            if name.strip() == "":
                warnings.append(
                    {
                        "code": "empty_layer_name",
                        "layer": name,
                        "index": rec["index"],
                        "message": f"Layer at index {rec['index']} has an empty name.",
                    }
                )
            else:
                drawable_names.add(name)
                if (
                    name != name.strip()
                    or any(ord(c) < 32 or ord(c) == 127 for c in name)
                    or any(c in FORBIDDEN_NAME_CHARS for c in name)
                ):
                    warnings.append(
                        {
                            "code": "invalid_layer_name",
                            "layer": name,
                            "index": rec["index"],
                            "message": f"Layer '{name}' contains leading/trailing whitespace or forbidden characters.",
                        }
                    )
                if name in seen_names:
                    warnings.append(
                        {
                            "code": "duplicate_layer_name",
                            "layer": name,
                            "index": rec["index"],
                            "message": f"Duplicate drawable layer name '{name}'.",
                        }
                    )
                seen_names.add(name)

            if is_empty:
                warnings.append(
                    {
                        "code": "empty_layer",
                        "layer": name,
                        "index": rec["index"],
                        "message": f"Layer '{name}' has empty bounds ({lw}x{lh}).",
                    }
                )
            elif is_zero_alpha:
                warnings.append(
                    {
                        "code": "zero_alpha_layer",
                        "layer": name,
                        "index": rec["index"],
                        "message": f"Layer '{name}' has non-empty bounds ({lw}x{lh}) with all-zero alpha.",
                    }
                )

            if rec["left"] < 0 or rec["top"] < 0 or rec["right"] > width or rec["bottom"] > height:
                warnings.append(
                    {
                        "code": "out_of_canvas",
                        "layer": name,
                        "index": rec["index"],
                        "bounds": [rec["left"], rec["top"], rec["right"], rec["bottom"]],
                        "message": f"Layer '{name}' bounds extend outside {width}x{height} canvas.",
                    }
                )

            if orphan_count >= min_orphan_pixels:
                warnings.append(
                    {
                        "code": "orphan_pixels",
                        "layer": name,
                        "index": rec["index"],
                        "count": orphan_count,
                        "message": f"Layer '{name}' has {orphan_count} isolated orphan pixels.",
                    }
                )

            if fringe_count >= min_fringe_pixels:
                warnings.append(
                    {
                        "code": "alpha_fringe",
                        "layer": name,
                        "index": rec["index"],
                        "count": fringe_count,
                        "message": f"Layer '{name}' has {fringe_count} detached low-alpha fringe pixels.",
                    }
                )

        report["layers"].append(
            {
                "index": rec["index"],
                "name": rec["name"],
                "kind": kind,
                "bounds": [rec["left"], rec["top"], rec["right"], rec["bottom"]],
                "size": [lw, lh],
                "visible": rec["visible"],
                "opacity": rec["opacity"],
                "clipping": rec["clipping"],
                "has_alpha": has_alpha,
                "orphan_pixels": orphan_count,
                "fringe_pixels": fringe_count,
            }
        )

    for idx, rec in enumerate(records):
        if rec["is_divider"] or rec["clipping"] != 1:
            continue
        base_idx = idx - 1
        while base_idx >= 0 and records[base_idx]["clipping"] == 1:
            base_idx -= 1
        if base_idx < 0:
            warnings.append(
                {
                    "code": "orphan_clipping",
                    "layer": rec["name"],
                    "index": idx,
                    "message": f"Clipped layer '{rec['name']}' is at the bottom of the layer stack without a base layer.",
                }
            )
        else:
            base = records[base_idx]
            if base["is_divider"] or base["is_empty"] or base["is_zero_alpha"]:
                warnings.append(
                    {
                        "code": "orphan_clipping",
                        "layer": rec["name"],
                        "index": idx,
                        "base_layer": base["name"],
                        "message": f"Clipped layer '{rec['name']}' has an invalid clipping base '{base['name']}'.",
                    }
                )

    for rec in records:
        if rec["divider_type"] == 3 or not rec["name"]:
            continue
        name = rec["name"]
        counterparts = _symmetry_counterparts(name)
        if not counterparts:
            continue
        pool = folder_names if rec["divider_type"] in (1, 2) else drawable_names
        if not any(c in pool for c in counterparts):
            warnings.append(
                {
                    "code": "unmatched_symmetry_pair",
                    "layer": name,
                    "index": rec["index"],
                    "expected": counterparts,
                    "message": f"Symmetry layer '{name}' is missing counterpart ({', '.join(counterparts)}).",
                }
            )

    report["warnings"] = warnings
    report["ok"] = (len(report["errors"]) == 0) and (not strict or len(warnings) == 0)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Analyze an 8-bit RGB PSD for Live2D rigging preflight diagnostics."
    )
    parser.add_argument("input", type=Path, help="Path to input .psd file")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when warnings are present")
    parser.add_argument("--fringe-alpha-max", type=int, default=16, help="Max alpha value treated as fringe (default: 16)")
    parser.add_argument("--min-orphan-pixels", type=int, default=4, help="Minimum orphan specks to warn (default: 4)")
    parser.add_argument("--min-fringe-pixels", type=int, default=16, help="Minimum detached fringe pixels to warn (default: 16)")
    args = parser.parse_args(argv)

    result = analyze_psd(
        args.input,
        strict=args.strict,
        fringe_alpha_max=args.fringe_alpha_max,
        min_orphan_pixels=args.min_orphan_pixels,
        min_fringe_pixels=args.min_fringe_pixels,
    )
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
    if result["errors"]:
        return 2
    if args.strict and result["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Synthetic binary fixture tests for psd_preflight.py."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
import zlib
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugin" / "skills" / "live2d-pro-rig" / "scripts" / "psd_preflight.py"

spec = importlib.util.spec_from_file_location("psd_preflight", SCRIPT)
psd_preflight = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(psd_preflight)


def _packbits_encode_row(row: bytes, *, inject_noop: bool = False) -> bytes:
    """Encode a scanline with PackBits, optionally inserting 0x80 no-op bytes."""
    out = bytearray()
    i = 0
    n = len(row)
    while i < n:
        if inject_noop and i == 0:
            out.append(0x80)
        run_end = i + 1
        while run_end < n and run_end - i < 128 and row[run_end] == row[i]:
            run_end += 1
        if run_end - i >= 3:
            count = run_end - i
            out.append(257 - count)
            out.append(row[i])
            i = run_end
        else:
            lit_start = i
            i += 1
            while i < n and i - lit_start < 128:
                if i + 2 < n and row[i] == row[i + 1] == row[i + 2]:
                    break
                i += 1
            lit_len = i - lit_start
            out.append(lit_len - 1)
            out.extend(row[lit_start:i])
    return bytes(out)


def _encode_channel(pixels: bytes, width: int, height: int, compression: int, *, inject_noop: bool = False) -> bytes:
    buf = bytearray(struct.pack(">H", compression))
    if compression == 0:
        buf.extend(pixels)
    elif compression == 1:
        rows = [_packbits_encode_row(pixels[y * width : (y + 1) * width], inject_noop=inject_noop) for y in range(height)]
        for r in rows:
            buf.extend(struct.pack(">H", len(r)))
        for r in rows:
            buf.extend(r)
    elif compression == 2:
        buf.extend(zlib.compress(pixels))
    elif compression == 3:
        pred = bytearray(len(pixels))
        for y in range(height):
            start = y * width
            prev = 0
            for x in range(width):
                val = pixels[start + x]
                pred[start + x] = (val - prev) & 0xFF
                prev = val
        buf.extend(zlib.compress(bytes(pred)))
    else:
        raise ValueError(f"Unsupported test compression: {compression}")
    return bytes(buf)


def build_psd(
    width: int = 32,
    height: int = 32,
    *,
    version: int = 1,
    channels: int = 4,
    depth: int = 8,
    color_mode: int = 3,
    layers: list[dict] | None = None,
    layer_mask_info_zero: bool = False,
    layer_info_zero: bool = False,
    negative_layer_count: bool = False,
) -> bytes:
    out = bytearray()
    out.extend(b"8BPS")
    out.extend(struct.pack(">H6sHIIHH", version, b"\x00" * 6, channels, height, width, depth, color_mode))
    out.extend(struct.pack(">I", 0))
    out.extend(struct.pack(">I", 0))

    if layer_mask_info_zero:
        out.extend(struct.pack(">I", 0))
        return bytes(out)

    if layer_info_zero:
        out.extend(struct.pack(">I", 4))
        out.extend(struct.pack(">I", 0))
        return bytes(out)

    layers = layers or []
    layer_info = bytearray()
    signed_count = -len(layers) if negative_layer_count else len(layers)
    layer_info.extend(struct.pack(">h", signed_count))

    channel_blobs: list[bytes] = []
    for layer in layers:
        top = layer.get("top", 0)
        left = layer.get("left", 0)
        bottom = layer.get("bottom", 0)
        right = layer.get("right", 0)
        lw = max(0, right - left)
        lh = max(0, bottom - top)
        comp = layer.get("compression", 0)
        inject_noop = layer.get("inject_noop", False)
        alpha = layer.get("alpha")
        include_alpha = layer.get("include_alpha", True)

        per_layer_channels: list[tuple[int, bytes]] = []
        if include_alpha:
            if alpha is None:
                alpha_bytes = bytes([255] * (lw * lh))
            else:
                alpha_bytes = alpha
            per_layer_channels.append(
                (-1, _encode_channel(alpha_bytes, lw, lh, comp, inject_noop=inject_noop))
            )
        rgb = layer.get("rgb")
        for ch_id in (0, 1, 2):
            ch_pixels = rgb[ch_id] if rgb is not None else bytes([128] * (lw * lh))
            per_layer_channels.append(
                (ch_id, _encode_channel(ch_pixels, lw, lh, comp, inject_noop=inject_noop))
            )
        if layer.get("rgb_first"):
            per_layer_channels = per_layer_channels[1:] + per_layer_channels[:1]

        layer_info.extend(struct.pack(">iiiiH", top, left, bottom, right, len(per_layer_channels)))
        for ch_id, blob in per_layer_channels:
            layer_info.extend(struct.pack(">hI", ch_id, len(blob)))
            channel_blobs.append(blob)

        opacity = layer.get("opacity", 255)
        clipping = layer.get("clipping", 0)
        flags = layer.get("flags", 0)
        layer_info.extend(b"8BIMnorm")
        layer_info.extend(struct.pack(">BBBB", opacity, clipping, flags, 0))

        extra = bytearray()
        extra.extend(struct.pack(">I", 0))
        extra.extend(struct.pack(">I", 0))

        pascal = layer.get("pascal_name", layer.get("name", "Layer")).encode("latin-1", errors="replace")[:255]
        extra.append(len(pascal))
        extra.extend(pascal)
        while len(extra) % 4 != 0:
            extra.append(0)

        if "luni" in layer:
            u16 = layer["luni"].encode("utf-16-be")
            u_count = len(u16) // 2
            blk_data = struct.pack(">I", u_count) + u16
            sig = layer.get("tagged_sig", b"8BIM")
            extra.extend(sig + b"luni" + struct.pack(">I", len(blk_data)) + blk_data)
            align = layer.get("tagged_align", 4)
            while len(blk_data) % align != 0:
                extra.append(0)
                blk_data += b"\x00"

        if "divider" in layer:
            div_key = layer.get("divider_key", b"lsct")
            blk_data = struct.pack(">I", layer["divider"])
            sig = layer.get("tagged_sig", b"8BIM")
            extra.extend(sig + div_key + struct.pack(">I", len(blk_data)) + blk_data)
            align = layer.get("tagged_align", 2)
            while len(blk_data) % align != 0:
                extra.append(0)
                blk_data += b"\x00"

        layer_info.extend(struct.pack(">I", len(extra)))
        layer_info.extend(extra)

    for blob in channel_blobs:
        layer_info.extend(blob)

    if len(layer_info) % 2 != 0:
        layer_info.append(0)

    out.extend(struct.pack(">I", len(layer_info) + 4))
    out.extend(struct.pack(">I", len(layer_info)))
    out.extend(layer_info)
    return bytes(out)


def _solid_alpha(w: int, h: int, val: int = 255) -> bytes:
    return bytes([val] * (w * h))


_MOD_TMP: tempfile.TemporaryDirectory | None = None
_MOD_DIR: Path | None = None


def setUpModule() -> None:
    global _MOD_TMP, _MOD_DIR
    _MOD_TMP = tempfile.TemporaryDirectory()
    _MOD_DIR = Path(_MOD_TMP.name)


def tearDownModule() -> None:
    global _MOD_TMP, _MOD_DIR
    if _MOD_TMP is not None:
        _MOD_TMP.cleanup()
    _MOD_TMP = _MOD_DIR = None


class PsdPreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / self._testMethodName
        self.dir.mkdir(parents=True, exist_ok=True)

    def _write_psd(self, name: str, data: bytes) -> Path:
        p = self.dir / name
        p.write_bytes(data)
        return p

    def test_clean_psd_all_compressions_luni_and_dividers(self) -> None:
        aa_alpha = bytearray(8 * 8)
        for y in range(2, 6):
            for x in range(2, 6):
                aa_alpha[y * 8 + x] = 255
        for y in range(1, 7):
            for x in range(1, 7):
                if aa_alpha[y * 8 + x] == 0:
                    aa_alpha[y * 8 + x] = 10

        layers = [
            {"name": "</Layer group>", "divider": 3, "divider_key": b"lsct"},
            {"name": "Base_0", "top": 0, "left": 0, "bottom": 8, "right": 8, "compression": 0, "alpha": bytes(aa_alpha)},
            {"name": "Eye_L", "top": 2, "left": 2, "bottom": 10, "right": 10, "compression": 1, "inject_noop": True, "alpha": _solid_alpha(8, 8)},
            {"name": "Eye_R", "top": 2, "left": 16, "bottom": 10, "right": 24, "compression": 2, "alpha": _solid_alpha(8, 8)},
            {"name": "ClippedHighlight", "top": 2, "left": 2, "bottom": 10, "right": 10, "clipping": 1, "compression": 3, "alpha": _solid_alpha(8, 8)},
            {"pascal_name": "???", "luni": "앞머리_L\x00", "tagged_sig": b"8B64", "tagged_align": 2, "top": 0, "left": 0, "bottom": 8, "right": 8, "compression": 1, "alpha": _solid_alpha(8, 8)},
            {"pascal_name": "???", "luni": "앞머리_R", "tagged_align": 4, "top": 0, "left": 8, "bottom": 8, "right": 16, "compression": 3, "alpha": _solid_alpha(8, 8)},
            {"name": "GroupOpen", "divider": 1, "divider_key": b"lsdk"},
        ]
        psd = self._write_psd("clean.psd", build_psd(32, 32, layers=layers, negative_layer_count=True))
        res = psd_preflight.analyze_psd(psd)
        self.assertTrue(res["ok"])
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        self.assertEqual(res["canvas"], [32, 32])
        self.assertEqual(res["layer_count"], 8)
        self.assertEqual(res["drawable_layers"], 6)
        self.assertEqual(res["groups"], 1)
        self.assertIn("앞머리_L", [l["name"] for l in res["layers"]])

    def test_no_false_positives_on_non_symmetry_words_or_opaque_no_alpha(self) -> None:
        layers = [
            {"name": "Copyright", "top": 0, "left": 0, "bottom": 4, "right": 4, "include_alpha": False},
            {"name": "Bright", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "All", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "Hair", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "RGB_Overlay", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "AA_Smooth", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "Brow.L", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "Brow.R", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "LeftHand", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "RightHand", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "</Layer group>", "divider": 3},
        ]
        psd = self._write_psd("nofp.psd", build_psd(16, 16, layers=layers))
        res = psd_preflight.analyze_psd(psd)
        self.assertEqual(res["warnings"], [])
        self.assertTrue(res["ok"])

    def test_all_warning_types_and_strict_mode(self) -> None:
        orphan_alpha = bytearray(16 * 16)
        for x in (1, 4, 7, 10):
            orphan_alpha[1 * 16 + x] = 200

        fringe_alpha = bytearray(16 * 16)
        for y in (1, 3, 5, 7):
            for x in (1, 4, 7, 10):
                fringe_alpha[y * 16 + x] = 8

        layers = [
            {"name": "BottomClipped", "top": 0, "left": 0, "bottom": 4, "right": 4, "clipping": 1},
            {"name": "</Layer group>", "divider": 3},
            {"name": "ClipOverDivider", "top": 0, "left": 0, "bottom": 4, "right": 4, "clipping": 1},
            {"name": " ", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "Bad/Name ", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "Dup", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "Dup", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "EmptyBounds", "top": 0, "left": 0, "bottom": 0, "right": 0},
            {"name": "ClipOverEmpty", "top": 0, "left": 0, "bottom": 4, "right": 4, "clipping": 1},
            {"name": "ZeroAlpha", "top": 0, "left": 0, "bottom": 4, "right": 4, "alpha": bytes(16)},
            {"name": "ClipOverZero", "top": 0, "left": 0, "bottom": 4, "right": 4, "clipping": 1},
            {"name": "OutOfBounds", "top": -2, "left": 0, "bottom": 4, "right": 4},
            {"name": "Eye_L", "top": 0, "left": 0, "bottom": 4, "right": 4},
            {"name": "OrphanSpecks", "top": 0, "left": 0, "bottom": 16, "right": 16, "alpha": bytes(orphan_alpha)},
            {"name": "FringeHalo", "top": 0, "left": 0, "bottom": 16, "right": 16, "alpha": bytes(fringe_alpha)},
        ]
        psd = self._write_psd("warnings.psd", build_psd(16, 16, layers=layers))
        res = psd_preflight.analyze_psd(psd)
        codes = {w["code"] for w in res["warnings"]}
        expected = {
            "empty_layer_name",
            "invalid_layer_name",
            "duplicate_layer_name",
            "empty_layer",
            "zero_alpha_layer",
            "out_of_canvas",
            "orphan_clipping",
            "unmatched_symmetry_pair",
            "orphan_pixels",
            "alpha_fringe",
        }
        self.assertEqual(codes, expected)
        self.assertTrue(res["ok"])

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc_normal = psd_preflight.main([str(psd)])
        self.assertEqual(rc_normal, 0)

        buf_strict = io.StringIO()
        with redirect_stdout(buf_strict):
            rc_strict = psd_preflight.main([str(psd), "--strict"])
        self.assertEqual(rc_strict, 1)
        strict_json = json.loads(buf_strict.getvalue())
        self.assertFalse(strict_json["ok"])

    def test_error_conditions_and_exit_2_json(self) -> None:
        cases = [
            ("psb.psd", build_psd(version=2), "unsupported_psb_version"),
            ("16bit.psd", build_psd(depth=16), "unsupported_bit_depth"),
            ("cmyk.psd", build_psd(color_mode=4), "unsupported_color_mode"),
            ("zero_mask.psd", build_psd(layer_mask_info_zero=True), "no_layers"),
            ("zero_info.psd", build_psd(layer_info_zero=True), "no_layers"),
            ("truncated.psd", b"8BPS\x00\x01\x00\x00", "truncated_psd"),
            ("bad_magic.psd", b"NOPE" + b"\x00" * 30, "invalid_psd_signature"),
        ]
        for fname, content, expected_code in cases:
            with self.subTest(fname=fname):
                p = self._write_psd(fname, content)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = psd_preflight.main([str(p)])
                self.assertEqual(rc, 2)
                payload = json.loads(buf.getvalue())
                self.assertFalse(payload["ok"])
                self.assertEqual(payload["errors"][0]["code"], expected_code)

    def test_packbits_overrun_underrun_and_zip_bomb_rejected(self) -> None:
        overrun_payload = struct.pack(">H", 1) + struct.pack(">H", 2) + bytes([257 - 5, 255])
        with self.assertRaises(psd_preflight.PreflightError) as cm_over:
            psd_preflight._decode_alpha_channel(memoryview(overrun_payload), 4, 1)
        self.assertEqual(cm_over.exception.code, "packbits_scanline_overrun")

        underrun_payload = struct.pack(">H", 1) + struct.pack(">H", 2) + bytes([257 - 3, 255])
        with self.assertRaises(psd_preflight.PreflightError) as cm_under:
            psd_preflight._decode_alpha_channel(memoryview(underrun_payload), 4, 1)
        self.assertEqual(cm_under.exception.code, "packbits_scanline_underrun")

        zip_bomb = struct.pack(">H", 2) + zlib.compress(b"\xff" * 64)
        with self.assertRaises(psd_preflight.PreflightError) as cm_zip:
            psd_preflight._decode_alpha_channel(memoryview(zip_bomb), 4, 4)
        self.assertEqual(cm_zip.exception.code, "corrupt_zip_channel_data")

        good = build_psd(4, 4, layers=[{"name": "L", "top": 0, "left": 0, "bottom": 4, "right": 4, "compression": 1}])
        p = self._write_psd("bad_rle.psd", good[:-5])
        res = psd_preflight.analyze_psd(p)
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])

    def test_zlib_bomb_bounded_memory_exit_2(self) -> None:
        bomb_compressed = zlib.compress(b"\xff" * 1_000_000)
        bomb_channel = struct.pack(">H", 2) + bomb_compressed
        rgb_channel = _encode_channel(b"\x80" * 4, 2, 2, 0)

        out = bytearray()
        out.extend(b"8BPS")
        out.extend(struct.pack(">H6sHIIHH", 1, b"\x00" * 6, 4, 2, 2, 8, 3))
        out.extend(struct.pack(">II", 0, 0))

        layer_info = bytearray()
        layer_info.extend(struct.pack(">h", 1))
        layer_info.extend(struct.pack(">iiiiH", 0, 0, 2, 2, 4))
        layer_info.extend(struct.pack(">hI", -1, len(bomb_channel)))
        for ch_id in (0, 1, 2):
            layer_info.extend(struct.pack(">hI", ch_id, len(rgb_channel)))
        layer_info.extend(b"8BIMnorm")
        layer_info.extend(struct.pack(">BBBB", 255, 0, 0, 0))
        extra = struct.pack(">II", 0, 0) + b"\x04Bomb\x00\x00\x00"
        layer_info.extend(struct.pack(">I", len(extra)) + extra)
        layer_info.extend(bomb_channel)
        layer_info.extend(rgb_channel * 3)
        if len(layer_info) % 2 != 0:
            layer_info.append(0)
        out.extend(struct.pack(">II", len(layer_info) + 4, len(layer_info)) + layer_info)

        bomb_psd = self._write_psd("zip_bomb.psd", bytes(out))
        tracemalloc.start()
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = psd_preflight.main([str(bomb_psd)])
            _, peak_bytes = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        self.assertEqual(rc, 2)
        payload = json.loads(buf.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["errors"][0]["code"], "corrupt_zip_channel_data")
        self.assertLess(peak_bytes, 5 * 1024 * 1024)

    def test_workspace_junction_allowed_and_leaf_links_rejected(self) -> None:
        real_dir = self.dir / "real"
        sub_dir = real_dir / "sub"
        sub_dir.mkdir(parents=True)
        psd_bytes = build_psd(8, 8, layers=[{"name": "Base", "top": 0, "left": 0, "bottom": 8, "right": 8}])
        target_psd = real_dir / "model.psd"
        target_psd.write_bytes(psd_bytes)
        nested_psd = sub_dir / "nested.psd"
        nested_psd.write_bytes(psd_bytes)

        def _run(path: Path) -> tuple[int, dict]:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = psd_preflight.main([str(path)])
            return rc, json.loads(buf.getvalue())

        rc_dir, out_dir = _run(real_dir)
        self.assertEqual(rc_dir, 2)
        self.assertEqual(out_dir["errors"][0]["code"], "not_regular_file")

        if os.name == "nt":
            junction_dir = self.dir / "workspace_junc"
            proc = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junction_dir), str(real_dir)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.addCleanup(lambda: os.rmdir(junction_dir) if junction_dir.exists() else None)

            for candidate in (junction_dir / "model.psd", junction_dir / "sub" / "nested.psd"):
                rc_ok, out_ok = _run(candidate)
                self.assertEqual(rc_ok, 0, out_ok)
                self.assertTrue(out_ok["ok"])

            with patch.object(Path, "is_junction", None, create=True):
                rc_311_ok, out_311_ok = _run(junction_dir / "sub" / "nested.psd")
            self.assertEqual(rc_311_ok, 0)
            self.assertTrue(out_311_ok["ok"])

            rc_leaf_junc, out_leaf_junc = _run(junction_dir)
            self.assertEqual(rc_leaf_junc, 2)
            self.assertEqual(out_leaf_junc["errors"][0]["code"], "unsafe_path")

            with patch.object(Path, "is_junction", None, create=True):
                rc_311_leaf, out_311_leaf = _run(junction_dir)
            self.assertEqual(rc_311_leaf, 2)
            self.assertEqual(out_311_leaf["errors"][0]["code"], "unsafe_path")

        ws_sym = self.dir / "ws_sym"
        leaf_sym = self.dir / "sym.psd"
        broken_sym = self.dir / "broken.psd"
        dir_sym = self.dir / "dir_sym.psd"
        try:
            os.symlink(real_dir, ws_sym, target_is_directory=True)
            os.symlink(target_psd, leaf_sym)
            os.symlink(self.dir / "missing.psd", broken_sym)
            os.symlink(real_dir, dir_sym, target_is_directory=True)
        except OSError:
            sym_set = {str(target_psd), str(broken_sym), str(sub_dir)}
            orig_is_symlink = Path.is_symlink
            with patch.object(Path, "is_symlink", lambda p: str(p) in sym_set or orig_is_symlink(p)):
                rc_leaf_ok, out_leaf_ok = _run(target_psd)
                self.assertEqual(rc_leaf_ok, 0, out_leaf_ok)
                self.assertTrue(out_leaf_ok["ok"])
                for bad_sym in (broken_sym, sub_dir):
                    rc_bad, out_bad = _run(bad_sym)
                    self.assertEqual(rc_bad, 2)
                    self.assertEqual(out_bad["errors"][0]["code"], "unsafe_path")
        else:
            rc_ws_sym, out_ws_sym = _run(ws_sym / "sub" / "nested.psd")
            self.assertEqual(rc_ws_sym, 0)
            self.assertTrue(out_ws_sym["ok"])

            rc_leaf_ok, out_leaf_ok = _run(leaf_sym)
            self.assertEqual(rc_leaf_ok, 0)
            self.assertTrue(out_leaf_ok["ok"])

            for bad_sym in (broken_sym, dir_sym):
                rc_sym, out_sym = _run(bad_sym)
                self.assertEqual(rc_sym, 2)
                self.assertEqual(out_sym["errors"][0]["code"], "unsafe_path")

    def test_cli_subprocess_smoke(self) -> None:
        psd = self._write_psd(
            "cli.psd",
            build_psd(8, 8, layers=[{"name": "Face", "top": 0, "left": 0, "bottom": 8, "right": 8, "compression": 2}]),
        )
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), str(psd)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["canvas"], [8, 8])

    def test_rgb_matte_halo_and_numpy_stdlib_exact_parity(self) -> None:
        w, h = 16, 16
        alpha = bytearray(w * h)
        for y in range(4, 12):
            for x in range(4, 12):
                alpha[y * w + x] = 255
        for y in range(3, 13):
            for x in range(3, 13):
                if alpha[y * w + x] == 0:
                    alpha[y * w + x] = 64

        white_bleed_r = bytearray([50] * (w * h))
        white_bleed_g = bytearray([60] * (w * h))
        white_bleed_b = bytearray([80] * (w * h))
        dark_bleed_r = bytearray([210] * (w * h))
        dark_bleed_g = bytearray([170] * (w * h))
        dark_bleed_b = bytearray([150] * (w * h))
        for i, a in enumerate(alpha):
            if a == 64:
                white_bleed_r[i] = white_bleed_g[i] = white_bleed_b[i] = 248
                dark_bleed_r[i] = dark_bleed_g[i] = dark_bleed_b[i] = 8

        clean_white = bytes([245] * (w * h))
        clean_dark = bytes([12] * (w * h))
        orphan_alpha = bytearray(w * h)
        for x in (1, 4, 7, 10, 13):
            orphan_alpha[2 * w + x] = 180
            orphan_alpha[12 * w + x] = 8

        layers = [
            {
                "name": "HairWhiteMatte",
                "top": 0, "left": 0, "bottom": h, "right": w,
                "compression": 3, "rgb_first": True,
                "alpha": bytes(alpha),
                "rgb": (bytes(white_bleed_r), bytes(white_bleed_g), bytes(white_bleed_b)),
            },
            {
                "name": "SkinDarkMatte",
                "top": 0, "left": 0, "bottom": h, "right": w,
                "compression": 2,
                "alpha": bytes(alpha),
                "rgb": (bytes(dark_bleed_r), bytes(dark_bleed_g), bytes(dark_bleed_b)),
            },
            {
                "name": "ScleraCleanWhite",
                "top": 0, "left": 0, "bottom": h, "right": w,
                "compression": 1,
                "alpha": bytes(alpha),
                "rgb": (clean_white, clean_white, clean_white),
            },
            {
                "name": "LashCleanBlack",
                "top": 0, "left": 0, "bottom": h, "right": w,
                "compression": 0,
                "alpha": bytes(alpha),
                "rgb": (clean_dark, clean_dark, clean_dark),
            },
            {
                "name": "OrphanAndFringe",
                "top": 0, "left": 0, "bottom": h, "right": w,
                "compression": 3,
                "alpha": bytes(orphan_alpha),
            },
        ]
        psd = self._write_psd("matte_parity.psd", build_psd(w, h, layers=layers))

        buf_np = io.StringIO()
        with redirect_stdout(buf_np):
            rc_np = psd_preflight.main([str(psd), "--min-fringe-pixels", "4", "--strict"])
        out_np = buf_np.getvalue()

        with patch.object(psd_preflight, "_np", None):
            buf_std = io.StringIO()
            with redirect_stdout(buf_std):
                rc_std = psd_preflight.main([str(psd), "--min-fringe-pixels", "4", "--strict"])
            out_std = buf_std.getvalue()

        self.assertEqual(rc_np, 1)
        self.assertEqual(rc_std, 1)
        self.assertEqual(out_np, out_std)
        parsed = json.loads(out_np)
        matte_warns = {w_item["layer"]: w_item for w_item in parsed["warnings"] if w_item["code"] == "rgb_matte_halo"}
        self.assertEqual(set(matte_warns.keys()), {"HairWhiteMatte", "SkinDarkMatte"})
        self.assertEqual(matte_warns["HairWhiteMatte"]["matte_kind"], "white")
        self.assertEqual(matte_warns["SkinDarkMatte"]["matte_kind"], "dark")
        self.assertEqual(matte_warns["HairWhiteMatte"]["count"], 36)
        self.assertEqual(matte_warns["SkinDarkMatte"]["count"], 36)
        self.assertEqual(len(matte_warns["HairWhiteMatte"]["craft_remediation"].splitlines()), 2)

        hi_alpha = bytearray(w * h)
        for y in range(4, 12):
            for x in range(4, 12):
                hi_alpha[y * w + x] = 255
        for x in range(4, 12):
            hi_alpha[3 * w + x] = 185
        psd_hi = self._write_psd(
            "fringe_190_parity.psd",
            build_psd(
                w,
                h,
                layers=[
                    {
                        "name": "Alpha185Edge",
                        "top": 0, "left": 0, "bottom": h, "right": w,
                        "compression": 0,
                        "alpha": bytes(hi_alpha),
                        "rgb": (bytes(white_bleed_r), bytes(white_bleed_g), bytes(white_bleed_b)),
                    }
                ],
            ),
        )
        b_np_hi = io.StringIO()
        with redirect_stdout(b_np_hi):
            rc_np_hi = psd_preflight.main([str(psd_hi), "--fringe-alpha-max", "190"])
        with patch.object(psd_preflight, "_np", None):
            b_std_hi = io.StringIO()
            with redirect_stdout(b_std_hi):
                rc_std_hi = psd_preflight.main([str(psd_hi), "--fringe-alpha-max", "190"])
        self.assertEqual(rc_np_hi, rc_std_hi)
        self.assertEqual(b_np_hi.getvalue(), b_std_hi.getvalue())

        b_err = io.StringIO()
        with redirect_stdout(b_err):
            rc_err = psd_preflight.main([str(self.dir / "nonexistent.psd")])
        self.assertEqual(rc_err, 2)
        err_doc = json.loads(b_err.getvalue())
        self.assertEqual(len(err_doc["craft_remediation"].splitlines()), 2)
        self.assertEqual(len(err_doc["errors"][0]["craft_remediation"].splitlines()), 2)


if __name__ == "__main__":
    unittest.main()

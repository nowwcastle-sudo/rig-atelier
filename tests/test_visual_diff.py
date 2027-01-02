"""Synthetic binary PNG and pixel QA tests for visual_diff.py."""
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
SCRIPT_PATH = ROOT / "plugin" / "skills" / "live2d-pro-rig" / "scripts" / "visual_diff.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("visual_diff", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


visual_diff = _load_module()


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _apply_filter(rows: list[bytes], filter_mode: int, bpp_bytes: int) -> bytes:
    prev = bytes(len(rows[0])) if rows else b""
    out = bytearray()
    for row in rows:
        n = len(row)
        out.append(filter_mode)
        if filter_mode == 0:
            out.extend(row)
        elif filter_mode == 1:
            for i in range(n):
                left = row[i - bpp_bytes] if i >= bpp_bytes else 0
                out.append((row[i] - left) & 0xFF)
        elif filter_mode == 2:
            for i in range(n):
                out.append((row[i] - prev[i]) & 0xFF)
        elif filter_mode == 3:
            for i in range(n):
                left = row[i - bpp_bytes] if i >= bpp_bytes else 0
                out.append((row[i] - ((left + prev[i]) >> 1)) & 0xFF)
        elif filter_mode == 4:
            for i in range(n):
                a = row[i - bpp_bytes] if i >= bpp_bytes else 0
                b = prev[i]
                c = prev[i - bpp_bytes] if i >= bpp_bytes else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                out.append((row[i] - pr) & 0xFF)
        else:
            raise ValueError(f"Unsupported test filter {filter_mode}")
        prev = row
    return bytes(out)


def encode_png(
    width: int,
    height: int,
    bit_depth: int,
    color_type: int,
    rows: list[bytes],
    *,
    filter_mode: int = 0,
    plte: bytes | None = None,
    trns: bytes | None = None,
    interlace: int = 0,
) -> bytes:
    spp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    bpp_bytes = max(1, (spp * bit_depth + 7) // 8)
    raw = _apply_filter(rows, filter_mode, bpp_bytes)
    parts = [
        b"\x89PNG\r\n\x1a\n",
        _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace)),
    ]
    if plte is not None:
        parts.append(_png_chunk(b"PLTE", plte))
    if trns is not None:
        parts.append(_png_chunk(b"tRNS", trns))
    parts.append(_png_chunk(b"IDAT", zlib.compress(raw)))
    parts.append(_png_chunk(b"IEND", b""))
    return b"".join(parts)


def make_rgba_canvas(width: int, height: int, fill: tuple[int, int, int, int] = (0, 0, 0, 0)) -> bytearray:
    return bytearray(bytes(fill) * (width * height))


def draw_rect(
    buf: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    w: int,
    h: int,
    color: tuple[int, int, int, int],
) -> None:
    for y in range(max(0, y0), min(height, y0 + h)):
        for x in range(max(0, x0), min(width, x0 + w)):
            idx = (y * width + x) * 4
            buf[idx : idx + 4] = bytes(color)


def write_rgba_png(path: Path, width: int, height: int, rgba: bytes | bytearray, filter_mode: int = 0) -> None:
    stride = width * 4
    rows = [bytes(rgba[y * stride : (y + 1) * stride]) for y in range(height)]
    path.write_bytes(encode_png(width, height, 8, 6, rows, filter_mode=filter_mode))


def run_main(*args: str) -> tuple[int, dict]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = visual_diff.main(list(args))
    return code, json.loads(buf.getvalue())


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


class TestPngDecoder(unittest.TestCase):
    def setUp(self) -> None:
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"dec_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def test_all_filter_modes_rgba8(self) -> None:
        w, h = 5, 4
        rgba = bytearray()
        for y in range(h):
            for x in range(w):
                rgba.extend(((x * 41 + y * 19) & 0xFF, (x * 13 + y * 53) & 0xFF, (x * 7 + y * 31) & 0xFF, 200 + x))
        stride = w * 4
        rows = [bytes(rgba[y * stride : (y + 1) * stride]) for y in range(h)]
        for flt in range(5):
            with self.subTest(filter_mode=flt):
                p = self.dir / f"flt_{flt}.png"
                p.write_bytes(encode_png(w, h, 8, 6, rows, filter_mode=flt))
                dw, dh, decoded = visual_diff.decode_png_rgba(p)
                self.assertEqual((dw, dh), (w, h))
                self.assertEqual(decoded, bytes(rgba))

    def test_color_type_0_grayscale_and_trns(self) -> None:
        p1 = self.dir / "gray1.png"
        p1.write_bytes(encode_png(4, 1, 1, 0, [bytes([0b10100000])], trns=struct.pack(">H", 0)))
        _, _, rgba1 = visual_diff.decode_png_rgba(p1)
        self.assertEqual(
            rgba1,
            bytes([255, 255, 255, 255, 0, 0, 0, 0, 255, 255, 255, 255, 0, 0, 0, 0]),
        )

        p2 = self.dir / "gray2.png"
        p2.write_bytes(encode_png(4, 1, 2, 0, [bytes([0b00011011])]))
        _, _, rgba2 = visual_diff.decode_png_rgba(p2)
        self.assertEqual(
            rgba2,
            bytes([0, 0, 0, 255, 85, 85, 85, 255, 170, 170, 170, 255, 255, 255, 255, 255]),
        )

        p4 = self.dir / "gray4.png"
        p4.write_bytes(encode_png(2, 1, 4, 0, [bytes([0x5F])], trns=struct.pack(">H", 5)))
        _, _, rgba4 = visual_diff.decode_png_rgba(p4)
        self.assertEqual(rgba4, bytes([85, 85, 85, 0, 255, 255, 255, 255]))

        p8 = self.dir / "gray8.png"
        p8.write_bytes(encode_png(2, 1, 8, 0, [bytes([10, 200])], trns=struct.pack(">H", 10)))
        _, _, rgba8 = visual_diff.decode_png_rgba(p8)
        self.assertEqual(rgba8, bytes([10, 10, 10, 0, 200, 200, 200, 255]))

        p16 = self.dir / "gray16.png"
        row16 = struct.pack(">HH", 0x1234, 0xABCD)
        p16.write_bytes(encode_png(2, 1, 16, 0, [row16], trns=struct.pack(">H", 0x1234)))
        _, _, rgba16 = visual_diff.decode_png_rgba(p16)
        self.assertEqual(rgba16, bytes([0x12, 0x12, 0x12, 0, 0xAB, 0xAB, 0xAB, 255]))

    def test_color_type_2_rgb_and_trns(self) -> None:
        p8 = self.dir / "rgb8.png"
        p8.write_bytes(
            encode_png(
                2, 1, 8, 2, [bytes([10, 20, 30, 40, 50, 60])],
                filter_mode=1,
                trns=struct.pack(">HHH", 10, 20, 30),
            )
        )
        _, _, rgba8 = visual_diff.decode_png_rgba(p8)
        self.assertEqual(rgba8, bytes([10, 20, 30, 0, 40, 50, 60, 255]))

        p16 = self.dir / "rgb16.png"
        row16 = struct.pack(">HHHHHH", 0x1100, 0x2200, 0x3300, 0x4400, 0x5500, 0x6600)
        p16.write_bytes(
            encode_png(2, 1, 16, 2, [row16], trns=struct.pack(">HHH", 0x4400, 0x5500, 0x6600))
        )
        _, _, rgba16 = visual_diff.decode_png_rgba(p16)
        self.assertEqual(rgba16, bytes([0x11, 0x22, 0x33, 255, 0x44, 0x55, 0x66, 0]))

    def test_color_type_3_indexed_no_index_scaling_and_trns(self) -> None:
        plte = bytes([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120])
        trns = bytes([0, 128])

        p2 = self.dir / "idx2.png"
        p2.write_bytes(encode_png(4, 1, 2, 3, [bytes([0b00011011])], plte=plte, trns=trns))
        _, _, rgba2 = visual_diff.decode_png_rgba(p2)
        self.assertEqual(
            rgba2,
            bytes([10, 20, 30, 0, 40, 50, 60, 128, 70, 80, 90, 255, 100, 110, 120, 255]),
        )

        p4 = self.dir / "idx4.png"
        p4.write_bytes(encode_png(2, 1, 4, 3, [bytes([0x12])], plte=plte, trns=trns))
        _, _, rgba4 = visual_diff.decode_png_rgba(p4)
        self.assertEqual(rgba4, bytes([40, 50, 60, 128, 70, 80, 90, 255]))

        p8 = self.dir / "idx8.png"
        p8.write_bytes(encode_png(2, 1, 8, 3, [bytes([0, 3])], plte=plte, trns=trns))
        _, _, rgba8 = visual_diff.decode_png_rgba(p8)
        self.assertEqual(rgba8, bytes([10, 20, 30, 0, 100, 110, 120, 255]))

        p1 = self.dir / "idx1.png"
        p1.write_bytes(encode_png(2, 1, 1, 3, [bytes([0b10000000])], plte=plte, trns=trns))
        _, _, rgba1 = visual_diff.decode_png_rgba(p1)
        self.assertEqual(rgba1, bytes([40, 50, 60, 128, 10, 20, 30, 0]))

    def test_color_type_4_and_6_8bit_16bit(self) -> None:
        ga8 = self.dir / "ga8.png"
        ga8.write_bytes(encode_png(2, 1, 8, 4, [bytes([90, 120, 210, 250])]))
        _, _, rgba_ga8 = visual_diff.decode_png_rgba(ga8)
        self.assertEqual(rgba_ga8, bytes([90, 90, 90, 120, 210, 210, 210, 250]))

        ga16 = self.dir / "ga16.png"
        ga16.write_bytes(encode_png(1, 1, 16, 4, [struct.pack(">HH", 0x5500, 0x7700)]))
        _, _, rgba_ga16 = visual_diff.decode_png_rgba(ga16)
        self.assertEqual(rgba_ga16, bytes([0x55, 0x55, 0x55, 0x77]))

        rgba16 = self.dir / "rgba16.png"
        rgba16.write_bytes(encode_png(1, 1, 16, 6, [struct.pack(">HHHH", 0x1234, 0x5678, 0x9ABC, 0xDEF0)]))
        _, _, decoded = visual_diff.decode_png_rgba(rgba16)
        self.assertEqual(decoded, bytes([0x12, 0x56, 0x9A, 0xDE]))

    def test_reject_illegal_and_bomb_pngs(self) -> None:
        inter = self.dir / "interlaced.png"
        inter.write_bytes(encode_png(2, 2, 8, 6, [bytes(8), bytes(8)], interlace=1))
        with self.assertRaises(visual_diff.VisualDiffError):
            visual_diff.decode_png_rgba(inter)

        dim_bomb = self.dir / "dim_bomb.png"
        dim_bomb.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 16385, 1, 8, 6, 0, 0, 0))
            + _png_chunk(b"IDAT", zlib.compress(b"\x00" + b"\x00" * 4))
            + _png_chunk(b"IEND", b"")
        )
        with self.assertRaises(visual_diff.VisualDiffError):
            visual_diff.decode_png_rgba(dim_bomb)

        mp_bomb = self.dir / "mp_bomb.png"
        mp_bomb.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 10000, 10000, 8, 0, 0, 0, 0))
            + _png_chunk(b"IDAT", zlib.compress(b"\x00"))
            + _png_chunk(b"IEND", b"")
        )
        with self.assertRaises(visual_diff.VisualDiffError):
            visual_diff.decode_png_rgba(mp_bomb)

        z_bomb = self.dir / "zbomb.png"
        z_bomb.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0))
            + _png_chunk(b"IDAT", zlib.compress(b"\x00" * 1024))
            + _png_chunk(b"IEND", b"")
        )
        with self.assertRaises(visual_diff.VisualDiffError):
            visual_diff.decode_png_rgba(z_bomb)

        comp = zlib.compressobj()
        chunk1 = comp.compress(b"\x00" * 20) + comp.flush(zlib.Z_SYNC_FLUSH)
        chunk2 = comp.compress(b"\x00" * (1024 * 1024)) + comp.flush()
        multi_bomb = self.dir / "multi_zbomb.png"
        multi_bomb.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0))
            + _png_chunk(b"IDAT", chunk1)
            + _png_chunk(b"IDAT", chunk2)
            + _png_chunk(b"IEND", b"")
        )
        tracemalloc.start()
        try:
            with self.assertRaises(visual_diff.VisualDiffError):
                visual_diff.decode_png_rgba(multi_bomb)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 5 * 1024 * 1024)

        bad_crc = bytearray(encode_png(1, 1, 8, 6, [bytes(4)]))
        bad_crc[-1] ^= 0xFF
        corrupt = self.dir / "corrupt.png"
        corrupt.write_bytes(bytes(bad_crc))
        with self.assertRaises(visual_diff.VisualDiffError):
            visual_diff.decode_png_rgba(corrupt)

        for bad_ct, bad_bd in ((2, 4), (3, 16), (4, 4), (6, 4), (1, 8)):
            bad_hdr = self.dir / f"bad_{bad_ct}_{bad_bd}.png"
            bad_hdr.write_bytes(
                b"\x89PNG\r\n\x1a\n"
                + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, bad_bd, bad_ct, 0, 0, 0))
                + _png_chunk(b"IDAT", zlib.compress(b"\x00\x00"))
                + _png_chunk(b"IEND", b"")
            )
            with self.assertRaises(visual_diff.VisualDiffError):
                visual_diff.decode_png_rgba(bad_hdr)

        no_plte = self.dir / "no_plte.png"
        no_plte.write_bytes(encode_png(1, 1, 8, 3, [bytes([0])]))
        with self.assertRaises(visual_diff.VisualDiffError):
            visual_diff.decode_png_rgba(no_plte)

        bad_trns = self.dir / "bad_trns.png"
        bad_trns.write_bytes(encode_png(1, 1, 8, 6, [bytes(4)], trns=b"\x00\x00"))
        with self.assertRaises(visual_diff.VisualDiffError):
            visual_diff.decode_png_rgba(bad_trns)


class TestVisualDiffMetricsAndCLI(unittest.TestCase):
    def setUp(self) -> None:
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"cli_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def test_clean_moving_sequence_stdlib_and_accelerated_match(self) -> None:
        w, h = 32, 32
        frames = []
        for i in range(4):
            buf = make_rgba_canvas(w, h)
            draw_rect(buf, w, h, 4 + i * 2, 8, 10, 10, (180, 90, 60, 255))
            p = self.dir / f"f{i}.png"
            write_rgba_png(p, w, h, buf, filter_mode=i % 5)
            frames.append(str(p))

        code, report = run_main("--frames", *frames, "--strict")
        self.assertEqual(code, 0)
        self.assertTrue(report["ok"])
        self.assertEqual(report["dimensions"], [w, h])
        self.assertEqual(report["frozen_frames"], [])
        self.assertEqual(report["jump_anomalies"], [])
        self.assertEqual(report["alpha_tears"], [])
        self.assertEqual(report["warnings"], [])

        with patch.object(visual_diff, "_np", None):
            code_std, report_std = run_main("--frames", *frames, "--strict")
        self.assertEqual(code_std, 0)
        self.assertEqual(report_std, report)

    def test_large_sequence_disk_buffer_matches_memory_and_profile_thresholds(self) -> None:
        frames = []
        for i in range(4):
            w = h = 32
            buf = make_rgba_canvas(w, h)
            draw_rect(buf, w, h, 4 + i * 2, 8, 10, 10, (180, 90, 60, 255))
            p = self.dir / f"mapped{i}.png"
            write_rgba_png(p, w, h, buf)
            frames.append(str(p))
        with patch.object(visual_diff, "_np", None):
            expected = run_main("--frames", *frames, "--strict")
            with patch.object(visual_diff, "MAX_RESIDENT_RGBA_BYTES", 1):
                self.assertEqual(run_main("--frames", *frames, "--strict"), expected)
                with patch.object(visual_diff.shutil, "disk_usage") as usage:
                    usage.return_value.free = 0
                    code, _ = run_main("--frames", *frames, "--strict")
                    self.assertEqual(code, 2)
        for field, invalid in (("tear_min_pixels", 0), ("freeze_threshold", -1),
                               ("jump_factor", 0), ("asymmetry_threshold", -0.1)):
            prof = self.dir / "profile.json"
            prof.write_text(json.dumps({field: invalid}), encoding="utf-8")
            code, _ = run_main("--frames", *frames, "--profile", str(prof))
            self.assertEqual(code, 2, field)

    def test_frozen_frames_and_strict_exit_1(self) -> None:
        w, h = 16, 16
        buf0 = make_rgba_canvas(w, h)
        draw_rect(buf0, w, h, 4, 4, 6, 6, (200, 100, 50, 255))
        f0 = self.dir / "f0.png"
        f1 = self.dir / "f1.png"
        write_rgba_png(f0, w, h, buf0)
        write_rgba_png(f1, w, h, buf0)

        code_ok, rep_ok = run_main("--frames", str(f0), str(f1))
        self.assertEqual(code_ok, 0)
        self.assertFalse(rep_ok["ok"])
        self.assertEqual(len(rep_ok["frozen_frames"]), 1)

        code_strict, _ = run_main("--frames", str(f0), str(f1), "--strict")
        self.assertEqual(code_strict, 1)

    def test_jump_anomaly_diff_and_centroid(self) -> None:
        w, h = 64, 64
        positions = [4, 5, 6, 32]
        paths = []
        for idx, x in enumerate(positions):
            buf = make_rgba_canvas(w, h)
            draw_rect(buf, w, h, x, 20, 16, 16, (220, 140, 80, 255))
            p = self.dir / f"j{idx}.png"
            write_rgba_png(p, w, h, buf)
            paths.append(str(p))

        code, rep = run_main("--frames", *paths, "--strict")
        self.assertEqual(code, 1)
        self.assertEqual(len(rep["jump_anomalies"]), 1)
        self.assertEqual(rep["jump_anomalies"][0]["step"], 2)
        self.assertIn("centroid_spike", rep["jump_anomalies"][0]["reasons"])

        colors = [(10, 10, 10, 255), (14, 14, 14, 255), (18, 18, 18, 255), (250, 250, 250, 255)]
        diff_paths = []
        for idx, col in enumerate(colors):
            p = self.dir / f"d{idx}.png"
            write_rgba_png(p, 16, 16, make_rgba_canvas(16, 16, col))
            diff_paths.append(str(p))
        code_d, rep_d = run_main("--frames", *diff_paths, "--strict")
        self.assertEqual(code_d, 1)
        self.assertEqual(len(rep_d["jump_anomalies"]), 1)
        self.assertEqual(rep_d["jump_anomalies"][0]["step"], 2)
        self.assertIn("diff_spike", rep_d["jump_anomalies"][0]["reasons"])

    def test_symmetry_mirror_asymmetric_and_zero_delta(self) -> None:
        w, h = 20, 16
        n_buf = make_rgba_canvas(w, h)
        draw_rect(n_buf, w, h, 8, 4, 4, 8, (120, 120, 120, 255))
        n_p = self.dir / "neutral.png"
        write_rgba_png(n_p, w, h, n_buf)

        l_buf = bytearray(n_buf)
        r_buf = bytearray(n_buf)
        draw_rect(l_buf, w, h, 2, 4, 4, 6, (200, 100, 50, 255))
        draw_rect(r_buf, w, h, 14, 4, 4, 6, (200, 100, 50, 255))
        l_p = self.dir / "left.png"
        r_p = self.dir / "right.png"
        write_rgba_png(l_p, w, h, l_buf)
        write_rgba_png(r_p, w, h, r_buf)

        code, rep = run_main("--neutral", str(n_p), "--left", str(l_p), "--right", str(r_p), "--strict")
        self.assertEqual(code, 0)
        self.assertEqual(rep["symmetry"]["asymmetry_score"], 0.0)
        self.assertFalse(rep["symmetry"]["asymmetry_warning"])

        r_asym = bytearray(n_buf)
        draw_rect(r_asym, w, h, 10, 4, 8, 8, (50, 220, 200, 255))
        write_rgba_png(r_p, w, h, r_asym)
        code_asym, rep_asym = run_main("--neutral", str(n_p), "--left", str(l_p), "--right", str(r_p), "--strict")
        self.assertEqual(code_asym, 1)
        self.assertTrue(rep_asym["symmetry"]["asymmetry_warning"])
        self.assertGreater(rep_asym["symmetry"]["asymmetry_score"], 0.15)

        write_rgba_png(l_p, w, h, n_buf)
        write_rgba_png(r_p, w, h, n_buf)
        code_zero, rep_zero = run_main("--neutral", str(n_p), "--left", str(l_p), "--right", str(r_p))
        self.assertEqual(code_zero, 0)
        self.assertEqual(rep_zero["symmetry"]["asymmetry_score"], 0.0)
        self.assertFalse(rep_zero["symmetry"]["asymmetry_warning"])

    def test_alpha_tear_inside_opaque_region(self) -> None:
        w, h = 16, 16
        n_buf = make_rgba_canvas(w, h)
        draw_rect(n_buf, w, h, 2, 2, 12, 12, (200, 180, 160, 255))
        draw_rect(n_buf, w, h, 4, 4, 1, 2, (0, 0, 0, 0))
        n_p = self.dir / "neutral.png"
        write_rgba_png(n_p, w, h, n_buf)

        f_buf = bytearray(n_buf)
        draw_rect(f_buf, w, h, 9, 6, 1, 4, (0, 0, 0, 0))
        f_p = self.dir / "deformed.png"
        write_rgba_png(f_p, w, h, f_buf)

        with patch.object(visual_diff, "_np", None):
            code_std, rep_std = run_main("--neutral", str(n_p), "--frames", str(f_p), "--strict")
        code_np, rep_np = run_main("--neutral", str(n_p), "--frames", str(f_p), "--strict")
        self.assertEqual(code_std, 1)
        self.assertEqual(rep_std, rep_np)
        self.assertEqual(len(rep_np["alpha_tears"]), 1)
        self.assertEqual(rep_np["alpha_tears"][0]["tear_pixels"], 4)

    def test_invalid_args_and_dimensions_exit_2(self) -> None:
        p1 = self.dir / "a.png"
        p2 = self.dir / "b.png"
        p_diff = self.dir / "diff.png"
        write_rgba_png(p1, 8, 8, make_rgba_canvas(8, 8, (1, 2, 3, 255)))
        write_rgba_png(p2, 8, 8, make_rgba_canvas(8, 8, (4, 5, 6, 255)))
        write_rgba_png(p_diff, 8, 10, make_rgba_canvas(8, 10, (1, 2, 3, 255)))

        self.assertEqual(run_main("--neutral", str(p1))[0], 2)
        self.assertEqual(run_main("--neutral", str(p1), "--left", str(p2))[0], 2)
        self.assertEqual(run_main("--neutral", str(p1), "--right", str(p2))[0], 2)
        self.assertEqual(run_main("--left", str(p1), "--right", str(p2))[0], 2)
        self.assertEqual(run_main("--frames", str(p1), str(p_diff))[0], 2)
        bad = self.dir / "not.png"
        bad.write_text("not a png", encoding="utf-8")
        self.assertEqual(run_main("--frames", str(p1), str(bad))[0], 2)
        self.assertEqual(run_main("--frames", str(p1), str(self.dir / "absent.png"))[0], 2)

    def test_workspace_junction_allowed_and_leaf_links_rejected_exit_2(self) -> None:
        real_dir = self.dir / "real"
        sub_dir = real_dir / "sub"
        sub_dir.mkdir(parents=True)
        p1 = real_dir / "a.png"
        p2 = sub_dir / "b.png"
        neutral = real_dir / "neutral.png"
        left = real_dir / "left.png"
        right = real_dir / "right.png"
        write_rgba_png(p1, 4, 4, make_rgba_canvas(4, 4, (10, 20, 30, 255)))
        write_rgba_png(p2, 4, 4, make_rgba_canvas(4, 4, (40, 50, 60, 255)))
        write_rgba_png(neutral, 4, 4, make_rgba_canvas(4, 4, (120, 120, 120, 255)))
        write_rgba_png(left, 4, 4, make_rgba_canvas(4, 4, (150, 120, 120, 255)))
        write_rgba_png(right, 4, 4, make_rgba_canvas(4, 4, (150, 120, 120, 255)))

        self.assertEqual(run_main("--frames", str(p1), str(real_dir))[0], 2)
        self.assertEqual(run_main("--frames", str(p1), str(p2) + "/")[0], 2)
        self.assertEqual(run_main("--frames", str(p1), str(p2) + "\\")[0], 2)

        if os.name == "nt":
            junc = self.dir / "workspace_junc"
            res = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junc), str(real_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.addCleanup(lambda: os.rmdir(junc) if junc.exists() else None)

            code_frames, rep_frames = run_main("--frames", str(junc / "a.png"), str(junc / "sub" / "b.png"), "--strict")
            self.assertEqual(code_frames, 0, rep_frames)
            self.assertTrue(rep_frames["ok"])

            code_sym_lr, rep_lr = run_main(
                "--neutral", str(junc / "neutral.png"),
                "--left", str(junc / "left.png"),
                "--right", str(junc / "right.png"),
                "--strict",
            )
            self.assertEqual(code_sym_lr, 0, rep_lr)
            self.assertTrue(rep_lr["ok"])

            with patch.object(Path, "is_junction", new=None, create=True):
                self.assertEqual(run_main("--frames", str(junc / "a.png"), str(junc / "sub" / "b.png"))[0], 0)
                self.assertEqual(run_main("--frames", str(p1), str(junc))[0], 2)

            self.assertEqual(run_main("--frames", str(p1), str(junc))[0], 2)
            self.assertEqual(run_main("--frames", str(p1), str(junc) + os.sep)[0], 2)

        ws_sym = self.dir / "ws_sym"
        sym = self.dir / "sym_b.png"
        broken_sym = self.dir / "broken_b.png"
        dir_sym = self.dir / "dir_sym.png"
        try:
            os.symlink(real_dir, ws_sym, target_is_directory=True)
            os.symlink(p2, sym)
            os.symlink(self.dir / "missing.png", broken_sym)
            os.symlink(sub_dir, dir_sym, target_is_directory=True)
        except OSError:
            sym_set = {str(p2), str(broken_sym), str(sub_dir)}
            orig_is_symlink = Path.is_symlink
            with patch.object(Path, "is_symlink", lambda p: str(p) in sym_set or orig_is_symlink(p)):
                self.assertEqual(run_main("--frames", str(p1), str(p2))[0], 0)
                self.assertEqual(run_main("--frames", str(p1), str(broken_sym))[0], 2)
                self.assertEqual(run_main("--frames", str(p1), str(sub_dir))[0], 2)
        else:
            self.assertEqual(run_main("--frames", str(ws_sym / "a.png"), str(ws_sym / "sub" / "b.png"))[0], 0)
            self.assertEqual(run_main("--frames", str(p1), str(sym))[0], 0)
            self.assertEqual(run_main("--frames", str(p1), str(broken_sym))[0], 2)
            self.assertEqual(run_main("--frames", str(p1), str(dir_sym))[0], 2)

    def test_cli_subprocess_smoke(self) -> None:
        p1 = self.dir / "s1.png"
        p2 = self.dir / "s2.png"
        write_rgba_png(p1, 8, 8, make_rgba_canvas(8, 8, (10, 10, 10, 255)))
        write_rgba_png(p2, 8, 8, make_rgba_canvas(8, 8, (200, 10, 10, 255)))
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT_PATH), "--frames", str(p1), str(p2), "--strict"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])


if __name__ == "__main__":
    unittest.main()

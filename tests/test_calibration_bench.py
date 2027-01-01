"""Closed-loop rigging QA calibration benchmark (TPR == 1.00, FPR == 0.00, 3/3 self-test gate)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugin" / "skills" / "live2d-pro-rig" / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


visual_diff = _load("visual_diff")
plan_poses = _load("plan_poses")


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def write_rgba_png(path: Path, width: int, height: int, rgba: bytes | bytearray) -> None:
    stride = width * 4
    mv = memoryview(rgba)
    raw = b"".join(b"\x00" + bytes(mv[y * stride : (y + 1) * stride]) for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=1))
        + _png_chunk(b"IEND", b"")
    )


def draw_rect(buf: bytearray, width: int, height: int, x0: int, y0: int, w: int, h: int, rgba: tuple[int, int, int, int]) -> None:
    px = bytes(rgba)
    cx0, cx1 = max(0, x0), min(width, x0 + w)
    cy0, cy1 = max(0, y0), min(height, y0 + h)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    row_span = px * (cx1 - cx0)
    stride = width * 4
    for y in range(cy0, cy1):
        off = y * stride + cx0 * 4
        buf[off : off + (cx1 - cx0) * 4] = row_span


def build_asymmetric_character_frame(
    width: int,
    height: int,
    *,
    yaw_px: int = 0,
    ponytail_swing_px: int = 0,
    eye_left_extra_px: int = 0,
    eye_right_extra_px: int = 0,
    mouth_extra_px: int = 0,
    jaw_extra_px: int = 0,
    freeze_right_eye: bool = False,
    facial_tear_4px: bool = False,
) -> bytearray:
    buf = bytearray(width * height * 4)
    mid = width // 2
    iod = width // 4
    eye_y = int(0.38 * height)

    face_w = int(1.5 * iod)
    face_h = int(1.9 * iod)
    draw_rect(buf, width, height, mid - face_w // 2 + yaw_px // 2, eye_y - int(0.45 * iod), face_w, face_h, (238, 208, 192, 255))

    pt_x = mid + face_w // 2 + 44 + ponytail_swing_px
    draw_rect(buf, width, height, pt_x, eye_y - int(0.3 * iod), int(0.40 * iod), int(1.5 * iod), (75, 55, 130, 255))

    feat = max(4, min(20, iod // 6))
    el_cx = mid - iod // 2 + yaw_px + eye_left_extra_px
    er_cx = mid + iod // 2 + (0 if freeze_right_eye else yaw_px + eye_right_extra_px)
    draw_rect(buf, width, height, el_cx - feat // 2, eye_y - feat // 2, feat, feat, (28, 32, 48, 255))
    draw_rect(buf, width, height, er_cx - feat // 2, eye_y - feat // 2, feat, feat, (28, 32, 48, 255))

    m_y = eye_y + int(0.65 * iod)
    m_cx = mid + yaw_px + mouth_extra_px
    draw_rect(buf, width, height, m_cx - feat // 2, m_y - feat // 2, feat, feat, (185, 65, 75, 255))

    j_y = eye_y + int(1.05 * iod)
    j_cx = mid + yaw_px + jaw_extra_px
    draw_rect(buf, width, height, j_cx - feat // 2, j_y - feat // 2, feat, feat, (190, 145, 130, 255))

    if facial_tear_4px:
        for dy in range(4):
            buf[((m_y - 2 + dy) * width + mid) * 4 + 3] = 0
    return buf


def run_vd(*args: str) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = visual_diff.main(list(args))
    return rc, json.loads(out.getvalue())


class CalibrationClosedLoopBenchTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_closed_loop_asymmetric_fpr_zero_and_planted_defects_tpr_one(self) -> None:
        w, h = 512, 512
        neutral_p = self.dir / "neutral.png"
        left_p = self.dir / "left.png"
        right_p = self.dir / "right.png"
        write_rgba_png(neutral_p, w, h, build_asymmetric_character_frame(w, h, yaw_px=0, ponytail_swing_px=0))
        write_rgba_png(left_p, w, h, build_asymmetric_character_frame(w, h, yaw_px=-12, ponytail_swing_px=-18))
        write_rgba_png(right_p, w, h, build_asymmetric_character_frame(w, h, yaw_px=12, ponytail_swing_px=26))

        rc_uncal, rep_uncal = run_vd("--neutral", str(neutral_p), "--left", str(left_p), "--right", str(right_p), "--strict")
        self.assertEqual(rc_uncal, 1)
        self.assertFalse((self.dir / ".rig-atelier").exists())
        self.assertTrue(rep_uncal["symmetry"]["asymmetry_warning"])

        asym_box = "366,120,508,420"
        rc_cal, rep_cal = run_vd(
            "--neutral", str(neutral_p), "--left", str(left_p), "--right", str(right_p),
            "--record-feedback", "false_positive",
            "--pose-id", "yaw_30_ponytail",
            "--asymmetric-box", asym_box,
        )
        self.assertEqual(rc_cal, 0, rep_cal)
        self.assertEqual(rep_cal["feedback"]["self_test"]["caught"], 3)

        sdir = self.dir / ".rig-atelier"
        self.assertEqual((sdir / ".gitignore").read_text("utf-8"), "*\n")
        ledger_rows = [json.loads(line) for line in (sdir / "qa_ledger.jsonl").read_text("utf-8").splitlines()]
        self.assertEqual(len(ledger_rows), 1)
        self.assertEqual(len(ledger_rows[0]["ref_sha12"]), 12)
        self.assertEqual(ledger_rows[0]["ref"], "neutral.png")

        clean_cases = [
            (0, 0),
            (-8, -14),
            (-12, -18),
            (-16, -24),
        ]
        false_positives = 0
        for yaw, pt in clean_cases:
            lp = self.dir / f"clean_l_{abs(yaw)}.png"
            rp = self.dir / f"clean_r_{abs(yaw)}.png"
            write_rgba_png(lp, w, h, build_asymmetric_character_frame(w, h, yaw_px=yaw - 4, ponytail_swing_px=pt - 6))
            write_rgba_png(rp, w, h, build_asymmetric_character_frame(w, h, yaw_px=-(yaw - 4), ponytail_swing_px=-(pt - 12)))
            rc_clean, rep_clean = run_vd("--neutral", str(neutral_p), "--left", str(lp), "--right", str(rp), "--strict")
            if rc_clean != 0 or not rep_clean["ok"]:
                false_positives += 1
        fpr = false_positives / len(clean_cases)
        self.assertEqual(fpr, 0.0)

        rc_bypass, _ = run_vd("--neutral", str(neutral_p), "--left", str(left_p), "--right", str(right_p), "--no-profile", "--strict")
        self.assertEqual(rc_bypass, 1)

        planted_defects = [
            ("eye_20x20_drift", {"yaw_px": 12, "ponytail_swing_px": 26, "eye_right_extra_px": 10}),
            ("mouth_20x20_drift", {"yaw_px": 12, "ponytail_swing_px": 26, "mouth_extra_px": 12}),
            ("jaw_20x20_drift", {"yaw_px": 12, "ponytail_swing_px": 26, "jaw_extra_px": 14}),
            ("facial_alpha_tear_4px", {"yaw_px": 12, "ponytail_swing_px": 26, "facial_tear_4px": True}),
            ("one_sided_frozen_eye", {"yaw_px": 12, "ponytail_swing_px": 26, "freeze_right_eye": True}),
        ]
        true_positives = 0
        for label, kw in planted_defects:
            bad_r = self.dir / f"defect_{label}.png"
            write_rgba_png(bad_r, w, h, build_asymmetric_character_frame(w, h, **kw))
            rc_def, rep_def = run_vd(
                "--neutral", str(neutral_p), "--left", str(left_p), "--right", str(bad_r),
                "--asymmetry-threshold", "0.50", "--strict",
            )
            with patch.object(visual_diff, "_np", None):
                rc_std, rep_std = run_vd(
                    "--neutral", str(neutral_p), "--left", str(left_p), "--right", str(bad_r),
                    "--asymmetry-threshold", "0.50", "--strict",
                )
            self.assertEqual(rep_def, rep_std, label)
            if rc_def == 1 and not rep_def["ok"]:
                true_positives += 1
        tpr = true_positives / len(planted_defects)
        self.assertEqual(tpr, 1.0)

    def test_4k_20x20_facial_defect_caught_and_self_test_blocks_bad_profile(self) -> None:
        w, h = 4096, 4096
        buf_n = bytearray(w * h * 4)
        draw_rect(buf_n, w, h, 1024, 600, 2048, 3000, (235, 205, 190, 255))
        draw_rect(buf_n, w, h, 1526, 1546, 20, 20, (25, 30, 45, 255))
        draw_rect(buf_n, w, h, 2550, 1546, 20, 20, (25, 30, 45, 255))
        draw_rect(buf_n, w, h, 2038, 2010, 20, 20, (180, 60, 70, 255))

        buf_l = bytearray(buf_n)
        draw_rect(buf_l, w, h, 1526, 1546, 20, 20, (235, 205, 190, 255))
        draw_rect(buf_l, w, h, 1506, 1546, 20, 20, (25, 30, 45, 255))

        buf_r_bad = bytearray(buf_n)
        draw_rect(buf_r_bad, w, h, 2550, 1546, 20, 20, (235, 205, 190, 255))
        draw_rect(buf_r_bad, w, h, 2615, 1546, 20, 20, (25, 30, 45, 255))

        pn = self.dir / "n4k.png"
        pl = self.dir / "l4k.png"
        pr = self.dir / "r4k.png"
        write_rgba_png(pn, w, h, buf_n)
        write_rgba_png(pl, w, h, buf_l)
        write_rgba_png(pr, w, h, buf_r_bad)

        rc, rep = run_vd("--neutral", str(pn), "--left", str(pl), "--right", str(pr), "--strict")
        self.assertEqual(rc, 1)
        self.assertEqual(rep["iod_source"], "canvas_fallback")
        self.assertEqual(rep["iod"], 1024.0)
        codes = {w_item["code"] for w_item in rep["warnings"]}
        self.assertTrue({"core_asymmetry_exceeded", "facial_roi_drift"} & codes)

        blank_a = self.dir / "blank_a.png"
        blank_b = self.dir / "blank_b.png"
        write_rgba_png(blank_a, 128, 128, bytearray(128 * 128 * 4))
        write_rgba_png(blank_b, 128, 128, bytearray(128 * 128 * 4))
        bad_prof = self.dir / "refused_profile.json"
        rc_refused, rep_refused = run_vd(
            "--frames", str(blank_a), str(blank_b),
            "--profile", str(bad_prof),
            "--record-feedback", "false_positive",
            "--pose-id", "blank_tamper",
        )
        self.assertEqual(rc_refused, 2)
        self.assertFalse(bad_prof.exists())
        self.assertIn("self-test gate failed", rep_refused["errors"][0])

    def test_false_pass_pinned_before_closing_neutral_and_corrupt_jsonl_resilience(self) -> None:
        w, h = 256, 256
        f0 = self.dir / "f0.png"
        f1 = self.dir / "f1.png"
        write_rgba_png(f0, w, h, build_asymmetric_character_frame(w, h, yaw_px=0))
        write_rgba_png(f1, w, h, build_asymmetric_character_frame(w, h, yaw_px=10))

        sdir = self.dir / ".rig-atelier"
        sdir.mkdir()
        ledger = sdir / "qa_ledger.jsonl"
        valid_lines = [json.dumps({"ts": i, "tool": "seed"}) for i in range(505)]
        corrupt_tail = (
            "\n{\"corrupt_nan\": NaN}"
            "\n{\"corrupt_inf\": Infinity}"
            "\n{\"corrupt_ninf\": -Infinity}"
            "\n{\"overflow\": 1e999}"
            "\n{corrupt_truncated_json\n"
        )
        ledger.write_text("\n".join(valid_lines) + corrupt_tail, encoding="utf-8")

        pose_str = json.dumps({"ParamAngleX": 23.5, "ParamMouthOpenY": 0.42})
        rc, rep = run_vd(
            "--frames", str(f0), str(f1),
            "--record-feedback", "false_pass",
            "--pose-id", "lip_seal_oblique",
            "--pose-json", pose_str,
        )
        self.assertEqual(rc, 0, rep)
        surviving = [json.loads(line) for line in ledger.read_text("utf-8").splitlines()]
        self.assertEqual(len(surviving), 500)
        self.assertEqual(surviving[-1]["verdict"], "false_pass")
        self.assertEqual(surviving[-1]["pose_id"], "lip_seal_oblique")

        inv_path = self.dir / "inv.json"
        bounds = {pid: [lo, hi] for pid, (lo, _, hi) in plan_poses.DEFAULT_RANGES.items() if pid != "ParamCheek"}
        defaults = {pid: base for pid, (_, base, _) in plan_poses.DEFAULT_RANGES.items() if pid != "ParamCheek"}
        inv_path.write_text(json.dumps({"bounds": bounds, "defaults": defaults}), encoding="utf-8")

        unprof_out = self.dir / "poses_default.json"
        prof_out = self.dir / "poses_profiled.json"
        prof_path = sdir / "qa_profile.json"

        with patch.object(plan_poses.sys, "argv", ["plan_poses", str(inv_path), "--out", str(unprof_out)]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(plan_poses.main(), 0)
        default_frames = json.loads(unprof_out.read_text("utf-8"))
        self.assertTrue(24 <= len(default_frames) <= 32)
        self.assertEqual(default_frames[0], default_frames[-1])

        with patch.object(plan_poses.sys, "argv", [
            "plan_poses", str(inv_path), "--profile", str(prof_path), "--out", str(prof_out)
        ]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(plan_poses.main(), 0)
        prof_frames = json.loads(prof_out.read_text("utf-8"))
        self.assertEqual(prof_frames[0], prof_frames[-1])
        self.assertEqual(len(prof_frames), len(default_frames) + 1)
        self.assertAlmostEqual(prof_frames[-2]["ParamAngleX"], 23.5)
        self.assertAlmostEqual(prof_frames[-2]["ParamMouthOpenY"], 0.42)

    def test_iod_resolution_order_profile_over_psd_over_canvas(self) -> None:
        from test_psd_preflight import build_psd

        w, h = 256, 256
        psd_path = self.dir / "char.psd"
        psd_path.write_bytes(build_psd(w, h, layers=[
            {"name": "Eye_R", "left": 70, "top": 80, "right": 90, "bottom": 100},
            {"name": "Eye_L", "left": 170, "top": 80, "right": 190, "bottom": 100},
            {"name": "Mouth", "left": 110, "top": 140, "right": 150, "bottom": 160},
        ]))
        f0 = self.dir / "a.png"
        f1 = self.dir / "b.png"
        write_rgba_png(f0, w, h, build_asymmetric_character_frame(w, h, yaw_px=0))
        write_rgba_png(f1, w, h, build_asymmetric_character_frame(w, h, yaw_px=6))

        _, rep_canvas = run_vd("--frames", str(f0), str(f1))
        self.assertEqual(rep_canvas["iod_source"], "canvas_fallback")
        self.assertEqual(rep_canvas["iod"], 64.0)

        _, rep_psd = run_vd("--frames", str(f0), str(f1), "--psd", str(psd_path))
        self.assertEqual(rep_psd["iod_source"], "psd")
        self.assertEqual(rep_psd["iod"], 100.0)

        prof = self.dir / "custom_prof.json"
        prof.write_text(json.dumps({"eye_centroids": {"left": [60.0, 90.0], "right": [180.0, 90.0]}}), encoding="utf-8")
        _, rep_prof = run_vd("--frames", str(f0), str(f1), "--psd", str(psd_path), "--profile", str(prof))
        self.assertEqual(rep_prof["iod_source"], "profile")
        self.assertEqual(rep_prof["iod"], 120.0)

    def test_failed_feedback_never_creates_state_dir_and_craft_remediation_and_git_clean(self) -> None:
        import subprocess

        clean_ws = self.dir / "unpolluted_ws"
        clean_ws.mkdir()
        fa = clean_ws / "fa.png"
        fb = clean_ws / "fb.png"
        write_rgba_png(fa, 128, 128, bytearray(128 * 128 * 4))
        write_rgba_png(fb, 128, 128, bytearray(128 * 128 * 4))

        rc_bad_box, rep_bad_box = run_vd(
            "--frames", str(fa), str(fb),
            "--record-feedback", "false_positive",
            "--pose-id", "bad_box_case",
            "--asymmetric-box", "not_a_box",
        )
        self.assertEqual(rc_bad_box, 2)
        self.assertFalse((clean_ws / ".rig-atelier").exists())
        self.assertEqual(len(rep_bad_box["craft_remediation"].splitlines()), 2)

        rc_bad_pose, _ = run_vd(
            "--frames", str(fa), str(fb),
            "--record-feedback", "false_pass",
            "--pose-id", "bad_pose_case",
            "--pose-json", "{invalid_json",
        )
        self.assertEqual(rc_bad_pose, 2)
        self.assertFalse((clean_ws / ".rig-atelier").exists())

        rc_self_fail, _ = run_vd(
            "--frames", str(fa), str(fb),
            "--record-feedback", "false_positive",
            "--pose-id", "blank_self_test_fail",
        )
        self.assertEqual(rc_self_fail, 2)
        self.assertFalse((clean_ws / ".rig-atelier").exists())

        _, rep_warn = run_vd("--frames", str(fa), str(fb))
        self.assertTrue(rep_warn["warnings"])
        for w_item in rep_warn["warnings"]:
            self.assertIn("craft_remediation", w_item)
            self.assertEqual(len(w_item["craft_remediation"].splitlines()), 2)

        git_ws = self.dir / "git_user_repo"
        git_ws.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=git_ws, check=True)
        ga = git_ws / "n.png"
        gb = git_ws / "m.png"
        write_rgba_png(ga, 256, 256, build_asymmetric_character_frame(256, 256, yaw_px=0))
        write_rgba_png(gb, 256, 256, build_asymmetric_character_frame(256, 256, yaw_px=8))
        subprocess.run(["git", "add", "n.png", "m.png"], cwd=git_ws, check=True)
        subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "init"], cwd=git_ws, check=True)
        rc_ok, _ = run_vd(
            "--frames", str(ga), str(gb),
            "--record-feedback", "true_defect",
            "--pose-id", "git_clean_check",
        )
        self.assertEqual(rc_ok, 0)
        self.assertTrue((git_ws / ".rig-atelier" / ".gitignore").is_file())
        untracked = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=git_ws, capture_output=True, text=True, check=True,
        ).stdout.strip()
        self.assertEqual(untracked, "")


if __name__ == "__main__":
    unittest.main()

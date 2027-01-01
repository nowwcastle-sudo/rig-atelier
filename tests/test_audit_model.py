"""Comprehensive offline tests for audit_model.py (.moc3 binary, defensive schemas, VBridger, security)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import struct

ROOT = Path(__file__).resolve().parents[1] / "plugin" / "skills" / "live2d-pro-rig"
SCRIPT_PATH = ROOT / "scripts" / "audit_model.py"


def _load_audit_model():
    spec = importlib.util.spec_from_file_location("audit_model", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


audit_model = _load_audit_model()


def dump_json(path: Path, obj: object) -> None:
    path.write_text(json.dumps(obj), encoding="utf-8")


def png_header(width: int, height: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", width, height)


def build_moc3(
    *,
    magic: bytes = b"MOC3",
    version: int = 4,
    endian_flag: int = 0,
    counts: tuple[int, int, int, int, int, int] = (2, 4, 2, 1, 8, 12),
    canvas: tuple[float, float, float, float, float, int] = (1000.0, 0.5, 0.5, 2.0, 2.0, 0),
    count_info_off: int | None = None,
    canvas_info_off: int | None = None,
    total_size: int | None = None,
) -> bytes:
    endian = "<" if endian_flag == 0 else ">"
    c_off = 0x50 if count_info_off is None else count_info_off
    v_off = 0x70 if canvas_info_off is None else canvas_info_off
    size = max(0x90, c_off + 24, v_off + 21) if total_size is None else total_size
    buf = bytearray(size)
    buf[0:4] = magic[:4]
    buf[4] = version & 0xFF
    buf[5] = endian_flag & 0xFF
    if size >= 0x48:
        struct.pack_into(f"{endian}II", buf, 0x40, c_off, v_off)
    if 0 <= c_off and c_off + 24 <= size:
        struct.pack_into(f"{endian}6I", buf, c_off, *counts)
    if 0 <= v_off and v_off + 21 <= size:
        struct.pack_into(f"{endian}5fB", buf, v_off, *canvas)
    return bytes(buf)


def run_main_capture(argv: list[str]) -> tuple[int, dict, str]:
    out = io.StringIO()
    err = io.StringIO()
    with patch.object(sys, "argv", ["audit_model.py", *argv]):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = audit_model.main()
    return code, json.loads(out.getvalue()), err.getvalue()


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


class TestMoc3BinaryParser(unittest.TestCase):
    def setUp(self):
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"moc3_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def test_valid_versions_little_and_big_endian(self):
        expected_labels = {
            1: "3.00",
            2: "3.03",
            3: "4.00",
            4: "4.02",
            5: "5.00+",
        }
        for ver, label in expected_labels.items():
            for endian_flag, endian_name in ((0, "little"), (1, "big")):
                moc = self.dir / f"v{ver}_{endian_flag}.moc3"
                moc.write_bytes(build_moc3(version=ver, endian_flag=endian_flag))
                parsed = audit_model.parse_moc3(moc)
                self.assertEqual(parsed["version"], ver)
                self.assertEqual(parsed["version_label"], label)
                self.assertEqual(parsed["endian"], endian_name)
                self.assertEqual(parsed["counts"]["art_meshes"], 8)
                self.assertEqual(parsed["counts"]["parameters"], 12)
                self.assertAlmostEqual(parsed["canvas"]["pixels_per_unit"], 1000.0)
                self.assertAlmostEqual(parsed["canvas"]["width"], 2.0)

    def test_unknown_future_version_emits_review_not_error(self):
        moc = self.dir / "future.moc3"
        moc.write_bytes(build_moc3(version=7, endian_flag=0))
        (self.dir / "tex.png").write_bytes(png_header(1024, 1024))
        model = self.dir / "future.model3.json"
        dump_json(model, {"FileReferences": {"Moc": "future.moc3", "Textures": ["tex.png"]}})

        result = audit_model.audit(model, use_vts=False)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["moc3"]["version_label"], "unknown_v7")
        self.assertIn({"kind": "unknown_moc3_version", "version": 7}, result["review"])

    def test_invalid_moc3_variants_raise_and_exit_2(self):
        bad_cases = [
            ("too_short_4", b"MOC3"),
            ("too_short_64", b"MOC3\x04\x00" + b"\x00" * 58),
            ("too_short_71", b"MOC3\x04\x00" + b"\x00" * 65),
            ("bad_magic", build_moc3(magic=b"NOPE")),
            ("version_0", build_moc3(version=0)),
            ("bad_endian", build_moc3(endian_flag=2)),
            ("count_off_under_64", build_moc3(count_info_off=32)),
            ("count_off_oob", build_moc3(count_info_off=0x80, total_size=0x90)),
            ("canvas_off_under_64", build_moc3(canvas_info_off=60)),
            ("canvas_off_oob", build_moc3(canvas_info_off=0x80, total_size=0x90)),
            ("ppu_zero", build_moc3(canvas=(0.0, 0.5, 0.5, 2.0, 2.0, 0))),
            ("neg_width", build_moc3(canvas=(1000.0, 0.5, 0.5, -1.0, 2.0, 0))),
            ("neg_height", build_moc3(canvas=(1000.0, 0.5, 0.5, 2.0, -0.5, 0))),
            ("nan_canvas", build_moc3(canvas=(float("nan"), 0.5, 0.5, 2.0, 2.0, 0))),
            ("inf_canvas", build_moc3(canvas=(float("inf"), 0.5, 0.5, 2.0, 2.0, 0))),
        ]
        (self.dir / "tex.png").write_bytes(png_header(512, 512))
        moc = self.dir / "bad_case.moc3"
        model = self.dir / "bad_case.model3.json"
        dump_json(model, {"FileReferences": {"Moc": moc.name, "Textures": ["tex.png"]}})
        for name, payload in bad_cases:
            with self.subTest(case=name):
                moc.write_bytes(payload)
                with self.assertRaises(ValueError):
                    audit_model.parse_moc3(moc)
                code, out_json, stderr = run_main_capture([str(model), "--no-vts"])
                self.assertEqual(code, 2)
                self.assertEqual(stderr, "")
                self.assertTrue(out_json["errors"])
                self.assertIsNone(out_json["moc3"])


class TestDefensiveSchemasAndFuzz(unittest.TestCase):
    def setUp(self):
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"fuzz_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "A.moc3").write_bytes(build_moc3())
        (self.dir / "tex.png").write_bytes(png_header(1024, 1024))

    def test_hostile_malformed_json_fuzzing_never_crashes(self):
        hostile_models = [
            {},
            {"FileReferences": None},
            {"FileReferences": "broken"},
            {"FileReferences": {"Moc": None, "Textures": None}},
            {"FileReferences": {"Moc": 123, "Textures": "tex.png"}},
            {"FileReferences": {"Moc": "A.moc3", "Textures": []}},
            {"FileReferences": {"Moc": "A.moc3", "Textures": [None, 42, ""]}},
            {
                "FileReferences": {"Moc": "A.moc3", "Textures": ["tex.png"], "Expressions": "bad", "Motions": []},
                "Groups": None,
            },
            {
                "FileReferences": {
                    "Moc": "A.moc3",
                    "Textures": ["tex.png"],
                    "Expressions": [123, {"File": 99}],
                    "Motions": {"Idle": "not_list", "Tap": [123, {"File": None, "Sound": 5}]},
                    "DisplayInfo": 123,
                    "Physics": [],
                    "Pose": 42,
                },
                "Groups": ["not_dict", {"Target": 5}, {"Target": "Parameter", "Name": None, "Ids": "bad"}],
            },
        ]
        hostile_model = self.dir / "hostile.model3.json"
        for idx, payload in enumerate(hostile_models):
            with self.subTest(idx=idx):
                dump_json(hostile_model, payload)
                code, out_json, stderr = run_main_capture([str(hostile_model), "--no-vts"])
                self.assertEqual(code, 2)
                self.assertEqual(stderr, "")
                self.assertTrue(out_json["errors"])

    def test_hostile_linked_json_files_never_crash(self):
        model = self.dir / "bad_links.model3.json"
        dump_json(model, {
            "FileReferences": {
                "Moc": "A.moc3",
                "Textures": ["tex.png"],
                "DisplayInfo": "bad.cdi3.json",
                "Physics": "bad.physics3.json",
                "Expressions": [{"File": "bad.exp3.json"}],
                "Motions": {"Idle": [{"File": "bad.motion3.json"}]},
            }
        })
        dump_json(self.dir / "bad.cdi3.json", {"Parameters": [123, {}, {"Id": 456}]})
        dump_json(self.dir / "bad.physics3.json", {
            "Meta": None,
            "PhysicsSettings": [
                "bad_group",
                {
                    "Id": 99,
                    "Input": [123, {"Source": None}, {"Source": {"Id": 1}}],
                    "Output": [123, {"Destination": {"Id": ""}}],
                    "Vertices": None,
                },
            ],
        })
        dump_json(self.dir / "bad.exp3.json", {"Parameters": [123, {"Id": "ParamAngleX", "Blend": 5}]})
        dump_json(self.dir / "bad.motion3.json", {
            "Curves": [123, {"Target": 9}, {"Target": "Parameter", "Id": None}],
        })
        dump_json(self.dir / "bad_links.vtube.json", {
            "FileReferences": {"Model": "bad_links.model3.json"},
            "ParameterSettings": [123, {"OutputLive2D": 5, "Input": 9}],
            "Hotkeys": [123, {"File": 7, "IsActive": True}],
        })

        code, out_json, stderr = run_main_capture([str(model)])
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "")
        self.assertGreaterEqual(len(out_json["errors"]), 8)

    def test_nan_inf_duplicate_keys_and_cli_stdout_json_on_exit_2(self):
        p = self.dir / "bad_json.model3.json"
        for name, raw in [
            ("nan.model3.json", '{"FileReferences": {"Moc": "A.moc3"}, "x": NaN}'),
            ("inf.model3.json", '{"FileReferences": {"Moc": "A.moc3"}, "x": Infinity}'),
            ("overflow.model3.json", '{"FileReferences": {"Moc": "A.moc3"}, "x": 1e999}'),
            ("dup.model3.json", '{"a": 1, "a": 2}'),
            ("arr.model3.json", "[]"),
            ("badutf8.model3.json", None),
        ]:
            with self.subTest(name=name):
                if raw is None:
                    p.write_bytes(b"\xff\xfe{")
                else:
                    p.write_text(raw, encoding="utf-8")
                with self.assertRaises(ValueError):
                    audit_model.read(p)
                code, parsed, stderr = run_main_capture([str(p)])
                self.assertEqual(code, 2)
                self.assertEqual(stderr, "")
                self.assertTrue(parsed["errors"])

        nan_p = self.dir / "nan.model3.json"
        nan_p.write_text('{"FileReferences": {"Moc": "A.moc3"}, "x": NaN}', encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT_PATH), str(nan_p)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stderr, "")
        self.assertTrue(json.loads(proc.stdout)["errors"])

    def test_size_caps_enforced(self):
        model = self.dir / "cap.model3.json"
        dump_json(model, {"FileReferences": {"Moc": "A.moc3", "Textures": ["tex.png"]}})
        with patch.object(audit_model, "MAX_JSON_BYTES", 16):
            with self.assertRaises(ValueError):
                audit_model.read(model)
        with patch.object(audit_model, "MAX_MOC3_BYTES", 64):
            with self.assertRaises(ValueError):
                audit_model.parse_moc3(self.dir / "A.moc3")


class TestModelPackageAndVBridger(unittest.TestCase):
    def setUp(self):
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"pkg_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.spec = self.dir / "A.model3.json"
        (self.dir / "A.moc3").write_bytes(build_moc3())
        (self.dir / "a.png").write_bytes(png_header(2048, 4096))
        self.refs = {
            "Moc": "A.moc3",
            "Textures": ["a.png"],
            "Expressions": [{"File": "smile.exp3.json"}],
            "Motions": {"Idle": [{"File": "hi.motion3.json"}]},
        }
        dump_json(self.spec, {"FileReferences": self.refs})
        dump_json(self.dir / "smile.exp3.json", {
            "Parameters": [{"Id": "Jaw", "Value": 0.4, "Blend": "Overwrite"}]
        })
        dump_json(self.dir / "hi.motion3.json", {
            "Curves": [{"Target": "Parameter", "Id": "Jaw"}],
            "FadeOutTime": 0.5,
        })
        self.vts = {
            "FileReferences": {"Model": self.spec.name, "Icon": "a.png"},
            "ParameterSettings": [{"Input": "MouthOpen", "OutputLive2D": "Jaw"}],
            "Hotkeys": [{"File": "smile.exp3.json"}, {"File": "hi.motion3.json"}],
        }
        dump_json(self.dir / "A.vtube.json", self.vts)

    def test_texture_thresholds(self):
        clean = audit_model.audit(self.spec)
        self.assertEqual(clean["errors"], [])
        self.assertEqual([x["kind"] for x in clean["review"]], ["expression_override", "motion_overlap"])
        self.assertEqual(clean["texture_sizes"], {"a.png": [2048, 4096]})

        (self.dir / "big.png").write_bytes(png_header(8192, 4096))
        (self.dir / "npot.png").write_bytes(png_header(300, 300))
        self.refs["Textures"] = ["big.png", "npot.png"]
        dump_json(self.spec, {"FileReferences": self.refs})
        res = audit_model.audit(self.spec)
        self.assertIn({"kind": "oversized_texture", "file": "big.png", "size": [8192, 4096]}, res["review"])
        self.assertIn({"kind": "non_pot_texture", "file": "npot.png", "size": [300, 300]}, res["review"])

    def test_vbridger_coverage_across_sources_and_cheek_alias(self):
        self.refs["DisplayInfo"] = "A.cdi3.json"
        self.refs["Physics"] = "A.physics3.json"
        dump_json(self.dir / "A.cdi3.json", {
            "Parameters": [{"Id": "ParamAngleX"}, {"Id": "ParamAngleY"}, {"Id": "ParamAngleZ"}]
        })
        dump_json(self.dir / "A.physics3.json", {
            "PhysicsSettings": [{
                "Input": [{"Source": {"Id": "ParamBrowLY"}}],
                "Output": [{"Destination": {"Id": "ParamBrowRY"}}],
            }]
        })
        dump_json(self.dir / "smile.exp3.json", {
            "Parameters": [{"Id": "ParamMouthPucker", "Value": 0.5, "Blend": "Add"}]
        })
        dump_json(self.dir / "hi.motion3.json", {
            "Curves": [{"Target": "Parameter", "Id": "ParamJawOpen"}]
        })
        self.vts["ParameterSettings"].append({"Input": "Cheek", "OutputLive2D": "ParamCheek"})
        dump_json(self.dir / "A.vtube.json", self.vts)
        dump_json(self.spec, {
            "FileReferences": self.refs,
            "Groups": [{"Target": "Parameter", "Name": "Eye", "Ids": ["ParamEyeBallX"]}],
        })

        vb = audit_model.audit(self.spec)["vbridger"]
        self.assertEqual(vb["core_axes_total"], 12)
        self.assertEqual(
            set(vb["present_axes"]),
            {
                "ParamAngleX", "ParamAngleY", "ParamAngleZ",
                "ParamBrowLY", "ParamBrowRY", "ParamMouthPucker",
                "ParamJawOpen", "ParamCheek", "ParamEyeBallX",
            },
        )
        self.assertEqual(
            vb["missing_core_axes"],
            ["ParamMouthFunnel", "ParamMouthShrug", "ParamEyeBallY"],
        )
        self.assertAlmostEqual(vb["coverage_ratio"], 0.75)

    def test_vts_only_does_not_hide_model_deletions(self):
        old = audit_model.audit(self.spec)
        self.refs.pop("Motions")
        self.refs.pop("Expressions")
        dump_json(self.spec, {"FileReferences": self.refs})
        new = audit_model.audit(self.spec)
        delta = audit_model.differences(old, new)["missing_from_new"]
        self.assertEqual(delta["declared_expressions"], ["smile.exp3.json"])
        self.assertEqual(delta["declared_motions"], ["hi.motion3.json"])
        self.assertEqual(new["expressions"], old["expressions"])
        self.assertEqual(new["motions"], old["motions"])

    def test_differences_and_before_cli(self):
        old = audit_model.audit(self.spec)
        old_path = self.dir / "old.model3.json"
        dump_json(old_path, {"FileReferences": dict(self.refs)})
        old_vts = dict(self.vts)
        old_vts["FileReferences"] = {"Model": old_path.name, "Icon": "a.png"}
        dump_json(self.dir / "old.vtube.json", old_vts)

        (self.dir / "A.vtube.json").unlink()
        dump_json(self.dir / "hi.motion3.json", {"Curves": []})

        new_same_desc = audit_model.audit(self.spec)
        delta_same = audit_model.differences(old, new_same_desc)
        self.assertFalse(delta_same["descriptor_changed"])
        self.assertEqual(delta_same["missing_from_new"]["files"], ["A.vtube.json"])
        self.assertEqual(delta_same["modified_files"], ["hi.motion3.json"])
        self.assertEqual(delta_same["removed_root_fades"], {"hi.motion3.json": ["FadeOutTime"]})

        dump_json(self.spec, {"FileReferences": self.refs, "Groups": []})
        new_diff_desc = audit_model.audit(self.spec)
        self.assertTrue(audit_model.differences(old, new_diff_desc)["descriptor_changed"])

        code, out_json, _ = run_main_capture([str(self.spec), "--before", str(old_path), "--no-vts"])
        self.assertEqual(code, 0)
        self.assertIn("comparison", out_json)
        self.assertNotIn({"kind": "vts_not_checked"}, out_json["review"])

        missing_before = self.dir / "does_not_exist.model3.json"
        code2, out_json2, stderr2 = run_main_capture([str(self.spec), "--before", str(missing_before)])
        self.assertEqual(code2, 2)
        self.assertEqual(stderr2, "")
        self.assertTrue(out_json2["baseline_errors"])
        self.assertTrue(out_json2["errors"])

    def test_physics_order_and_vts_validation(self):
        self.refs["Physics"] = "p.json"
        dump_json(self.spec, {"FileReferences": self.refs})
        dump_json(self.dir / "p.json", {
            "PhysicsSettings": [
                {"Input": [{"Source": {"Id": "A"}}], "Output": [{"Destination": {"Id": "B"}}]},
                {"Input": [{"Source": {"Id": "A"}}], "Output": [{"Destination": {"Id": "C"}}]},
                {"Input": [], "Output": [{"Destination": {"Id": "A"}}]},
            ]
        })
        kinds = [r["kind"] for r in audit_model.audit(self.spec)["review"]]
        self.assertEqual(kinds.count("later_physics_input"), 2)
        self.assertNotIn("multiple_writers", kinds)

        for cfg in [None, {"Model": "missing.model3.json"}, {"Model": False}, {"IdleAnimation": 5}]:
            dump_json(self.dir / "A.vtube.json", {"FileReferences": cfg})
            self.assertTrue(audit_model.audit(self.spec)["errors"])

    def test_clipping_mask_cap_cubism53_and_cdi3_parity(self):
        moc_53 = bytearray(256)
        moc_53[0:4] = b"MOC3"
        moc_53[4] = 5
        moc_53[5] = 0
        c_off, v_off = 0x50, 0xB0
        struct.pack_into("<II", moc_53, 0x40, c_off, v_off)
        struct.pack_into("<6I", moc_53, c_off, 2, 4, 2, 1, 8, 3)
        struct.pack_into("<I", moc_53, c_off + 17 * 4, 42)
        struct.pack_into("<II", moc_53, c_off + 20 * 4, 2, 1)
        struct.pack_into("<5fB", moc_53, v_off, 1000.0, 0.5, 0.5, 2.0, 2.0, 0)
        (self.dir / "A.moc3").write_bytes(bytes(moc_53))

        self.refs["DisplayInfo"] = "A.cdi3.json"
        dump_json(self.dir / "A.cdi3.json", {
            "Parameters": [{"Id": "Jaw"}, {"Id": "ParamAngleX"}],
            "Parts": [{"Id": "PartFace"}],
        })
        dump_json(self.dir / "smile.exp3.json", {
            "Parameters": [{"Id": "Jaw", "Value": 0.4, "Blend": "Overlay"}],
        })
        self.vts["ParameterSettings"] = [{"Input": "", "OutputLive2D": "ParamHiddenVts"}]
        dump_json(self.dir / "A.vtube.json", self.vts)
        dump_json(self.spec, {"FileReferences": self.refs, "Offscreen": [{"Id": "Off0"}]})

        res = audit_model.audit(self.spec)
        self.assertEqual(res["errors"], [])
        by_kind = {item["kind"]: item for item in res["review"]}
        self.assertIn("clipping_mask_cap_exceeded", by_kind)
        self.assertEqual(by_kind["clipping_mask_cap_exceeded"]["mask_count"], 42)
        self.assertIn("cubism53_runtime_incompatibility", by_kind)
        self.assertIn("offscreen_drawing", by_kind["cubism53_runtime_incompatibility"]["features"])
        self.assertIn("expression_blend:Overlay", by_kind["cubism53_runtime_incompatibility"]["features"])
        self.assertIn("cdi3_parameter_count_mismatch", by_kind)
        self.assertIn("cdi3_part_count_mismatch", by_kind)
        self.assertIn("absent_from_display_info", by_kind)
        self.assertIn("ParamHiddenVts", by_kind["absent_from_display_info"]["ids"])


class TestSecurityPathContainment(unittest.TestCase):
    def setUp(self):
        assert _MOD_DIR is not None
        self.base = _MOD_DIR / f"sec_{self._testMethodName}"
        self.base.mkdir(parents=True, exist_ok=True)
        self.pkg = self.base / "pkg"
        self.outside = self.base / "outside"
        self.pkg.mkdir()
        self.outside.mkdir()
        (self.pkg / "a.png").write_bytes(png_header(64, 64))
        (self.pkg / "A.moc3").write_bytes(build_moc3())
        dump_json(self.pkg / "valid.model3.json", {"FileReferences": {"Moc": "A.moc3", "Textures": ["a.png"]}})
        (self.outside / "secret.png").write_bytes(png_header(64, 64))
        (self.outside / "secret.model3.json").write_text(
            json.dumps({"FileReferences": {"Moc": "A.moc3", "Textures": ["a.png"]}}),
            encoding="utf-8",
        )
        nested = self.outside / "sub"
        nested.mkdir()
        (nested / "A.moc3").write_bytes(build_moc3())
        (nested / "a.png").write_bytes(png_header(64, 64))
        dump_json(nested / "avatar.model3.json", {"FileReferences": {"Moc": "A.moc3", "Textures": ["a.png"]}})

    def test_traversal_anchors_and_case_exactness(self):
        for bad in ("../outside/secret.png", r"C:\Windows\test", "//server/x", r"\drive", "x:part", "/etc/passwd", "a.png "):
            with self.assertRaises(ValueError):
                audit_model.inside(self.pkg, bad)
        with self.assertRaises(ValueError):
            audit_model.inside(self.pkg, "A.PNG")
        resolved = audit_model.inside(self.pkg, "a.png")
        self.assertEqual(resolved, (self.pkg / "a.png").resolve())

    @unittest.skipUnless(sys.platform == "win32", "NTFS junctions are Windows-specific")
    def test_ntfs_junction_workspace_allowed_and_internal_or_leaf_rejected(self):
        nested = self.outside / "sub"
        dump_json(nested / "avatar.vtube.json", {
            "FileReferences": {"Model": "avatar.model3.json", "Icon": "a.png"},
        })

        junc_inside = self.pkg / "junc_dir"
        junc_parent = self.base / "workspace_junc"
        junc_leaf_model = self.base / "leaf_junc.model3.json"
        pairs = (
            (junc_inside, self.outside),
            (junc_parent, self.outside),
            (junc_leaf_model, self.outside),
        )
        mklinks = " && ".join(f'mklink /J "{link}" "{target}"' for link, target in pairs)
        proc = subprocess.run(mklinks, shell=True, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for link, _ in pairs:
            self.addCleanup(lambda p=link: os.rmdir(p) if p.exists() else None)

        nested_model = junc_parent / "sub" / "avatar.model3.json"
        code_ok, out_ok, stderr_ok = run_main_capture([str(nested_model), "--before", str(nested_model)])
        self.assertEqual(code_ok, 0, out_ok)
        self.assertEqual(stderr_ok, "")
        self.assertEqual(out_ok["errors"], [])
        self.assertTrue(out_ok["vts"])
        self.assertIn("comparison", out_ok)
        self.assertEqual(audit_model.inside(junc_parent / "sub", "a.png"), (nested / "a.png").resolve())

        with patch.object(Path, "is_junction", None, create=True):
            code_311, out_311, _ = run_main_capture([str(nested_model), "--no-vts"])
            self.assertEqual(code_311, 0, out_311)

        with self.assertRaises(ValueError):
            audit_model.inside(self.pkg, "junc_dir/secret.png")
        with patch.object(Path, "is_junction", None, create=True):
            with self.assertRaises(ValueError):
                audit_model.inside(self.pkg, "junc_dir/secret.png")

        bad_pkg_model = self.pkg / "internal_junc.model3.json"
        dump_json(bad_pkg_model, {"FileReferences": {"Moc": "A.moc3", "Textures": ["junc_dir/secret.png"]}})
        code_int, out_int, _ = run_main_capture([str(bad_pkg_model), "--no-vts"])
        self.assertEqual(code_int, 2)
        self.assertTrue(out_int["errors"])

        dir_model = self.base / "dir_as_file.model3.json"
        dir_model.mkdir()
        for bad_target in (junc_parent, junc_leaf_model, dir_model):
            code_bad, out_bad, stderr_bad = run_main_capture([str(bad_target), "--no-vts"])
            self.assertEqual(code_bad, 2)
            self.assertEqual(stderr_bad, "")
            self.assertTrue(out_bad["errors"])

        with patch.object(Path, "is_junction", None, create=True):
            code_leaf_311, out_leaf_311, _ = run_main_capture([str(junc_leaf_model), "--no-vts"])
            self.assertEqual(code_leaf_311, 2)
            self.assertTrue(out_leaf_311["errors"])

        code_before, out_before, stderr_before = run_main_capture([
            str(self.pkg / "valid.model3.json"),
            "--no-vts",
            "--before",
            str(junc_leaf_model),
        ])
        self.assertEqual(code_before, 2)
        self.assertEqual(stderr_before, "")
        self.assertTrue(out_before["baseline_errors"])
        self.assertTrue(out_before["errors"])

    def test_symlink_workspace_allowed_and_package_or_leaf_rejected_when_supported(self):
        link_file = self.pkg / "link.png"
        ws_sym = self.base / "ws_sym"
        link_model = self.base / "link.model3.json"
        broken_model = self.base / "broken.model3.json"
        dir_sym_model = self.base / "dir_sym.model3.json"
        nested_avatar = self.outside / "sub" / "avatar.model3.json"
        try:
            os.symlink(self.outside / "secret.png", link_file)
            os.symlink(self.outside, ws_sym, target_is_directory=True)
            os.symlink(nested_avatar, link_model)
            os.symlink(self.outside / "does_not_exist.model3.json", broken_model)
            os.symlink(self.outside / "sub", dir_sym_model, target_is_directory=True)
        except OSError:
            (self.pkg / "link.png").write_bytes(png_header(64, 64))
            mock_valid = self.outside / "sub" / "mock_link.model3.json"
            mock_valid.write_text(nested_avatar.read_text("utf-8"), encoding="utf-8")
            sym_set = {
                str(link_file),
                str(mock_valid),
                str(broken_model),
                str(self.outside / "sub"),
            }
            orig_is_symlink = Path.is_symlink

            def fake_is_symlink(p: Path) -> bool:
                return str(p) in sym_set or orig_is_symlink(p)

            with patch.object(Path, "is_symlink", fake_is_symlink):
                code_ok, out_ok, stderr_ok = run_main_capture([str(mock_valid), "--no-vts"])
                self.assertEqual(code_ok, 0, out_ok)
                self.assertEqual(stderr_ok, "")
                self.assertEqual(out_ok["errors"], [])

                code_b_ok, out_b_ok, _ = run_main_capture([
                    str(self.pkg / "valid.model3.json"), "--no-vts", "--before", str(mock_valid),
                ])
                self.assertEqual(code_b_ok, 0, out_b_ok)
                self.assertEqual(out_b_ok["errors"], [])

                with self.assertRaises(ValueError):
                    audit_model.inside(self.pkg, "link.png")
                bad_sym_pkg = self.pkg / "internal_sym.model3.json"
                dump_json(bad_sym_pkg, {"FileReferences": {"Moc": "A.moc3", "Textures": ["link.png"]}})
                code_pkg, out_pkg, _ = run_main_capture([str(bad_sym_pkg), "--no-vts"])
                self.assertEqual(code_pkg, 2)
                self.assertTrue(out_pkg["errors"])

                for bad_leaf in (broken_model, self.outside / "sub"):
                    code_bad, out_bad, stderr_bad = run_main_capture([str(bad_leaf), "--no-vts"])
                    self.assertEqual(code_bad, 2)
                    self.assertEqual(stderr_bad, "")
                    self.assertTrue(out_bad["errors"])
            return

        code_ws, out_ws, _ = run_main_capture([str(ws_sym / "sub" / "avatar.model3.json"), "--no-vts"])
        self.assertEqual(code_ws, 0, out_ws)
        self.assertEqual(out_ws["errors"], [])

        code_leaf_ok, out_leaf_ok, _ = run_main_capture([str(link_model), "--no-vts"])
        self.assertEqual(code_leaf_ok, 0, out_leaf_ok)
        self.assertEqual(out_leaf_ok["errors"], [])

        code_before_ok, out_before_ok, _ = run_main_capture([
            str(self.pkg / "valid.model3.json"), "--no-vts", "--before", str(link_model),
        ])
        self.assertEqual(code_before_ok, 0, out_before_ok)
        self.assertEqual(out_before_ok["errors"], [])

        with self.assertRaises(ValueError):
            audit_model.inside(self.pkg, "link.png")
        bad_sym_pkg = self.pkg / "internal_sym.model3.json"
        dump_json(bad_sym_pkg, {"FileReferences": {"Moc": "A.moc3", "Textures": ["link.png"]}})
        code_pkg, out_pkg, _ = run_main_capture([str(bad_sym_pkg), "--no-vts"])
        self.assertEqual(code_pkg, 2)
        self.assertTrue(out_pkg["errors"])

        for bad_leaf in (broken_model, dir_sym_model):
            code, out_json, stderr = run_main_capture([str(bad_leaf), "--no-vts"])
            self.assertEqual(code, 2)
            self.assertEqual(stderr, "")
            self.assertTrue(out_json["errors"])
            self.assertEqual(len(out_json["craft_remediation"].splitlines()), 2)

            code_b, out_b, _ = run_main_capture([
                str(self.pkg / "valid.model3.json"), "--no-vts", "--before", str(bad_leaf),
            ])
            self.assertEqual(code_b, 2)
            self.assertTrue(out_b["baseline_errors"])
            self.assertTrue(out_b["errors"])


if __name__ == "__main__":
    unittest.main()

"""Distribution, hygiene, link, and standalone CLI smoke tests."""
from __future__ import annotations

import functools
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
SKILL = PLUGIN / "skills" / "live2d-pro-rig"

EXPECTED_DESC = (
    "Automated Live2D PSD preflight, .moc3/model3 audit, "
    "Cubism/VTube Studio pose probing, and pixel visual QA."
)
EXPECTED_AUTHOR = {"name": "rig-atelier maintainers"}


def gfm_anchor(heading_text: str, counts: dict[str, int]) -> str:
    # Strip markdown link labels `[text](url)` -> `text`, inline code/emphasis markers
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", heading_text.strip())
    text = re.sub(r"[`*_~]", "", text).lower()
    # Keep Unicode word chars, spaces, and hyphens (strip punctuation)
    cleaned = "".join(ch for ch in text if ch.isalnum() or ch in (" ", "-", "_"))
    slug = cleaned.replace(" ", "-")
    idx = counts.get(slug, 0)
    counts[slug] = idx + 1
    return slug if idx == 0 else f"{slug}-{idx}"


@functools.lru_cache(maxsize=None)
def collect_headings(md_path: Path) -> set[str]:
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    for raw_line in md_path.read_text("utf-8").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", raw_line)
        if m:
            anchors.add(gfm_anchor(m.group(1), counts))
    return anchors


def build_minimal_psd(path: Path, width: int = 4, height: int = 4) -> None:
    # Minimal valid 8-bit RGB PSD with 1 non-empty RGBA layer (raw compression = 0)
    header = struct.pack(">4sH6sHIIHH", b"8BPS", 1, b"\x00" * 6, 4, height, width, 8, 3)
    color_mode_data = struct.pack(">I", 0)
    image_resources = struct.pack(">I", 0)

    pixel_count = width * height
    ch_data = struct.pack(">H", 0) + (b"\xff" * pixel_count)
    ch_len = len(ch_data)
    channels_info = b"".join(struct.pack(">hI", cid, ch_len) for cid in (-1, 0, 1, 2))
    pascal_name = b"\x04Body" + b"\x00" * 3  # 1 + 4 = 5 -> pad to 4-byte boundary (+3)
    extra = struct.pack(">II", 0, 0) + pascal_name
    layer_record = (
        struct.pack(">iiiiH", 0, 0, height, width, 4)
        + channels_info
        + struct.pack(">4s4sBBBB", b"8BIM", b"norm", 255, 0, 0, 0)
        + struct.pack(">I", len(extra))
        + extra
    )
    layer_info = struct.pack(">h", 1) + layer_record + (ch_data * 4)
    if len(layer_info) % 2:
        layer_info += b"\x00"
    layer_mask = struct.pack(">II", 4 + len(layer_info) + 4, len(layer_info)) + layer_info + struct.pack(">I", 0)
    merged_image = struct.pack(">H", 0) + (b"\xff" * (pixel_count * 4))
    path.write_bytes(header + color_mode_data + image_resources + layer_mask + merged_image)


def build_minimal_moc3(path: Path) -> None:
    buf = bytearray(128)
    buf[0:4] = b"MOC3"
    buf[4] = 5  # Cubism 5.00+
    buf[5] = 0  # Little-endian
    count_off = 72
    canvas_off = 96
    struct.pack_into("<II", buf, 0x40, count_off, canvas_off)
    struct.pack_into("<6I", buf, count_off, 1, 1, 0, 0, 1, 2)
    struct.pack_into("<5fB", buf, canvas_off, 1000.0, 0.5, 0.5, 1.0, 1.0, 0)
    path.write_bytes(bytes(buf))


def build_minimal_png(path: Path, width: int = 4, height: int = 4, rgba: tuple[int, int, int, int] = (200, 100, 50, 255)) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    row = b"\x00" + bytes(rgba) * width
    idat = zlib.compress(row * height)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))


class Distribution(unittest.TestCase):
    def test_manifests_synchronized_1_0_0(self) -> None:
        claude_plugin = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text("utf-8"))
        codex_plugin = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text("utf-8"))
        claude_market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text("utf-8"))
        codex_market = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text("utf-8"))

        for manifest in (claude_plugin, codex_plugin):
            self.assertEqual(manifest["name"], "rig-atelier")
            self.assertEqual(manifest["version"], "1.0.0")
            self.assertEqual(manifest["license"], "MIT")
            self.assertEqual(manifest["author"], EXPECTED_AUTHOR)
            self.assertEqual(manifest["description"], EXPECTED_DESC)

        self.assertEqual(codex_plugin.get("skills"), "./skills/")

        self.assertEqual(claude_market["name"], "rig-atelier-market")
        self.assertEqual(claude_market["owner"], EXPECTED_AUTHOR)
        self.assertEqual(claude_market["description"], EXPECTED_DESC)
        [claude_entry] = claude_market["plugins"]
        self.assertEqual(claude_entry["name"], "rig-atelier")
        self.assertEqual(claude_entry["version"], "1.0.0")
        self.assertEqual(claude_entry["license"], "MIT")
        self.assertEqual(claude_entry["author"], EXPECTED_AUTHOR)
        self.assertEqual(claude_entry["description"], EXPECTED_DESC)
        self.assertEqual((ROOT / claude_entry["source"]).resolve(), PLUGIN.resolve())

        self.assertEqual(codex_market["name"], "rig-atelier-market")
        [codex_entry] = codex_market["plugins"]
        self.assertEqual(codex_entry["name"], "rig-atelier")
        self.assertEqual(codex_entry["version"], "1.0.0")
        self.assertEqual(codex_entry["license"], "MIT")
        self.assertEqual(codex_entry["author"], EXPECTED_AUTHOR)
        self.assertEqual(codex_entry["description"], EXPECTED_DESC)
        self.assertEqual(codex_entry["source"]["source"], "local")
        self.assertEqual((ROOT / codex_entry["source"]["path"]).resolve(), PLUGIN.resolve())

    def test_purged_files_absent(self) -> None:
        purged = [
            PLUGIN / "agents",
            PLUGIN / "ROLES.md",
            PLUGIN / "CONTROL.md",
            PLUGIN / "scripts",
            ROOT / "docs",
            ROOT / "GLOSSARY.md",
            ROOT / "tests/test_crew.py",
            ROOT / "tests/test_screen_test.py",
            ROOT / "tests/test_calibration.py",
            SKILL / "scripts/screen_test.py",
            SKILL / "scripts/check_sweep.py",
            SKILL / "scripts/check_trace.py",
            SKILL / "scripts/calibrate.py",
        ]
        for old_ref in ("calibration.md", "evidence.md", "review.md"):
            purged.append(SKILL / "references" / old_ref)

        for path in purged:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertFalse(path.exists())

    def test_skill_layout_and_size(self) -> None:
        skill_md = SKILL / "SKILL.md"
        self.assertTrue(skill_md.is_file())
        raw = skill_md.read_bytes()
        self.assertLessEqual(len(raw), 9000)

        refs = {p.name for p in (SKILL / "references").glob("*.md")}
        self.assertEqual(
            refs,
            {
                "acting.md",
                "artwork.md",
                "direction.md",
                "dynamics.md",
                "face.md",
                "model-psd-audit.md",
                "paired-tests.md",
                "parameters-vbridger.md",
                "rehearsal-visual-qa.md",
                "rehearsal.md",
                "runtime.md",
                "volume.md",
            },
        )

        scripts = {p.name for p in (SKILL / "scripts").glob("*.py")}
        self.assertEqual(
            scripts,
            {"psd_preflight.py", "audit_model.py", "plan_poses.py", "cubism_pose.py", "visual_diff.py"},
        )
        self.assertTrue((SKILL / "agents/openai.yaml").is_file())

    def test_links_and_gfm_headings(self) -> None:
        docs = list(PLUGIN.rglob("*.md")) + [ROOT / ".github/README.md"]
        for doc in docs:
            text = doc.read_text("utf-8")
            for link in re.findall(r"\]\(([^)\n]+)\)", text):
                if link.startswith(("https://", "http://")):
                    continue
                with self.subTest(doc=str(doc.relative_to(ROOT)), link=link):
                    if doc.is_relative_to(SKILL):
                        self.assertNotIn("..", link.split("/"))
                    rel, _, anchor = link.partition("#")
                    dest = (doc.parent / rel).resolve() if rel else doc.resolve()
                    self.assertTrue(dest.is_relative_to(ROOT) and dest.exists())
                    if anchor:
                        self.assertIn(anchor, collect_headings(dest))

    def test_no_symlinks_or_private_payload(self) -> None:
        forbidden = re.compile(
            r"(?i)(file:///|[a-z]:\\users\\|/users/[^/]+/|notebooklm\.google\.com/notebook/|-----BEGIN .*PRIVATE KEY|\bnlm\b)"
        )
        obsolete = re.compile(
            r"(?i)(\bcrew\.py\b|\bROLES\.md\b|\bCONTROL\.md\b|\bscreen_test\.py\b|\bcheck_sweep\.py\b|\bcheck_trace\.py\b|\bcalibrate\.py\b)"
        )
        for path in PLUGIN.rglob("*"):
            self.assertFalse(path.is_symlink(), f"Symlink found: {path}")
            self.assertFalse(getattr(path, "is_junction", lambda: False)(), f"Junction found: {path}")
            if path.is_file() and "__pycache__" not in path.parts:
                self.assertIn(path.suffix, {".md", ".json", ".py", ".yaml"})
                content = path.read_text("utf-8")
                self.assertNotRegex(content, forbidden)
                self.assertNotRegex(content, obsolete)

    def test_standalone_skill_external_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            standalone = Path(tmp) / "live2d-pro-rig"
            shutil.copytree(SKILL, standalone)

            # Verify zero broken local links inside standalone copy
            for doc in standalone.rglob("*.md"):
                for link in re.findall(r"\]\(([^)\n]+)\)", doc.read_text("utf-8")):
                    if link.startswith(("https://", "http://")):
                        continue
                    rel, _, anchor = link.partition("#")
                    self.assertNotIn("..", rel.split("/"))
                    dest = (doc.parent / rel).resolve() if rel else doc.resolve()
                    self.assertTrue(dest.is_relative_to(standalone.resolve()) and dest.exists())
                    if anchor:
                        self.assertIn(anchor, collect_headings(dest))

            fixtures = Path(tmp) / "fixtures"
            fixtures.mkdir()

            psd_path = fixtures / "sample.psd"
            build_minimal_psd(psd_path)

            model_dir = fixtures / "model"
            model_dir.mkdir()
            build_minimal_moc3(model_dir / "hero.moc3")
            build_minimal_png(model_dir / "tex_00.png")
            model_json = model_dir / "hero.model3.json"
            model_json.write_text(
                json.dumps({
                    "Version": 3,
                    "FileReferences": {
                        "Moc": "hero.moc3",
                        "Textures": ["tex_00.png"],
                    },
                }),
                encoding="utf-8",
            )

            inv_path = fixtures / "inventory.json"
            inv_path.write_text(
                json.dumps({
                    "bounds": {"ParamAngleX": [-30.0, 30.0], "ParamMouthOpenY": [0.0, 1.0]},
                    "defaults": {"ParamAngleX": 0.0, "ParamMouthOpenY": 0.0},
                }),
                encoding="utf-8",
            )
            poses_out = fixtures / "poses.json"

            f0 = fixtures / "f0.png"
            f1 = fixtures / "f1.png"
            build_minimal_png(f0, rgba=(200, 100, 50, 255))
            build_minimal_png(f1, rgba=(220, 110, 60, 255))

            commands = {
                "psd": ("scripts/psd_preflight.py", [str(psd_path)]),
                "audit": ("scripts/audit_model.py", [str(model_json)]),
                "plan": ("scripts/plan_poses.py", [str(inv_path), "--out", str(poses_out)]),
                "visual": ("scripts/visual_diff.py", ["--frames", str(f0), str(f1)]),
                "cubism_help": ("scripts/cubism_pose.py", ["--help"]),
            }

            runner = (
                "import contextlib, io, json, runpy, sys; from pathlib import Path; "
                "cmds = json.loads(sys.argv[1]); out = {}; "
                "\nfor name, (script, argv) in cmds.items():\n"
                "    sp = str(Path(script).resolve()); sd = str(Path(sp).parent)\n"
                "    sys.path[0] = sd; sys.argv = [sp, *argv]\n"
                "    ob, eb = io.StringIO(), io.StringIO(); rc = 0\n"
                "    try:\n"
                "        with contextlib.redirect_stdout(ob), contextlib.redirect_stderr(eb):\n"
                "            runpy.run_path(sp, run_name='__main__')\n"
                "    except SystemExit as exc:\n"
                "        rc = 0 if exc.code is None else int(exc.code)\n"
                "    out[name] = {'rc': rc, 'stdout': ob.getvalue(), 'stderr': eb.getvalue()}\n"
                "print(json.dumps(out))"
            )
            proc = subprocess.run(
                [sys.executable, "-B", "-c", runner, json.dumps(commands)],
                cwd=standalone,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, f"{proc.stderr}\n{proc.stdout}")
            results = json.loads(proc.stdout)

            for name, res in results.items():
                self.assertEqual(res["rc"], 0, f"{name}: {res['stderr']}\n{res['stdout']}")

            self.assertTrue(json.loads(results["psd"]["stdout"])["ok"])
            self.assertEqual(json.loads(results["audit"]["stdout"])["errors"], [])
            poses_data = json.loads(poses_out.read_text("utf-8"))
            self.assertIsInstance(poses_data, list)
            self.assertGreaterEqual(len(poses_data), 2)
            self.assertEqual(json.loads(results["visual"]["stdout"])["frames_analyzed"], 2)
            self.assertIn("cubism", results["cubism_help"]["stdout"].lower())


if __name__ == "__main__":
    unittest.main()

"""Check the synthetic stimulus and the coordinator's scoring protocol offline."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

SCRIPTS = Path(__file__).resolve().parents[1] / "plugin/skills/live2d-pro-rig/scripts"
sys.path.insert(0, str(SCRIPTS))
import calibrate  # noqa: E402


class Stimulus(unittest.TestCase):
    def test_only_one_panel_changes_in_each_positive(self):
        for motif in ("occlusion", "loop"):
            for mirror in (True, False):
                clean = dict(motif=motif, mirror=mirror, finding="clear", frame=None)
                reference = [calibrate.frame(clean, i) for i in range(1, 8)]
                for finding in ("widening", "ghost", "pop", "gap"):
                    for at in (3, 4, 5) if finding in ("pop", "widening") else range(2, 7):
                        with self.subTest(finding=finding, motif=motif, mirror=mirror, at=at):
                            case = dict(clean, finding=finding, frame=at)
                            frames = [calibrate.frame(case, i) for i in range(1, 8)]
                            self.assertEqual([i for i in range(7) if frames[i] != reference[i]],
                                             [at - 1])
                            changed = [(x, y) for y, (a, b) in enumerate(
                                zip(frames[at - 1], reference[at - 1]))
                                for x, (p, q) in enumerate(zip(a, b)) if p != q]
                            self.assertGreater(len(changed), 100)
                            xs, ys = zip(*changed)
                            if finding == "gap":
                                self.assertGreaterEqual(min(ys), 130)
                            if finding in ("pop", "ghost"):
                                self.assertTrue(max(xs) < 76 if mirror else min(xs) > 76)
                            if finding == "widening":
                                def width(rows):
                                    return sum(p == calibrate.SKIN for p in rows[100])
                                self.assertGreater(width(frames[at - 1]),
                                                   width(reference[at - 1]) + 15)

    def test_png_metadata_and_byte_length_do_not_distinguish_cases(self):
        lengths = set()
        for code, case in calibrate.draw_cases().items():
            self.assertRegex(code, r"^[0-9a-f]{10}$")
            data = calibrate.sheet(case)
            self.assertEqual(data, calibrate.sheet(case))
            lengths.add(len(data))
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            i, chunks = 8, {}
            while i < len(data):
                size, name = struct.unpack_from(">I4s", data, i)
                payload = data[i + 8:i + 8 + size]
                crc, = struct.unpack_from(">I", data, i + 8 + size)
                self.assertEqual(crc, zlib.crc32(name + payload))
                self.assertNotIn(name, chunks)
                chunks[name] = payload
                i += 12 + size
            self.assertEqual(list(chunks), [b"IHDR", b"PLTE", b"IDAT", b"IEND"])
            self.assertEqual(struct.unpack_from(">II", chunks[b"IHDR"]), (1070, 176))
            self.assertEqual(len(zlib.decompress(chunks[b"IDAT"])), 1071 * 176)
        self.assertEqual(len(lengths), 1)


class Scoring(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "trial"
        calibrate.issue(self.root)
        self.cases = json.loads((self.root / "key.json").read_bytes())["cases"]
        self.path = self.root / "coded.json"
        self.data = json.loads((self.root / "answers.json").read_bytes())
        self.answers = self.data["answers"]
        self.assertEqual(self.answers, dict.fromkeys(self.cases))
        self.assertEqual(len(self.cases), 6)
        # Synthetic oracle for the software test only. No independent reader here.
        self.transcript = self.root / "read.txt"
        for code, case in self.cases.items():
            kind = case["finding"]
            self.answers[code] = {"finding": kind}
            if kind != "clear":
                side = "left" if case["mirror"] else "right"
                region = {"widening": "face", "gap": "collar",
                          "ghost": f"{side}_hair", "pop": f"{side}_eye"}[kind]
                self.answers[code].update(frame=case["frame"], region=region)
        lines = [f"{code}.png {item['finding']} {item.get('region', '')} {item.get('frame', '')}"
                 for code, item in self.answers.items()]
        self.transcript.write_text("\n".join(lines), encoding="utf-8")
        self.data["read_sha256"] = hashlib.sha256(self.transcript.read_bytes()).hexdigest()

    def ids(self, kind):
        return [code for code, case in self.cases.items() if case["finding"] == kind]

    def score(self):
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        return calibrate.score(self.root, self.path)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPTS / "calibrate.py", *args],
                              encoding="utf-8", capture_output=True, timeout=15)

    def test_cli_no_overwrite_and_private_files_separate(self):
        target = self.root.parent / "검수"
        run = self.cli("issue", target)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), {"sheets": 6, "frames_per_sheet": 7})
        self.assertEqual({p.name for p in target.iterdir()}, {"answers.json", "key.json", "public"})
        public = list((target / "public").iterdir())
        self.assertEqual(len(public), 6)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{10}\.png", p.name) for p in public))
        self.assertTrue({p.stem for p in public}.isdisjoint(self.cases))
        key = (target / "key.json").read_bytes()
        repeated = self.cli("issue", target)
        self.assertEqual(repeated.returncode, 2)
        self.assertIn(target.name, repeated.stderr)
        self.assertEqual((target / "key.json").read_bytes(), key)

    def test_cli_success_shortfall_invalid(self):
        result = self.score()
        self.assertTrue(result["qualified"])
        self.assertEqual((result["recall"], result["false_positives"]), (1.0, 0))
        run = self.cli("score", self.root, self.path)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), result)
        for code in self.cases:
            self.answers[code] = {"finding": "clear"}
        self.assertEqual(self.score()["recall"], 0)
        self.assertEqual(self.cli("score", self.root, self.path).returncode, 1)
        self.assertEqual(self.cli("score", self.root, self.root / "answers.json").returncode, 2)

    def test_wrong_side_and_time_lose_hits(self):
        ghost, = self.ids("ghost")
        pop, = self.ids("pop")
        self.answers[ghost]["region"] = "right_hair" if self.cases[ghost]["mirror"] else "left_hair"
        self.answers[pop]["frame"] += 1
        result = self.score()
        self.assertFalse(result["qualified"])
        self.assertEqual(result["recall"], 0.5)
        self.assertCountEqual(result["false_positive_ids"], [ghost, pop])
        self.assertCountEqual(result["missed_ids"], [ghost, pop])

    def test_flag_everything_or_abstain_on_controls(self):
        controls = self.ids("clear")
        for code in controls:
            self.answers[code] = {"finding": "gap", "region": "collar", "frame": 4}
        result = self.score()
        self.assertEqual((result["recall"], result["false_positives"]), (1.0, 2))
        self.assertEqual(result["failed_control_ids"], controls)
        self.assertFalse(result["qualified"])
        for code in controls:
            self.answers[code] = {"finding": "unresolved"}
        result = self.score()
        self.assertEqual(result["unresolved_ids"], controls)
        self.assertEqual(result["false_positives"], 0)
        self.assertFalse(result["qualified"])

    def test_reject_hedges_and_bad_locations(self):
        code, = self.ids("gap")
        answer = self.answers[code]
        for invalid in (None, [answer], {"finding": "gap"}, dict(answer, extra="pop"),
                        dict(answer, finding="unknown"), dict(answer, region="face"),
                        dict(answer, frame=True), dict(answer, frame=4.0), dict(answer, frame=8),
                        dict(answer, frame=[2, 3]), dict(answer, finding="clear")):
            self.answers[code] = invalid
            with self.subTest(answer=invalid), self.assertRaises(ValueError):
                self.score()

    def test_reject_unknown_missing_and_duplicate_ids(self):
        code, = self.ids("pop")
        raw = json.dumps(self.data).replace(f'"{code}":', f'"{code}":null,"{code}":')
        self.path.write_text(raw, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            calibrate.score(self.root, self.path)
        answer = self.answers.pop(code)
        with self.assertRaises(ValueError):
            self.score()
        self.answers["unknown"] = answer
        with self.assertRaises(ValueError):
            self.score()

    def test_reject_changed_transcript_or_partial_read(self):
        self.transcript.write_text(next(iter(self.cases)), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.score()
        self.data["read_sha256"] = hashlib.sha256(self.transcript.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            self.score()

    def test_reject_filenames_without_observations(self):
        for suffix in ("", ".png", ".PNG", ".PnG"):
            with self.subTest(suffix=suffix):
                lines = [code + suffix for code in self.cases]
                self.transcript.write_text("\n".join(lines), encoding="utf-8")
                self.data["read_sha256"] = hashlib.sha256(self.transcript.read_bytes()).hexdigest()
                with self.assertRaisesRegex(ValueError, "missing first observation"):
                    self.score()

    def test_reject_tampered_stimulus_or_extra_public_files(self):
        sheet = next((self.root / "public").glob("*.png"))
        sheet.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "changed public sheet"):
            self.score()
        (self.root / "public" / "leak.txt").touch()
        with self.assertRaisesRegex(ValueError, "changed public set"):
            self.score()


if __name__ == "__main__":
    unittest.main()

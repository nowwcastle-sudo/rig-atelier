# SPDX-License-Identifier: MIT
"""Unit and command-line tests for rendered screen measurements."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin' / 'skills' / 'live2d-pro-rig' / 'scripts'))

import screen_test as st  # noqa: E402

SCRIPT = Path(st.__file__).resolve()
TURNS = [0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1]
CLEAN = [210, 205, 198, 190, 180, 170, 162, 155, 150]
FIELDS = {"face": "face_width", "head": "head_width", "root": "root_gap",
          "shadow": "shadow_gap", "ghost": "double_edge", "aperture": "aperture"}
S = ("runs", 0, "samples")


def sweep(turns=TURNS, **columns):
    samples = []
    for i, turn in enumerate(turns):
        sample = {"frame": i, "turn": turn, "face_width": 210, "head_width": 430,
                  "root_gap": 0, "shadow_gap": 0, "double_edge": 0, "aperture": 25}
        sample.update({FIELDS[name]: values[i] for name, values in columns.items()})
        samples.append(sample)
    return samples


def scan(*runs):
    return {"schema": 1, "width": 960, "height": 1280, "fps": 60,
            "runs": [{"id": run_id, "samples": samples} for run_id, samples in runs]}


def only_leg(doc):
    (leg,) = st.build_report(doc)["runs"][0]["legs"]
    return leg


def found(leg, kind, metric):
    return [f for f in leg["findings"] if f["kind"] == kind and f["metric"] == metric]


def put(path, value):
    def apply(doc):
        target = doc
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        return doc
    return apply


def drop(path):
    def apply(doc):
        target = doc
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]
        return doc
    return apply


class AnalysisTests(unittest.TestCase):
    def test_clean_control_has_no_findings(self):
        doc = scan(("left", sweep(face=CLEAN)))
        report = st.build_report(doc)
        self.assertEqual(set(report), {"schema", "runs"})
        run = report["runs"][0]
        self.assertEqual((run["id"], run["samples"], len(run["legs"])), ("left", 9, 1))
        leg = run["legs"][0]
        self.assertEqual((leg["direction"], leg["source_frames"], leg["findings"]),
                         ("out", [0, 8], []))
        self.assertIsNone(leg["aperture_step"])
        face = leg["widths"]["face_width"]
        self.assertEqual((face["start"]["value"], face["end"]["value"], face["end"]["change"]),
                         (210, 150, -60))
        self.assertEqual((face["peak"]["frame"], face["low"]["frame"]), (0, 8))
        self.assertEqual(json.dumps(report, allow_nan=False),
                         json.dumps(st.build_report(doc), allow_nan=False))

    def test_stable_endpoints_middle_broad_then_narrow(self):
        leg = only_leg(scan(("left", sweep(face=[210, 230, 260, 240, 200, 170, 160, 190, 210]))))
        self.assertEqual(leg["widths"]["face_width"]["end"]["change"], 0)
        self.assertEqual(len(leg["findings"]), 4)
        (above,) = found(leg, "above_endpoints", "face_width")
        self.assertEqual(above["at"], {"frame": 2, "source_frame": 2, "turn": 0.25, "value": 260})
        self.assertEqual((above["bound"], above["excess"], above["count"], above["first"]["frame"]),
                         (210, 50, 3, 1))
        self.assertEqual((above["prev"]["value"], above["next"]["value"]), (230, 240))
        (below,) = found(leg, "below_endpoints", "face_width")
        self.assertEqual((below["at"]["frame"], below["at"]["value"], below["excess"],
                          below["count"], below["first"]["frame"]), (6, 160, 50, 4, 4))
        self.assertEqual((below["prev"]["value"], below["next"]["value"]), (170, 190))
        self.assertEqual(found(leg, "above_endpoints", "face_ratio")[0]["at"]["value"], 260 / 430)
        self.assertEqual(len(found(leg, "below_endpoints", "face_ratio")), 1)
        self.assertEqual(found(leg, "above_endpoints", "head_width"), [])

    def test_one_frame_duplicate_edge(self):
        ghost = [0] * 9
        ghost[4] = 37
        (edge,) = only_leg(scan(("left", sweep(face=CLEAN, ghost=ghost))))["findings"]
        self.assertEqual((edge["kind"], edge["count"], edge["first"]["frame"],
                          edge["at"]["frame"], edge["at"]["value"]), ("ghost_edge", 1, 4, 4, 37))
        self.assertEqual((edge["prev"]["frame"], edge["prev"]["value"],
                          edge["next"]["frame"], edge["next"]["value"]), (3, 0, 5, 0))

    def test_same_size_zoom_keeps_ratio_clean(self):
        scale = [10, 11, 12, 13, 12, 11, 10, 10, 10]
        leg = only_leg(scan(("left", sweep(face=[21 * m for m in scale],
                                           head=[43 * m for m in scale]))))
        kinds = {(f["kind"], f["metric"]) for f in leg["findings"]}
        self.assertEqual(kinds, {("above_endpoints", "face_width"),
                                 ("above_endpoints", "head_width")})
        face = found(leg, "above_endpoints", "face_width")[0]
        self.assertEqual((face["at"]["frame"], face["at"]["value"]), (3, 273))
        ratio = leg["widths"]["face_ratio"]
        self.assertEqual(ratio["peak"]["value"], ratio["start"]["value"])
        self.assertEqual((ratio["end"]["change"], ratio["low"]["change"]), (0, 0))

    def test_gap_and_aperture_step_locations(self):
        leg = only_leg(scan(("left", sweep(face=CLEAN, root=[0, 0, -2, 3, 5, 5, 1, 0, -1],
                                           aperture=[25, 25, 24, 24, 12, 23, 22, 22, 22]))))
        (gap,) = leg["findings"]
        self.assertEqual((gap["kind"], gap["metric"], gap["count"], gap["first"]["frame"],
                          gap["at"]["frame"], gap["at"]["value"]),
                         ("positive_gap", "root_gap", 4, 3, 4, 5))
        step = leg["aperture_step"]
        self.assertEqual(step["step"], -12)
        self.assertEqual([step[k]["frame"] for k in ("prev", "from", "to", "next")], [2, 3, 4, 5])

    def test_return_leg_reversed_and_renumbered(self):
        doc = scan(("right", sweep([0, 0.5, 1, 1, 0.5, 0], face=[210, 190, 170, 170, 185, 210],
                                   ghost=[0, 0, 0, 0, 9, 0])))
        run = st.build_report(doc)["runs"][0]
        self.assertEqual(run["samples"], 6)
        out, back = run["legs"]
        self.assertEqual((out["direction"], out["source_frames"], out["samples"], out["findings"]),
                         ("out", [0, 3], 4, []))
        self.assertEqual((back["direction"], back["source_frames"], back["samples"]),
                         ("return", [3, 5], 3))
        (edge,) = back["findings"]
        self.assertEqual((edge["at"]["frame"], edge["at"]["source_frame"], edge["at"]["turn"]),
                         (1, 4, 0.5))
        self.assertEqual((edge["prev"]["source_frame"], edge["next"]["source_frame"]), (5, 3))
        self.assertEqual(back["widths"]["face_width"]["start"]["source_frame"], 5)

    def test_accepts_holds_floats_and_return_only(self):
        doc = scan(("hold", sweep([0, 0, 0.5, 0.5, 1, 1],
                                  face=[210.5, 210.5, 200.25, 199.0, 180.0, 180.0])),
                   ("back", sweep([1, 0.5, 0])))
        doc["fps"] = 29.97
        hold, back = st.build_report(doc)["runs"]
        self.assertEqual((len(hold["legs"]), hold["legs"][0]["findings"]), (1, []))
        (leg,) = back["legs"]
        self.assertEqual((leg["direction"], leg["widths"]["face_width"]["start"]["source_frame"]),
                         ("return", 2))


class ValidationTests(unittest.TestCase):
    def base(self):
        return scan(("left", sweep(face=CLEAN)))

    def test_rejects_malformed_text(self):
        good = json.dumps(self.base())
        cases = {
            "duplicate top key": '{"schema": 1, "schema": 1}',
            "duplicate sample key": good.replace('"turn": 0,', '"turn": 0, "turn": 0,', 1),
            "nan": good.replace('"aperture": 25', '"aperture": NaN', 1),
            "infinity": good.replace('"aperture": 25', '"aperture": Infinity', 1),
            "negative infinity": good.replace('"root_gap": 0', '"root_gap": -Infinity', 1),
            "overflow": good.replace('"aperture": 25', '"aperture": 1e999', 1),
            "trailing data": good + " {}",
            "truncated": good[:-1],
            "empty": "",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.assertNotEqual(text, good)
                with self.assertRaises(st.InputError):
                    st.build_report(st.loads(text))

    def test_rejects_invalid_documents(self):
        shifted = [{**s, "frame": s["frame"] + 1} for s in sweep(face=CLEAN)]
        cases = {
            "top-level array": lambda d: [d],
            "schema 2": put(("schema",), 2),
            "schema bool": put(("schema",), True),
            "schema string": put(("schema",), "1"),
            "unknown top field": put(("extra",), 1),
            "missing fps": drop(("fps",)),
            "float width": put(("width",), 960.0),
            "zero height": put(("height",), 0),
            "bool fps": put(("fps",), True),
            "zero fps": put(("fps",), 0),
            "empty runs": put(("runs",), []),
            "run not object": put(("runs", 0), []),
            "unknown run field": put(("runs", 0, "note"), "x"),
            "missing samples": drop(("runs", 0, "samples")),
            "blank id": put(("runs", 0, "id"), " "),
            "numeric id": put(("runs", 0, "id"), 7),
            "duplicate id": lambda d: {**d, "runs": d["runs"] * 2},
            "two samples": put(S, sweep([0, 1])),
            "sample not object": put(S + (1,), 5),
            "missing sample field": drop(S + (1, "aperture")),
            "unknown sample field": put(S + (1, "mask"), 1),
            "frames start at 1": put(S, shifted),
            "frame gap": put(S + (3, "frame"), 4),
            "float frame": put(S + (0, "frame"), 0.0),
            "bool frame": put(S + (1, "frame"), True),
            "turn above 1": put(S + (8, "turn"), 1.5),
            "negative turn": put(S + (0, "turn"), -0.1),
            "turn not monotonic": put(S + (2, "turn"), 0.05),
            "starts mid-turn": put(S, sweep([0.25, 0.5, 1])),
            "does not reach end": put(S, sweep([0, 0.5, 0.9])),
            "no intermediate turn": put(S, sweep([0, 0, 1])),
            "return without intermediate": put(S, sweep([0, 0.5, 1, 0])),
            "string width": put(S + (1, "face_width"), "210"),
            "vanished face": put(S + (1, "face_width"), 0),
            "face outside head": put(S + (1, "face_width"), 440),
            "aperture outside height": put(S + (1, "aperture"), 1281),
            "negative face width": put(S + (1, "face_width"), -1),
            "face wider than canvas": put(S + (1, "face_width"), 961),
            "zero head width": put(S + (1, "head_width"), 0),
            "gap beyond canvas": put(S + (1, "root_gap"), 2241),
            "negative double edge": put(S + (1, "double_edge"), -1),
            "negative aperture": put(S + (1, "aperture"), -1),
            "bool aperture": put(S + (1, "aperture"), True),
            "null shadow gap": put(S + (1, "shadow_gap"), None),
        }
        for name, mutate in cases.items():
            with self.subTest(name), self.assertRaises(st.InputError):
                st.build_report(mutate(copy.deepcopy(self.base())))

    def test_error_names_location(self):
        doc = put(S + (3, "frame"), 4)(self.base())
        with self.assertRaisesRegex(st.InputError, r"runs\[0\]\.samples\[3\]\.frame"):
            st.build_report(doc)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              capture_output=True, text=True, timeout=60)

    def run_file(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scan.json"
            path.write_bytes(data)
            return self.run_cli(str(path))

    def test_success_exits_zero_with_report(self):
        doc = scan(("left", sweep(face=CLEAN)), ("right", sweep(face=CLEAN)))
        proc = self.run_file(json.dumps(doc).encode("utf-8-sig"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(json.loads(proc.stdout), st.build_report(doc))

    def test_malformed_input_exits_two_without_output(self):
        good = scan(("left", sweep(face=CLEAN)))
        late_error = scan(("left", sweep(face=CLEAN)), ("right", sweep([0, 1])))
        cases = [json.dumps(late_error).encode(), b'{"schema": 1, "schema": 1}',
                 json.dumps(good).replace('"aperture": 25', '"aperture": NaN', 1).encode(),
                 b"not json", b"\xff\xfe\x00"]
        for data in cases:
            with self.subTest(data=data[:30]):
                proc = self.run_file(data)
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertEqual(len(proc.stderr.strip().splitlines()), 1)
                self.assertIn("error", proc.stderr)

    def test_usage_missing_file_and_help(self):
        self.assertEqual(self.run_cli().returncode, 2)
        self.assertEqual(self.run_cli("a.json", "b.json").returncode, 2)
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(self.run_cli(str(Path(folder) / "absent.json")).returncode, 2)
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("never passes or fails a model", " ".join(proc.stdout.split()))


if __name__ == "__main__":
    unittest.main()

"""Synthetic regression cases. Never open Cubism or a real character directory."""
import importlib.util
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "plugin" / "skills" / "live2d-pro-rig"


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


audit = module("audit_model")
client = module("cubism_pose")
planner = module("plan_poses")

trace = module("check_trace")
sweep = module("check_sweep")


def dump(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


class Pack(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        d = self.dir = Path(temp.name)
        self.spec = d / "A.model3.json"
        (d / "A.moc3").write_bytes(b"MOC3")
        (d / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 8, 9))
        self.refs = {"Moc": "A.moc3", "Textures": ["a.png"],
                     "Expressions": [{"File": "smile.exp3.json"}],
                     "Motions": {"Idle": [{"File": "hi.motion3.json"}]}}
        dump(self.spec, {"FileReferences": self.refs})
        dump(d / "smile.exp3.json", {"Parameters": [
            {"Id": "Jaw", "Value": 0.4, "Blend": "Overwrite"}]})
        dump(d / "hi.motion3.json", {"Curves": [
            {"Target": "Parameter", "Id": "Jaw"}], "FadeOutTime": 0.5})
        self.vts = {"FileReferences": {"Model": self.spec.name, "Icon": "a.png"},
                    "ParameterSettings": [{"Input": "MouthOpen", "OutputLive2D": "Jaw"}],
                    "Hotkeys": [{"File": n} for n in ["smile.exp3.json", "hi.motion3.json"]]}
        dump(d / "A.vtube.json", self.vts)

    def test_overrides_are_review_not_errors(self):
        result = audit.audit(self.spec)
        self.assertFalse(result["errors"])
        self.assertEqual([x["kind"] for x in result["review"]],
                         ["expression_override", "motion_overlap"])
        self.assertEqual(result["texture_sizes"], {"a.png": [8, 9]})

    def test_vts_only_does_not_hide_model_deletions(self):
        old = audit.audit(self.spec)
        self.refs.pop("Motions")
        self.refs.pop("Expressions")
        dump(self.spec, {"FileReferences": self.refs})
        new = audit.audit(self.spec)
        delta = audit.differences(old, new)["missing_from_new"]
        self.assertEqual(delta["declared_expressions"], ["smile.exp3.json"])
        self.assertEqual(delta["declared_motions"], ["hi.motion3.json"])
        self.assertEqual(new["expressions"], old["expressions"])

    def test_removed_profile_and_fade(self):
        old = audit.audit(self.spec)
        (self.dir / "A.vtube.json").unlink()
        dump(self.dir / "hi.motion3.json", {"Curves": []})
        changes = audit.differences(old, audit.audit(self.spec))
        self.assertEqual(changes["missing_from_new"]["files"], ["A.vtube.json"])
        self.assertEqual(changes["removed_root_fades"], {"hi.motion3.json": ["FadeOutTime"]})

    def test_references_and_case(self):
        self.vts["FileReferences"]["Icon"] = "missing.jpg"
        self.vts["Hotkeys"].append({"File": "ABSENT.EXP3.JSON"})
        dump(self.dir / "A.vtube.json", self.vts)
        self.refs["Motions"]["Idle"][0]["Sound"] = "gone.wav"
        dump(self.spec, {"FileReferences": self.refs})
        self.assertEqual(len(audit.audit(self.spec)["errors"]), 3)
        for name in ("../out", r"C:\Windows\test", "//server/x", r"\drive", "x:part"):
            with self.assertRaises(ValueError):
                audit.inside(self.dir, name)

    def test_display_group_only(self):
        self.refs["DisplayInfo"] = "names.cdi3.json"
        dump(self.dir / "names.cdi3.json", {"Parameters": [{"Id": "Jaw"}]})
        dump(self.spec, {"FileReferences": self.refs, "Groups": [
            {"Target": "Parameter", "Name": "EyeBlink", "Ids": ["EyeLeft"]}]})
        findings = audit.audit(self.spec)["review"]
        self.assertTrue(any("EyeLeft" in r.get("ids", []) for r in findings))

    def test_case_and_invalid_vts(self):
        with self.assertRaises(ValueError):
            audit.inside(self.dir, "A.PNG")
        for cfg in [None, {"Model": "missing.model3.json"}, {"Model": False}, {"Model": []},
                    {"IdleAnimation": 5}, {"IdleAnimationWhenTrackingLost": ["intro"]}]:
            dump(self.dir / "A.vtube.json", {"FileReferences": cfg})
            self.assertTrue(audit.audit(self.spec)["errors"])

    def test_no_nonfinite_values(self):
        for value in ("NaN", "Infinity", "1e999"):
            self.spec.write_text('{"value":' + value + '}')
            with self.assertRaises(ValueError):
                audit.read(self.spec)

    def test_optional_json_files_are_parsed(self):
        (self.dir / "broken.json").write_bytes(b"{")
        for k in ("Pose", "UserData", "MotionSync"):
            self.refs[k] = "broken.json"
        dump(self.spec, {"FileReferences": self.refs})
        self.assertEqual(len(audit.audit(self.spec)["errors"]), 3)

    def test_late_output_is_distinct_from_shared_input(self):
        self.refs["Physics"] = "p.json"
        dump(self.spec, {"FileReferences": self.refs})
        dump(self.dir / "p.json", {"PhysicsSettings": [
            {"Input": [{"Source": {"Id": "A"}}], "Output": [{"Destination": {"Id": "B"}}]},
            {"Input": [{"Source": {"Id": "A"}}], "Output": [{"Destination": {"Id": "C"}}]},
            {"Input": [], "Output": [{"Destination": {"Id": "A"}}]}]})
        kinds = [r["kind"] for r in audit.audit(self.spec)["review"]]
        self.assertEqual(kinds.count("later_physics_input"), 2)
        self.assertNotIn("multiple_writers", kinds)


class Pose(unittest.TestCase):
    def setUp(self):
        self.path = Path("fixture.cmo3").resolve()
        self.values = {"Turn": 2, "Jaw": 0, "Light": 0.5}
        self.actions = []
        self.active = "test"
        self.partial = False

    def api(self, method, data):
        if method == "GetCurrentEditMode":
            return {"EditMode": "Modeling"}
        if method == "GetCurrentModelUID":
            return {"ModelUID": self.active}
        if method == "GetDocuments":
            return {"ModelingDocuments": [{"DocumentFilePath": str(self.path),
                                           "Views": [{"ModelUID": "test"}]}]}
        if method == "GetParameters":
            return {"Parameters": [{"Id": key, "Min": -18, "Max": 26, "Default": v}
                                   for key, v in self.values.items()]}
        if method == "GetParameterValues":
            return {"Parameters": [{"Id": k, "Value": v} for k, v in self.values.items()
                                   if not self.partial or k != "Light"]}
        if method == "SetParameterValues":
            self.values.update({x["Id"]: x["Value"] for x in data["Parameters"]})
            self.actions.append(self.values.copy())
        elif method != "ClearParameterValues":
            raise AssertionError(method)
        return {}

    def test_complete_baseline_before_writes(self):
        self.partial = True
        with self.assertRaises(client.CheckError):
            client.run(self.api, self.path, [{"Turn": 1}], 0)
        self.assertFalse(self.actions)

    def test_standard_planner_without_sibling_on_path(self):
        self.values = {"ParamAngleX": 0.0}
        with patch.object(client.time, "sleep"):
            result = client.run(self.api, self.path, [], 0, standard=True)
        self.assertTrue(result["restored"])

    def test_probe_requires_explicit_drive_option(self):
        with patch.object(client.sys, "argv", ["probe", "fixture.cmo3", "--s"]), \
                patch.object(client.sys, "stderr"), self.assertRaises(SystemExit) as stop:
            client.main()
        self.assertEqual(stop.exception.code, 2)
        observed = client.run(self.api, self.path, [], 0)
        self.assertEqual(observed["values"], self.values)
        self.assertIsNone(observed["restored"])
        self.assertFalse(self.actions)

    def test_document_change_during_restoration(self):
        for switch in ("SetParameterValues", "GetParameterValues"):
            with self.subTest(switch=switch):
                self.active = "test"
                self.actions.clear()
                calls = []

                def api(method, data):
                    calls.append(method)
                    result = self.api(method, data)
                    if method == switch and len(self.actions) == 2:
                        self.active = "other"
                    return result

                with patch.object(client.time, "sleep"), self.assertRaisesRegex(client.CheckError, "복원 미확인"):
                    client.run(api, self.path, [{"Turn": 10}], 0)
                self.assertEqual(calls.count("ClearParameterValues"), int(switch == "GetParameterValues"))

    def test_all_poses_validated_first(self):
        for bad in [{"other": 0}, {"Turn": 27}]:
            with self.assertRaises(client.CheckError):
                client.run(self.api, self.path, [{"Turn": 13}, bad], 0)
        self.assertFalse(self.actions)

    def test_each_pose_resets_and_restores(self):
        initial = self.values.copy()
        with patch.object(client.time, "sleep"):
            report = client.run(self.api, self.path, [{"Turn": 13}, {"Jaw": 0.7}], 0)
        self.assertTrue(report["restored"])
        self.assertEqual(self.actions[1]["Turn"], 2)
        self.assertEqual(self.values, initial)

    def test_lost_reply_after_write(self):
        initial = self.values.copy()

        def drop(method, data):
            response = self.api(method, data)
            if method == "SetParameterValues" and len(self.actions) == 1:
                raise TimeoutError()
            return response

        with patch.object(client.time, "sleep"), self.assertRaises(TimeoutError):
            client.run(drop, self.path, [{"Turn": 20}], 0)
        self.assertEqual(self.values, initial)

    def test_wrong_document(self):
        self.active = "another"
        with self.assertRaises(client.CheckError):
            client.run(self.api, self.path, [{"Turn": 4}], 0)
        self.assertFalse(self.actions)

    def test_non_object_inventory(self):
        with self.assertRaisesRegex(ValueError, "inventory"):
            planner.build([], {})

    def test_repeated_roles_rejected(self):
        with self.assertRaises(ValueError):
            json.loads('{"yaw":"Turn","yaw":"Tail"}', object_pairs_hook=planner.unique)
        with self.assertRaises(ValueError):
            json.loads('{"bounds":{"Turn":[-18,26],"Turn":[-1,1]}}',
                       object_pairs_hook=planner.unique)

    def test_skip_only_implicit_unavailable_axes(self):
        info = {"bounds": {"ParamAngleX": [-1, 1], "ParamAngleY": [0, 0],
                           "ParamAngleZ": [-1, 1]}, "defaults": {"ParamAngleX": 0}}
        frames, omitted = planner.build(info, {})
        self.assertEqual(frames[0], {"ParamAngleX": 0})
        self.assertTrue({"pitch", "roll"} <= set(omitted))
        with self.assertRaises(ValueError):
            planner.build(info, {"roll": "ParamAngleZ"})

    def test_partial_rig_still_covers_speaking_turns(self):
        frames, omitted = planner.build({
            "bounds": {"Turn": [-18, 26], "Jaw": [0, 0.85]},
            "defaults": {"Turn": 2, "Jaw": 0}},
            {"yaw": "Turn", "open": "Jaw", "look": None})
        self.assertIn("form", omitted)
        self.assertIn("look", omitted)
        self.assertEqual(frames[0], {"Turn": 2, "Jaw": 0})
        self.assertEqual(frames[0], frames[-1])
        self.assertTrue(all(-18 <= f["Turn"] <= 26 and 0 <= f["Jaw"] <= 0.85 for f in frames))
        for angle in (-18, 26):
            self.assertGreaterEqual(sum(f["Turn"] == angle and f["Jaw"] > 0 for f in frames), 2)

    def test_turns_with_opposite_endpoint_defaults(self):
        frames, _ = planner.build({
            "bounds": {"Turn": [-18, 26], "Jaw": [0, 1], "L": [0, 1], "R": [0, 1]},
            "defaults": {"Turn": 0, "Jaw": 1, "L": 0, "R": 1}},
            {"yaw": "Turn", "open": "Jaw", "left": "L", "right": "R"})
        for angle in (-18, 26):
            poses = [f for f in frames if f["Turn"] == angle]
            self.assertTrue(any(f["Jaw"] == 0 for f in poses))
            self.assertTrue(any(0 < f["Jaw"] < 1 for f in poses))
            self.assertTrue(any(f["L"] == 1 and f["R"] == 0 for f in poses))
        self.assertEqual(frames[0], frames[-1])

class Transitions(unittest.TestCase):
    def setUp(self):
        self.data = {"complete": True, "fields": ["lid", "jaw"], "sequence": [
            {"id": "sweep", "samples": [[0, 1, 0], [0.05, 0.8, 1], [0.15, 0.5, 1],
                                          [0.25, 0.5, 0], [0.5, 0.75, 0]]},
            {"id": "hold", "samples": [[0, 0, 0], [1, 0, 0]]}]}

    def test_missing_completion(self):
        self.data.pop("complete")
        with self.assertRaises(ValueError):
            trace.measure(self.data)

    def test_observed_intervals_and_resets(self):
        result = trace.measure(self.data, ["lid"])
        self.assertEqual(result["samples"], 7)
        segment = result["segments"]["sweep"]
        self.assertEqual(set(segment["fields"]), {"lid"})
        lid = segment["fields"]["lid"]
        self.assertEqual(lid["reversals"], 1)
        self.assertEqual(lid["peakStep"]["from"], 1)
        self.assertAlmostEqual(lid["peakStep"]["signed"], -0.3)
        self.assertEqual(lid["peakPerSecond"]["from"], 0)
        self.assertAlmostEqual(lid["peakPerSecond"]["signed"], -4)
        self.assertEqual(result["segments"]["hold"]["fields"]["lid"]["peakStep"]["signed"], 0)

    def test_invalid_observations_rejected_even_in_unselected_columns(self):
        for row in ([0, 1, 2], [-1, 1, 2], [1, 2], [1, 0, True], [1, 2, float("nan")],
                    [1, 1, "1"], [1, 0, float("inf")], [1, 2, 10**400]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.data["sequence"][1]["samples"][1] = row
                trace.measure(self.data, ["lid"])

    def test_conflicting_labels_or_partial_capture(self):
        for update in ({"complete": False}, {"fields": ["same", "same"]},
                       {"sequence": self.data["sequence"] * 2}, {"sequence": []}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                trace.measure({**self.data, **update})
        with self.assertRaises(ValueError):
            trace.measure(self.data, ["missing"])

class PathEvidence(unittest.TestCase):
    def setUp(self):
        self.example = {"id": "eye", "forward": [0, -2],
                        "samples": [[0, 10, 20, 10, 20], [5, 10, 16, 10, 16],
                                    [10, 10, 17, 10, 13]]}

    def test_turning_point_in_spite_of_good_endpoints(self):
        values = sweep.analyze(self.example)
        self.assertEqual(values["opposingSteps"], [1])
        self.assertEqual(values["slopeChangeAt"], 1)
        self.assertEqual(values["driverAt"], 5)
        self.assertAlmostEqual(values["peakSlipPerUnit"], .8)
        self.assertAlmostEqual(values["peakSlopeChange"], 1.)

    def test_irregular_spacing_and_independent_paths(self):
        other = {"id": "mouth", "forward": [1, 1],
                 "samples": [[0, 1, 2, 4, 5], [1, 3, 4, 6, 7], [4, 9, 10, 12, 13]]}
        out = sweep.measure({"complete": True, "paths": [self.example, other]})
        self.assertEqual(out["landmarkSamples"], 6)
        self.assertEqual(out["paths"]["mouth"]["peakSlopeChange"], 0)
        self.assertEqual(out["paths"]["mouth"]["peakSlipPerUnit"], 0)
        self.assertEqual(out["paths"]["mouth"]["opposingSteps"], [])

    def test_incomplete_or_ambiguous_paths(self):
        for invalid in [{}, {"complete": False, "paths": [self.example]},
                        {"complete": True, "paths": [self.example, self.example]}]:
            with self.assertRaises(ValueError):
                sweep.measure(invalid)
        rows = self.example["samples"]
        for update in [{"forward": [0, 0]}, {"forward": [True, 0]},
                       {"samples": [rows[0], rows[0], rows[2]]},
                       {"samples": rows[::-1]}, {"samples": rows[:2]},
                       {"samples": [rows[0], rows[1], [6, 0, 0, float("nan"), 3]]}]:
            with self.assertRaises(ValueError):
                sweep.analyze({**self.example, **update})


if __name__ == "__main__":
    unittest.main()

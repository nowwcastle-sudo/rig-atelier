"""Unit and loopback RFC 6455 E2E tests for plan_poses.py and cubism_pose.py."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "plugin" / "skills" / "live2d-pro-rig"


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


planner = load_script("plan_poses")
client = load_script("cubism_pose")


def dump_json(path: Path, obj: object) -> None:
    path.write_text(json.dumps(obj), encoding="utf-8")


def make_junction(link: Path, target: Path) -> None:
    res = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"mklink /J failed: {res.stdout} {res.stderr}")


def remove_junction(link: Path) -> None:
    if os.name == "nt" and link.exists():
        os.rmdir(link)


_MOD_TMP: tempfile.TemporaryDirectory | None = None
_MOD_DIR: Path | None = None
_MOD_REAL: Path | None = None
_MOD_JUNC: Path | None = None


def setUpModule() -> None:
    global _MOD_TMP, _MOD_DIR, _MOD_REAL, _MOD_JUNC
    _MOD_TMP = tempfile.TemporaryDirectory()
    _MOD_DIR = Path(_MOD_TMP.name)
    _MOD_REAL = _MOD_DIR / "shared_real"
    _MOD_REAL.mkdir()
    if os.name == "nt":
        _MOD_JUNC = _MOD_DIR / "shared_junc"
        make_junction(_MOD_JUNC, _MOD_REAL)


def tearDownModule() -> None:
    global _MOD_TMP, _MOD_DIR, _MOD_REAL, _MOD_JUNC
    if _MOD_JUNC is not None:
        remove_junction(_MOD_JUNC)
    if _MOD_TMP is not None:
        _MOD_TMP.cleanup()
    _MOD_TMP = _MOD_DIR = _MOD_REAL = _MOD_JUNC = None


def ws_server_frame(opcode: int, payload: bytes, *, fin: bool = True, rsv: int = 0, masked: bool = False) -> bytes:
    b1 = (0x80 if fin else 0) | ((rsv & 0x07) << 4) | (opcode & 0x0F)
    n = len(payload)
    mask_bit = 0x80 if masked else 0
    if n < 126:
        hdr = struct.pack("!BB", b1, mask_bit | n)
    elif n <= 0xFFFF:
        hdr = struct.pack("!BBH", b1, mask_bit | 126, n)
    else:
        hdr = struct.pack("!BBQ", b1, mask_bit | 127, n)
    if masked:
        m = b"\x12\x34\x56\x78"
        body = bytes(b ^ m[i & 3] for i, b in enumerate(payload))
        return hdr + m + body
    return hdr + payload


def ws_read_client_frame(conn: socket.socket) -> tuple[bool, int, bytes]:
    def exact(n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise EOFError("client closed")
            buf.extend(chunk)
        return bytes(buf)

    b1, b2 = exact(2)
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    if not (b2 & 0x80):
        raise AssertionError("Client frame must be masked per RFC 6455")
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack("!H", exact(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", exact(8))[0]
    mask = exact(4)
    raw = exact(length)
    payload = bytes(b ^ mask[i & 3] for i, b in enumerate(raw))
    return fin, opcode, payload


def ws_accept_key(req_bytes: bytes) -> str:
    for line in req_bytes.decode("latin-1").split("\r\n"):
        if line.lower().startswith("sec-websocket-key:"):
            key = line.split(":", 1)[1].strip()
            return base64.b64encode(
                hashlib.sha1((key + client.WS_GUID).encode("ascii")).digest()
            ).decode("ascii")
    raise AssertionError("Missing Sec-WebSocket-Key")


def start_ws_server(handler):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    port = srv.getsockname()[1]
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                srv.settimeout(0.1)
                conn, _ = srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(5.0)
                buf = bytearray()
                while b"\r\n\r\n" not in buf:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf.extend(chunk)
                if b"\r\n\r\n" in buf:
                    handler(conn, bytes(buf))

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()

    def close():
        stop.set()
        srv.close()
        thread.join(timeout=2.0)

    return port, close


class PlanPosesTests(unittest.TestCase):
    def setUp(self):
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"plan_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def test_non_object_inventory_and_duplicate_keys_rejected(self):
        with self.assertRaisesRegex(ValueError, "inventory"):
            planner.build([], {})
        with self.assertRaises(ValueError):
            json.loads('{"yaw":"Turn","yaw":"Tail"}', object_pairs_hook=planner.unique)
        with self.assertRaises(ValueError):
            json.loads('{"bounds":{"Turn":[-18,26],"Turn":[-1,1]}}', object_pairs_hook=planner.unique)
        for bad in (True, float("nan"), float("inf"), "1"):
            with self.assertRaises(ValueError):
                planner.scalar(bad)

    def test_skip_only_implicit_unavailable_axes(self):
        info = {
            "bounds": {"ParamAngleX": [-1, 1], "ParamAngleY": [0, 0], "ParamAngleZ": [-1, 1]},
            "defaults": {"ParamAngleX": 0},
        }
        frames, omitted = planner.build(info, {})
        self.assertEqual(frames[0], {"ParamAngleX": 0})
        self.assertTrue({"pitch", "roll"} <= set(omitted))
        with self.assertRaises(ValueError):
            planner.build(info, {"roll": "ParamAngleZ"})

    def test_partial_rig_covers_speaking_turns_and_legacy_map(self):
        frames, omitted = planner.build(
            {"bounds": {"Turn": [-18, 26], "Jaw": [0, 0.85]}, "defaults": {"Turn": 2, "Jaw": 0}},
            {"yaw": "Turn", "open": "Jaw", "look": None},
        )
        self.assertIn("form", omitted)
        self.assertIn("look_x", omitted)
        self.assertEqual(frames[0], {"Turn": 2, "Jaw": 0})
        self.assertEqual(frames[0], frames[-1])
        self.assertTrue(all(-18 <= f["Turn"] <= 26 and 0 <= f["Jaw"] <= 0.85 for f in frames))
        for angle in (-18, 26):
            self.assertGreaterEqual(sum(f["Turn"] == angle and f["Jaw"] > 0 for f in frames), 2)

        with self.assertRaises(ValueError):
            planner.build(
                {"bounds": {"A": [-1, 1], "B": [-1, 1]}, "defaults": {"A": 0, "B": 0}},
                {"look": "A", "look_x": "B"},
            )

    def test_turns_with_opposite_endpoint_defaults(self):
        frames, _ = planner.build(
            {
                "bounds": {"Turn": [-18, 26], "Jaw": [0, 1], "L": [0, 1], "R": [0, 1]},
                "defaults": {"Turn": 0, "Jaw": 1, "L": 0, "R": 1},
            },
            {"yaw": "Turn", "open": "Jaw", "left": "L", "right": "R"},
        )
        for angle in (-18, 26):
            poses = [f for f in frames if f["Turn"] == angle]
            self.assertTrue(any(f["Jaw"] == 0 for f in poses))
            self.assertTrue(any(0 < f["Jaw"] < 1 for f in poses))
            self.assertTrue(any(f["L"] == 1 and f["R"] == 0 for f in poses))
        self.assertEqual(frames[0], frames[-1])

    def test_full_standard_and_vbridger_rig_budget(self):
        bounds = {pid: [lo, hi] for pid, (lo, _, hi) in planner.DEFAULT_RANGES.items() if pid != "ParamCheek"}
        defaults = {pid: base for pid, (_, base, _) in planner.DEFAULT_RANGES.items() if pid != "ParamCheek"}
        frames, omitted = planner.build({"bounds": bounds, "defaults": defaults}, {})
        self.assertEqual(omitted, [])
        self.assertTrue(24 <= len(frames) <= 32, f"Expected 24..32 poses, got {len(frames)}")
        self.assertEqual(frames[0], frames[-1])
        for pid in bounds:
            self.assertGreaterEqual(len({f[pid] for f in frames}), 2, f"Axis {pid} was never moved")

        bounds.pop("ParamCheekPuff")
        defaults.pop("ParamCheekPuff")
        bounds["ParamCheek"] = [0.0, 1.0]
        defaults["ParamCheek"] = 0.0
        frames_fb, omitted_fb = planner.build({"bounds": bounds, "defaults": defaults}, {})
        self.assertEqual(omitted_fb, [])
        self.assertGreaterEqual(len({f["ParamCheek"] for f in frames_fb}), 2)

    def test_cdi3_and_model3_discovery_and_confinement(self):
        cdi = self.dir / "char.cdi3.json"
        dump_json(cdi, {"Parameters": [{"Id": "ParamAngleX"}, {"Id": "ParamMouthOpenY"}, {"Id": "ParamJawOpen"}]})
        inv = planner.load_inventory(cdi)
        frames, _ = planner.build(inv, {})
        self.assertGreaterEqual(len(frames), 4)
        self.assertEqual(frames[0], frames[-1])

        model = self.dir / "char.model3.json"
        dump_json(self.dir / "phys.physics3.json", {
            "PhysicsSettings": [{"Input": [{"Source": {"Id": "ParamAngleY"}}],
                                 "Output": [{"Destination": {"Id": "ParamBodyAngleX"}}]}]
        })
        dump_json(self.dir / "smile.exp3.json", {"Parameters": [{"Id": "ParamMouthForm", "Value": 1.0}]})
        dump_json(self.dir / "idle.motion3.json", {"Curves": [{"Target": "Parameter", "Id": "ParamEyeBallX"}]})
        dump_json(model, {
            "FileReferences": {
                "DisplayInfo": "char.cdi3.json",
                "Physics": "phys.physics3.json",
                "Expressions": [{"File": "smile.exp3.json"}],
                "Motions": {"Idle": [{"File": "idle.motion3.json"}]},
            },
            "Groups": [{"Target": "Parameter", "Name": "EyeBlink", "Ids": ["ParamEyeLOpen", "ParamEyeROpen"]}],
        })
        out = self.dir / "out.json"
        with patch.object(planner.sys, "argv", ["plan_poses", str(model), "--out", str(out)]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(planner.main(), 0)
        written = json.loads(out.read_text(encoding="utf-8"))
        self.assertIn("ParamJawOpen", written[0])
        self.assertIn("ParamEyeBallX", written[0])
        self.assertIn("ParamEyeLOpen", written[0])

        with patch.object(planner.sys, "argv", ["plan_poses", str(model), "--out", str(out)]), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(planner.main(), 2)

        out.write_text('{"stale": true}', encoding="utf-8")
        for flag in ("--force", "-f"):
            with patch.object(planner.sys, "argv", ["plan_poses", str(model), "--out", str(out), flag]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(planner.main(), 0)
            overwritten = json.loads(out.read_text(encoding="utf-8"))
            self.assertIsInstance(overwritten, list)
            self.assertIn("ParamJawOpen", overwritten[0])
        self.assertEqual([p.name for p in self.dir.glob("*.tmp")], [])

        out_dir_target = self.dir / "existing_dir"
        out_dir_target.mkdir()
        with patch.object(planner.sys, "argv", ["plan_poses", str(model), "--out", str(out_dir_target), "--force"]), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(planner.main(), 2)

        for bad_ref in ("../escape.json", r"C:\Windows\a.json", "//server/x", "CHAR.CDI3.JSON"):
            with self.assertRaises(ValueError):
                planner.inside(self.dir, bad_ref)

    def test_workspace_junction_allowed_and_internal_or_leaf_rejected(self):
        cdi = self.dir / "char.cdi3.json"
        dump_json(cdi, {"Parameters": [{"Id": "ParamAngleX"}, {"Id": "ParamMouthOpenY"}]})
        ext_dir = self.dir / "ext"
        nested = ext_dir / "nested"
        nested.mkdir(parents=True)
        (nested / "hidden.cdi3.json").write_text(cdi.read_text(encoding="utf-8"), encoding="utf-8")
        (nested / "map.json").write_text('{"yaw":"ParamAngleX"}', encoding="utf-8")
        dump_json(nested / "nested.model3.json", {"FileReferences": {"DisplayInfo": "hidden.cdi3.json"}})

        if os.name == "nt":
            junc = self.dir / "linked_dir"
            make_junction(junc, ext_dir)
            self.addCleanup(remove_junction, junc)

            with patch.object(Path, "is_junction", return_value=False, create=True):
                self.assertTrue(planner._is_link(junc))
            with patch.object(Path, "is_junction", None, create=True):
                self.assertTrue(planner._is_link(junc))

            inv_j = planner.load_inventory(junc / "nested" / "hidden.cdi3.json")
            self.assertIn("ParamAngleX", inv_j["bounds"])
            junc_out = junc / "nested" / "out_junc.json"
            with patch.object(planner.sys, "argv", [
                "plan_poses", str(junc / "nested" / "nested.model3.json"),
                "--map", str(junc / "nested" / "map.json"),
                "--out", str(junc_out),
            ]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(planner.main(), 0)
            with patch.object(planner.sys, "argv", [
                "plan_poses", str(junc / "nested" / "hidden.cdi3.json"),
                "--out", str(junc_out),
            ]), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(planner.main(), 2)
            for flag in ("--force", "-f"):
                with patch.object(planner.sys, "argv", [
                    "plan_poses", str(junc / "nested" / "hidden.cdi3.json"),
                    "--out", str(junc_out), flag,
                ]), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(planner.main(), 0)

            model = self.dir / "junc.model3.json"
            dump_json(model, {"FileReferences": {"DisplayInfo": "linked_dir/nested/hidden.cdi3.json"}})
            with self.assertRaises(ValueError):
                planner.load_inventory(model)
            with patch.object(Path, "is_junction", None, create=True):
                with self.assertRaises(ValueError):
                    planner.load_inventory(model)

            with self.assertRaises(ValueError):
                planner.load_inventory(junc)
            for argv in (
                ["plan_poses", str(junc), "--out", str(self.dir / "bad_in.json")],
                ["plan_poses", str(cdi), "--map", str(junc), "--out", str(self.dir / "bad_map.json")],
                ["plan_poses", str(cdi), "--out", str(junc)],
                ["plan_poses", str(cdi), "--out", str(junc), "--force"],
            ):
                with patch.object(planner.sys, "argv", argv), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(planner.main(), 2)

        ws_sym = self.dir / "ws_sym"
        sym_in = self.dir / "sym_in.cdi3.json"
        sym_out = self.dir / "sym_out.json"
        broken_sym = self.dir / "broken_out.json"
        pkg_sym = self.dir / "pkg_sym.cdi3.json"
        try:
            os.symlink(ext_dir, ws_sym, target_is_directory=True)
            os.symlink(cdi, sym_in)
            os.symlink(nested / "map.json", sym_out)
            os.symlink(self.dir / "missing.json", broken_sym)
            os.symlink(nested / "hidden.cdi3.json", pkg_sym)
        except OSError:
            pkg_sym.write_text(cdi.read_text("utf-8"), encoding="utf-8")
            sym_out.write_text('{"yaw":"ParamAngleX"}', encoding="utf-8")
            sym_set = {str(cdi), str(sym_out), str(broken_sym), str(pkg_sym)}
            orig_is_symlink = Path.is_symlink
            with patch.object(Path, "is_symlink", lambda p: str(p) in sym_set or orig_is_symlink(p)):
                with patch.object(planner.sys, "argv", [
                    "plan_poses", str(cdi), "--out", str(self.dir / "mock_x1.json"),
                ]), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(planner.main(), 0)
                bad_model = self.dir / "sym_pkg.model3.json"
                dump_json(bad_model, {"FileReferences": {"DisplayInfo": "pkg_sym.cdi3.json"}})
                with self.assertRaises(ValueError):
                    planner.load_inventory(bad_model)
                for argv in (
                    ["plan_poses", str(broken_sym), "--out", str(self.dir / "x_broken.json")],
                    ["plan_poses", str(cdi), "--out", str(sym_out)],
                    ["plan_poses", str(cdi), "--out", str(sym_out), "--force"],
                    ["plan_poses", str(cdi), "--out", str(broken_sym), "--force"],
                ):
                    with patch.object(planner.sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(planner.main(), 2)
        else:
            with patch.object(planner.sys, "argv", [
                "plan_poses", str(ws_sym / "nested" / "hidden.cdi3.json"),
                "--out", str(ws_sym / "nested" / "sym_ws_out.json"),
            ]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(planner.main(), 0)

            with patch.object(planner.sys, "argv", [
                "plan_poses", str(sym_in), "--out", str(self.dir / "x1.json"),
            ]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(planner.main(), 0)

            bad_model = self.dir / "sym_pkg.model3.json"
            dump_json(bad_model, {"FileReferences": {"DisplayInfo": "pkg_sym.cdi3.json"}})
            with self.assertRaises(ValueError):
                planner.load_inventory(bad_model)

            for argv in (
                ["plan_poses", str(broken_sym), "--out", str(self.dir / "x_broken.json")],
                ["plan_poses", str(cdi), "--out", str(sym_out)],
                ["plan_poses", str(cdi), "--out", str(sym_out), "--force"],
                ["plan_poses", str(cdi), "--out", str(broken_sym), "--force"],
            ):
                with patch.object(planner.sys, "argv", argv), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(planner.main(), 2)

    def test_inside_relative_root_and_non_list_model3_fields(self):
        sub = self.dir / "rel_pkg"
        sub.mkdir()
        (sub / "a.cdi3.json").write_text('{"Parameters":[{"Id":"ParamAngleX"}]}', encoding="utf-8")
        old_cwd = Path.cwd()
        try:
            os.chdir(self.dir)
            found = planner.inside(Path("rel_pkg"), "a.cdi3.json")
            self.assertEqual(found, (sub / "a.cdi3.json").resolve())
        finally:
            os.chdir(old_cwd)

        for field, filename, bad_doc in (
            ("Physics", "bad.physics3.json", {"PhysicsSettings": [{"Input": None, "Output": []}]}),
            ("Physics", "bad2.physics3.json", {"PhysicsSettings": [{"Input": [], "Output": {}}]}),
            ("Expressions", "bad.exp3.json", {"Parameters": "not-a-list"}),
            ("Motions", "bad.motion3.json", {"Curves": None}),
        ):
            with self.subTest(field=field, filename=filename):
                pkg = self.dir / f"pkg_{filename}"
                pkg.mkdir()
                dump_json(pkg / filename, bad_doc)
                if field == "Expressions":
                    refs = {"Expressions": [{"File": filename}]}
                elif field == "Motions":
                    refs = {"Motions": {"Idle": [{"File": filename}]}}
                else:
                    refs = {"Physics": filename}
                m = pkg / "m.model3.json"
                dump_json(m, {"FileReferences": refs})
                with self.assertRaises(ValueError):
                    planner.load_inventory(m)


class CubismPoseUnitTests(unittest.TestCase):
    def setUp(self):
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"unit_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = (self.dir / "fixture.cmo3").resolve()
        self.path.write_bytes(b"cmo3-stub")
        self.values = {"Turn": 2.0, "Jaw": 0.0, "Light": 0.5}
        self.actions: list[dict[str, float]] = []
        self.active = "test"
        self.partial = False
        self.calls: list[str] = []

    def api(self, method: str, data: dict) -> dict:
        self.calls.append(method)
        if method == "GetCurrentEditMode":
            return {"EditMode": "Modeling"}
        if method == "GetCurrentModelUID":
            return {"ModelUID": self.active}
        if method == "GetDocuments":
            return {"ModelingDocuments": [{"DocumentFilePath": str(self.path), "Views": [{"ModelUID": "test"}]}]}
        if method == "GetParameters":
            return {"Parameters": [{"Id": key, "Min": -18, "Max": 26, "Default": v} for key, v in self.values.items()]}
        if method == "GetParameterValues":
            return {"Parameters": [{"Id": k, "Value": v} for k, v in self.values.items() if not self.partial or k != "Light"]}
        if method == "SetParameterValues":
            self.values.update({x["Id"]: x["Value"] for x in data["Parameters"]})
            self.actions.append(self.values.copy())
        elif method != "ClearParameterValues":
            raise AssertionError(method)
        return {}

    def test_complete_baseline_and_single_target_cache(self):
        self.partial = True
        with self.assertRaises(client.CheckError):
            client.run(self.api, self.path, [{"Turn": 1}], 0)
        self.assertFalse(self.actions)

        self.partial = False
        self.calls.clear()
        poses = [{"Turn": -10}, {"Turn": 10}, {"Jaw": 0.5}, {"Turn": 2}]
        with patch.object(client.time, "sleep"):
            report = client.run(self.api, self.path, poses, 0)
        self.assertTrue(report["restored"])
        self.assertLessEqual(self.calls.count("GetDocuments"), 4)

    def test_standard_planner_and_cli_abbreviations(self):
        self.values = {"ParamAngleX": 0.0}
        with patch.object(client.time, "sleep"):
            result = client.run(self.api, self.path, [], 0, standard=True)
        self.assertTrue(result["restored"])

        with patch.object(client.sys, "argv", ["probe", str(self.path), "--s"]), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            client.main()
        self.assertEqual(stop.exception.code, 2)

        self.actions.clear()
        observed = client.run(self.api, self.path, [], 0)
        self.assertEqual(observed["values"], self.values)
        self.assertIsNone(observed["restored"])
        self.assertFalse(self.actions)

    def test_all_poses_validated_first_and_reset_between_poses(self):
        for bad in [{"other": 0}, {"Turn": 27}]:
            with self.assertRaises(client.CheckError):
                client.run(self.api, self.path, [{"Turn": 13}, bad], 0)
        self.assertFalse(self.actions)

        initial = self.values.copy()
        with patch.object(client.time, "sleep"):
            report = client.run(self.api, self.path, [{"Turn": 13}, {"Jaw": 0.7}], 0)
        self.assertTrue(report["restored"])
        self.assertEqual(self.actions[1]["Turn"], 2.0)
        self.assertEqual(self.values, initial)

    def test_tolerance_and_allow_idle_drift(self):
        def drifting_api(method: str, data: dict) -> dict:
            resp = self.api(method, data)
            if method == "GetParameterValues" and self.actions:
                for row in resp["Parameters"]:
                    if row["Id"] == "Turn":
                        row["Value"] += 5e-4
                    elif row["Id"] == "Light":
                        row["Value"] += 0.25
            return resp

        with patch.object(client.time, "sleep"), self.assertRaisesRegex(client.CheckError, "tolerance"):
            client.run(drifting_api, self.path, [{"Turn": 10}], 0, tolerance=1e-3, allow_idle_drift=False)

        with patch.object(client.time, "sleep"):
            rep = client.run(drifting_api, self.path, [{"Turn": 10}], 0, tolerance=1e-3, allow_idle_drift=True)
        self.assertTrue(rep["restored"])

        with patch.object(client.time, "sleep"), self.assertRaisesRegex(client.CheckError, "tolerance"):
            client.run(drifting_api, self.path, [{"Turn": 10}], 0, tolerance=1e-4, allow_idle_drift=True)

    def test_timeout_and_exception_preservation_in_finally(self):
        initial = self.values.copy()
        ticks = iter([0.0, 0.0, 5.0])
        with patch.object(client.time, "sleep"), patch.object(client.time, "monotonic", side_effect=lambda: next(ticks, 10.0)):
            with self.assertRaisesRegex(client.CheckError, "Timeout"):
                client.run(self.api, self.path, [{"Turn": 5}, {"Turn": -5}], 0, timeout=1.0)
        self.assertEqual(self.values, initial)

        self.actions.clear()
        def broken_after_write(method: str, data: dict) -> dict:
            resp = self.api(method, data)
            if method == "SetParameterValues" and len(self.actions) == 1:
                raise TimeoutError("primary read timeout")
            if method == "SetParameterValues" and len(self.actions) == 2:
                raise ConnectionError("secondary restore failure")
            return resp

        with patch.object(client.time, "sleep"), self.assertRaisesRegex(TimeoutError, "primary read timeout"):
            client.run(broken_after_write, self.path, [{"Turn": 20}], 0)

        for switch in ("SetParameterValues", "GetParameterValues"):
            with self.subTest(switch=switch):
                self.active = "test"
                self.actions.clear()

                def doc_switch(method: str, data: dict) -> dict:
                    resp = self.api(method, data)
                    if method == switch and len(self.actions) == 2:
                        self.active = "other"
                    return resp

                with patch.object(client.time, "sleep"), self.assertRaisesRegex(client.CheckError, "restoration"):
                    client.run(doc_switch, self.path, [{"Turn": 10}], 0)

    def test_token_cache_permissions_and_junction_rejection(self):
        tok_file = self.dir / "tokens.json"
        client.save_token_cache(tok_file, "cubism", "secret-cub")
        client.save_token_cache(tok_file, "vts", "secret-vts")
        loaded = client.load_token_cache(tok_file)
        self.assertEqual(loaded, {"cubism": "secret-cub", "vts": "secret-vts"})
        if os.name == "posix":
            self.assertEqual(tok_file.stat().st_mode & 0o777, 0o600)

        assert _MOD_REAL is not None
        target = _MOD_REAL / "unit_nested"
        nested = target / "nested"
        nested.mkdir(parents=True, exist_ok=True)
        (nested / "model.cmo3").write_bytes(b"cmo3")
        (nested / "poses.json").write_text('[{"Turn": 1}]', encoding="utf-8")

        with self.assertRaisesRegex(client.CheckError, "regular file"):
            client.read_poses(target)
        for argv in (
            ["cubism_pose", str(target)],
            ["cubism_pose", str(target), "--runtime", "vts"],
            ["cubism_pose", str(self.path), "--token-file", str(target)],
        ):
            with patch.object(client.sys, "argv", argv), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(client.main(), 2)

        if os.name == "nt":
            assert _MOD_JUNC is not None
            junc = _MOD_JUNC
            junc_sub = junc / "unit_nested"

            with patch.object(Path, "is_junction", return_value=False, create=True):
                self.assertTrue(client._is_link(junc))
            with patch.object(Path, "is_junction", None, create=True):
                self.assertTrue(client._is_link(junc))

            client.save_token_cache(junc_sub / "nested" / "tok.json", "cubism", "junc-tok")
            self.assertEqual(client.load_token_cache(junc_sub / "nested" / "tok.json"), {"cubism": "junc-tok"})
            self.assertEqual(client.read_poses(junc_sub / "nested" / "poses.json"), [{"Turn": 1.0}])

            with patch.object(Path, "is_junction", None, create=True):
                self.assertEqual(client.read_poses(junc_sub / "nested" / "poses.json"), [{"Turn": 1.0}])

            with self.assertRaisesRegex(client.CheckError, "junction"):
                client.save_token_cache(junc, "cubism", "abc")
            with self.assertRaisesRegex(client.CheckError, "junction"):
                client.read_poses(junc)
            for argv in (
                ["cubism_pose", str(junc)],
                ["cubism_pose", str(junc), "--runtime", "vts"],
                ["cubism_pose", str(self.path), "--token-file", str(junc)],
            ):
                with patch.object(client.sys, "argv", argv), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(client.main(), 2)

        ws_sym = self.dir / "ws_sym"
        sym_cmo3 = self.dir / "sym.cmo3"
        broken_cmo3 = self.dir / "broken.cmo3"
        sym_poses = self.dir / "sym_poses.json"
        broken_poses = self.dir / "broken_poses.json"
        sym_tok = self.dir / "sym_tok.json"
        try:
            os.symlink(target, ws_sym, target_is_directory=True)
            os.symlink(self.path, sym_cmo3)
            os.symlink(self.dir / "missing.cmo3", broken_cmo3)
            os.symlink(nested / "poses.json", sym_poses)
            os.symlink(self.dir / "missing_poses.json", broken_poses)
            os.symlink(tok_file, sym_tok)
        except OSError:
            sym_set = {str(nested / "poses.json"), str(broken_poses), str(tok_file), str(self.path)}
            orig_is_symlink = Path.is_symlink
            with patch.object(Path, "is_symlink", lambda p: str(p) in sym_set or orig_is_symlink(p)):
                self.assertEqual(client.read_poses(nested / "poses.json"), [{"Turn": 1.0}])
                with self.assertRaises(client.CheckError):
                    client.read_poses(broken_poses)
                with self.assertRaises(client.CheckError):
                    client.save_token_cache(tok_file, "cubism", "abc")
                for argv in (
                    ["cubism_pose", str(self.path)],
                    ["cubism_pose", str(broken_cmo3)],
                ):
                    with patch.object(client.sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(client.main(), 2)
        else:
            self.assertEqual(client.read_poses(ws_sym / "nested" / "poses.json"), [{"Turn": 1.0}])
            self.assertEqual(client.read_poses(sym_poses), [{"Turn": 1.0}])
            with self.assertRaises(client.CheckError):
                client.read_poses(broken_poses)
            with self.assertRaises(client.CheckError):
                client.save_token_cache(sym_tok, "cubism", "abc")
            for argv in (
                ["cubism_pose", str(sym_cmo3)],
                ["cubism_pose", str(broken_cmo3)],
                ["cubism_pose", str(broken_cmo3), "--runtime", "vts"],
                ["cubism_pose", str(self.path), "--token-file", str(sym_tok)],
            ):
                with patch.object(client.sys, "argv", argv), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(client.main(), 2)


class RFC6455AndLoopbackE2ETests(unittest.TestCase):
    def setUp(self):
        assert _MOD_DIR is not None
        self.dir = _MOD_DIR / f"e2e_{self._testMethodName}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def test_handshake_leftover_and_interleaved_ping_pong_fragments(self):
        received_pongs: list[bytes] = []

        def handler(conn: socket.socket, req: bytes):
            accept = ws_accept_key(req)
            first_frame = ws_server_frame(0x1, b"hello-leftover")
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii") + first_frame
            )
            fin, op, msg = ws_read_client_frame(conn)
            assert fin and op == 0x1 and msg == b"ping-me"

            conn.sendall(ws_server_frame(0x1, b'{"part1":', fin=False))
            conn.sendall(ws_server_frame(0x9, b"hb1", fin=True))
            _, p1_op, p1_pay = ws_read_client_frame(conn)
            received_pongs.append((p1_op, p1_pay))
            conn.sendall(ws_server_frame(0x0, b'"ok",', fin=False))
            conn.sendall(ws_server_frame(0xA, b"ignored-pong", fin=True))
            conn.sendall(ws_server_frame(0x9, b"hb2", fin=True))
            _, p2_op, p2_pay = ws_read_client_frame(conn)
            received_pongs.append((p2_op, p2_pay))
            conn.sendall(ws_server_frame(0x0, b'"n":2}', fin=True))
            try:
                ws_read_client_frame(conn)
            except EOFError:
                pass

        port, stop = start_ws_server(handler)
        self.addCleanup(stop)
        with client.RFC6455Client("127.0.0.1", port) as ws:
            self.assertEqual(ws.recv(timeout=2.0), "hello-leftover")
            ws.send("ping-me")
            self.assertEqual(ws.recv(timeout=2.0), '{"part1":"ok","n":2}')
        self.assertEqual(received_pongs, [(0xA, b"hb1"), (0xA, b"hb2")])

    def test_rejects_masked_server_frame_and_nonzero_rsv_and_oversize(self):
        for bad_frame in (
            ws_server_frame(0x1, b"bad", masked=True),
            ws_server_frame(0x1, b"bad", rsv=1),
            ws_server_frame(0x1, b"x" * 64),
        ):
            def handler(conn: socket.socket, req: bytes, frame=bad_frame):
                accept = ws_accept_key(req)
                conn.sendall(
                    (
                        "HTTP/1.1 101 Switching Protocols\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                    ).encode("ascii") + frame
                )

            port, stop = start_ws_server(handler)
            self.addCleanup(stop)
            with client.RFC6455Client("127.0.0.1", port, max_size=32) as ws:
                with self.assertRaises(client.CheckError):
                    ws.recv(timeout=2.0)

    def test_cubism_e2e_with_stale_token_refresh(self):
        cmo3 = (self.dir / "model.cmo3").resolve()
        cmo3.write_bytes(b"cmo3")
        tok_file = self.dir / "tokens.json"
        dump_json(tok_file, {"cubism": "stale-cub-token", "vts": "keep-vts-token"})

        state = {
            "params": {
                "ParamAngleX": 0.0,
                "ParamAngleY": 0.0,
                "ParamMouthOpenY": 0.0,
                "ParamJawOpen": 0.0,
            },
            "approved": False,
        }

        def handler(conn: socket.socket, req: bytes):
            accept = ws_accept_key(req)
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii")
            )
            while True:
                try:
                    _, op, payload = ws_read_client_frame(conn)
                except EOFError:
                    break
                if op == 0x8:
                    conn.sendall(ws_server_frame(0x8, b"\x03\xe8"))
                    break
                if op != 0x1:
                    continue
                msg = json.loads(payload.decode("utf-8"))
                method = msg["Method"]
                data = msg.get("Data") or {}
                rid = msg["RequestId"]
                resp_data: dict = {}
                if method == "RegisterPlugin":
                    if data.get("Token") == "stale-cub-token":
                        state["approved"] = False
                        resp_data = {}
                    else:
                        state["approved"] = True
                        resp_data = {"Token": "fresh-cub-token-999"}
                elif method == "GetIsApproval":
                    resp_data = {"Result": state["approved"]}
                elif method == "GetCurrentEditMode":
                    resp_data = {"EditMode": "Modeling"}
                elif method == "GetCurrentModelUID":
                    resp_data = {"ModelUID": "uid-1"}
                elif method == "GetDocuments":
                    resp_data = {"ModelingDocuments": [{"DocumentFilePath": str(cmo3), "Views": [{"ModelUID": "uid-1"}]}]}
                elif method == "GetParameters":
                    resp_data = {"Parameters": [
                        {"Id": "ParamAngleX", "Min": -30.0, "Max": 30.0, "Default": 0.0},
                        {"Id": "ParamAngleY", "Min": -30.0, "Max": 30.0, "Default": 0.0},
                        {"Id": "ParamMouthOpenY", "Min": 0.0, "Max": 1.0, "Default": 0.0},
                        {"Id": "ParamJawOpen", "Min": 0.0, "Max": 1.0, "Default": 0.0},
                    ]}
                elif method == "GetParameterValues":
                    resp_data = {"Parameters": [{"Id": k, "Value": v} for k, v in state["params"].items()]}
                elif method == "SetParameterValues":
                    for item in data["Parameters"]:
                        state["params"][item["Id"]] = float(item["Value"])
                elif method == "ClearParameterValues":
                    state["params"] = {k: 0.0 for k in state["params"]}
                conn.sendall(ws_server_frame(0x1, json.dumps({
                    "RequestId": rid, "Type": "Response", "Method": method, "Data": resp_data
                }).encode("utf-8")))

        port, stop = start_ws_server(handler)
        self.addCleanup(stop)
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        argv = [
            "cubism_pose", str(cmo3),
            "--runtime", "cubism", "--standard", "--port", str(port),
            "--hold-ms", "20", "--wait", "5", "--token-file", str(tok_file),
        ]
        with patch.object(client.sys, "argv", argv), \
                patch.object(client.time, "sleep"), \
                contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = client.main()
        self.assertEqual(rc, 0, err_buf.getvalue())
        report = json.loads(out_buf.getvalue())
        self.assertEqual(report["runtime"], "cubism")
        self.assertTrue(report["restored"])
        self.assertGreaterEqual(len(report["samples"]), 8)
        self.assertNotIn("fresh-cub-token-999", out_buf.getvalue())
        self.assertNotIn("fresh-cub-token-999", err_buf.getvalue())
        saved = json.loads(tok_file.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"cubism": "fresh-cub-token-999", "vts": "keep-vts-token"})

    def test_vts_e2e_protocol_api_error_and_idle_drift(self):
        vtube = (self.dir / "model.vtube.json").resolve()
        vtube.write_text("{}", encoding="utf-8")
        tok_file = self.dir / "tokens.json"
        dump_json(tok_file, {"cubism": "keep-cub", "vts": "stale-vts"})

        vts_state = {
            "params": {
                "ParamAngleX": 0.0,
                "ParamMouthOpenY": 0.0,
                "ParamEyeLOpen": 1.0,
            },
            "model_loaded": True,
            "inject_count": 0,
        }

        def handler(conn: socket.socket, req: bytes):
            accept = ws_accept_key(req)
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii")
            )
            while True:
                try:
                    _, op, payload = ws_read_client_frame(conn)
                except EOFError:
                    break
                if op == 0x8:
                    conn.sendall(ws_server_frame(0x8, b"\x03\xe8"))
                    break
                if op != 0x1:
                    continue
                msg = json.loads(payload.decode("utf-8"))
                rid = msg["requestID"]
                mtype = msg["messageType"]
                mdata = msg.get("data") or {}
                resp_type = mtype[:-7] + "Response"
                resp_data: dict = {}

                if mtype == "AuthenticationRequest":
                    tok = mdata.get("authenticationToken")
                    if tok == "stale-vts-apierror":
                        resp_type = "APIError"
                        resp_data = {"errorID": 8, "message": "Invalid authentication token"}
                    else:
                        resp_data = {"authenticated": tok == "fresh-vts-token-777", "reason": "ok" if tok == "fresh-vts-token-777" else "stale"}
                elif mtype == "AuthenticationTokenRequest":
                    resp_data = {"authenticationToken": "fresh-vts-token-777"}
                elif mtype == "Live2DParameterListRequest":
                    if not vts_state["model_loaded"]:
                        resp_data = {"modelLoaded": False}
                    else:
                        blink_val = 0.2 if vts_state["inject_count"] > 0 else 1.0
                        resp_data = {
                            "modelLoaded": True,
                            "modelName": "TestVTS",
                            "modelID": "vts-01",
                            "parameters": [
                                {"name": "ParamAngleX", "min": -30.0, "max": 30.0, "defaultValue": 0.0, "value": vts_state["params"]["ParamAngleX"]},
                                {"id": "ParamMouthOpenY", "min": 0.0, "max": 1.0, "defaultValue": 0.0, "value": vts_state["params"]["ParamMouthOpenY"]},
                                {"name": "ParamEyeLOpen", "min": 0.0, "max": 1.0, "defaultValue": 1.0, "value": blink_val},
                            ],
                        }
                elif mtype == "InjectParameterDataRequest":
                    if any(x["id"] == "TRIGGER_API_ERROR" for x in mdata.get("parameterValues", [])):
                        resp_type = "APIError"
                        resp_data = {"errorID": 50, "message": "Simulated VTS error"}
                    else:
                        vts_state["inject_count"] += 1
                        for item in mdata.get("parameterValues", []):
                            vts_state["params"][item["id"]] = float(item["value"])
                conn.sendall(ws_server_frame(0x1, json.dumps({
                    "apiName": "VTubeStudioPublicAPI",
                    "apiVersion": "1.0",
                    "requestID": rid,
                    "messageType": resp_type,
                    "data": resp_data,
                }).encode("utf-8")))

        port, stop = start_ws_server(handler)
        self.addCleanup(stop)
        poses_file = self.dir / "vts_poses.json"
        dump_json(poses_file, [{"ParamAngleX": -30.0, "ParamMouthOpenY": 0.8}, {"ParamAngleX": 30.0}])
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        argv = [
            "cubism_pose", str(vtube),
            "--runtime", "vts", "--poses", str(poses_file),
            "--port", str(port), "--hold-ms", "20", "--allow-idle-drift",
            "--token-file", str(tok_file),
        ]
        with patch.object(client.sys, "argv", argv), \
                patch.object(client.time, "sleep"), \
                contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = client.main()
        self.assertEqual(rc, 0, err_buf.getvalue())
        rep = json.loads(out_buf.getvalue())
        self.assertEqual(rep["runtime"], "vts")
        self.assertEqual(rep["model_name"], "TestVTS")
        self.assertTrue(rep["restored"])
        self.assertNotIn("fresh-vts-token-777", out_buf.getvalue())
        self.assertNotIn("fresh-vts-token-777", err_buf.getvalue())
        self.assertEqual(
            json.loads(tok_file.read_text(encoding="utf-8")),
            {"cubism": "keep-cub", "vts": "fresh-vts-token-777"},
        )

        with client.RFC6455Client("127.0.0.1", port) as ws:
            vts = client.VTSClient(ws)
            with self.assertRaisesRegex(client.CheckError, "VTS APIError \\(50\\)"):
                vts.call("InjectParameterDataRequest", {"parameterValues": [{"id": "TRIGGER_API_ERROR", "value": 0}]})
            vts_state["model_loaded"] = False
            with self.assertRaisesRegex(client.CheckError, "No Live2D model"):
                client.run_vts(vts.call, "TestVTS", [], 0.02)

        dump_json(tok_file, {"cubism": "keep-cub", "vts": "stale-vts-apierror"})
        with client.RFC6455Client("127.0.0.1", port) as ws:
            vts = client.VTSClient(ws)
            with contextlib.redirect_stderr(io.StringIO()):
                vts.authenticate(5.0, token_file=tok_file)
        self.assertEqual(
            json.loads(tok_file.read_text(encoding="utf-8")),
            {"cubism": "keep-cub", "vts": "fresh-vts-token-777"},
        )

    def test_workspace_junction_cubism_and_vts_e2e(self):
        assert _MOD_REAL is not None
        real_ws = _MOD_REAL / "e2e_ws"
        real_ws.mkdir(parents=True, exist_ok=True)
        cmo3 = (real_ws / "avatar.cmo3").resolve()
        cmo3.write_bytes(b"cmo3")
        vtube = real_ws / "avatar.vtube.json"
        vtube.write_text("{}", encoding="utf-8")
        poses_file = real_ws / "poses.json"
        dump_json(poses_file, [{"ParamAngleX": 15.0}])
        tok_file = real_ws / "tokens.json"
        dump_json(tok_file, {"cubism": "tok-c", "vts": "tok-v"})

        if os.name == "nt":
            assert _MOD_JUNC is not None
            ws_link = _MOD_JUNC / "e2e_ws"
        else:
            ws_link = self.dir / "ws_sym"
            try:
                os.symlink(real_ws, ws_link, target_is_directory=True)
            except OSError:
                self.skipTest("OS does not allow unprivileged symlinks")

        cub_params = {"ParamAngleX": 0.0}
        vts_params = {"ParamAngleX": 0.0}

        def handler(conn: socket.socket, req: bytes):
            accept = ws_accept_key(req)
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode("ascii")
            )
            while True:
                try:
                    _, op, payload = ws_read_client_frame(conn)
                except EOFError:
                    break
                if op == 0x8:
                    conn.sendall(ws_server_frame(0x8, b"\x03\xe8"))
                    break
                if op != 0x1:
                    continue
                msg = json.loads(payload.decode("utf-8"))
                if "Method" in msg:
                    method = msg["Method"]
                    rid = msg["RequestId"]
                    data = msg.get("Data") or {}
                    rdata: dict = {}
                    if method == "RegisterPlugin":
                        rdata = {"Token": "tok-c"}
                    elif method == "GetIsApproval":
                        rdata = {"Result": True}
                    elif method == "GetCurrentEditMode":
                        rdata = {"EditMode": "Modeling"}
                    elif method == "GetCurrentModelUID":
                        rdata = {"ModelUID": "uid-junc"}
                    elif method == "GetDocuments":
                        rdata = {"ModelingDocuments": [{"DocumentFilePath": str(cmo3), "Views": [{"ModelUID": "uid-junc"}]}]}
                    elif method == "GetParameters":
                        rdata = {"Parameters": [{"Id": "ParamAngleX", "Min": -30.0, "Max": 30.0, "Default": 0.0}]}
                    elif method == "GetParameterValues":
                        rdata = {"Parameters": [{"Id": "ParamAngleX", "Value": cub_params["ParamAngleX"]}]}
                    elif method == "SetParameterValues":
                        for row in data["Parameters"]:
                            cub_params[row["Id"]] = float(row["Value"])
                    elif method == "ClearParameterValues":
                        cub_params["ParamAngleX"] = 0.0
                    conn.sendall(ws_server_frame(0x1, json.dumps({
                        "RequestId": rid, "Type": "Response", "Method": method, "Data": rdata
                    }).encode("utf-8")))
                else:
                    rid = msg["requestID"]
                    mtype = msg["messageType"]
                    rdata = {}
                    if mtype == "AuthenticationRequest":
                        rdata = {"authenticated": True}
                    elif mtype == "Live2DParameterListRequest":
                        rdata = {
                            "modelLoaded": True,
                            "modelName": "JuncVTS",
                            "modelID": "j-1",
                            "parameters": [{"name": "ParamAngleX", "min": -30.0, "max": 30.0, "defaultValue": 0.0, "value": vts_params["ParamAngleX"]}],
                        }
                    elif mtype == "InjectParameterDataRequest":
                        for row in (msg.get("data") or {}).get("parameterValues", []):
                            vts_params[row["id"]] = float(row["value"])
                    conn.sendall(ws_server_frame(0x1, json.dumps({
                        "apiName": "VTubeStudioPublicAPI",
                        "apiVersion": "1.0",
                        "requestID": rid,
                        "messageType": mtype[:-7] + "Response",
                        "data": rdata,
                    }).encode("utf-8")))

        port, stop = start_ws_server(handler)
        self.addCleanup(stop)

        for runtime, target_file in (("cubism", ws_link / "avatar.cmo3"), ("vts", ws_link / "avatar.vtube.json")):
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            argv = [
                "cubism_pose", str(target_file),
                "--runtime", runtime, "--poses", str(ws_link / "poses.json"),
                "--port", str(port), "--hold-ms", "20", "--token-file", str(ws_link / "tokens.json"),
            ]
            with patch.object(client.sys, "argv", argv), \
                    patch.object(client.time, "sleep"), \
                    contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc = client.main()
            self.assertEqual(rc, 0, f"{runtime}: {err_buf.getvalue()}")
            rep = json.loads(out_buf.getvalue())
            self.assertTrue(rep["restored"])
            self.assertEqual(rep["runtime"], runtime)

    def test_atomic_crash_backup_restore_inventory_structure_and_renderer(self):
        cmo3 = (self.dir / "crash_test.cmo3").resolve()
        cmo3.write_bytes(b"cmo3")
        sdir = self.dir / ".rig-atelier"
        sdir.mkdir(exist_ok=True)
        live_vals = {"ParamAngleX": 1.5, "ParamMouthOpenY": 0.1}

        def cub_api_54(method: str, data: dict) -> dict:
            if method == "GetCurrentEditMode":
                return {"EditMode": "Modeling"}
            if method == "GetCurrentModelUID":
                return {"ModelUID": "u54"}
            if method == "GetDocuments":
                return {"ModelingDocuments": [{"DocumentFilePath": str(cmo3), "Views": [{"ModelUID": "u54"}]}]}
            if method == "GetParameters":
                return {"Parameters": [
                    {"Id": "ParamAngleX", "Min": -30.0, "Max": 30.0, "Default": 0.0},
                    {"Id": "ParamMouthOpenY", "Min": 0.0, "Max": 1.0, "Default": 0.0},
                ]}
            if method == "GetParameterValues":
                return {"Parameters": [{"Id": k, "Value": v} for k, v in live_vals.items()]}
            if method == "SetParameterValues":
                for item in data["Parameters"]:
                    live_vals[item["Id"]] = float(item["Value"])
                return {}
            if method == "ClearParameterValues":
                return {}
            if method == "GetParameterStructure":
                return {"Tree": [{"Id": "ParamAngleX"}]}
            if method == "GetPartStructure":
                return {"Parts": [{"Id": "PartHead"}]}
            if method == "GetDeformerStructure":
                return {"Deformers": [{"Id": "WarpHead"}]}
            raise client.CheckError(f"MethodNotFound: {method}")

        inv_rep = client.run(cub_api_54, cmo3, [], 0.02, structure=True, workspace_dir=self.dir)
        self.assertTrue(inv_rep["structure"]["supported"])
        self.assertIn("Parts", inv_rep["structure"]["parts"])
        self.assertTrue((sdir / "cubism_inventory.json").is_file())
        self.assertTrue((sdir / ".gitignore").is_file())

        def cub_api_53_no_struct(method: str, data: dict) -> dict:
            if method in ("GetParameterStructure", "GetPartStructure", "GetDeformerStructure"):
                raise client.CheckError(f"{method} request failed")
            return cub_api_54(method, data)

        fb_rep = client.run(cub_api_53_no_struct, cmo3, [], 0.02, structure=True, workspace_dir=self.dir)
        self.assertFalse(fb_rep["structure"]["supported"])
        self.assertEqual(fb_rep["parameters"], 2)

        dropped = False

        def crashing_api(method: str, data: dict) -> dict:
            nonlocal dropped
            if dropped:
                raise ConnectionError("Cubism socket already closed")
            if method == "SetParameterValues":
                for item in data["Parameters"]:
                    live_vals[item["Id"]] = float(item["Value"])
                dropped = True
                raise ConnectionError("Cubism socket dropped mid-pose")
            return cub_api_54(method, data)

        with patch.object(client.time, "sleep"):
            with self.assertRaises(ConnectionError):
                client.run(crashing_api, cmo3, [{"ParamAngleX": -25.0}], 0.02, workspace_dir=self.dir)

        self.assertEqual(live_vals["ParamAngleX"], -25.0)
        bfile = sdir / "last_pose_backup.json"
        self.assertTrue(bfile.is_file())
        bdoc = json.loads(bfile.read_text("utf-8"))
        self.assertFalse(bdoc["restored"])
        self.assertEqual(bdoc["values"]["ParamAngleX"], 1.5)

        with patch.object(client.time, "sleep"):
            rec = client.restore_from_backup(cub_api_54, cmo3, bfile, runtime="cubism")
        self.assertTrue(rec["restored"])
        self.assertTrue(rec["restored_from_backup"])
        self.assertAlmostEqual(live_vals["ParamAngleX"], 1.5)
        self.assertTrue(json.loads(bfile.read_text("utf-8"))["restored"])

        def vts_struct_api(mtype: str, data: dict | None = None) -> dict:
            if mtype == "Live2DParameterListRequest":
                return {
                    "modelLoaded": True,
                    "modelName": "VTS54",
                    "modelID": "v54",
                    "parameters": [{"name": "ParamAngleX", "min": -30.0, "max": 30.0, "defaultValue": 0.0, "value": 0.0}],
                }
            if mtype == "ArtMeshListRequest":
                return {"numberOfArtMeshes": 14}
            if mtype == "ExpressionStateRequest":
                return {"expressions": [{"file": "smile.exp3.json", "active": False}]}
            raise client.CheckError(mtype)

        vts_rep = client.run_vts(vts_struct_api, "VTS54", [], 0.02, structure=True, workspace_dir=self.dir)
        self.assertTrue(vts_rep["structure"]["supported"])
        self.assertEqual(vts_rep["structure"]["art_meshes"]["numberOfArtMeshes"], 14)

        cdi = self.dir / "render_char.cdi3.json"
        dump_json(cdi, {"Parameters": [{"Id": "ParamAngleX"}, {"Id": "ParamMouthOpenY"}]})
        visual_diff = load_script("visual_diff")

        class FakeLAppModel:
            def __init__(self) -> None:
                self.angle = 0.0

            def LoadModelJson(self, path_str: str) -> None:
                assert Path(path_str).is_file()

            def Resize(self, w: int, h: int) -> None:
                self.w, self.h = w, h

            def SetParameterValue(self, pid: str, val: float, weight: float) -> None:
                if pid == "ParamAngleX":
                    self.angle = val

            def Update(self) -> None:
                pass

            def Draw(self) -> None:
                pass

            def ReadPixels(self, w: int, h: int) -> bytes:
                buf = bytearray(w * h * 4)
                x0 = max(2, min(w - 10, int(w // 2 + self.angle * 0.3)))
                for y in range(8, 20):
                    for x in range(x0, x0 + 8):
                        idx = (y * w + x) * 4
                        buf[idx : idx + 4] = bytes((200, 110, 90, 255))
                return bytes(buf)

        class FakeLive2DBackend:
            inited = False
            disposed = False

            @classmethod
            def init(cls) -> None:
                cls.inited = True

            @classmethod
            def dispose(cls) -> None:
                cls.disposed = True

            LAppModel = FakeLAppModel

        render_dir_1 = self.dir / "renders_l2d"
        poses_in = [{"ParamAngleX": -20.0}, {"ParamAngleX": 0.0}, {"ParamAngleX": 20.0}]
        r_rep = client.render_poses_offline(
            cdi, poses_in, render_dir_1, renderer="live2d-py", width=32, height=32, backend=FakeLive2DBackend
        )
        self.assertTrue(FakeLive2DBackend.inited and FakeLive2DBackend.disposed)
        self.assertEqual(r_rep["poses_rendered"], 3)
        vd_rep = visual_diff.analyze(frames=r_rep["frames"])
        self.assertTrue(vd_rep["ok"], vd_rep)

        render_dir_2 = self.dir / "renders_p2l"
        def fake_p2l_cb(mpath: Path, pose: dict, w: int, h: int) -> bytes:
            buf = bytearray(w * h * 4)
            shift = int(pose.get("ParamAngleX", 0.0) * 0.2)
            for y in range(6, 16):
                for x in range(10 + shift, 18 + shift):
                    buf[(y * w + x) * 4 : (y * w + x) * 4 + 4] = bytes((120, 180, 210, 255))
            return bytes(buf)

        r_p2l = client.render_poses_offline(
            cdi, poses_in, render_dir_2, renderer="p2l-player", width=32, height=32, backend=fake_p2l_cb
        )
        self.assertEqual(r_p2l["poses_rendered"], 3)
        self.assertTrue(visual_diff.analyze(frames=r_p2l["frames"])["ok"])

        with patch.object(client.shutil, "which", return_value=None):
            with self.assertRaisesRegex(client.CheckError, "p2l-player"):
                client.render_poses_offline(cdi, poses_in, self.dir / "no_bin", renderer="p2l-player")

    def test_ci_env_backup_explicit_readonly_0555_inventory_and_json_cli_errors(self):
        ci_ws = self.dir / "ci_live_ws"
        ci_ws.mkdir(parents=True, exist_ok=True)
        cmo3 = (ci_ws / "ci_avatar.cmo3").resolve()
        cmo3.write_bytes(b"cmo3")
        vals = {"ParamAngleX": 0.0}

        def api_ci(method: str, data: dict) -> dict:
            if method == "GetCurrentEditMode":
                return {"EditMode": "Modeling"}
            if method == "GetCurrentModelUID":
                return {"ModelUID": "uci"}
            if method == "GetDocuments":
                return {"ModelingDocuments": [{"DocumentFilePath": str(cmo3), "Views": [{"ModelUID": "uci"}]}]}
            if method == "GetParameters":
                return {"Parameters": [{"Id": "ParamAngleX", "Min": -30.0, "Max": 30.0, "Default": 0.0}]}
            if method == "GetParameterValues":
                return {"Parameters": [{"Id": "ParamAngleX", "Value": vals["ParamAngleX"]}]}
            if method == "SetParameterValues":
                for p in data["Parameters"]:
                    vals[p["Id"]] = float(p["Value"])
                return {}
            if method == "ClearParameterValues":
                return {}
            raise client.CheckError(method)

        with patch.dict(os.environ, {"CI": "1"}, clear=False), patch.object(client.time, "sleep"):
            inv_only = client.run(api_ci, cmo3, [], 0.02, workspace_dir=ci_ws)
            self.assertEqual(inv_only["parameters"], 1)
            self.assertFalse((ci_ws / ".rig-atelier").exists())

            pose_rep = client.run(api_ci, cmo3, [{"ParamAngleX": 12.0}], 0.02, workspace_dir=ci_ws)
            self.assertTrue(pose_rep["restored"])
            bpath = ci_ws / ".rig-atelier" / "last_pose_backup.json"
            self.assertTrue(bpath.is_file())
            self.assertTrue(json.loads(bpath.read_text("utf-8"))["restored"])

        ro_ws = self.dir / "ro_0555_ws"
        ro_ws.mkdir(parents=True, exist_ok=True)
        with patch.object(Path, "mkdir", side_effect=PermissionError("0555 read-only directory")):
            ro_rep = client.run(api_ci, cmo3, [], 0.02, workspace_dir=ro_ws)
            self.assertEqual(ro_rep["parameters"], 1)

        planner = load_script("plan_poses")
        plan_err = io.StringIO()
        with patch.object(planner.sys, "argv", ["plan_poses", str(self.dir / "missing_inv.json"), "--out", str(self.dir / "o.json")]), \
                contextlib.redirect_stderr(plan_err):
            self.assertEqual(planner.main(), 2)
        plan_err_doc = json.loads(plan_err.getvalue())
        self.assertFalse(plan_err_doc["ok"])
        self.assertEqual(len(plan_err_doc["craft_remediation"].splitlines()), 2)

        cub_err = io.StringIO()
        with patch.object(client.sys, "argv", ["cubism_pose", str(self.dir / "missing_model.cmo3")]), \
                contextlib.redirect_stderr(cub_err):
            self.assertEqual(client.main(), 2)
        cub_err_doc = json.loads(cub_err.getvalue())
        self.assertFalse(cub_err_doc["ok"])
        self.assertEqual(len(cub_err_doc["craft_remediation"].splitlines()), 2)


if __name__ == "__main__":
    unittest.main()

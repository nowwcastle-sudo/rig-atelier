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
        subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True)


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
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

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

        # Conflicting alias + canonical role rejected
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

        # Fallback ParamCheek works when ParamCheekPuff is absent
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

        # Refuse overwrite on existing --out
        with patch.object(planner.sys, "argv", ["plan_poses", str(model), "--out", str(out)]), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(planner.main(), 2)

        # inside() path confinement checks
        for bad_ref in ("../escape.json", r"C:\Windows\a.json", "//server/x", "CHAR.CDI3.JSON"):
            with self.assertRaises(ValueError):
                planner.inside(self.dir, bad_ref)

    def test_junction_and_symlink_rejection(self):
        cdi = self.dir / "char.cdi3.json"
        dump_json(cdi, {"Parameters": [{"Id": "ParamAngleX"}, {"Id": "ParamMouthOpenY"}]})
        if os.name == "nt":
            ext_dir = self.dir / "ext"
            nested = ext_dir / "nested"
            nested.mkdir(parents=True)
            (nested / "hidden.cdi3.json").write_text(cdi.read_text(encoding="utf-8"), encoding="utf-8")
            (nested / "map.json").write_text('{"yaw":"ParamAngleX"}', encoding="utf-8")
            junc = self.dir / "linked_dir"
            make_junction(junc, ext_dir)
            self.addCleanup(remove_junction, junc)

            # Python 3.11 fallback: _is_link still detects junction when is_junction() returns False
            with patch.object(Path, "is_junction", return_value=False):
                self.assertTrue(planner._is_link(junc))

            # Junction in DisplayInfo reference rejected
            model = self.dir / "junc.model3.json"
            dump_json(model, {"FileReferences": {"DisplayInfo": "linked_dir/nested/hidden.cdi3.json"}})
            with self.assertRaises(ValueError):
                planner.load_inventory(model)

            # 2-level ancestor junction rejected for input, --map, and --out
            with self.assertRaises(ValueError):
                planner.load_inventory(junc / "nested" / "hidden.cdi3.json")
            with patch.object(planner.sys, "argv", [
                "plan_poses", str(cdi), "--map", str(junc / "nested" / "map.json"),
                "--out", str(self.dir / "m_out.json"),
            ]), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(planner.main(), 2)
            with patch.object(planner.sys, "argv", [
                "plan_poses", str(cdi), "--out", str(junc / "nested" / "out.json"),
            ]), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(planner.main(), 2)

        # macOS system symlink exemption (/var, /tmp, /etc)
        from pathlib import PurePosixPath

        class PosixLinkPath(PurePosixPath):
            def is_symlink(self):
                return str(self) == "/var"

        with patch.object(planner.sys, "platform", "darwin"), \
                patch.object(planner, "Path", PosixLinkPath), \
                patch.object(planner.os.path, "abspath", side_effect=lambda p: str(p)):
            planner._reject_links(PosixLinkPath("/var/folders/test.json"))
            with patch.object(PosixLinkPath, "is_symlink", lambda self: str(self) == "/var/folders/evil"):
                with self.assertRaises(ValueError):
                    planner._reject_links(PosixLinkPath("/var/folders/evil/test.json"))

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
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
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
        # target() called once at start + 3 verification points in finally (NOT per-pose)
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
                # Simulate slight physics drift on driven Turn and auto-blink on undriven Light
                for row in resp["Parameters"]:
                    if row["Id"] == "Turn":
                        row["Value"] += 5e-4
                    elif row["Id"] == "Light":
                        row["Value"] += 0.25
            return resp

        # Fails without allow_idle_drift because Light drifted by 0.25
        with patch.object(client.time, "sleep"), self.assertRaisesRegex(client.CheckError, "tolerance"):
            client.run(drifting_api, self.path, [{"Turn": 10}], 0, tolerance=1e-3, allow_idle_drift=False)

        # Passes with allow_idle_drift=True and tolerance=1e-3
        with patch.object(client.time, "sleep"):
            rep = client.run(drifting_api, self.path, [{"Turn": 10}], 0, tolerance=1e-3, allow_idle_drift=True)
        self.assertTrue(rep["restored"])

        # Fails if driven Turn exceeds strict tolerance=1e-4
        with patch.object(client.time, "sleep"), self.assertRaisesRegex(client.CheckError, "tolerance"):
            client.run(drifting_api, self.path, [{"Turn": 10}], 0, tolerance=1e-4, allow_idle_drift=True)

    def test_timeout_and_exception_preservation_in_finally(self):
        # 1. Timeout exceeded mid-run raises CheckError and restores
        initial = self.values.copy()
        ticks = iter([0.0, 0.0, 5.0])
        with patch.object(client.time, "sleep"), patch.object(client.time, "monotonic", side_effect=lambda: next(ticks, 10.0)):
            with self.assertRaisesRegex(client.CheckError, "Timeout"):
                client.run(self.api, self.path, [{"Turn": 5}, {"Turn": -5}], 0, timeout=1.0)
        self.assertEqual(self.values, initial)

        # 2. Primary exception is NOT masked if restore also fails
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

        # 3. Document change during clean restoration raises CheckError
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

        if os.name == "nt":
            target = self.dir / "real_dir"
            nested = target / "nested"
            nested.mkdir(parents=True)
            (nested / "model.cmo3").write_bytes(b"cmo3")
            (nested / "poses.json").write_text('[{"Turn": 1}]', encoding="utf-8")
            junc = self.dir / "junc_dir"
            make_junction(junc, target)
            self.addCleanup(remove_junction, junc)

            # Python 3.11 fallback check
            with patch.object(Path, "is_junction", return_value=False):
                self.assertTrue(client._is_link(junc))

            # 2-level ancestor junction rejected for token_file, model, and poses
            with self.assertRaisesRegex(client.CheckError, "junction"):
                client.save_token_cache(junc / "nested" / "tok.json", "cubism", "abc")
            with self.assertRaisesRegex(client.CheckError, "junction"):
                client.read_poses(junc / "nested" / "poses.json")
            for argv in (
                ["cubism_pose", str(junc / "nested" / "model.cmo3")],
                ["cubism_pose", str(self.path), "--token-file", str(junc / "nested" / "tok.json")],
            ):
                with patch.object(client.sys, "argv", argv), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(client.main(), 2)

        # macOS system symlink exemption (/var, /tmp, /etc)
        from pathlib import PurePosixPath

        class PosixLinkPath(PurePosixPath):
            def is_symlink(self):
                return str(self) == "/var"

        with patch.object(client.sys, "platform", "darwin"), \
                patch.object(client, "Path", PosixLinkPath), \
                patch.object(client.os.path, "abspath", side_effect=lambda p: str(p)):
            client._reject_links(PosixLinkPath("/var/folders/tokens.json"))
            with patch.object(PosixLinkPath, "is_symlink", lambda self: str(self) == "/var/folders/evil"):
                with self.assertRaises(client.CheckError):
                    client._reject_links(PosixLinkPath("/var/folders/evil/tokens.json"))


class RFC6455AndLoopbackE2ETests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_handshake_leftover_and_interleaved_ping_pong_fragments(self):
        received_pongs: list[bytes] = []

        def handler(conn: socket.socket, req: bytes):
            accept = ws_accept_key(req)
            # Send HTTP 101 + first frame in the SAME TCP packet (tests leftover buffer)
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

            # Fragmented response with interleaved Ping & Pong frames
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
            # Wait for client close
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
                        # Mix "name" and fallback "id", plus simulate auto-blink on undriven ParamEyeLOpen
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

        # Direct VTSClient APIError & modelLoaded=False handling + stale token APIError refresh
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


if __name__ == "__main__":
    unittest.main()

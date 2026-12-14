"""Exercise the public CLI through synthetic projects. No Cubism or production data."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib
import struct

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "plugin" / "scripts"))
import crew  # noqa: E402


def png(color):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(bytes([0, color, 0, 0]))) + chunk(b"IEND", b""))


def clip(path, i):
    color = ["red", "green", "blue"][i]
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    f"color={color}:s=32x32:d=0.25", "-c:v", "mpeg4", "-y", str(path)], check=True)


class Approval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.home.cleanup)
        cls.keys = Path(cls.home.name)
        policy = {"roles": {r: f"r{i}" for i, r in enumerate(crew.ROLES)}, "keys": {}}
        cls.ssh = shutil.which("ssh-keygen")
        if not cls.ssh:
            raise RuntimeError("OpenSSH is required to test sign-off")
        for actor in ("maker", "officer"):
            subprocess.run([cls.ssh, "-q", "-t", "ed25519", "-N", "", "-f",
                            str(cls.keys / actor)], check=True)
        cls.policy = {"roles": policy["roles"]}

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.vault = self.root / "control"
        self.files = self.root / "submission"
        self.files.mkdir()
        self.base = self.root / "original"
        self.base.mkdir()
        (self.base / "control.png").write_bytes(png(1))
        (self.base / "held-control.png").write_bytes(png(4))
        for i, tag in enumerate(["control", "candidate", "held-out", "held-control"], start=1):
            (self.files / (tag + ".png")).write_bytes(png(i))
        (self.root / "policy.json").write_text(json.dumps(self.policy))
        self.start = self.call("init", "--policy", "policy.json", "--baseline", "original")

    def call(self, *argv, reject=None):
        result = subprocess.run([sys.executable, "-B", str(Path(crew.__file__)),
                                 "--vault", str(self.vault), *argv],
                                cwd=self.root, capture_output=True, text=True)
        if reject is not None:
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn(reject, result.stderr)
            return None
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def submit(self, stage="visual", maker="maker", **kwargs):
        return self.call("submit", "--files", "submission", "--method", "lid",
                         "--preserve", "jaw", "--change", "lid arc", "--stage", stage,
                         "--maker", maker, "--limit", "one short clip", **kwargs)

    def receipt(self, role, verdict="pass", submit=True, **kwargs):
        r = self.call("packet", role)
        r.update(verdict=verdict, locator="candidate.png left brow", observation="lid clears iris",
                 preserved="jaw edge", regression="none" if verdict == "pass" else "iris clipped",
                 recommendation="keep" if verdict == "pass" else "repair")
        p = self.root / (role + ".json")
        p.write_text(json.dumps(r), encoding="utf-8")
        if submit:
            self.call("review", str(p), **kwargs)
        return p

    def sign(self, actor, p):
        sig = Path(str(p) + ".sig")
        sig.unlink(missing_ok=True)
        subprocess.run([self.ssh, "-Y", "sign", "-f", str(self.keys / actor),
                        "-n", crew.NAMESPACE, str(p)], check=True, capture_output=True)
        return str(sig)

    def test_full_lifecycle(self):
        for stage in crew.STAGES:
            if stage == "performance":
                for i, take in enumerate(["take-a", "take-b", "return"]):
                    clip(self.files / (take + ".mp4"), i)
            if stage == "release":
                self.submit("release", reject="bind")
                self.call("bind", "--signer", "maker", "--public-key", str(self.keys / "maker.pub"), reject="maker")
                self.call("bind", "--signer", "officer", "--public-key", str(self.keys / "officer.pub"))
                (self.files / "runtime.json").write_text(json.dumps(dict(
                    host="fixture", input="recording", reopen="tested", interruption="released")))
                delivery = self.files / "delivery"
                delivery.mkdir()
                (delivery / "sample.moc3").write_bytes(b"MOC3" + bytes(100))
                (delivery / "tex.png").write_bytes(png(9))
                (delivery / "sample.model3.json").write_text(
                    '{"FileReferences":{"Moc":"sample.moc3","Textures":["tex.png"]}}')
            job = self.submit(stage)
            self.assertEqual(job["best"], self.start["best"])
            if stage == "release":
                self.call("packet", "release-auditor", reject="collect")
            for role in crew.required(stage):
                self.receipt(role)
            if stage == "release":
                self.call("advance", reject="signature required")
                seal = self.root / "release.json"
                seal.write_text(json.dumps(self.call("seal")))
                self.call("advance", "--seal", str(seal), "--signature",
                          self.sign("maker", seal), reject="signature")
                sig = self.sign("officer", seal)
                after = self.call("advance", "--seal", str(seal), "--signature", sig)
            else:
                after = self.call("advance")
        self.assertEqual(after["next"], "complete")
        self.assertEqual(after["best"], job["pending"]["bundle"])
        self.assertEqual((self.base / "control.png").read_bytes(), png(1))
        self.assertEqual(self.call("status")["integrity"], "checked")
        path = self.vault / "state.json"
        before = path.read_bytes()
        data = json.loads(before)
        data["history"][-1]["intent"]["limit"] = "changed scope"
        path.write_text(json.dumps(data))
        self.call("status", reject="inconsistent submission brief")
        data = json.loads(before)
        data["history"][-1]["makers"] = ["somebody"]
        path.write_text(json.dumps(data))
        self.call("status", reject="inconsistent submission brief")
        data = json.loads(before)
        data["best"] = data["anchor"]
        path.write_text(json.dumps(data))
        self.call("status", reject="unexpected incumbent")
        data = json.loads(before)
        del data["history"][-1]["authorization"]
        path.write_text(json.dumps(data))
        self.call("status", reject="signature record")
        path.write_bytes(before)
        (self.vault / "objects" / after["best"] / "delivery" / "sample.moc3").unlink()
        self.call("status", reject="altered")

    def test_paused_and_order(self):
        self.call("pause")
        self.submit(reject="paused")
        self.call("advance", reject="paused")
        self.call("resume", "--reason", "explicit test reset")
        self.submit("release", reject="stage")
        self.submit(maker="r0", reject="reviewer")
        self.submit()
        self.call("advance", reject="missing")
        self.call("pause")
        self.call("packet", crew.VISUAL[0], reject="paused")

    def test_signature_and_replay(self):
        self.submit()
        role = crew.VISUAL[0]
        p = self.receipt(role)
        self.call("review", str(p), reject="immutable")
        self.call("reject", "--reason", "regression")
        self.submit()
        self.call("review", str(p), reject="different job")
        self.call("reject", "--reason", "same regression")
        self.submit(reject="retired")

    def test_rejected_and_unknown(self):
        for verdict in ("fail", "unknown"):
            self.submit()
            self.receipt(crew.VISUAL[0], verdict)
            self.receipt(crew.VISUAL[1])
            self.call("advance", reject="not cleared")
            self.call("reject", "--reason", "declined")

    def test_missing_or_changed_evidence(self):
        control = self.files / "control.png"
        control.write_bytes(png(42))
        self.submit(reject="control")
        control.write_bytes(png(1))
        file = self.files / "candidate.png"
        file.write_bytes(b"looks good")
        self.submit(reject="PNG")
        file.write_bytes(png(2))
        state = self.submit()
        frozen = self.vault / "objects" / state["pending"]["bundle"]
        for role in crew.VISUAL:
            self.receipt(role)
        file.write_bytes(b"changed")
        self.assertEqual((frozen / file.name).read_bytes(), png(2))
        (frozen / "held-out.png").write_bytes(png(4))
        self.call("advance", reject="altered")

    def test_roles_keys_and_payload(self):
        policy = json.loads(json.dumps(self.policy))
        policy["roles"][crew.VISUAL[0]] = "r1"
        with self.assertRaisesRegex(ValueError, "separate"):
            crew.reviewer_map(policy)
        self.submit()
        p = self.receipt(crew.VISUAL[0], submit=False)
        p.write_text(p.read_text().replace('"actor": "r0"', '"actor": "maker"'))
        self.call("review", str(p), reject="different job")
        with self.assertRaises(ValueError):
            crew.parse(b'{"verdict":"pass", "verdict":"fail"}')

    def test_busy_vault(self):
        (self.vault / ".busy").mkdir()
        self.call("pause", reject=".busy")

    def test_no_reinit_or_baseline_tampering(self):
        self.call("init", "--policy", "policy.json", "--baseline", "original", reject="already")
        (self.vault / "objects" / self.start["best"] / "control.png").write_bytes(png(20))
        self.submit(reject="altered")

    def test_invalid_baseline_recoverable(self):
        self.vault = self.root / "bad"
        (self.base / "control.png").write_bytes(b"wrong")
        self.call("init", "--baseline", "original", "--policy", "policy.json", reject="PNG")
        self.assertFalse((self.vault / "state.json").exists())
        (self.base / "control.png").write_bytes(png(1))
        self.call("init", "--baseline", "original", "--policy", "policy.json")

    def test_fake_release_files_and_bad_frames(self):
        with self.assertRaisesRegex(ValueError, "undecodable"):
            p = self.root / "invalid.mp4"
            p.write_bytes(b"0000ftypisom")
            crew.media(p, clip=True)
        delivery = self.files / "delivery"
        delivery.mkdir()
        model = delivery / "fake.model3.json"
        model.mkdir()
        (delivery / "fake.moc3").mkdir()
        (self.files / "runtime.json").write_text(json.dumps(dict(
            host="fixture", input="recording", reopen="tested", interruption="released")))
        for i, n in enumerate(["take-a", "take-b", "return"]):
            clip(self.files / (n + ".mp4"), i)
        with self.assertRaisesRegex(ValueError, "runtime model"):
            crew.verify_evidence(self.files, "release")
        model.rmdir()
        model.write_text('{"FileReferences":{"Moc":"absent.moc3","Textures":["absent.png"]}}')
        with self.assertRaisesRegex(ValueError, "broken"):
            crew.verify_evidence(self.files, "release")

    def test_reject_duplicate_input(self):
        from importlib import util
        for helper in ("check_sweep", "check_trace"):
            path = HERE / f"plugin/skills/live2d-pro-rig/scripts/{helper}.py"
            spec = util.spec_from_file_location(helper, path)
            mod = util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                json.loads('{"complete":false,"complete":true}', object_pairs_hook=mod.unique)

    def test_incomplete_reviewer_answer(self):
        self.submit()
        p = self.receipt(crew.VISUAL[0], submit=False)
        packet = json.loads(p.read_text())
        for k in crew.NOTES:
            packet[k] = "none"
        p.write_text(json.dumps(packet))
        self.call("review", str(p), reject="incomplete findings")

    def test_historical_damage_blocks_inspection(self):
        job = self.submit()
        self.call("reject", "--reason", "iris")
        (self.vault / "objects" / job["pending"]["bundle"] / "candidate.png").unlink()
        self.call("status", reject="altered")
        self.call("pause")

    def test_missing_reference_and_release_alias(self):
        (self.files / "held-control.png").unlink()
        self.submit(reject="regular evidence file")

    def test_null_regression(self):
        self.submit()
        p = self.receipt(crew.VISUAL[0], submit=False)
        packet = json.loads(p.read_text())
        packet["regression"] = None
        p.write_text(json.dumps(packet))
        self.call("review", str(p), reject="invalid regression")

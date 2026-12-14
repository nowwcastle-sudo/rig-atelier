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


def png(color, width=1):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", width, 1, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"\0" + b"".join(bytes([color + i, 0, 0])
                                                       for i in range(width)))) + chunk(b"IEND", b""))


def clip(path, i):
    color = ["red", "green", "blue"][i]
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    f"color={color}:s=32x32:d=0.25,negate=enable='lt(n,3)'", "-c:v", "mpeg4", "-y", str(path)], check=True)


class Approval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.home.cleanup)
        cls.keys = Path(cls.home.name)
        policy = {"roles": {r: f"r{i}" for i, r in enumerate(crew.ROLES)}}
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
        (self.files / "turn.png").write_bytes(png(5, 3))
        for key, (_, fields) in crew.SCOPES.items():
            conditions = {name: "controlled" for name in fields}
            if key == "performance":
                conditions["mode"] = "silent"
            (self.files / (key + ".json")).write_text(json.dumps(conditions))
        (self.root / "policy.json").write_text(json.dumps(self.policy))
        self.start = self.call("init", "--policy", "policy.json", "--baseline", "original")

    def call(self, *argv, reject=None):
        result = subprocess.run([sys.executable, "-X", "utf8", "-B", str(Path(crew.__file__)),
                                 "--vault", str(self.vault), *argv],
                                cwd=self.root, capture_output=True, encoding="utf-8")
        if reject is not None:
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn(reject, result.stderr)
            return None
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else None

    def submit(self, stage="visual", maker="maker", method="lid", **kwargs):
        return self.call("submit", "--files", "submission", "--method", method,
                         "--preserve", "jaw", "--change", "lid arc", "--stage", stage,
                         "--maker", maker, "--limit", "one short clip", **kwargs)

    def first(self, role, submit=True):
        r = self.call("packet", role, "--first")
        notes = (["far eye tapers at the corner", "jawline follows the left cheek",
                  "right ear peeks through curls", "bangs frame forehead", "nose leads the turn"]
                 if role in crew.VISUAL else
                 ["hesitant smile at opening", "eyes glance right before speech", "blink after a pause"])
        r["reads"] = dict(zip(sorted(r["reads"]), notes, strict=True))
        p = self.root / (role + "-first.json")
        p.write_text(json.dumps(r), encoding="utf-8")
        if submit:
            self.call("first", str(p))
        return p

    def receipt(self, role, verdict="pass", submit=True, **kwargs):
        job = json.loads((self.vault / "state.json").read_bytes())["job"]
        if role in job["views"] and role not in job["first_reads"]:
            self.first(role)
        r = self.call("packet", role)
        if role in job["views"]:
            by_source = {v["source"]: k for k, v in job["views"][role].items()}
            r["checks"] = ({
                "silhouette_appeal": by_source["candidate.png"] + " left temple narrows to jaw",
                "intermediate_turn": by_source["turn.png"] + " step 2 nose overlaps cheek",
                "identity": by_source["held-out.png"] + " the upper eyelid keeps its arch",
                "visible_handoff": by_source["turn.png"] + " step 3 ear edge emerges cleanly",
            } if role in crew.VISUAL else {
                "interruption_recovery": by_source["return.mp4"] + " f4 smile returns after blink",
                "unintended_jumps": by_source["take-a.mp4"] + " f2-4 jaw traces an unbroken arc",
                "character_intent": (by_source["take-a.mp4"] + " f2 hesitant eyebrow versus " +
                                     by_source["take-b.mp4"] + " f2 eyebrow lifts in surprise"),
            })
        if role in crew.ACTING:
            r["playback_mode"] = "verified-video-host"
        if role == "release-auditor":
            r["incumbent_delta"] = "initial"
        names = list(job["views"].get(role, ["delivery"]))
        locator = " ".join(names if verdict == "pass" else names[:1]) + " left brow"
        r.update(verdict=verdict, locator=locator, observation="lid clears iris",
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
                self.call("bind", "--signer", "r1", "--public-key", str(self.keys / "officer.pub"), reject="reviewer")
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
            self.assertEqual(len(job["pending"]["carried_roles"]),
                             {"visual": 0, "performance": 2, "release": 5}[stage])
            if stage == "release":
                self.call("packet", "technical-qa", "--first", reject="only coded roles")
                self.call("packet", "release-auditor", reject="collect")
                self.call("dossier", "--out", "early.json", reject="collect")
            for role in crew.required(stage):
                if role == "release-auditor":
                    self.call("dossier", "--out", "audit.json")
                    audit = json.loads((self.root / "audit.json").read_bytes())
                    self.assertEqual(set(audit["reports"]), set(crew.ROLES[:-1]))
                    self.assertEqual(audit["prior"], self.call("packet", role)["prior"])
                    self.assertEqual(set(audit["first_reads"]), set(crew.VISUAL + crew.ACTING))
                    for reviewer, first in audit["first_reads"].items():
                        self.assertEqual(set(first["reads"]), set(audit["mapping"][reviewer]))
                        self.assertEqual(crew.digest(crew.canonical(first)), audit["reports"][reviewer]["first"])
                        source = json.loads((self.root / (reviewer + "-first.json")).read_bytes())
                        self.assertEqual(first, dict(source, locked_at=first["locked_at"]))
                if role in crew.VISUAL + crew.ACTING:
                    self.call("packet", role, reject="lock first read")
                if role == "performance-reviewer" or role == "release-auditor":
                    p = self.receipt(role, submit=False)
                    data = json.loads(p.read_bytes())
                    if role == "performance-reviewer":
                        names = data["locator"].split()[:3]
                        self.assertEqual(len(set(names)), 3)
                        for locator in (" ".join(names[:2]), " ".join([names[0]] * 3),
                                        " ".join(names) + ".bak"):
                            p.write_text(json.dumps({**data, "locator": locator + " f3"}))
                            self.call("review", str(p), reject="cite every coded filename")
                        wrong_clip = data["checks"]["character_intent"].split()[0]
                        checks = dict(data["checks"], interruption_recovery=wrong_clip + " f2 eyes reopen")
                        p.write_text(json.dumps(dict(data, checks=checks)))
                        self.call("review", str(p), reject="coded interruption clip")
                        checks = dict(data["checks"], character_intent=wrong_clip + " f2 hesitant eyebrow")
                        p.write_text(json.dumps(dict(data, checks=checks)))
                        self.call("review", str(p), reject="cite both coded takes")
                        partial = dict(data, checks=checks, verdict="unknown", regression="second take unseen")
                        active = crew.read(self.vault / "state.json")["job"]
                        crew.validate_receipt(active, self.policy, crew.canonical(partial))
                        return_code = data["checks"]["interruption_recovery"].split()[0]
                        blank = dict(data["checks"], interruption_recovery=return_code + " null")
                        with self.assertRaisesRegex(ValueError, "specific observation"):
                            crew.validate_receipt(active, self.policy, crew.canonical(dict(data, checks=blank)))
                        data["playback_mode"] = "contact-sheet"
                        expected_error = "playback"
                    else:
                        data["incumbent_delta"] = "ties"
                        expected_error = "incumbent"
                    p.write_text(json.dumps(data))
                    self.call("review", str(p), reject=expected_error)
                self.receipt(role)
            if stage == "release":
                self.call("advance", reject="signature required")
                seal = self.root / "release.json"
                packet = self.call("seal")
                self.assertEqual(packet["first"], crew.first_digests(audit["first_reads"]))
                seal.write_text(json.dumps(packet))
                self.call("advance", "--seal", str(seal), "--signature",
                          self.sign("maker", seal), reject="signature")
                sig = self.sign("officer", seal)
                after = self.call("advance", "--seal", str(seal), "--signature", sig)
            else:
                after = self.call("advance")
        self.assertEqual(sum(len(crew.required(s)) for s in crew.STAGES), 7)
        self.assertEqual(after["next"], "complete")
        self.assertEqual(after["best"], job["pending"]["bundle"])
        self.assertEqual((self.base / "control.png").read_bytes(), png(1))
        self.assertEqual(self.call("status")["integrity"], "checked")
        path = self.vault / "state.json"
        before = path.read_bytes()
        # Even a rewritten lock and second receipt cannot match the signed history.
        data = json.loads(before)
        role = crew.VISUAL[0]
        lock = data["history"][0]["first_reads"][role]
        reads = lock["data"]["reads"]
        reads[next(iter(reads))] = "changed after the release"
        path.write_bytes(crew.canonical(data))
        self.call("status", reject="altered first read")
        lock["digest"] = crew.digest(crew.canonical(lock["data"]))
        receipt = data["history"][0]["receipts"][role]
        report = json.loads(bytes.fromhex(receipt["raw"]))
        receipt["raw"] = crew.canonical(dict(report, first=lock["digest"])).hex()
        path.write_bytes(crew.canonical(data))
        self.call("status", reject="stored approval does not match")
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
        self.call("restart", "--reason", "independent next revision")
        self.assertEqual(self.call("status")["best"], after["best"])
        self.submit()
        for role in crew.VISUAL:
            self.receipt(role)
        self.call("advance")
        self.submit("performance")
        self.call("packet", crew.VISUAL[0], reject="role not requested")
        for role in crew.ACTING:
            self.receipt(role)
        self.call("advance")
        self.submit("release", reject="identical to the incumbent")
        turn = self.files / "turn.png"
        before = turn.read_bytes()
        turn.write_bytes(png(30, 3))
        self.submit("release", reject="visual changed")
        turn.write_bytes(before)
        visual = self.files / "visual.json"
        before = visual.read_bytes()
        changed = json.loads(before)
        changed["lighting"] = "darker"
        visual.write_text(json.dumps(changed))
        self.submit("release", reject="visual changed")
        visual.write_bytes(before)
        performance = self.files / "performance.json"
        changed = json.loads(performance.read_bytes())
        changed["inputs"] = "new calibration"
        performance.write_text(json.dumps(changed))
        self.submit("release", reject="performance changed")
        self.call("restart", "--stage", "performance", "--reason", "inputs changed")
        renewed = self.submit("performance")
        self.assertEqual(len(renewed["pending"]["carried_roles"]), 2)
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
        self.call("submit", "--stage", "visual", "--files", "submission", "--maker", "maker",
                  "--method", "renamed", "--preserve", "jaw", "--change", "same",
                  "--limit", "single", reject="relabeled")

    def test_rejected_and_unknown(self):
        for verdict in ("fail", "unknown"):
            self.submit()
            self.receipt(crew.VISUAL[0], verdict)
            self.receipt(crew.VISUAL[1])
            self.call("advance", reject="not cleared")
            self.call("reject", "--reason", "declined")

    def test_twice_rejected_bundle_cannot_change_method_again(self):
        self.submit(method="alpha")
        self.call("reject", "--reason", "first problem")
        self.submit(method="beta")
        self.call("reject", "--reason", "same problem")
        self.submit(method="gamma", reject="relabeled")
        (self.files / "turn.png").write_bytes(png(80, 3))
        self.submit(method="gamma")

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
        self.assertTrue(self.call("status")["busy"])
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
        self.assertFalse(list((self.vault / "objects").iterdir()))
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

    def test_review_must_identify_real_evidence_and_provide_content(self):
        self.submit()
        p = self.receipt(crew.VISUAL[0], submit=False)
        packet = json.loads(p.read_text())
        filename, *others = packet["locator"].split()[:5]
        self.assertEqual(len(others), 4)
        for key, value, error in [("observation", "?? ?", "incomplete findings"),
                                  ("regression", " NONE ", "unresolved regression")]:
            with self.subTest(key=key, value=value):
                p.write_text(json.dumps({**packet, key: value}))
                self.call("review", str(p), reject=error)
        for replacement in ("", others[0], filename + ".bak", "other-" + filename,
                            "other+" + filename, filename + "..bak", filename + "/other.png"):
            with self.subTest(replacement=replacement):
                locator = " ".join([replacement, *others]) + " left brow"
                p.write_text(json.dumps({**packet, "locator": locator}))
                self.call("review", str(p), reject="cite every coded filename")
        locator = f"왼쪽 눈 ({filename}), [{others[2]}]; “{others[0]}” {others[1]}. {others[3]}"
        p.write_text(json.dumps({**packet, "locator": locator}))
        self.call("review", str(p))

    def test_reused_heldout(self):
        (self.files / "held-out.png").write_bytes((self.files / "candidate.png").read_bytes())
        self.submit(reject="duplicate held-out")

    def test_turn_sheet_required_and_distinct(self):
        sheet = self.files / "turn.png"
        sheet.unlink()
        self.submit(reject="regular evidence file")
        sheet.write_bytes(png(6))
        self.submit(reject="three steps")
        for source in ("control", "candidate", "held-control", "held-out"):
            with self.subTest(source=source):
                pixels = (self.files / (source + ".png")).read_bytes()
                metadata = b"tEXtNote\0changed"
                chunk = struct.pack(">I", len(metadata) - 4) + metadata + struct.pack(">I", zlib.crc32(metadata))
                sheet.write_bytes(pixels[:-12] + chunk + pixels[-12:])
                self.submit(reject="duplicate turn sheet")

    def test_first_binding_and_lock(self):
        self.submit()
        role, other = crew.VISUAL
        self.call("packet", role, "--first", "--out", "blank.json")
        self.call("first", "blank.json", reject="placeholder")
        p = self.first(role, submit=False)
        response = json.loads(p.read_bytes())
        self.assertEqual(set(response), {"role", "actor", "id", "view", "reads"})
        self.call("review", str(p), reject="lock first read")
        job = crew.read(self.vault / "state.json")["job"]
        reads = response["reads"]
        self.assertEqual(set(reads), set(job["views"][role]))
        key = next(iter(reads))
        duplicate = {code: f"{code} left lid raises at frame {i}!" for i, code in enumerate(reads)}
        for update, error in [
                ({"id": "other"}, "different job"),
                ({"actor": self.policy["roles"][other]}, "different job"),
                ({"role": other}, "different job"),
                ({"view": "changed"}, "different job"),
                ({"verdict": "pass"}, "first read fields"),
                ({"reads": {k: v for k, v in reads.items() if k != key}}, "every coded file"),
                ({"reads": dict(reads, extra="unissued")}, "every coded file"),
                ({"reads": {**reads, key: "tbd"}}, "placeholder"),
                ({"reads": {**reads, key: "2026-12-15T12:00:00Z unknown"}}, "specific observation"),
                ({"reads": {**reads, key: "frame 12: 00:02.31 unknown"}}, "specific observation"),
                ({"reads": {**reads, key: key}}, "specific observation"),
                ({"reads": {**reads, key: Path(key).stem}}, "specific observation"),
                ({"reads": {**reads, key: "null"}}, "specific observation"),
                ({"reads": duplicate}, "distinct")]:
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, error):
                crew.validate_first(job, self.policy, {**response, **update})
        local = {**reads, key: "2026-12-15T12:00:00Z 2번째 칸에서 왼쪽 눈이 좁아진다"}
        crew.validate_first(job, self.policy, dict(response, reads=local))
        state = self.call("first", str(p))
        self.assertEqual(state["pending"]["first_locked"], [role])
        self.call("packet", role, "--first", reject="already locked")
        self.call("first", str(p), reject="immutable first")
        self.call("packet", other, reject="lock first read")
        self.call("reject", "--reason", "return for new evidence")
        self.submit()
        self.call("first", str(p), reject="different job")

    def test_explicit_gaps_only_allow_veto(self):
        self.submit()
        for role, verdict in zip(crew.VISUAL, ("fail", "unknown"), strict=True):
            p = self.first(role, submit=False)
            response = crew.read(p)
            response["reads"][next(iter(response["reads"]))] = None
            p.write_bytes(crew.canonical(response))
            self.call("first", str(p))
            p = self.receipt(role, submit=False)
            self.call("review", str(p), reject="incomplete first read")
            report = crew.read(self.receipt(role, verdict=verdict, submit=False))
            report["checks"]["intermediate_turn"] = None
            p.write_bytes(crew.canonical(report))
            self.call("review", str(p))
        self.call("advance", reject="not cleared")
        self.call("upgrade", reject="only legacy")

    def test_second_read_needs_distinct_issued_findings(self):
        self.submit()
        role = crew.VISUAL[0]
        p = self.receipt(role, submit=False)
        report = crew.read(p)
        job = crew.read(self.vault / "state.json")["job"]
        checks = report["checks"]
        self.assertEqual(set(checks), {"silhouette_appeal", "intermediate_turn", "identity", "visible_handoff"})
        other = checks["identity"].split()[0]
        turn = checks["intermediate_turn"].split()[0]
        for updates, error in [
                ({"first": "changed"}, "different job"),
                ({"checks": {}}, "check dimensions"),
                ({"checks": dict(checks, extra="unissued")}, "check dimensions"),
                ({"checks": dict(checks, identity=None)}, "cannot pass"),
                ({"checks": dict(checks, identity=other)}, "specific observation"),
                ({"checks": dict(checks, silhouette_appeal=other + " silhouette_appeal")}, "specific observation"),
                ({"checks": dict(checks, visible_handoff=turn + " panel 2 visible handoff")}, "specific observation"),
                ({"checks": dict(checks, identity=other + ".bak left lid rises")}, "issued filename"),
                ({"checks": dict(checks, intermediate_turn=other + " nose at panel two")}, "turn sheet"),
                ({"checks": dict(checks, visible_handoff=other + " ear meets curls")}, "turn sheet"),
                ({"checks": dict(checks, identity=checks["intermediate_turn"].replace(turn, other))}, "distinct")]:
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, error):
                crew.validate_receipt(job, self.policy, crew.canonical({**report, **updates}))
        p.write_bytes(crew.canonical({k: v for k, v in report.items() if k != "checks"}))
        self.call("review", str(p), reject="incorrect report fields")
        self.receipt(role)
        path = self.vault / "state.json"
        data = crew.read(path)
        del data["job"]["first_reads"][role]
        path.write_bytes(crew.canonical(data))
        self.call("advance", reject="locked first read")

    def test_advanced_history_requires_all_review_records(self):
        self.submit()
        for role in crew.VISUAL:
            self.receipt(role)
        self.call("advance")
        path = self.vault / "state.json"
        original = path.read_bytes()
        for fields in (("first_reads", "receipts"), ("receipts",), ("first_reads", "receipts", "views")):
            state = json.loads(original)
            for field in fields:
                del state["history"][-1][field][crew.VISUAL[0]]
            path.write_bytes(crew.canonical(state))
            self.call("status", reject="advanced review records")
        state = json.loads(original)
        receipt = state["history"][-1]["receipts"][crew.VISUAL[0]]
        report = json.loads(bytes.fromhex(receipt["raw"]))
        report.update(verdict="fail", regression="visible gap at the collar")
        receipt["raw"] = crew.canonical(report).hex()
        path.write_bytes(crew.canonical(state))
        self.call("status", reject="advanced history requires matching approvals")
        path.write_bytes(original)
        self.assertEqual(self.call("status")["integrity"], "checked")

    def test_incumbent_loss(self):
        for folder in (self.base, self.files):
            delivery = folder / "delivery"
            delivery.mkdir()
            (delivery / "A.moc3").write_bytes(b"MOC3" + bytes(20))
            (delivery / "t.png").write_bytes(png(1))
            refs = {"Moc": "A.moc3", "Textures": ["t.png"]}
            if folder == self.base:
                refs["Expressions"] = [{"File": "smile.exp3.json"}]
                (delivery / "smile.exp3.json").write_text('{"Parameters":[]}')
            (delivery / "A.model3.json").write_text(json.dumps({"FileReferences": refs}))
        runtime = self.files / "runtime.json"
        runtime.write_text("{}")
        with self.assertRaisesRegex(ValueError, "smile.exp3.json") as caught:
            crew.compare_delivery(self.base, self.files)
        losses = json.loads(str(caught.exception).split("retirements ")[1])
        runtime.write_text(json.dumps({"retirements": {k: "merged into smile control" for k in losses}}))
        self.assertEqual(crew.compare_delivery(self.base, self.files), losses)

    def test_blind_copies_and_nonclobber(self):
        self.submit()
        self.call("packet", crew.VISUAL[0], "--first", "--out", "review.json", "--materialize", "coded")
        report = self.root / "review.json"
        packet = json.loads(report.read_bytes())
        self.assertEqual(self.call("packet", crew.VISUAL[0], "--first"), packet)
        self.assertNotIn("control.png", report.read_text())
        self.assertFalse(set(packet) & {"bundle", "baseline", "brief"})
        self.assertEqual(packet["view"], crew.digest(crew.canonical(crew.manifest(self.root / "coded"))))
        self.call("packet", crew.VISUAL[0], "--first", "--out", "review.json", "--materialize", "unused",
                  reject="review.json")
        self.assertFalse((self.root / "unused").exists())
        copies = list((self.root / "coded").iterdir())
        self.assertEqual(len(copies), 5)
        self.assertEqual({file.read_bytes() for file in copies},
                         {file.read_bytes() for file in self.files.glob("*.png")})
        self.assertFalse({file.name for file in copies} & {f.name for f in self.files.iterdir()})
        self.call("packet", crew.VISUAL[0], "--out", "review.json", reject="review.json")
        self.call("packet", crew.VISUAL[0], "--first", "--materialize", "control/nested", reject="separate")
        self.call("packet", crew.VISUAL[0], "--out", "control/no.json", reject="outside")

    def test_legacy_pending_submission(self):
        self.submit()
        path = self.vault / "state.json"
        data = json.loads(path.read_bytes())
        del data["job"]["carried"]
        del data["job"]["intent"]["receipt_format"]
        data["job"]["brief"] = crew.digest(crew.canonical(data["job"]["intent"]))
        path.write_text(json.dumps(data))
        self.call("packet", crew.VISUAL[0], reject="older pending")
        self.assertEqual(self.call("upgrade")["repairs"], {})
        self.submit()
        self.call("upgrade", reject="only legacy")

    def test_prelock_format_reissues_from_visual(self):
        self.submit()
        path = self.vault / "state.json"
        data = crew.read(path)
        job = data["job"]
        job["intent"]["receipt_format"] = "all-coded-locators"
        job["brief"] = crew.digest(crew.canonical(job["intent"]))
        del job["first_reads"], job["carried_first"]
        path.write_bytes(crew.canonical(data))
        self.call("packet", crew.VISUAL[0], "--first", reject="use upgrade")
        self.call("advance", reject="use upgrade")
        self.assertEqual(self.call("upgrade")["repairs"], {})
        self.assertEqual(crew.read(path)["history"][-1]["id"], job["id"])
        self.submit()
        self.call("packet", crew.VISUAL[0], reject="lock first read")

    def test_signed_prelock_history_readable_without_turn_sheet(self):
        self.call("bind", "--signer", "officer", "--public-key", str(self.keys / "officer.pub"))
        (self.files / "turn.png").unlink()
        path = self.vault / "state.json"
        state = crew.read(path)
        token = crew.freeze(self.files, self.vault)
        intent = dict(makers=["maker"], receipt_format="all-coded-locators")
        fields = dict(project=state["project"], id="archived", stage="release", bundle=token,
                      baseline=state["anchor"], brief=crew.digest(crew.canonical(intent)))
        job = dict(fields, intent=intent, initial=True, makers=["maker"], receipts={}, carried={},
                   views={}, event_count=len(state["events"]), outcome="advance")
        # Reproduce the old wire format independently of the current packet generator.
        empty = crew.digest(crew.canonical({}))
        packet = dict(fields, signer="officer", key_digest=crew.digest(state["key"].encode()),
                      policy=crew.digest(crew.canonical(state["policy"])), reviews=empty,
                      history=crew.digest(crew.canonical([])), events=crew.digest(crew.canonical(state["events"])),
                      carried=empty, views=empty)
        seal = self.root / "archive.json"
        seal.write_bytes(crew.canonical(packet))
        signature = Path(self.sign("officer", seal)).read_bytes()
        job["authorization"] = dict(seal=seal.read_bytes().hex(), signature=signature.hex())
        state.update(history=[job], best=token, next="complete")
        path.write_bytes(crew.canonical(state))
        self.assertEqual(self.call("status")["best"], token)
        self.call("restart", "--reason", "new review")
        self.submit(reject="regular evidence file")
        self.assertEqual(crew.read(path)["history"], [job])

    def test_reissue_pending_old_locator_format_without_retiring_method(self):
        self.submit()
        self.receipt(crew.VISUAL[0])
        path = self.vault / "state.json"
        state = json.loads(path.read_bytes())
        job = state["job"]
        del job["intent"]["receipt_format"]
        job["brief"] = crew.digest(crew.canonical(job["intent"]))
        receipt = job["receipts"][crew.VISUAL[0]]
        packet = json.loads(bytes.fromhex(receipt["raw"]))
        packet["regression"] = " NONE "
        receipt["raw"] = crew.canonical(packet).hex()
        path.write_bytes(crew.canonical(state))
        self.assertEqual(self.call("upgrade")["repairs"], {})
        history = json.loads(path.read_bytes())["history"]
        self.assertEqual(history[-1]["receipts"], job["receipts"])
        self.submit()
        self.call("upgrade", reject="only legacy")

    def test_partial_pass_cannot_advance_or_skip_reissue(self):
        self.submit()
        for role in crew.VISUAL:
            self.receipt(role)
        path = self.vault / "state.json"
        state = json.loads(path.read_bytes())
        job = state["job"]
        self.assertEqual(job["intent"]["receipt_format"], "locked-first-reads")
        receipt = job["receipts"][crew.VISUAL[0]]
        report = json.loads(bytes.fromhex(receipt["raw"]))
        report["locator"] = " ".join([report["locator"].split()[0]] * 4) + " left brow"
        receipt["raw"] = crew.canonical(report).hex()
        path.write_bytes(crew.canonical(state))
        self.call("advance", reject="cite every coded filename")
        job["intent"]["receipt_format"] = "exact-locator"
        job["brief"] = crew.digest(crew.canonical(job["intent"]))
        path.write_bytes(crew.canonical(state))
        self.assertEqual(self.call("status")["pending"]["id"], job["id"])
        self.call("advance", reject="use upgrade")
        self.call("packet", crew.VISUAL[0], reject="use upgrade")
        self.assertEqual(self.call("upgrade")["repairs"], {})
        self.assertEqual(json.loads(path.read_bytes())["history"][-1]["receipts"], job["receipts"])
        self.assertNotEqual(self.submit()["pending"]["id"], job["id"])

    def test_legacy_approval_cannot_carry(self):
        self.submit()
        for role in crew.VISUAL:
            self.receipt(role)
        self.call("advance")
        path = self.vault / "state.json"
        state = json.loads(path.read_bytes())
        job = state["history"][-1]
        for i, take in enumerate(["take-a", "take-b", "return"]):
            clip(self.files / (take + ".mp4"), i)
        for old in ("exact-locator", "all-coded-locators"):
            job["intent"]["receipt_format"] = old
            job["brief"] = crew.digest(crew.canonical(job["intent"]))
            path.write_bytes(crew.canonical(state))
            self.submit("performance", reject="restart visual")
        self.call("restart", "--stage", "visual", "--reason", "reissue coded views")
        self.assertEqual(self.submit()["pending"]["carried_roles"], [])

    def test_incomplete_or_unknown_format_cannot_downgrade(self):
        self.submit()
        path = self.vault / "state.json"
        state = json.loads(path.read_bytes())
        job = state["job"]
        del job["carried"]
        path.write_bytes(crew.canonical(state))
        self.call("upgrade", reject="only legacy")
        self.call("packet", crew.VISUAL[0], reject="missing carried")
        job["carried"] = {}
        job["intent"]["receipt_format"] = "future-format"
        job["brief"] = crew.digest(crew.canonical(job["intent"]))
        path.write_bytes(crew.canonical(state))
        self.call("upgrade", reject="unsupported receipt format")
        self.call("packet", crew.VISUAL[0], reject="unsupported receipt format")

    def test_migration_cannot_clear_an_existing_veto(self):
        self.submit()
        self.receipt(crew.VISUAL[0], verdict="fail")
        path = self.vault / "state.json"
        state = json.loads(path.read_bytes())
        job = state["job"]
        del job["intent"]["receipt_format"]
        job["brief"] = crew.digest(crew.canonical(job["intent"]))
        path.write_bytes(crew.canonical(state))
        self.call("upgrade", reject="blocking findings")

    def test_still_video_rejected(self):
        path = self.root / "static.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "color=red:s=32x32:d=0.25", "-c:v", "mpeg4", str(path)], check=True)
        with self.assertRaisesRegex(ValueError, "movement"):
            crew.media(path, clip=True)

    def test_reencoded_baseline(self):
        self.vault = self.root / "duplicate-anchor"
        data = png(1)
        note = b"tEXtKey\0Value"
        metadata = struct.pack(">I", len(note) - 4) + note + struct.pack(">I", zlib.crc32(note))
        (self.base / "held-control.png").write_bytes(data[:-12] + metadata + data[-12:])
        self.call("init", "--policy", "policy.json", "--baseline", "original", reject="duplicate baseline")
        self.assertFalse((self.vault / "state.json").exists())

    def test_missing_blind_assignment(self):
        self.submit()
        state = self.vault / "state.json"
        data = json.loads(state.read_bytes())
        del data["job"]["views"][crew.VISUAL[0]]
        state.write_text(json.dumps(data))
        self.call("packet", crew.VISUAL[0], reject="blind role")

    def test_audio_contract(self):
        quiet = self.root / "quiet.mp4"
        clip(quiet, 1)
        with self.assertRaisesRegex(ValueError, "audio"):
            crew.media(quiet, clip=True, spoken=True)
        spoken = self.root / "spoken.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(quiet), "-f", "lavfi",
                        "-i", "sine=frequency=400:duration=0.25", "-c:v", "copy",
                        "-c:a", "aac", str(spoken)], check=True)
        crew.media(spoken, clip=True, spoken=True)

    def test_preserve_control_history(self):
        self.call("pause")
        self.call("resume", "--reason", "explicit test restart")
        self.call("pause")
        events = json.loads((self.vault / "state.json").read_bytes())["events"]
        self.assertEqual([event["action"] for event in events],
                         ["init", "pause", "resume", "pause"])

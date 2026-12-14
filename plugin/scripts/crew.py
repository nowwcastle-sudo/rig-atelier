"""Local Live2D review coordinator. No network, renderer or production writes."""
from __future__ import annotations

import argparse
import base64
import hashlib
from datetime import datetime, timezone
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

if sys.version_info < (3, 12):
    raise SystemExit("Rig Atelier controller requires Python 3.12+")

VISUAL = ("aesthetic-reviewer", "identity-reviewer")
ACTING = ("performance-reviewer", "motion-reviewer", "audience-reviewer")
FINAL = ("technical-qa", "release-auditor")
ROLES = VISUAL + ACTING + FINAL
STAGES = ("visual", "performance", "release")
NAMESPACE = "live2d-review-v1"
RECEIPT_FORMAT = "all-coded-locators"
NOTES = ("locator", "observation", "preserved", "regression", "recommendation")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(fields):
    obj = dict(fields)
    require(len(obj) == len(fields), "duplicate JSON keys")
    return obj


def parse(data):
    value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(value, dict), "expected an object")
    return value


def read(path):
    return parse(Path(path).read_bytes())


def usable(text):
    return isinstance(text, str) and any(c.isalnum() for c in text) and text.strip().lower() not in {
        "tbd", "todo", "pass", "unknown", "none", "n/a", "ok"
    }


def reviewer_map(policy):
    roles = policy["roles"]
    require(isinstance(roles, dict) and set(roles) == set(ROLES),
            "missing or unexpected reviewer role")
    require(all(actor_id(x) for x in roles.values()), "invalid reviewer ID")
    require(len(set(roles.values())) == len(ROLES), "roles require separate reviewers")
    return roles


def actor_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", value)


def public_key(path):
    values = Path(path).read_text(encoding="utf-8-sig").split()
    require(len(values) >= 2 and values[0] == "ssh-ed25519", "use Ed25519 public key")
    blob = base64.b64decode(values[1], validate=True)
    require(len(blob) == 51 and blob[:19] == bytes.fromhex(
        "0000000b7373682d6564323535313900000020"), "invalid key")
    return " ".join(values[:2])


def verify_signature(key, signed, signature):
    exe = shutil.which("ssh-keygen")
    require(exe, "OpenSSH ssh-keygen with -Y verify required")
    with tempfile.TemporaryDirectory() as td:
        signers, sig = Path(td) / "allowed", Path(td) / "review.sig"
        signers.write_text("reviewer " + key + "\n", encoding="ascii")
        sig.write_bytes(signature)
        result = subprocess.run([exe, "-Y", "verify", "-I", "reviewer", "-n", NAMESPACE,
                                 "-f", str(signers), "-s", str(sig)],
                                input=signed, capture_output=True, timeout=15, check=False)
        require(result.returncode == 0, "invalid signature or incorrect reviewer")


def redirect(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def manifest(directory):
    """Fingerprint the whole bundle, including supporting files, with no link traversal."""
    require(directory.is_dir() and not redirect(directory), "missing or linked bundle")
    files = {}
    pending = [directory]
    while pending:
        child = pending.pop()
        require(not redirect(child), "links are not supported")
        if child.is_dir():
            pending.extend(child.iterdir())
            continue
        require(child.is_file() and child.stat().st_size, "missing or empty evidence")
        with child.open("rb") as stream:
            files[child.relative_to(directory).as_posix()] = hashlib.file_digest(
                stream, "sha256").hexdigest()
    require(files, "empty bundle")
    return files


def media(path, clip=False, spoken=False):
    require(path.is_file() and not redirect(path), "expected regular evidence file")
    binary = shutil.which("ffmpeg")
    require(binary, "FFmpeg is required to decode review evidence")
    kind = "MP4" if clip else "PNG"
    with path.open("rb") as src:
        header = src.read(24)
    require((header[4:8] == b"ftyp") if clip else
            (header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR"),
            kind + " evidence required")
    fmt = ["-f", "mov", "-enable_drefs", "0"] if clip else ["-f", "png_pipe"]
    cmd = [binary, "-nostdin", "-loglevel", "error", "-xerror", "-protocol_whitelist",
           "file", *fmt, "-i", str(path), "-map", "0:v:0", "-an", "-fps_mode", "passthrough",
           "-nostats", "-f", "framehash", "pipe:1"]
    result = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    frames = [line.rsplit(b",", 1)[-1].strip()
              for line in result.stdout.splitlines() if line.startswith(b"0,")]
    require(result.returncode == 0 and frames, "undecodable " + kind)
    if clip:
        require(len(set(frames)) >= 2, "expected visible movement in review clip")
    if spoken:
        audio = cmd[:cmd.index("-map")] + ["-map", "0:a:0", "-vn", "-f", "framehash", "pipe:1"]
        sound = subprocess.run(audio, capture_output=True, timeout=180, check=False)
        require(sound.returncode == 0 and any(row.startswith(b"0,") for row in sound.stdout.splitlines()),
                "spoken take needs a decodable audio stream")
    return header[16:24], digest(b"|".join(frames))


def audit_delivery(model):
    script = Path(__file__).resolve().parents[1] / "skills/live2d-pro-rig/scripts/audit_model.py"
    spec = importlib.util.spec_from_file_location("rig_audit", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.audit(model)
    require(not result["errors"], "broken model references or assets: " + "; ".join(result["errors"]))
    return module, result


def compare_delivery(incumbent, folder):
    before = list((incumbent / "delivery").rglob("*.model3.json"))
    if not before:
        return []
    require(len(before) == 1, "ambiguous incumbent runtime")
    module, prior = audit_delivery(before[0])
    _, candidate = audit_delivery(next((folder / "delivery").rglob("*.model3.json")))
    delta = module.differences(prior, candidate)
    losses = [f"{kind}:{item}" for kind, items in delta["missing_from_new"].items()
              for item in items]
    losses += [f"fade:{motion}:{key}" for motion, keys in delta["removed_root_fades"].items()
               for key in keys]
    declared = read(folder / "runtime.json").get("retirements", {})
    require(isinstance(declared, dict) and set(declared) == set(losses)
            and all(usable(reason) for reason in declared.values()),
            "review runtime retirements " + json.dumps(sorted(losses), ensure_ascii=True))
    return sorted(losses)


def verify_evidence(bundle, stage):
    # Sample names describe intent. People must still inspect the actual material.
    stills = {name: media(bundle / (name + ".png"))
              for name in ("control", "candidate", "held-out", "held-control")}
    for a, b in [("control", "candidate"), ("held-control", "held-out")]:
        require(stills[a][0] == stills[b][0], "mismatched comparison dimensions")
    require(stills["control"][1] != stills["held-control"][1] and
            stills["candidate"][1] != stills["held-out"][1], "duplicate held-out view")
    if stage != "visual":
        mode = read(bundle / "performance.json").get("mode")
        require(mode in ("spoken", "silent"), "specify spoken or silent performance")
        takes = [media(bundle / (name + ".mp4"), clip=True,
                       spoken=(mode == "spoken" and name != "return"))[1]
                 for name in ("take-a", "take-b", "return")]
        require(len(set(takes)) == 3, "identical acting clips")
    if stage == "release":
        require((bundle / "runtime.json").is_file(), "missing runtime record")
        runtime = read(bundle / "runtime.json")
        require(all(usable(runtime[k]) for k in ("host", "input", "reopen", "interruption")),
                "incomplete runtime evidence")
        models = list((bundle / "delivery").rglob("*.model3.json"))
        require(len(models) == 1 and models[0].is_file(), "provide one runtime model under delivery")
        audit_delivery(models[0])


def freeze(source, vault, *, anchor=False):
    original = Path(source).absolute()
    require(not redirect(original), "linked source")
    source = original.resolve(strict=True)
    require(not (source.is_relative_to(vault) or vault.is_relative_to(source)),
            "keep submission, baseline and private controller separate")
    before = manifest(source)
    if anchor:
        require(media(source / "control.png")[1] != media(source / "held-control.png")[1],
                "duplicate baseline views")
    token = digest(canonical(before))
    target = vault / "objects" / token
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=vault) as td:
            copy = Path(td) / "files"
            shutil.copytree(source, copy, symlinks=True)
            require(manifest(copy) == before, "source changed during intake")
            copy.rename(target)
    require(manifest(target) == before, "snapshot altered")
    return token


def check_object(vault, token):
    require(re.fullmatch("[0-9a-f]{64}", token), "invalid object ID")
    obj = vault / "objects" / token
    require(digest(canonical(manifest(obj))) == token, "snapshot altered")
    return obj


@contextmanager
def locked(vault):
    lock = vault / ".busy"
    lock.mkdir()
    owner = lock / "owner.json"
    try:
        owner.write_bytes(canonical({"pid": os.getpid(), "started": now()}))
        yield
    finally:
        owner.unlink(missing_ok=True)
        lock.rmdir()


def save(vault, state):
    fd, name = tempfile.mkstemp(dir=vault)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(canonical(state))
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, vault / "state.json")
    finally:
        Path(name).unlink(missing_ok=True)


def required(stage):
    return {"visual": VISUAL, "performance": ACTING, "release": FINAL}[stage]


def blind_map(folder, stage):
    """Keep the join private. The coded viewer receives byte copies, never source names."""
    files = manifest(folder)
    result = {}
    for role in required(stage):
        if role in FINAL:
            continue
        groups = ([("front", ["control.png", "candidate.png"]),
                   ("angle", ["held-control.png", "held-out.png"])] if role in VISUAL else
                  [("take", ["take-a.mp4", "take-b.mp4", "return.mp4"])])
        coding = {}
        for label, names in groups:
            secrets.SystemRandom().shuffle(names)
            for name in names:
                code = label + "-" + secrets.token_hex(6) + Path(name).suffix
                coding[code] = {"source": name, "sha256": files[name]}
        result[role] = coding
    return result


def validate_views(job, folder):
    expect = set(required(job["stage"])) - set(FINAL)
    require(set(job["views"]) == expect, "missing or unexpected blind role")
    files = manifest(folder)
    for role, coding in job["views"].items():
        names = ({"control.png", "candidate.png", "held-control.png", "held-out.png"}
                 if role in VISUAL else {"take-a.mp4", "take-b.mp4", "return.mp4"})
        require(len(coding) == len(names), "incomplete view")
        for alias, entry in coding.items():
            name = entry["source"]
            require(name in names and files.get(name) == entry["sha256"],
                    "incorrect view binding")
            prefix = "angle" if name.startswith("held-") else "take" if name.endswith("mp4") else "front"
            require(re.fullmatch(prefix + r"-[0-9a-f]{12}" + re.escape(Path(name).suffix), alias),
                    "invalid alias")
            names.remove(name)


def materialize(folder, dest, coding):
    require(coding, "only blind roles have coded media")
    require(not dest.is_relative_to(folder.parent.parent), "use a separate reviewer directory")
    require(not dest.exists(), "review path already exists")
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        staged = Path(temp) / "views"
        staged.mkdir()
        copy_views(folder, staged, coding)
        staged.rename(dest)


def copy_views(folder, dest, coding):
    for code, record in sorted(coding.items()):
        require(re.fullmatch(r"(front|angle|take)-[0-9a-f]{12}\.(png|mp4)", code),
                "unexpected media alias")
        require(record["source"] in {"control.png", "candidate.png", "held-control.png",
                                     "held-out.png", "take-a.mp4", "take-b.mp4", "return.mp4"},
                "unexpected source name")
        shutil.copyfile(folder / record["source"], dest / code)
    require(manifest(dest) == {k: v["sha256"] for k, v in coding.items()},
            "incomplete coded export")


def write_new(path, data, vault):
    """Never truncate a previous report or write inside a controller."""
    path = Path(path).absolute()
    require(not path.resolve().is_relative_to(vault), "write reports outside the vault")
    with path.open("xb") as stream:
        stream.write(canonical(data) + b"\n")


def template(job, role, policy):
    require(role in required(job["stage"]), "role not requested")
    fields = {k: job[k] for k in ("project", "id", "stage", "bundle", "baseline", "brief")}
    fields.update(role=role, actor=policy["roles"][role])
    require("carried" in job and "views" in job, "missing carried evidence or coded views")
    if role not in FINAL:
        require(role in job["views"], "missing coded view")
        public = {k: v["sha256"] for k, v in job["views"][role].items()}
        fields = {k: fields[k] for k in ("project", "id", "stage", "role", "actor")}
        fields["view"] = digest(canonical(public))
    if role == "release-auditor":
        receipts = {**job["carried"], **job["receipts"]}
        require(all(r in receipts for r in ROLES[:-1]), "collect independent reviews first")
        fields["prior"] = digest(canonical({r: receipts[r] for r in ROLES[:-1]}))
    return fields


def extra_fields(role):
    if role in ACTING:
        return {"playback_mode": "unverified"}
    if role == "release-auditor":
        return {"incumbent_delta": "unknown"}
    return {}


def validate_receipt(job, policy, raw):
    report = parse(raw)
    gate = template(job, report["role"], policy)
    require(set(report) == set(gate) | set(NOTES) | {"verdict"} | set(extra_fields(report["role"])), "incorrect report fields")
    require(all(report[k] == v for k, v in gate.items()), "review is for a different job or actor")
    require(report["actor"] not in job["makers"], "maker cannot review")
    require(report["verdict"] in ("pass", "fail", "unknown"), "invalid verdict")
    require(all(usable(report[k]) for k in NOTES if k != "regression"), "incomplete findings")
    require(isinstance(report["regression"], str), "invalid regression")
    if report["verdict"] != "pass":
        require(usable(report["regression"]), "missing reason for hold")
    require(report["verdict"] != "pass" or report["regression"] == "none",
            "pass with unresolved regression")
    if report["verdict"] == "pass":
        role = report["role"]
        if role in job["views"]:
            tokens = re.split(r"""[\s,;:()\[\]{}'"`“”‘’]+""", report["locator"])
            cited = {token.removesuffix(".") for token in tokens}
            require(job["views"][role].keys() <= cited, "cite every coded filename in the locator")
        if role in ACTING:
            require(report["playback_mode"] in ("human-realtime", "verified-video-host"),
                    "normal-speed playback is unverified")
        if role == "release-auditor":
            expected = "initial" if job["initial"] else "improves"
            require(report["incumbent_delta"] == expected, "incumbent has priority on a tie")
    return report


def check_brief(job):
    require(digest(canonical(job["intent"])) == job["brief"]
            and job["intent"]["makers"] == job["makers"], "inconsistent submission brief")


def legacy_submission(job):
    """Only known older briefs can be reissued. Signed history keeps its original bytes."""
    intent = job["intent"]
    if "receipt_format" not in intent or intent["receipt_format"] == "exact-locator":
        return True
    require(intent["receipt_format"] == RECEIPT_FORMAT, "unsupported receipt format")
    return False


def release_packet(state, job):
    check_brief(job)
    if "initial" in job:
        require(job["bundle"] != job["baseline"], "identical to the incumbent")
        require(state["signer"] not in state["policy"]["roles"].values()
                and state["signer"] not in job["makers"], "officer role collision")
        require(job["initial"] == (job["baseline"] == state["anchor"]), "bad comparison type")
    packet = dict(signer=state["signer"], key_digest=digest(state["key"].encode()),
                project=state["project"], id=job["id"], stage=job["stage"],
                bundle=job["bundle"], baseline=job["baseline"], brief=job["brief"],
                policy=digest(canonical(state["policy"])), reviews=digest(canonical(job["receipts"])),
                history=digest(canonical(state["history"])))
    if "event_count" in job:
        require(len(state["events"]) >= job["event_count"], "lost control history")
        packet["events"] = digest(canonical(state["events"][:job["event_count"]]))
    if "carried" in job:
        packet["carried"] = digest(canonical(job["carried"]))
    if "views" in job:
        packet["views"] = digest(canonical(job["views"]))
    return packet


SCOPES = {
    "visual": (("control.png", "candidate.png", "held-control.png", "held-out.png"),
               ("master", "camera", "crop", "lighting", "pose", "criteria")),
    "performance": (("take-a.mp4", "take-b.mp4", "return.mp4"),
                    ("event", "playback", "timing", "inputs", "criteria")),
}


def conditions(folder, stage, preserve):
    """Bind each review to the exact evidence and declared comparison conditions."""
    files = manifest(folder)
    scopes = {}
    for name, (media_names, fields) in SCOPES.items():
        if name == "performance" and stage == "visual":
            break
        filename = name + ".json"
        require(filename in files, "missing " + filename)
        data = read(folder / filename)
        require(all(usable(data.get(field)) for field in fields), "incomplete " + filename)
        proof = {key: files[key] for key in (*media_names, filename)}
        scopes[name] = digest(canonical([proof, preserve]))
    return scopes


def carry(state, vault, stage, conditions_now):
    """No cross-cycle or cross-project reuse. Preserve provenance of each earlier verdict."""
    history = {item["id"]: item for item in state["history"]}
    carried, reports, views = {}, {}, {}
    for key in STAGES[:STAGES.index(stage)]:
        prev = history.get(state.get("cycle", {}).get(key))
        require(prev and prev["outcome"] == "advance" and prev["stage"] == key
                and prev["baseline"] == state["best"] and prev["project"] == state["project"],
                "no active " + key + " decision; restart visual")
        check_brief(prev)
        require(not legacy_submission(prev), "older " + key + " approval: restart visual")
        folder = check_object(vault, prev["bundle"])
        validate_views(prev, folder)
        old = conditions(folder, key, prev["intent"]["preserve"])
        require(old == prev["conditions"] and prev["carried"] == carried,
                "invalid upstream chain")
        require(old[key] == conditions_now[key], key + " changed; restart " + key)
        for role in required(key):
            record = prev["receipts"][role]
            report = validate_receipt(prev, state["policy"], bytes.fromhex(record["raw"]))
            require(report["role"] == role and report["verdict"] == "pass", "lost prior approval")
            carried[role] = digest(canonical([prev["id"], prev["bundle"], prev["brief"],
                                              old[key], record, prev["views"][role]]))
            reports[role] = report
        views.update(prev["views"])
    return carried, reports, views


def check_history(vault, state):
    tokens = {state["best"], state["anchor"]}
    tokens.update(entry["bundle"] for entry in state["history"])
    if state["job"]:
        check_brief(state["job"])
        tokens.add(state["job"]["bundle"])
    for token in tokens:
        check_object(vault, token)
    incumbent = state["anchor"]
    for idx, job in enumerate(state["history"]):
        check_brief(job)
        require(job["baseline"] == incumbent, "broken incumbent lineage")
        if job["stage"] != "release" or job["outcome"] != "advance":
            continue
        approval = job.get("authorization")
        require(isinstance(approval, dict), "missing release signature record")
        signed = bytes.fromhex(approval["seal"])
        snapshot = dict(state, history=state["history"][:idx])
        expected = release_packet(snapshot, job)
        require(canonical(parse(signed)) == canonical(expected), "stored approval does not match")
        verify_signature(state["key"], signed, bytes.fromhex(approval["signature"]))
        incumbent = job["bundle"]
    require(state["best"] == incumbent, "unexpected incumbent")
    if state["next"] == "complete":
        require(state["history"] and state["history"][-1]["stage"] == "release" and
                state["history"][-1]["outcome"] == "advance", "missing final decision")


def summary(state):
    job = state.get("job")
    return {
        "project": state["project"], "release_officer": state.get("signer"),
        "paused": state["paused"], "best": state["best"],
        "next": state["next"], "repairs": state["repairs"],
        "rejections": [item["id"] for item in state["history"] if item["outcome"] == "reject"],
        "pending": None if not job else {
            "stage": job["stage"], "id": job["id"], "bundle": job["bundle"],
            "carried_roles": sorted(job.get("carried", {})),
            "brief": job["brief"], "missing": sorted(set(required(job["stage"])) -
                                                       set(job["receipts"])),
            "verdicts": {r: parse(bytes.fromhex(pair["raw"]))["verdict"]
                         for r, pair in job["receipts"].items()}
        }
    }


def now():
    return datetime.now(timezone.utc).isoformat()


def run(args, vault):
    cmd = args.command
    path = vault / "state.json"
    if cmd == "init":
        require(not path.exists(), "already initialized")
        policy = read(args.policy)
        reviewer_map(policy)
        (vault / "objects").mkdir(exist_ok=True)
        best = freeze(args.baseline, vault, anchor=True)
        state = dict(project=secrets.token_hex(16), policy=policy, best=best, anchor=best,
                     next="visual", paused=False, job=None, history=[], repairs={}, cycle={})
    else:
        state = read(path)
        state.setdefault("events", [])
    if cmd == "status":
        check_history(vault, state)
        busy = (vault / ".busy").exists()
        latest = read(path)
        latest.setdefault("events", [])
        require(latest == state, "state changed during verification; query status again")
        return dict(summary(state), integrity="checked", busy=busy)
    if cmd == "pause":
        state["paused"] = True
    elif cmd == "resume":
        require(state["paused"] and usable(args.reason), "resume needs explicit direction")
        state["resume"] = args.reason
        state["paused"] = False
    elif cmd != "init":
        require(not state["paused"], "project is paused")
        policy = state["policy"]
        reviewer_map(policy)
        job = state["job"]
        if cmd == "bind":
            require(not job and not state.get("key"), "release key already bound or review active")
            require(actor_id(args.signer), "invalid release officer")
            require(args.signer not in policy["roles"].values(), "reviewer cannot sign release")
            require(all(args.signer not in x["makers"] for x in state["history"]),
                    "maker cannot be release officer")
            state.update(key=public_key(args.public_key), signer=args.signer)
        elif cmd == "submit":
            require(state.get("signer") not in policy["roles"].values(),
                    "legacy reviewer/officer collision; initialize a separate vault")
            require(not job, "resolve prior submission first")
            require(args.stage == state["next"], "stage not eligible")
            makers = set(args.maker)
            require(all(actor_id(m) for m in makers) and not makers.intersection(policy["roles"].values()),
                    "unknown maker or reviewer also producing")
            require(all(usable(v) for v in (args.method, args.change, args.preserve, args.limit)),
                    "missing scope or bound")
            require(state.get("signer") not in makers, "maker cannot sign release")
            if args.stage == "release":
                require(state.get("key"), "bind release public key first")
            method = " ".join(args.method.lower().split())
            require(state["repairs"].get(method, 0) < 2, "approach retired")
            token = freeze(args.files, vault)
            for failed in state["history"]:
                if failed["outcome"] == "reject" and failed["bundle"] == token:
                    original_method = failed["intent"]["method"]
                    require(state["repairs"].get(original_method, 0) < 2,
                            "retired evidence cannot be relabeled")
            folder = check_object(vault, token)
            verify_evidence(folder, args.stage)
            incumbent = check_object(vault, state["best"])
            if args.stage == "release":
                require(token != state["best"], "identical to the incumbent")
                compare_delivery(incumbent, folder)
            anchor = check_object(vault, state["anchor"])
            locked_files, submitted = manifest(anchor), manifest(folder)
            require(all(locked_files[name] == submitted[name] for name in ("control.png", "held-control.png")),
                    "original control was replaced")
            scopes = conditions(folder, args.stage, args.preserve)
            carried, _, _ = carry(state, vault, args.stage, scopes)
            intent = dict(makers=sorted(makers), method=method, change=args.change,
                          preserve=args.preserve, limit=args.limit, receipt_format=RECEIPT_FORMAT)
            state["job"] = dict(project=state["project"], id=secrets.token_hex(16),
                                stage=args.stage, bundle=token, baseline=state["best"],
                                brief=digest(canonical(intent)), intent=intent, receipts={},
                                makers=sorted(makers), initial=state["best"] == state["anchor"],
                                views=blind_map(folder, args.stage), conditions=scopes, carried=carried)
        elif cmd == "restart":
            require(not job and usable(args.reason), "reject active submission before restarting")
            if args.stage == "performance":
                require(state.get("cycle", {}).get("visual"), "visual decision required")
                state["cycle"] = {"visual": state["cycle"]["visual"]}
            else:
                state["cycle"] = {}
            state["next"] = args.stage
            state["restart"] = args.reason
        else:
            require(job, "no submission")
            if cmd == "upgrade":
                check_brief(job)
                require(legacy_submission(job), "only legacy submissions can be migrated")
                require(all(parse(bytes.fromhex(r["raw"]))["verdict"] == "pass"
                            for r in job["receipts"].values()), "resolve blocking findings before migration")
                state.update(cycle={}, next="visual")
                job.update(outcome=cmd, reason="reissue coded review packets")
                state["history"].append(job)
                state["job"] = None
            elif cmd == "reject":
                require(usable(args.reason), "supply the observed failure")
                method = job["intent"]["method"]
                counts = state["repairs"]
                counts[method] = counts.get(method, 0) + 1
                job.update(outcome=cmd, reason=args.reason)
                state["history"].append(job)
                state["job"] = None
            else:
                check_brief(job)
                require(not legacy_submission(job), "older pending submission: use upgrade then resubmit from visual")
                require("carried" in job and "views" in job, "missing carried evidence or coded views")
                folder = check_object(vault, job["bundle"])
                validate_views(job, folder)
                check_object(vault, job["baseline"])
                require(state["best"] == job["baseline"], "baseline changed")
                scopes = conditions(folder, job["stage"], job["intent"]["preserve"])
                carried, earlier, views = carry(state, vault, job["stage"], scopes)
                require(job["conditions"] == scopes and job["carried"] == carried,
                        "carried evidence changed")
                receipts = job["receipts"]
                if cmd == "dossier":
                    require(job["stage"] == "release", "release audit only")
                    final_packet = template(job, "release-auditor", policy)
                    check_history(vault, state)
                    reports = {r: validate_receipt(job, policy, bytes.fromhex(pair["raw"]))
                               for r, pair in receipts.items()}
                    return dict(project=job["project"], submission=job["id"], scope=job["intent"],
                                bundle=job["bundle"], files=manifest(folder), baseline=job["baseline"],
                                mapping=views, reports={**earlier, **reports}, prior=final_packet["prior"],
                                carried=carried, cycle=state["cycle"],
                                history=[(v["id"], v["outcome"], v["bundle"]) for v in state["history"]])
                if cmd == "packet":
                    data = template(job, args.role, policy)
                    if args.materialize:
                        view = Path(args.materialize).resolve()
                        if args.out:
                            require(not Path(args.out).resolve().is_relative_to(view),
                                    "keep the report outside the blind media folder")
                        materialize(folder, view, job["views"].get(args.role))
                    data.update({k: "" for k in NOTES}, verdict="unknown", **extra_fields(args.role))
                    return data
                if cmd == "review":
                    raw = Path(args.report).read_bytes()
                    report = validate_receipt(job, policy, raw)
                    role = report["role"]
                    require(role not in receipts, "immutable receipt; reject and resubmit")
                    receipts[role] = dict(raw=raw.hex())
                elif cmd in ("advance", "seal"):
                    verify_evidence(folder, job["stage"])
                    for r in required(job["stage"]):
                        require(r in receipts, "missing " + r)
                        pair = receipts[r]
                        report = validate_receipt(job, policy, bytes.fromhex(pair["raw"]))
                        require(report["role"] == r and report["verdict"] == "pass",
                                "not cleared by " + r)
                    if job["stage"] == "release":
                        check_history(vault, state)
                        job["event_count"] = len(state.get("events", []))
                    if cmd == "seal":
                        require(job["stage"] == "release", "seal only at release")
                        return release_packet(state, job)
                    if job["stage"] == "release":
                        require(args.seal and args.signature, "final release signature required")
                        signed = Path(args.seal).read_bytes()
                        require(canonical(parse(signed)) == canonical(release_packet(state, job)),
                                "stale or different release packet")
                        sig = Path(args.signature).read_bytes()
                        verify_signature(state["key"], signed, sig)
                        job.update(authorization={"seal": signed.hex(), "signature": sig.hex()})
                    job.update(outcome=cmd)
                    state["history"].append(job)
                    state["job"] = None
                    if job["stage"] == "release":
                        state["best"] = job["bundle"]
                        state["next"] = "complete"
                        state["cycle"] = {}
                    else:
                        state.setdefault("cycle", {})[job["stage"]] = job["id"]
                        state["next"] = STAGES[STAGES.index(job["stage"]) + 1]
    if cmd in ("init", "pause", "resume", "restart", "upgrade", "reject", "bind"):
        state.setdefault("events", []).append({
            "action": cmd, "time": now(), "reason": getattr(args, "reason", ""),
            "next": state["next"], "best": state["best"],
        })
    save(vault, state)
    return summary(state)


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--vault", type=Path, required=True)
    subs = p.add_subparsers(dest="command", required=True)
    init = subs.add_parser("init")
    init.add_argument("--policy", required=True)
    init.add_argument("--baseline", required=True)
    bind = subs.add_parser("bind")
    bind.add_argument("--signer", required=True)
    bind.add_argument("--public-key", required=True)
    advance = subs.add_parser("advance")
    advance.add_argument("--seal")
    advance.add_argument("--signature")
    subs.add_parser("seal").add_argument("--out")
    subs.add_parser("dossier").add_argument("--out", required=True)
    for name in ("status", "pause", "upgrade"):
        subs.add_parser(name)
    restart = subs.add_parser("restart")
    restart.add_argument("--stage", choices=("visual", "performance"), default="visual")
    restart.add_argument("--reason", required=True)
    for name in ("resume", "reject"):
        subs.add_parser(name).add_argument("--reason", required=True)
    sub = subs.add_parser("submit")
    sub.add_argument("--stage", required=True, choices=STAGES)
    sub.add_argument("--maker", action="append", required=True)
    for flag in ("files", "method", "change", "preserve", "limit"):
        sub.add_argument("--" + flag, required=True)
    packet = subs.add_parser("packet")
    packet.add_argument("role", choices=ROLES)
    packet.add_argument("--materialize")
    packet.add_argument("--out")
    review = subs.add_parser("review")
    review.add_argument("report")
    args = p.parse_args()
    vault = args.vault.expanduser().resolve()
    if args.command == "init":
        vault.mkdir(parents=True, exist_ok=True)
    if args.command == "status":
        result = run(args, vault)
    else:
        with locked(vault):
            if getattr(args, "out", None):
                dest = Path(args.out)
                require(not dest.resolve().is_relative_to(vault), "write reports outside the vault")
                require(not dest.exists() and not redirect(dest) and dest.parent.is_dir(),
                        "unavailable output path " + dest.name)
            result = run(args, vault)
            if getattr(args, "out", None):
                try:
                    write_new(args.out, result, vault)
                except OSError:
                    if getattr(args, "materialize", None):
                        view = Path(args.materialize)
                        if (not redirect(view) and view.is_dir()
                                and digest(canonical(manifest(view))) == result["view"]):
                            for item in view.iterdir():
                                item.unlink()
                            view.rmdir()
                    raise
                return
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    try:
        cli()
    except (ValueError, TypeError, OSError, KeyError, StopIteration, subprocess.SubprocessError) as e:
        print(f"Blocked: {e}", file=sys.stderr)
        sys.exit(2)

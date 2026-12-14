"""Local Live2D review coordinator. No network, renderer or production writes."""
from __future__ import annotations

import argparse
import base64
import hashlib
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
    return isinstance(text, str) and text.strip().lower() not in {
        "", "?", "tbd", "todo", "pass", "unknown", "none", "n/a", "ok", "..."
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


def media(path, clip=False):
    require(path.is_file() and not redirect(path), "expected regular evidence file")
    binary = shutil.which("ffmpeg")
    require(binary, "FFmpeg is required to decode review evidence")
    kind = "MP4" if clip else "PNG"
    with path.open("rb") as src:
        header = src.read(24)
    require((header[4:8] == b"ftyp") if clip else
            (header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR"),
            kind + " evidence required")
    frames = 2 if clip else 1
    fmt = ["-f", "mov", "-enable_drefs", "0"] if clip else ["-f", "png_pipe"]
    cmd = [binary, "-nostdin", "-loglevel", "error", "-xerror", "-protocol_whitelist",
           "file", *fmt, "-i", str(path), "-map", "0:v:0", "-an", "-frames:v", str(frames),
           "-f", "framehash", "pipe:1"]
    result = subprocess.run(cmd, capture_output=True, timeout=40, check=False)
    rows = [s for s in result.stdout.splitlines() if s.startswith(b"0,")]
    require(result.returncode == 0 and len(rows) == frames, "undecodable " + kind)


def audit_delivery(model):
    script = Path(__file__).resolve().parents[1] / "skills/live2d-pro-rig/scripts/audit_model.py"
    spec = importlib.util.spec_from_file_location("rig_audit", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.audit(model)
    require(not result["errors"], "broken model references or assets")


def verify_evidence(bundle, stage):
    # Sample names describe intent. People must still inspect the actual material.
    for name in ["control", "candidate", "held-out", "held-control"]:
        media(bundle / (name + ".png"))
    if stage != "visual":
        for name in ["take-a", "take-b", "return"]:
            media(bundle / (name + ".mp4"), clip=True)
        files = manifest(bundle)
        require(files["take-a.mp4"] != files["take-b.mp4"], "identical acting clips")
    if stage == "release":
        require((bundle / "runtime.json").is_file(), "missing runtime record")
        runtime = read(bundle / "runtime.json")
        require(all(usable(runtime[k]) for k in ("host", "input", "reopen", "interruption")),
                "incomplete runtime evidence")
        models = list((bundle / "delivery").rglob("*.model3.json"))
        require(len(models) == 1 and models[0].is_file(), "provide one runtime model under delivery")
        audit_delivery(models[0])


def freeze(source, vault):
    original = Path(source).absolute()
    require(not redirect(original), "linked source")
    source = original.resolve(strict=True)
    require(not (source.is_relative_to(vault) or vault.is_relative_to(source)),
            "keep submission, baseline and private controller separate")
    before = manifest(source)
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
    try:
        yield
    finally:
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
    return (VISUAL if stage == "visual" else VISUAL + ACTING if stage == "performance"
            else ROLES)


def template(job, role, policy):
    require(role in required(job["stage"]), "role not requested")
    fields = {k: job[k] for k in ("project", "id", "stage", "bundle", "baseline", "brief")}
    fields.update(role=role, actor=policy["roles"][role])
    if role == "release-auditor":
        receipts = job["receipts"]
        require(all(r in receipts for r in ROLES[:-1]), "collect independent reviews first")
        fields["prior"] = digest(canonical({r: receipts[r] for r in ROLES[:-1]}))
    return fields


def validate_receipt(job, policy, raw):
    report = parse(raw)
    gate = template(job, report["role"], policy)
    require(set(report) == set(gate) | set(NOTES) | {"verdict"}, "incorrect report fields")
    require(all(report[k] == v for k, v in gate.items()), "review is for a different job or actor")
    require(report["actor"] not in job["makers"], "maker cannot review")
    require(report["verdict"] in ("pass", "fail", "unknown"), "invalid verdict")
    require(all(usable(report[k]) for k in NOTES if k != "regression"), "incomplete findings")
    require(isinstance(report["regression"], str), "invalid regression")
    if report["verdict"] != "pass":
        require(usable(report["regression"]), "missing reason for hold")
    require(report["verdict"] != "pass" or report["regression"].strip().lower() == "none",
            "pass with unresolved regression")
    return report

def check_brief(job):
    require(digest(canonical(job["intent"])) == job["brief"]
            and job["intent"]["makers"] == job["makers"], "inconsistent submission brief")


def release_packet(state, job):
    check_brief(job)
    return dict(signer=state["signer"], key_digest=digest(state["key"].encode()),
                project=state["project"], id=job["id"], stage=job["stage"],
                bundle=job["bundle"], baseline=job["baseline"], brief=job["brief"],
                policy=digest(canonical(state["policy"])), reviews=digest(canonical(job["receipts"])),
                history=digest(canonical(state["history"])))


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
            "brief": job["brief"], "missing": sorted(set(required(job["stage"])) -
                                                       set(job["receipts"])),
            "verdicts": {r: parse(bytes.fromhex(pair["raw"]))["verdict"]
                         for r, pair in job["receipts"].items()}
        }
    }


def run(args, vault):
    cmd = args.command
    path = vault / "state.json"
    if cmd == "init":
        require(not path.exists(), "already initialized")
        policy = read(args.policy)
        reviewer_map(policy)
        (vault / "objects").mkdir(exist_ok=True)
        best = freeze(args.baseline, vault)
        media(check_object(vault, best) / "control.png")
        media(check_object(vault, best) / "held-control.png")
        state = dict(project=secrets.token_hex(16), policy=policy, best=best, anchor=best,
                     next="visual", paused=False, job=None, history=[], repairs={})
    else:
        state = read(path)
    if cmd == "status":
        check_history(vault, state)
        return dict(summary(state), integrity="checked")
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
            require(all(args.signer not in x["makers"] for x in state["history"]),
                    "maker cannot be release officer")
            state.update(key=public_key(args.public_key), signer=args.signer)
        elif cmd == "submit":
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
            folder = check_object(vault, token)
            verify_evidence(folder, args.stage)
            check_object(vault, state["best"])
            anchor = check_object(vault, state["anchor"])
            locked_files, submitted = manifest(anchor), manifest(folder)
            require(all(locked_files[name] == submitted[name] for name in ("control.png", "held-control.png")),
                    "original control was replaced")
            if args.stage != "visual":
                prior = next(item for item in reversed(state["history"]) if item["outcome"] == "advance")
                previous = check_object(vault, prior["bundle"])
                before, after = manifest(previous), manifest(folder)
                kept = ["candidate.png", "held-out.png"]
                if args.stage == "release":
                    kept += ["take-a.mp4", "take-b.mp4", "return.mp4"]
                for name in kept:
                    require(before[name] == after[name], "visual changed; revisit visual stage")
            intent = dict(makers=sorted(makers), method=method, change=args.change,
                          preserve=args.preserve, limit=args.limit)
            state["job"] = dict(project=state["project"], id=secrets.token_hex(16),
                                stage=args.stage, bundle=token, baseline=state["best"],
                                brief=digest(canonical(intent)), intent=intent, receipts={},
                                makers=sorted(makers))
        elif cmd == "restart":
            require(not job and usable(args.reason), "reject active submission before restarting")
            state["next"] = "visual"
            state["restart"] = args.reason
        else:
            require(job, "no submission")
            if cmd == "reject":
                require(usable(args.reason), "supply the observed failure")
                method = job["intent"]["method"]
                counts = state["repairs"]
                counts[method] = counts.get(method, 0) + 1
                job.update(outcome=cmd, reason=args.reason)
                state["history"].append(job)
                state["job"] = None
            else:
                check_brief(job)
                folder = check_object(vault, job["bundle"])
                check_object(vault, job["baseline"])
                require(state["best"] == job["baseline"], "baseline changed")
                receipts = job["receipts"]
                if cmd == "packet":
                    data = template(job, args.role, policy)
                    data.update({k: "" for k in NOTES}, verdict="unknown")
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
                    else:
                        state["next"] = STAGES[STAGES.index(job["stage"]) + 1]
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
    for name in ("status", "pause", "seal"):
        subs.add_parser(name)
    for name in ("resume", "reject", "restart"):
        subs.add_parser(name).add_argument("--reason", required=True)
    sub = subs.add_parser("submit")
    sub.add_argument("--stage", required=True, choices=STAGES)
    sub.add_argument("--maker", action="append", required=True)
    for flag in ("files", "method", "change", "preserve", "limit"):
        sub.add_argument("--" + flag, required=True)
    subs.add_parser("packet").add_argument("role", choices=ROLES)
    review = subs.add_parser("review")
    review.add_argument("report")
    args = p.parse_args()
    vault = args.vault.expanduser().resolve()
    if args.command == "init":
        vault.mkdir(parents=True, exist_ok=True)
    with locked(vault):
        result = run(args, vault)
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    try:
        cli()
    except (ValueError, TypeError, OSError, KeyError, StopIteration, subprocess.SubprocessError) as e:
        print(f"Blocked: {e}", file=sys.stderr)
        sys.exit(2)

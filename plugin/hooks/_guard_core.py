"""Core 3-host PreToolUse, PostToolUse, and Stop guard logic for rig-atelier."""
from __future__ import annotations

import hashlib, json, os, re, sys, time

GITIGNORE_BODY = "*\n"
SHELL_TOOLS = frozenset({"run_command", "Bash", "PowerShell", "shell", "exec_command"})
WRITE_TOOLS = frozenset({
    "write_file", "edit_file", "write_to_file", "replace_file_content",
    "multi_replace_file_content", "Write", "Edit", "MultiEdit", "apply_patch",
})
RIG_SUFFIXES = (
    ".psd", ".model3.json", ".moc3", ".cdi3.json",
    ".physics3.json", ".vtube.json", ".exp3.json", ".motion3.json",
)
_PATCH_HDR_RE = re.compile(r"^\*\*\*\s+(?:(?:Add|Update|Delete)\s+File|Move to):\s+(.+)$", re.MULTILINE)
_MODEL_TOK_RE = re.compile(
    r"""(?:"([^"]+\.(?:cmo3|vtube\.json|model3\.json))"|'([^']+\.(?:cmo3|vtube\.json|model3\.json))'|([^\s"']+\.(?:cmo3|vtube\.json|model3\.json)))""",
    re.IGNORECASE,
)
_BACKUP_FLAG_RE = re.compile(r"""--backup-file(?:=|\s+)(?:"([^"]+)"|'([^']+)'|([^\s"']+))""")


def _emit(obj: dict[str, object]) -> int:
    sys.stdout.write(json.dumps(obj, ensure_ascii=True))
    sys.stdout.flush()
    return 0


def _allow(is_agy: bool, event: str) -> int:
    return _emit({"decision": "allow"} if (is_agy and event in ("PreToolUse", "Stop")) else {})


def _deny_pre(is_agy: bool, reason: str) -> int:
    if is_agy:
        return _emit({"decision": "deny", "reason": reason})
    return _emit({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    })


def _block_stop(is_agy: bool, reason: str) -> int:
    return _emit({"decision": "continue" if is_agy else "block", "reason": reason})


def _extract_targets(args: object) -> list[str]:
    paths: list[str] = []
    texts: list[str] = []
    if isinstance(args, dict):
        for k in ("Path", "TargetFile", "file_path", "path"):
            val = args.get(k)
            if isinstance(val, str) and val.strip():
                paths.append(val.strip())
        for k in ("command", "patch", "input", "diff"):
            val = args.get(k)
            if isinstance(val, str) and val:
                texts.append(val)
    elif isinstance(args, str) and args:
        texts.append(args)
    for txt in texts:
        for match in _PATCH_HDR_RE.findall(txt):
            cleaned = match.strip().strip("\"'")
            if cleaned:
                paths.append(cleaned)
    return paths


def _extract_cmd(args: object) -> str:
    if not isinstance(args, dict):
        return ""
    for k in ("CommandLine", "command"):
        val = args.get(k)
        if isinstance(val, str) and val:
            return val
    cmd_list = args.get("cmd")
    if isinstance(cmd_list, list):
        return " ".join(str(x) for x in cmd_list)
    return ""


def _sha12(path: str) -> str:
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read(4_194_304)).hexdigest()[:12]
    except OSError:
        return ""


def _load_receipt(rpath: str) -> dict[str, object]:
    try:
        with open(rpath, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_receipt(ws: str, doc: dict[str, object]) -> None:
    if not ws or not os.path.isdir(ws):
        return
    sdir = os.path.join(ws, ".rig-atelier")
    try:
        os.makedirs(sdir, exist_ok=True)
        gi = os.path.join(sdir, ".gitignore")
        if not os.path.exists(gi):
            with open(gi, "w", encoding="utf-8") as fh:
                fh.write(GITIGNORE_BODY)
        rpath = os.path.join(sdir, "turn_receipt.json")
        tmp = rpath + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=True, indent=2)
        os.replace(tmp, rpath)
    except OSError:
        pass


def _candidate_state_files(ws: str, cmd: str, filename: str, extra: list[str] | None = None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()

    def _add(p: str) -> None:
        norm = os.path.normcase(os.path.abspath(p))
        if norm not in seen:
            seen.add(norm)
            out.append(os.path.abspath(p))

    if filename == "last_pose_backup.json" and cmd:
        for g1, g2, g3 in _BACKUP_FLAG_RE.findall(cmd):
            tok = g1 or g2 or g3
            full = tok if os.path.isabs(tok) else os.path.join(ws, tok)
            _add(full)
    if cmd:
        for g1, g2, g3 in _MODEL_TOK_RE.findall(cmd):
            tok = g1 or g2 or g3
            full = tok if os.path.isabs(tok) else os.path.join(ws, tok)
            _add(os.path.join(os.path.dirname(os.path.abspath(full)), ".rig-atelier", filename))
    for item in extra or ():
        if isinstance(item, str) and item:
            _add(item)
    _add(os.path.join(ws, ".rig-atelier", filename))
    return out


def _has_fresh_inventory(ws: str, cmd: str) -> bool:
    now = time.time()
    for inv in _candidate_state_files(ws, cmd, "cubism_inventory.json"):
        try:
            if os.path.isfile(inv) and (now - os.path.getmtime(inv)) < 1800.0:
                return True
        except OSError:
            continue
    return False


def _has_unrestored_backup(paths: list[str]) -> bool:
    for bpath in paths:
        if os.path.isfile(bpath) and _load_receipt(bpath).get("restored") is False:
            return True
    return False


def _parse_tool_response(payload: dict[str, object]) -> tuple[bool, str]:
    failed = bool(payload.get("error"))
    resp = payload.get("toolResponse") if "toolResponse" in payload else payload.get("tool_response")
    stdout_txt = ""
    if isinstance(resp, str):
        stdout_txt = resp
    elif isinstance(resp, dict):
        for k in ("returncode", "returnCode", "exitCode", "exit_code"):
            if resp.get(k) not in (None, 0):
                failed = True
        if resp.get("error") or resp.get("isError") or resp.get("is_error"):
            failed = True
        stdout_txt = str(resp.get("stdout") or resp.get("output") or resp.get("content") or resp.get("result") or "")
    return failed, stdout_txt


def dispatch(payload: dict[str, object], is_agy: bool, event: str) -> int:
    ws_list = payload.get("workspacePaths")
    ws = str(payload.get("cwd") or (ws_list[0] if isinstance(ws_list, list) and ws_list else "") or os.getcwd())
    sid = str(payload.get("conversationId") or payload.get("session_id") or payload.get("sessionId") or "default")

    if is_agy and "toolCall" in payload:
        tc = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
        tool_name = str(tc.get("name") or "")
        args: object = tc.get("args") if tc.get("args") is not None else {}
    else:
        tool_name = str(payload.get("tool_name") or "")
        args = payload.get("tool_input") if payload.get("tool_input") is not None else {}

    if event == "PreToolUse":
        if tool_name in WRITE_TOOLS:
            for target in _extract_targets(args):
                base = os.path.basename(target.strip().strip("\"'").replace("\\", "/")).lower()
                if base == "qa_profile.json":
                    return _deny_pre(
                        is_agy,
                        "Direct file edits to qa_profile.json are blocked; run visual_diff.py --record-feedback so the 3/3 synthetic defect self-test runs.",
                    )
        elif tool_name in SHELL_TOOLS:
            cmd = _extract_cmd(args)
            low = cmd.lower()
            if "qa_profile.json" in low and "visual_diff.py" not in low and "plan_poses.py" not in low:
                if any(op in cmd for op in (">", "Set-Content", "Out-File", "Copy-Item", "Move-Item", "write_text", "json.dump")):
                    return _deny_pre(is_agy, "Direct shell writes to qa_profile.json are blocked; use visual_diff.py --record-feedback.")
            if "cubism_pose.py" in low and ("--poses" in low or "--standard" in low):
                if "--renderer" not in low and "--restore-from-backup" not in low:
                    if _has_unrestored_backup(_candidate_state_files(ws, cmd, "last_pose_backup.json")):
                        return _deny_pre(
                            is_agy,
                            "Previous live pose drive left restored=false in last_pose_backup.json; run cubism_pose.py --restore-from-backup first.",
                        )
                    if "--allow-live-drive" not in low and not _has_fresh_inventory(ws, cmd):
                        return _deny_pre(
                            is_agy,
                            "Live parameter drive blocked: run cubism_pose.py inventory first (<30m .rig-atelier/cubism_inventory.json) or pass --allow-live-drive.",
                        )
        return _allow(is_agy, "PreToolUse")

    if event == "PostToolUse":
        failed, stdout_txt = _parse_tool_response(payload)
        rpath = os.path.join(ws, ".rig-atelier", "turn_receipt.json")
        if tool_name in WRITE_TOOLS and not failed:
            dirty_hits: dict[str, str] = {}
            for target in _extract_targets(args):
                clean = target.strip().strip("\"'")
                if clean.lower().endswith(RIG_SUFFIXES):
                    full = clean if os.path.isabs(clean) else os.path.join(ws, clean)
                    rel = os.path.relpath(os.path.abspath(full), os.path.abspath(ws)).replace("\\", "/")
                    dirty_hits[rel] = _sha12(full) or "edited"
            if dirty_hits:
                doc = _load_receipt(rpath)
                sessions = doc.setdefault("sessions", {})
                if not isinstance(sessions, dict):
                    sessions = doc["sessions"] = {}
                s_entry = sessions.setdefault(sid, {})
                if not isinstance(s_entry, dict):
                    s_entry = sessions[sid] = {}
                dmap = s_entry.setdefault("dirty", {})
                if isinstance(dmap, dict):
                    dmap.update(dirty_hits)
                s_entry["mutated"] = True
                s_entry.pop("breaker_sig", None)
                _save_receipt(ws, doc)
        elif tool_name in SHELL_TOOLS:
            cmd = _extract_cmd(args)
            low = cmd.lower()
            if "cubism_pose.py" in low and ("--poses" in low or "--standard" in low) and "--renderer" not in low:
                restored_ok = not failed and '"restored": false' not in stdout_txt.lower()
                bpaths = _candidate_state_files(ws, cmd, "last_pose_backup.json")
                existing_bdocs = [_load_receipt(bp) for bp in bpaths if os.path.isfile(bp)]
                if any(bd.get("restored") is False for bd in existing_bdocs):
                    restored_ok = False
                elif existing_bdocs and all(bd.get("restored") is True for bd in existing_bdocs) and not failed:
                    restored_ok = True
                if not restored_ok or os.path.isfile(rpath):
                    doc = _load_receipt(rpath)
                    sessions = doc.setdefault("sessions", {})
                    if isinstance(sessions, dict):
                        s_entry = sessions.setdefault(sid, {})
                        if isinstance(s_entry, dict):
                            s_entry["unrestored_pose"] = not restored_ok
                            s_entry["pose_backup_paths"] = bpaths
                            s_entry["mutated"] = True
                            if not restored_ok:
                                s_entry.pop("breaker_sig", None)
                            _save_receipt(ws, doc)
            elif "cubism_pose.py" in low and "--restore-from-backup" in low and not failed and os.path.isfile(rpath):
                doc = _load_receipt(rpath)
                s_entry = (doc.get("sessions") or {}).get(sid) if isinstance(doc.get("sessions"), dict) else None
                if isinstance(s_entry, dict):
                    s_entry["unrestored_pose"] = False
                    _save_receipt(ws, doc)
            elif not failed and os.path.isfile(rpath) and any(sc in low for sc in ("psd_preflight.py", "audit_model.py", "visual_diff.py")):
                if '"ok": false' not in stdout_txt.lower():
                    doc = _load_receipt(rpath)
                    s_entry = (doc.get("sessions") or {}).get(sid) if isinstance(doc.get("sessions"), dict) else None
                    if isinstance(s_entry, dict) and isinstance(s_entry.get("dirty"), dict):
                        dmap = s_entry["dirty"]
                        if "psd_preflight.py" in low:
                            for k in [k for k in dmap if k.lower().endswith(".psd")]:
                                dmap.pop(k, None)
                        if "audit_model.py" in low:
                            for k in [k for k in dmap if not k.lower().endswith(".psd")]:
                                dmap.pop(k, None)
                        if "visual_diff.py" in low and not dmap:
                            s_entry.pop("breaker_sig", None)
                        _save_receipt(ws, doc)
        return _allow(is_agy, "PostToolUse")

    if event == "Stop":
        rpath = os.path.join(ws, ".rig-atelier", "turn_receipt.json")
        if not os.path.isfile(rpath):
            return _allow(is_agy, "Stop")
        doc = _load_receipt(rpath)
        sessions = doc.get("sessions")
        s_entry = sessions.get(sid) if isinstance(sessions, dict) else None
        if not isinstance(s_entry, dict) or not s_entry.get("mutated"):
            return _allow(is_agy, "Stop")

        unrestored = bool(s_entry.get("unrestored_pose"))
        if unrestored:
            stored_paths = s_entry.get("pose_backup_paths")
            bpaths = _candidate_state_files(
                ws, "", "last_pose_backup.json", stored_paths if isinstance(stored_paths, list) else None
            )
            existing_bdocs = [_load_receipt(bp) for bp in bpaths if os.path.isfile(bp)]
            if existing_bdocs and all(bd.get("restored") is True for bd in existing_bdocs):
                unrestored = False
                s_entry["unrestored_pose"] = False

        raw_dirty = s_entry.get("dirty") if isinstance(s_entry.get("dirty"), dict) else {}
        active_dirty = sorted(
            rel for rel in raw_dirty
            if isinstance(rel, str) and os.path.isfile(os.path.join(ws, rel))
        )
        if not unrestored and not active_dirty:
            return _allow(is_agy, "Stop")

        turn_sig = hashlib.sha256(
            json.dumps({
                "u": str(payload.get("lastUserInput") or ""),
                "d": active_dirty,
                "r": unrestored,
            }, sort_keys=True).encode("utf-8")
        ).hexdigest()[:12]
        if s_entry.get("breaker_sig") == turn_sig:
            return _allow(is_agy, "Stop")

        s_entry["breaker_sig"] = turn_sig
        _save_receipt(ws, doc)
        reasons: list[str] = []
        if unrestored:
            reasons.append("Live pose probe did not confirm 'restored': true; run cubism_pose.py <target> --restore-from-backup.")
        if active_dirty:
            reasons.append(f"Unverified rig edits ({', '.join(active_dirty[:4])}); run psd_preflight.py --strict or audit_model.py before completing.")
        return _block_stop(is_agy, " ".join(reasons))

    return _allow(is_agy, event)

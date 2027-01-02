"""3-host subprocess replay (PowerShell & cmd.exe), schema, and Round-2 regression tests for rig-atelier hooks."""
from __future__ import annotations

import base64
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
AGY_HOOKS = PLUGIN / "hooks.json"
CC_HOOKS = PLUGIN / "hooks" / "hooks.json"
HOOK_GUARD_PY = PLUGIN / "hooks" / "hook_guard.py"


def _run_hook_cmd(
    cmd: str,
    payload: dict,
    *,
    cwd: Path,
    env_extra: dict[str, str] | None = None,
    shell_kind: str = "cmd",
) -> tuple[int, dict, float]:
    env = os.environ.copy()
    env["PLUGIN_ROOT"] = str(PLUGIN)
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    env.pop("RIG_ATELIER_DISABLE_HOOKS", None)
    if env_extra:
        env.update(env_extra)

    expanded_cmd = cmd.replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN))
    stdin_text = json.dumps(payload)
    if os.name == "nt":
        if shell_kind == "powershell":
            ps_cmd = f"$global:LASTEXITCODE=0; [Console]::In.ReadLine() | {expanded_cmd}"
            argv: str | list[str] = [
                "powershell.exe",
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-EncodedCommand",
                base64.b64encode(ps_cmd.encode("utf-16-le")).decode("ascii"),
            ]
            stdin_text += "\n"
        else:
            argv = f'cmd.exe /d /s /c "{expanded_cmd}"'
    else:
        argv = ["sh", "-c", expanded_cmd]

    t0 = time.perf_counter()
    proc = subprocess.run(
        argv,
        input=stdin_text,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        raise AssertionError(
            f"Hook ({shell_kind}) exited {proc.returncode}: stderr={proc.stderr!r} stdout={proc.stdout!r}"
        )
    return proc.returncode, json.loads(proc.stdout), elapsed_ms


class ThreeHostHookReplayTests(unittest.TestCase):
    def test_hook_accepts_standard_json_transport_encodings(self) -> None:
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Edit",
                              "tool_input": {"file_path": str(self.ws / "qa_profile.json")}})
        env = os.environ.copy()
        env.pop("RIG_ATELIER_DISABLE_HOOKS", None)
        for encoding in ("utf-8", "utf-8-sig", "utf-16"):
            with self.subTest(encoding=encoding):
                result = subprocess.run([sys.executable, "-B", "-S", str(HOOK_GUARD_PY)],
                                        input=payload.encode(encoding), capture_output=True,
                                        env=env, cwd=self.ws, timeout=60, check=True)
                self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_hook_manifests_exact_schemas_anchors_single_if_and_loc_budget(self) -> None:
        guard_lines = HOOK_GUARD_PY.read_text("utf-8").splitlines()
        self.assertLessEqual(len(guard_lines), 70)
        guard_src = HOOK_GUARD_PY.read_text("utf-8")
        self.assertLess(guard_src.index("RIG_ATELIER_DISABLE_HOOKS"), guard_src.index('getattr(sys.stdin, "buffer", sys.stdin).read()'))

        agy = json.loads(AGY_HOOKS.read_text("utf-8"))
        self.assertIn("rig-atelier-guard", agy)
        spec = agy["rig-atelier-guard"]
        self.assertTrue(spec["enabled"])
        for grouped_ev in ("PreToolUse", "PostToolUse"):
            self.assertIsInstance(spec[grouped_ev], list)
            for grp in spec[grouped_ev]:
                matcher = grp["matcher"]
                self.assertTrue(matcher.startswith("^") and matcher.endswith("$"), matcher)
                compiled = re.compile(matcher)
                self.assertIsNone(compiled.match("not_run_command"))
                self.assertIsNone(compiled.match("write_file_extra"))
                self.assertEqual(grp["hooks"][0]["command"], "python -B -S ./hooks/hook_guard.py")
        self.assertIsInstance(spec["Stop"], list)
        self.assertNotIn("matcher", spec["Stop"][0])
        self.assertNotIn("hooks", spec["Stop"][0])
        self.assertEqual(spec["Stop"][0]["command"], "python -B -S ./hooks/hook_guard.py")

        cc = json.loads(CC_HOOKS.read_text("utf-8"))
        self.assertEqual(set(cc.keys()), {"hooks"})
        single_if_re = re.compile(r"^[A-Za-z0-9_]+\([^|]+\)$")
        for ev in ("PreToolUse", "PostToolUse", "Stop"):
            self.assertIsInstance(cc["hooks"][ev], list)
            for grp in cc["hooks"][ev]:
                if "matcher" in grp:
                    m = grp["matcher"]
                    self.assertTrue(m.startswith("^") and m.endswith("$"), m)
                    re.compile(m)
                self.assertIn("hooks", grp)
                for h in grp["hooks"]:
                    if "if" in h:
                        self.assertNotIn("|", h["if"])
                        self.assertRegex(h["if"], single_if_re)
                    self.assertIn("commandWindows", h)
                    self.assertIn("${CLAUDE_PLUGIN_ROOT}", h["command"])
                    self.assertIn('python -B -S -c "', h["commandWindows"])

    def test_kill_switch_exits_before_reading_stdin(self) -> None:
        spec = importlib.util.spec_from_file_location("hook_guard_entry", HOOK_GUARD_PY)
        assert spec is not None and spec.loader is not None
        hg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hg)

        class PoisonStdin:
            def read(self, *_args: object) -> str:
                raise AssertionError("stdin.read() must never be called when RIG_ATELIER_DISABLE_HOOKS=1")

        out_b = io.StringIO()
        old_env = os.environ.get("RIG_ATELIER_DISABLE_HOOKS")
        old_stdin = sys.stdin
        os.environ["RIG_ATELIER_DISABLE_HOOKS"] = "1"
        sys.stdin = PoisonStdin()  # type: ignore[assignment]
        try:
            with contextlib.redirect_stdout(out_b):
                rc = hg.main()
        finally:
            sys.stdin = old_stdin
            if old_env is None:
                os.environ.pop("RIG_ATELIER_DISABLE_HOOKS", None)
            else:
                os.environ["RIG_ATELIER_DISABLE_HOOKS"] = old_env
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out_b.getvalue()), {})

    def test_three_host_six_cases_cmd_and_powershell_replay(self) -> None:
        agy_doc = json.loads(AGY_HOOKS.read_text("utf-8"))["rig-atelier-guard"]
        cc_doc = json.loads(CC_HOOKS.read_text("utf-8"))["hooks"]
        agy_cmd = agy_doc["PreToolUse"][0]["hooks"][0]["command"]
        cc_cmd = cc_doc["PreToolUse"][0]["hooks"][0]["commandWindows" if os.name == "nt" else "command"]

        _run_hook_cmd(
            agy_cmd,
            {"hookEventName": "PreToolUse", "cwd": str(self.ws), "toolCall": {"name": "run_command", "args": {"CommandLine": "echo hi"}}},
            cwd=PLUGIN,
        )

        _, agy_deny_prof, ms1 = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-agy",
                "hookEventName": "PreToolUse",
                "cwd": str(self.ws),
                "toolCall": {"name": "write_file", "args": {"Path": str(self.ws / ".rig-atelier" / "qa_profile.json")}},
            },
            cwd=PLUGIN,
        )
        self.assertEqual(set(agy_deny_prof.keys()), {"decision", "reason"})
        self.assertEqual(agy_deny_prof["decision"], "deny")

        _, agy_deny_drive, ms2 = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-agy",
                "hookEventName": "PreToolUse",
                "cwd": str(self.ws),
                "toolCall": {"name": "run_command", "args": {"CommandLine": "python -B scripts/cubism_pose.py avatar.cmo3 --standard"}},
            },
            cwd=PLUGIN,
        )
        self.assertEqual(set(agy_deny_drive.keys()), {"decision", "reason"})
        self.assertEqual(agy_deny_drive["decision"], "deny")

        _, agy_allow_flag, ms3 = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-agy",
                "hookEventName": "PreToolUse",
                "cwd": str(self.ws),
                "toolCall": {"name": "run_command", "args": {"CommandLine": "python -B scripts/cubism_pose.py avatar.cmo3 --standard --allow-live-drive"}},
            },
            cwd=PLUGIN,
        )
        self.assertEqual(agy_allow_flag, {"decision": "allow"})

        sdir = self.ws / ".rig-atelier"
        sdir.mkdir(exist_ok=True)
        (sdir / "cubism_inventory.json").write_text('{"runtime":"cubism"}', encoding="utf-8")
        _, agy_allow_inv, ms4 = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-agy",
                "hookEventName": "PreToolUse",
                "cwd": str(self.ws),
                "toolCall": {"name": "run_command", "args": {"CommandLine": "python -B scripts/cubism_pose.py avatar.cmo3 --poses poses.json"}},
            },
            cwd=PLUGIN,
        )
        self.assertEqual(agy_allow_inv, {"decision": "allow"})

        _, cc_deny, ms5 = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-claude",
                "hook_event_name": "PreToolUse",
                "cwd": str(self.ws),
                "tool_name": "Edit",
                "tool_input": {"file_path": str(sdir / "qa_profile.json")},
            },
            cwd=self.ws,
            shell_kind="cmd",
        )
        self.assertEqual(set(cc_deny.keys()), {"hookSpecificOutput"})
        self.assertEqual(
            set(cc_deny["hookSpecificOutput"].keys()),
            {"hookEventName", "permissionDecision", "permissionDecisionReason"},
        )
        self.assertEqual(cc_deny["hookSpecificOutput"]["permissionDecision"], "deny")

        _, cc_allow, ms6 = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-claude",
                "hook_event_name": "PreToolUse",
                "cwd": str(self.ws),
                "tool_name": "Bash",
                "tool_input": {"command": "python -B scripts/psd_preflight.py char.psd"},
            },
            cwd=self.ws,
            shell_kind="cmd",
        )
        self.assertEqual(cc_allow, {})

        patch_body = "*** Begin Patch\n*** Update File: .rig-atelier/qa_profile.json\n@@\n-{}\n+{\"asymmetry_threshold\": 0.99}\n*** End Patch\n"
        ms7_cmd = 0.0
        for sh_mode in (("cmd", "powershell") if os.name == "nt" else ("cmd",)):
            _, codex_deny, dt_sh = _run_hook_cmd(
                cc_cmd,
                {
                    "session_id": "s-codex",
                    "hook_event_name": "PreToolUse",
                    "cwd": str(self.ws),
                    "tool_name": "apply_patch",
                    "tool_input": {"patch": patch_body},
                },
                cwd=self.ws,
                shell_kind=sh_mode,
            )
            if sh_mode == "cmd":
                ms7_cmd = dt_sh
            self.assertEqual(set(codex_deny.keys()), {"hookSpecificOutput"}, sh_mode)
            self.assertEqual(codex_deny["hookSpecificOutput"]["permissionDecision"], "deny")

        model_file = self.ws / "hero.model3.json"
        model_file.write_text('{"Version": 3}', encoding="utf-8")
        _, post_out, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-dirty",
                "hookEventName": "PostToolUse",
                "cwd": str(self.ws),
                "toolCall": {"name": "write_file", "args": {"Path": str(model_file)}},
            },
            cwd=PLUGIN,
        )
        self.assertEqual(post_out, {})
        self.assertEqual((sdir / ".gitignore").read_text("utf-8"), "*\n")

        (sdir / "last_pose_backup.json").write_text('{"runtime":"cubism","restored":false}', encoding="utf-8")
        _, post_pose, _ = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-codex-stop",
                "hook_event_name": "PostToolUse",
                "cwd": str(self.ws),
                "tool_name": "Bash",
                "tool_input": {"command": "python -B scripts/cubism_pose.py avatar.cmo3 --standard"},
                "tool_response": {"returncode": 2, "stdout": ""},
            },
            cwd=self.ws,
            shell_kind="powershell" if os.name == "nt" else "cmd",
        )
        self.assertEqual(post_pose, {})

        _, stop_readonly_agy, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-readonly-never-mutated",
                "hookEventName": "Stop",
                "cwd": str(self.ws),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
            },
            cwd=PLUGIN,
        )
        self.assertEqual(stop_readonly_agy, {"decision": "allow"})

        _, stop_agy_1, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-dirty",
                "hookEventName": "Stop",
                "cwd": str(self.ws),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
                "lastUserInput": "edit model",
            },
            cwd=PLUGIN,
        )
        self.assertEqual(set(stop_agy_1.keys()), {"decision", "reason"})
        self.assertEqual(stop_agy_1["decision"], "continue")

        _, stop_agy_breaker, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-dirty",
                "hookEventName": "Stop",
                "cwd": str(self.ws),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
                "lastUserInput": "edit model",
            },
            cwd=PLUGIN,
        )
        self.assertEqual(stop_agy_breaker, {"decision": "allow"})

        _, stop_agy_cont, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-dirty",
                "hookEventName": "Stop",
                "cwd": str(self.ws),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": True,
                "lastUserInput": "new turn",
            },
            cwd=PLUGIN,
        )
        self.assertEqual(stop_agy_cont, {"decision": "allow"})

        _, stop_cc_1, _ = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-codex-stop",
                "hook_event_name": "Stop",
                "cwd": str(self.ws),
                "stop_hook_active": False,
            },
            cwd=self.ws,
        )
        self.assertEqual(set(stop_cc_1.keys()), {"decision", "reason"})
        self.assertEqual(stop_cc_1["decision"], "block")

        _, stop_cc_loop, _ = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-codex-stop",
                "hook_event_name": "Stop",
                "cwd": str(self.ws),
                "stop_hook_active": True,
            },
            cwd=self.ws,
        )
        self.assertEqual(stop_cc_loop, {})

        _, kill_agy, ms_kill = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-agy",
                "hookEventName": "PreToolUse",
                "cwd": str(self.ws),
                "toolCall": {"name": "write_file", "args": {"Path": str(sdir / "qa_profile.json")}},
            },
            cwd=PLUGIN,
            env_extra={"RIG_ATELIER_DISABLE_HOOKS": "1"},
        )
        self.assertEqual(kill_agy, {})

        warm_median = sorted([ms1, ms2, ms3, ms4, ms5, ms6, ms7_cmd, ms_kill])[3]
        base_samples: list[float] = []
        base_argv: str | list[str] = 'cmd.exe /d /s /c "python -B -S -c \"\""' if os.name == "nt" else ["sh", "-c", "python -B -S -c ''"]
        for _ in range(3):
            t0 = time.perf_counter()
            subprocess.run(base_argv, capture_output=True, text=True, check=False)
            base_samples.append((time.perf_counter() - t0) * 1000.0)
        os_spawn_baseline_ms = sorted(base_samples)[1]
        net_hook_ms = max(0.0, warm_median - os_spawn_baseline_ms)
        self.assertLess(net_hook_ms, 200.0)
        self.assertLess(warm_median, 1000.0)

        spec = importlib.util.spec_from_file_location("hook_guard", HOOK_GUARD_PY)
        assert spec is not None and spec.loader is not None
        hg = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hg)
        inproc_times: list[float] = []
        sample_in = json.dumps({
            "hookEventName": "PreToolUse",
            "cwd": str(self.ws),
            "toolCall": {"name": "write_file", "args": {"Path": str(sdir / "qa_profile.json")}},
        })
        for _ in range(7):
            out_b = io.StringIO()
            t0 = time.perf_counter()
            with contextlib.redirect_stdout(out_b):
                orig_stdin = sys.stdin
                sys.stdin = io.StringIO(sample_in)
                try:
                    rc_in = hg.main()
                finally:
                    sys.stdin = orig_stdin
            inproc_times.append((time.perf_counter() - t0) * 1000.0)
            self.assertEqual(rc_in, 0)
            self.assertEqual(json.loads(out_b.getvalue())["decision"], "deny")
        self.assertLess(sorted(inproc_times)[3], 5.0)

    def test_inferred_post_tool_use_toolresponse_and_subdir_cmo3_backup(self) -> None:
        agy_cmd = json.loads(AGY_HOOKS.read_text("utf-8"))["rig-atelier-guard"]["PreToolUse"][0]["hooks"][0]["command"]
        cc_cmd = json.loads(CC_HOOKS.read_text("utf-8"))["hooks"]["PreToolUse"][0]["hooks"][0][
            "commandWindows" if os.name == "nt" else "command"
        ]

        sub_dir = self.ws / "models" / "hero"
        sub_state = sub_dir / ".rig-atelier"
        sub_state.mkdir(parents=True)
        sub_cmo3 = sub_dir / "hero.cmo3"
        sub_cmo3.write_bytes(b"cmo3")
        (sub_state / "cubism_inventory.json").write_text('{"runtime":"cubism"}', encoding="utf-8")

        _, pre_allow, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-sub",
                "hookEventName": "PreToolUse",
                "cwd": str(self.ws),
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "python -B scripts/cubism_pose.py models/hero/hero.cmo3 --standard"},
                },
            },
            cwd=PLUGIN,
        )
        self.assertEqual(pre_allow, {"decision": "allow"})

        sub_backup = sub_state / "last_pose_backup.json"
        sub_backup.write_text('{"runtime":"cubism","restored":false}', encoding="utf-8")

        _, pre_deny_unrestored, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-sub",
                "hookEventName": "PreToolUse",
                "cwd": str(self.ws),
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "python -B scripts/cubism_pose.py models/hero/hero.cmo3 --standard --allow-live-drive"},
                },
            },
            cwd=PLUGIN,
        )
        self.assertEqual(pre_deny_unrestored["decision"], "deny")

        _, inferred_post_agy, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-sub",
                "cwd": str(self.ws),
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "python -B scripts/cubism_pose.py models/hero/hero.cmo3 --standard"},
                },
                "toolResponse": {"returnCode": 2, "stdout": ""},
            },
            cwd=PLUGIN,
        )
        self.assertEqual(inferred_post_agy, {})

        _, stop_blocked, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-sub",
                "hookEventName": "Stop",
                "cwd": str(self.ws),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
                "lastUserInput": "probe hero",
            },
            cwd=PLUGIN,
        )
        self.assertEqual(stop_blocked["decision"], "continue")

        sub_backup.write_text('{"runtime":"cubism","restored":true}', encoding="utf-8")
        _, stop_after_sub_restore, _ = _run_hook_cmd(
            agy_cmd,
            {
                "conversationId": "s-sub",
                "hookEventName": "Stop",
                "cwd": str(self.ws),
                "terminationReason": "NO_TOOL_CALL",
                "continuationActive": False,
                "lastUserInput": "probe hero again",
            },
            cwd=PLUGIN,
        )
        self.assertEqual(stop_after_sub_restore, {"decision": "allow"})

        sub_psd = sub_dir / "hero.psd"
        sub_psd.write_bytes(b"8BPS")
        _, inferred_post_cc, _ = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-inferred-cc",
                "cwd": str(self.ws),
                "tool_name": "Write",
                "tool_input": {"file_path": str(sub_psd)},
                "tool_response": "written",
            },
            cwd=self.ws,
        )
        self.assertEqual(inferred_post_cc, {})
        _, stop_inferred_cc, _ = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-inferred-cc",
                "hook_event_name": "Stop",
                "cwd": str(self.ws),
                "stop_hook_active": False,
            },
            cwd=self.ws,
        )
        self.assertEqual(stop_inferred_cc["decision"], "block")


if __name__ == "__main__":
    unittest.main()

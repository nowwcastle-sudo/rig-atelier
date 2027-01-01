"""Windows cmd.exe /d /c 3-host subprocess replay & schema tests for rig-atelier hooks."""
from __future__ import annotations

import json
import os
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


def _run_hook_cmd(cmd: str, payload: dict, *, cwd: Path, env_extra: dict[str, str] | None = None) -> tuple[int, dict, float]:
    env = os.environ.copy()
    env["PLUGIN_ROOT"] = str(PLUGIN)
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    env.pop("RIG_ATELIER_DISABLE_HOOKS", None)
    if env_extra:
        env.update(env_extra)

    expanded_cmd = cmd.replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN))
    if os.name == "nt":
        argv = ["cmd.exe", "/d", "/c", expanded_cmd]
    else:
        argv = ["sh", "-c", expanded_cmd]

    t0 = time.perf_counter()
    proc = subprocess.run(
        argv,
        input=json.dumps(payload),
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        raise AssertionError(f"Hook exited {proc.returncode}: stderr={proc.stderr!r} stdout={proc.stdout!r}")
    return proc.returncode, json.loads(proc.stdout), elapsed_ms


class ThreeHostHookReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_hook_manifests_exact_schemas(self) -> None:
        agy = json.loads(AGY_HOOKS.read_text("utf-8"))
        self.assertIn("rig-atelier-guard", agy)
        spec = agy["rig-atelier-guard"]
        self.assertTrue(spec["enabled"])
        for grouped_ev in ("PreToolUse", "PostToolUse"):
            self.assertIsInstance(spec[grouped_ev], list)
            self.assertIn("matcher", spec[grouped_ev][0])
            self.assertIn("hooks", spec[grouped_ev][0])
            self.assertEqual(spec[grouped_ev][0]["hooks"][0]["command"], "python -B -S ./hooks/hook_guard.py")
        self.assertIsInstance(spec["Stop"], list)
        self.assertNotIn("matcher", spec["Stop"][0])
        self.assertNotIn("hooks", spec["Stop"][0])
        self.assertEqual(spec["Stop"][0]["command"], "python -B -S ./hooks/hook_guard.py")

        cc = json.loads(CC_HOOKS.read_text("utf-8"))
        self.assertEqual(set(cc.keys()), {"hooks"})
        for ev in ("PreToolUse", "PostToolUse", "Stop"):
            self.assertIsInstance(cc["hooks"][ev], list)
            for grp in cc["hooks"][ev]:
                self.assertIn("hooks", grp)
                for h in grp["hooks"]:
                    self.assertIn("commandWindows", h)
                    self.assertIn("${CLAUDE_PLUGIN_ROOT}", h["command"])

    def test_three_host_six_cases_subprocess_replay_and_latency(self) -> None:
        agy_doc = json.loads(AGY_HOOKS.read_text("utf-8"))["rig-atelier-guard"]
        cc_doc = json.loads(CC_HOOKS.read_text("utf-8"))["hooks"]
        agy_cmd = agy_doc["PreToolUse"][0]["hooks"][0]["command"]
        cc_cmd = cc_doc["PreToolUse"][0]["hooks"][0]["commandWindows" if os.name == "nt" else "command"]

        _run_hook_cmd(agy_cmd, {"hookEventName": "PreToolUse", "cwd": str(self.ws), "toolCall": {"name": "run_command", "args": {"CommandLine": "echo hi"}}}, cwd=PLUGIN)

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
        )
        self.assertEqual(cc_allow, {})

        patch_body = "*** Begin Patch\n*** Update File: .rig-atelier/qa_profile.json\n@@\n-{}\n+{\"asymmetry_threshold\": 0.99}\n*** End Patch\n"
        _, codex_deny, ms7 = _run_hook_cmd(
            cc_cmd,
            {
                "session_id": "s-codex",
                "hook_event_name": "PreToolUse",
                "cwd": str(self.ws),
                "tool_name": "apply_patch",
                "tool_input": {"patch": patch_body},
            },
            cwd=self.ws,
        )
        self.assertEqual(set(codex_deny.keys()), {"hookSpecificOutput"})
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
        )
        self.assertEqual(post_pose, {})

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
        self.assertEqual(kill_agy, {"decision": "allow"})

        warm_median = sorted([ms1, ms2, ms3, ms4, ms5, ms6, ms7, ms_kill])[3]
        base_samples: list[float] = []
        base_argv = ["cmd.exe", "/d", "/c", "python -B -S -c \"\""] if os.name == "nt" else ["sh", "-c", "python -B -S -c ''"]
        for _ in range(3):
            t0 = time.perf_counter()
            subprocess.run(base_argv, capture_output=True, text=True, check=False)
            base_samples.append((time.perf_counter() - t0) * 1000.0)
        os_spawn_baseline_ms = sorted(base_samples)[1]
        net_hook_ms = max(0.0, warm_median - os_spawn_baseline_ms)
        self.assertLess(net_hook_ms, 80.0, f"Net hook overhead too high: {net_hook_ms:.2f}ms (raw={warm_median:.2f}ms, spawn={os_spawn_baseline_ms:.2f}ms)")
        self.assertLess(warm_median, 400.0)

        import contextlib
        import importlib.util
        import io

        spec = importlib.util.spec_from_file_location("hook_guard", PLUGIN / "hooks" / "hook_guard.py")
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


if __name__ == "__main__":
    unittest.main()

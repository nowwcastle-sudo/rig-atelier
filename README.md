[English](README.md) · [한국어](README.ko.md) · [Skill Guide](plugin/skills/live2d-pro-rig/SKILL.md) · [License](LICENSE)

# Rig Atelier

**Audit Live2D PSDs and `.moc3` binaries, probe Cubism & VTube Studio live over WebSockets, and catch pixel tears before export.**

Rig Atelier is an AI-native Live2D rigging craft and binary QA plugin for Claude Code, Codex, and Antigravity (`v1.0.0`). Every automated preflight, binary `.moc3` inspector, pose planner, live WebSocket rig probe, and RGBA pixel-diff verifier runs offline on the **Python 3.11+ standard library alone** (`struct`, `zlib`, `socket`, `json`, `hashlib`) — zero third-party packages required, with optional NumPy acceleration and optional `live2d-py` / `p2l-player` headless render bridges when installed.

Current version `v1.0.0` · MIT-NC license · Python 3.11+ · Windows, macOS, and Linux

## Why Rig Atelier

- **Zero-dependency binary inspection before opening Cubism.** Catch RGB/8-bit mode mismatches, clipped orphan fringes, broken L/R symmetry pairs, oversized `>4096` or non-POT atlases, and missing VBridger ARKit axes directly from `.psd`, `.moc3`, and `.model3.json` bytes.
- **Live editor & runtime rehearsal over pure-stdlib WebSockets.** Generate 24–32 diagnostic poses tailored to a model's actual parameter bounds and drive Cubism Editor (`ws://127.0.0.1:22033`) or VTube Studio (`ws://127.0.0.1:8001`) over RFC 6455 WebSockets without external SDKs.
- **Deterministic pixel QA for tears, freezes, and silhouette pops.** Decode RGBA PNG pairs and frame sequences to pinpoint interior alpha cracks, frozen motion segments, L/R asymmetry drift, and sudden bounding-box jumps.
- **12 high-density rigging craft & engineering guides.** Structured decision tables cover head/hair 3D volume continuity, lip-seal & VBridger mouth shapes, pendulum physics chains, acting recovery beats, and runtime parameter ownership.
- **3-host lifecycle hooks & closed-loop lessons.** Built-in `PreToolUse` / `PostToolUse` / `Stop` hooks across Claude Code, Codex (including Windows PowerShell), and Antigravity block accidental corruption of binary `.moc3` / `.psd` / `.cmo3` files, remind agents to re-run `audit_model.py` after JSON edits, and record recurring model findings in a corrupt-resilient `.rig-atelier/rig-lessons.jsonl` ledger.

## Five core CLI tools

All scripts live in [`plugin/skills/live2d-pro-rig/scripts/`](plugin/skills/live2d-pro-rig/scripts) and emit structured JSON reports (`exit 0` pass, `exit 1` audit failure, `exit 2` invalid/unsafe path).

| Script | Role | What it verifies |
| --- | --- | --- |
| `psd_preflight.py` | PSD binary preflight | 8-bit RGB header, `luni` Unicode layer names, `lsct`/`lsdk` folder hierarchy, PackBits/ZIP channels, clipping bases, L/R symmetry pairs, out-of-canvas bounds, orphan pixels, and detached alpha fringes |
| `audit_model.py` | `.model3.json` & `.moc3` audit | `.moc3` binary header & section offsets, `.model3.json`, `.vtube.json`, `.cdi3.json`, `.physics3.json`, `.exp3.json`, `.motion3.json`, PNG atlas dimensions (`<=4096`, POT), VBridger ARKit coverage, baseline diffs, and `.rig-atelier/rig-lessons.jsonl` closed-loop lesson capture |
| `plan_poses.py` | Diagnostic pose generator | Derives 24–32 high-signal extreme, diagonal, blink-mouth, and VBridger speech poses from parameter bounds or `.cdi3.json` / `.model3.json` (`--force` atomic overwrite supported) |
| `cubism_pose.py` | Live WebSocket rig probe | Drives and reads back live parameter states in Cubism Editor (`ws://127.0.0.1:22033`) or VTube Studio (`ws://127.0.0.1:8001`) with loopback-only host enforcement and local token persistence |
| `visual_diff.py` | RGBA pixel & sequence QA | Detects interior alpha tears/cracks, frozen frames, silhouette jump anomalies, and L/R asymmetry across PNG pairs or rendered rehearsal sequences |

## Install

Requires **Python 3.11 or newer** on `PATH`. Pick one installation path:

### 1. GitHub marketplace (Claude Code & Codex)

In Claude Code:

```text
/plugin marketplace add nowwcastle-sudo/rig-atelier#v1.0.0
/plugin install rig-atelier@rig-atelier-market
```

In Codex:

```text
codex plugin marketplace add nowwcastle-sudo/rig-atelier --ref v1.0.0
codex plugin add rig-atelier@rig-atelier-market
```

### 2. Local clone (Claude Code, Codex, Antigravity)

```sh
git clone --branch v1.0.0 https://github.com/nowwcastle-sudo/rig-atelier.git
cd rig-atelier
```

- **Claude Code (one session or local marketplace):** `claude --plugin-dir ./plugin` or `claude plugin marketplace add ./ && claude plugin install rig-atelier@rig-atelier-market`
- **Codex (local marketplace):** `codex plugin marketplace add . && codex plugin add rig-atelier@rig-atelier-market`

### 3. Standalone skill folder (any agent host)

Copy [`plugin/skills/live2d-pro-rig/`](plugin/skills/live2d-pro-rig) directly into any host's `skills/` directory. The skill folder is 100% self-contained with zero parent-directory links and zero external Python dependencies.

## Quick start

Run any tool directly from a checkout or installed skill folder:

```sh
python plugin/skills/live2d-pro-rig/scripts/psd_preflight.py character.psd
python plugin/skills/live2d-pro-rig/scripts/audit_model.py Export/character.model3.json --record-lessons
python plugin/skills/live2d-pro-rig/scripts/plan_poses.py Export/character.model3.json --out poses.json --force
python plugin/skills/live2d-pro-rig/scripts/cubism_pose.py --target vts --poses poses.json
python plugin/skills/live2d-pro-rig/scripts/visual_diff.py --frames renders/pose_00.png renders/pose_01.png
```

## Pro rigging & engineering reference library

Start with [`SKILL.md`](plugin/skills/live2d-pro-rig/SKILL.md), or open any domain reference directly:

| Rigging craft guides | Engineering & QA specifications |
| --- | --- |
| [Direction & evidence boundary](plugin/skills/live2d-pro-rig/references/direction.md) | [PSD & `.moc3` model audit rules](plugin/skills/live2d-pro-rig/references/model-psd-audit.md) |
| [Art direction & layer separation](plugin/skills/live2d-pro-rig/references/artwork.md) | [Parameters, VBridger & WebSocket probing](plugin/skills/live2d-pro-rig/references/parameters-vbridger.md) |
| [Continuous head & hair 3D volume](plugin/skills/live2d-pro-rig/references/volume.md) | [Rehearsal capture & pixel visual QA](plugin/skills/live2d-pro-rig/references/rehearsal-visual-qa.md) |
| [Acting face, lip seal & VBridger](plugin/skills/live2d-pro-rig/references/face.md) | [Paired measurements & editor probe](plugin/skills/live2d-pro-rig/references/paired-tests.md) |
| [Contact, weight & pendulum dynamics](plugin/skills/live2d-pro-rig/references/dynamics.md) | [Editor rehearsal discipline](plugin/skills/live2d-pro-rig/references/rehearsal.md) |
| [Acting beats & motion recovery](plugin/skills/live2d-pro-rig/references/acting.md) | [Runtime ownership & export audit](plugin/skills/live2d-pro-rig/references/runtime.md) |

## Verify

Run the full offline test suite (manifest parity, 3-host hooks & Windows PowerShell replay, binary PSD/`.moc3`/PNG fuzzing, WebSocket framing, and clean-room standalone smoke test) from the repository root:

```sh
python -B -m unittest discover -s tests -v
```

## Not affiliated

Rig Atelier is an independent toolset and has no affiliation with Live2D Inc. or DenchiSoft (VTube Studio).

## License

MIT Non-Commercial License (`MIT-NC`). Free for personal, educational, research, and non-commercial use; commercial use, paid hosting, or commercial redistribution requires prior written permission. See [LICENSE](LICENSE).

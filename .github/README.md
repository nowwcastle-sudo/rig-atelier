# Rig Atelier

Zero-dependency Live2D Pro Rigging & Engineering Automation (`v1.0.0`) for Python 3.11+ standard library only.

Start with the [live2d-pro-rig skill](../plugin/skills/live2d-pro-rig/SKILL.md), or read the guides directly:

## Pro Rigging Domain Guides
- [Direction & evidence boundary](../plugin/skills/live2d-pro-rig/references/direction.md)
- [Art direction & separation](../plugin/skills/live2d-pro-rig/references/artwork.md)
- [Continuous head & hair volume](../plugin/skills/live2d-pro-rig/references/volume.md)
- [Acting face, lip seal & VBridger](../plugin/skills/live2d-pro-rig/references/face.md)
- [Contact, weight & dynamics](../plugin/skills/live2d-pro-rig/references/dynamics.md)
- [Acting beats & recovery](../plugin/skills/live2d-pro-rig/references/acting.md)
- [Runtime ownership & export audit](../plugin/skills/live2d-pro-rig/references/runtime.md)
- [Paired measurements & editor probe](../plugin/skills/live2d-pro-rig/references/paired-tests.md)
- [Editor rehearsal discipline](../plugin/skills/live2d-pro-rig/references/rehearsal.md)

## Automated Engineering & CLI References
- [PSD & model audit rules](../plugin/skills/live2d-pro-rig/references/model-psd-audit.md)
- [Parameters, VBridger & WebSocket probing](../plugin/skills/live2d-pro-rig/references/parameters-vbridger.md)
- [Rehearsal capture & pixel visual QA](../plugin/skills/live2d-pro-rig/references/rehearsal-visual-qa.md)

## Four Core Tools

All scripts live in [`plugin/skills/live2d-pro-rig/scripts/`](../plugin/skills/live2d-pro-rig/scripts) (`_common.py`, `psd_preflight.py`, `audit_model.py`, `plan_poses.py`, `cubism_pose.py`, `visual_diff.py`) and run offline on pure Python 3.11+ stdlib (`struct`, `zlib`, `socket`, `json`, `hashlib`), with optional NumPy pixel acceleration and optional `live2d-py`/`p2l-player` headless render bridges. Workspace ancestor directories and valid read-only leaf input symlinks are supported, while broken/directory symlinks, linked write targets, and package-internal links remain strictly rejected (`exit 2`).

1. **PSD Binary Preflight (`psd_preflight.py`)**: Parses 8-bit RGB Adobe `.psd` headers, `luni` Unicode layer names, `lsct`/`lsdk` folders, PackBits/ZIP channels, clipping bases, L/R symmetry pairs, out-of-canvas bounds, orphan pixels, and detached alpha fringes.
2. **Model & `.moc3` Audit (`audit_model.py`)**: Validates `.model3.json`, `.moc3` binary header/sections, `.vtube.json`, `.cdi3.json`, `.physics3.json`, `.exp3.json`, `.motion3.json`, PNG atlas sizes (`4096` / POT checks), VBridger ARKit axis coverage, and baseline diffs with strict package confinement.
3. **Dynamic Pose Planner & Live WebSocket Probe (`plan_poses.py` + `cubism_pose.py`)**: Generates 24–32 high-signal Live2D + VBridger diagnostic poses from model bounds or `.cdi3.json`/`.model3.json` (with `--force` / `-f` atomic overwrite support), then drives and verifies live models over pure-stdlib RFC 6455 WebSockets in Cubism Editor (`ws://127.0.0.1:22033`) or VTube Studio (`ws://127.0.0.1:8001`).
4. **Pixel Visual QA (`visual_diff.py`)**: Decodes RGBA PNG pairs and frame sequences to detect frozen frames, silhouette jump anomalies, L/R asymmetry deviations, and interior alpha tears/cracks automatically.

## Install

### Option A: Plugin install (v1.0.0)

Clone this repository and install from the repository root.

For Codex:

~~~sh
codex plugin marketplace add .
codex plugin add rig-atelier@rig-atelier-market
~~~

For Claude Code (`claude --plugin-dir ./plugin` for one session, or marketplace install):

~~~sh
claude plugin marketplace add ./
claude plugin install rig-atelier@rig-atelier-market
~~~

### Option B: Standalone skill copy

Copy `plugin/skills/live2d-pro-rig/` alone to any host skill directory. The skill is completely self-contained with zero parent links and zero third-party Python dependencies.

## Verify

Run the full test suite from the repository root on Python 3.11+:

~~~sh
python -B -m unittest discover -s tests -v
~~~

## License

MIT covers original code and documentation in this repository. See [LICENSE](../LICENSE). Rig Atelier is independent of Live2D Inc. and DenchiSoft.

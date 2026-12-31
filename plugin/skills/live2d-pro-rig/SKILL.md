---
name: live2d-pro-rig
description: "Automated Live2D Cubism engineering workflow: 8-bit RGB PSD preflight, .moc3 and model3.json package audit, dynamic VBridger/Live2D pose planning, Cubism/VTube Studio WebSocket probing, and pixel visual QA."
---

# Live2D Pro Rig

Self-contained Python 3.11+ standard-library toolkit for Live2D Cubism and VTube Studio rigs. Every script runs standalone from this skill directory without third-party packages.

## Core Workflow

1. **PSD Preflight (`scripts/psd_preflight.py`)** — Validate an 8-bit RGB `.psd` before importing into Cubism: layer names, duplicates, empty/zero-alpha layers, out-of-canvas bounds, orphan clipping bases, `L`/`R` symmetry pairs, orphan pixels, and detached alpha fringes.
2. **Model & `.moc3` Audit (`scripts/audit_model.py`)** — Verify `.model3.json`, `.moc3` binary header/sections, `.vtube.json`, `.cdi3.json`, `.physics3.json`, `.exp3.json`, `.motion3.json`, PNG texture sizes, VBridger ARKit coverage, and baseline regressions.
3. **Dynamic Pose Plan & Live Probe (`scripts/plan_poses.py`, `scripts/cubism_pose.py`)** — Generate 24–32 diagnostic poses from model bounds or `.cdi3.json`/`.model3.json`, then drive and read back live parameters via WebSocket in Cubism Editor (`ws://127.0.0.1:22033`) or VTube Studio (`ws://127.0.0.1:8001`).
4. **Pixel Visual QA (`scripts/visual_diff.py`)** — Analyze exported PNG frames for frozen frames, silhouette jump anomalies, left/right asymmetry deviation, and interior alpha tears.

## CLI Reference

### 1. PSD Preflight

```sh
python -B scripts/psd_preflight.py model.psd [--strict] [--fringe-alpha-max 16] [--min-orphan-pixels 4] [--min-fringe-pixels 16]
```

- Exits `0` when clean (or warnings only without `--strict`), `1` on warnings with `--strict`, `2` on binary/header/symlink errors.
- See [PSD & model audit rules](references/model-psd-audit.md) for layer rules and JSON schema details.

### 2. Model & `.moc3` Audit

```sh
python -B scripts/audit_model.py path/to/model.model3.json [--before prev.model3.json] [--no-vts]
```

- Enforces strict case-exact package confinement (no `..`, drive anchors, symlinks, or NTFS junctions).
- Emits structured JSON on `stdout` even when exiting `2` on invalid schemas or corrupt `.moc3` binaries.
- See [PSD & model audit rules](references/model-psd-audit.md#model-and-moc3-audit-rules).

### 3. Dynamic Pose Planner & Live WebSocket Probe

```sh
python -B scripts/plan_poses.py inventory_or_model.json [--map roles.json] --out poses.json
python -B scripts/cubism_pose.py target.cmo3 [--runtime cubism|vts] [--standard | --poses poses.json] [--port PORT] [--wait 90] [--hold-ms 90] [--tolerance 1e-3] [--timeout 120] [--token-file path] [--allow-idle-drift]
```

- `plan_poses.py` accepts a `cubism_pose.py` parameter dump, `.cdi3.json`, or `.model3.json`, and refuses to overwrite an existing `--out` file.
- `cubism_pose.py` uses `--port 22033` by default for `cubism` (`.cmo3`) and `--port 8001` for `vts` (`.vtube.json` / `.model3.json`), caches `target()` once per session, stores opt-in runtime-keyed tokens in `--token-file` with `0o600` permissions, and restores baseline parameters in `finally`.
- See [Parameters, VBridger & WebSocket probing](references/parameters-vbridger.md) for ARKit axis IDs and runtime setup.

### 4. Pixel Visual QA

```sh
python -B scripts/visual_diff.py [--neutral neutral.png] [--left left.png --right right.png] [--frames f0.png f1.png ...] [--alpha-threshold 16] [--freeze-threshold 0.001] [--jump-factor 3.0] [--asymmetry-threshold 0.15] [--tear-min-pixels 4] [--strict]
```

- Requires at least 2 PNG images with identical dimensions (`--left` and `--right` must be paired and evaluated against `--neutral` or `frames[0]`).
- Exits `0` when clean (`1` with `--strict` if any warning/anomaly is detected, `2` on invalid args, mismatched sizes, or corrupt PNGs).
- See [Rehearsal capture & pixel visual QA](references/rehearsal-visual-qa.md) for capture setup and metric thresholds.

## Local References

- [PSD & model audit rules](references/model-psd-audit.md)
- [Parameters, VBridger & WebSocket probing](references/parameters-vbridger.md)
- [Rehearsal capture & pixel visual QA](references/rehearsal-visual-qa.md)

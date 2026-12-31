---
name: live2d-pro-rig
description: "Direct Live2D Cubism production, separate artwork, rig volume/expressions/physics, and diagnose export or player defects. Includes pure Python 3.11+ stdlib automation for 8-bit RGB PSD preflight, .moc3/.model3.json audit, dynamic VBridger/Live2D pose planning, Cubism/VTube Studio WebSocket probing, and pixel visual QA. Use for Live2D 원화·파츠 분리·얼굴 회전·머리카락·표정·물리·리깅·시연 검수."
---

# Live2D Pro Rig

Decide what the viewer should feel in one unlabelled shot. Inspect at audience display size before reading maker notes. A new build starts from **one selected master illustration**: retain its visible paint, draw what motion reveals, and prove each contact in the editor before expanding. Diagnosis starts from a reproducible failure and leaves work unchanged unless revision was requested.

All `scripts/*.py` tools run offline on pure Python 3.11+ stdlib with zero third-party packages.

## Entrypoints

- **New commission** — Set the [brief and input boundary](references/direction.md). For a clean reset, open a fresh root, identify qualities that must survive, establish a new master, and keep retired pixels and fitted data out.
- **Focused repair** — Reproduce the complaint, preserve working behavior, and enter the failing stage below. Use [paired measurements](references/paired-tests.md) and [`visual_diff.py`](references/rehearsal-visual-qa.md) to separate input, rig, and display; recheck the whole shot before reporting a fix.
- **Standalone verification** — Run `psd_preflight.py`, `audit_model.py`, `plan_poses.py` + `cubism_pose.py`, and `visual_diff.py` directly from this skill directory against external workspaces.

## Integrated Production & Engineering Sequence

Each stage ends in concrete evidence before widening the rig. Never increase output volume to compensate for weak source paint or an unproved contact.

| Stage | Domain Guide | Automated Check & Evidence |
|---|---|---|
| 1. Direction | [Brief & evidence hierarchy](references/direction.md) | Origin, crop, display size, visible turn endpoint, quality floor, handoff record |
| 2. Art & PSD Prep | [Art direction & separation](references/artwork.md) | Single master, characteristic asymmetry, cut plan; run `psd_preflight.py --strict` before import |
| 3. Import Proof | [Prove the import](references/artwork.md#prove-the-import) | Staged reassembly on contrasting backgrounds; verify hardest moving-edge contact and return |
| 4. Head & Body Volume | [Continuous volume & turn](references/volume.md) | Head/neck turn, far-eye/nose parallax, hair outer mass; sweep via `plan_poses.py` + `cubism_pose.py` |
| 5. Acting Face & VBridger | [Features, gaze & lip seal](references/face.md) | Lid/brow rhythm, `form x open` seal, VBridger ARKit without double jaw drive, collision recovery |
| 6. Secondary Motion | [Contact & dynamics](references/dynamics.md) | Dynamics-off attachment, root-mid-tip damping lag, producer order (`audit_model.py`: `later_physics_input`) |
| 7. Character Acting | [Acting & recovery](references/acting.md) | Quiet attention, opposite intentions, silent substitution, unscripted interruption without neutral snap |
| 8. Rehearsal & Pixel QA | [Editor rehearsal](references/rehearsal.md) | Isolated contact holds, symmetric pairs, sweep frames checked with `visual_diff.py --strict` |
| 9. Runtime & Delivery | [Player ownership & export](references/runtime.md) | Clean staging export audited with `audit_model.py --before`, writer ownership, fade parity, host replay |

## Return to the First Visible Failure

- **Broad face, flat mask, pointed cheek, or split head** -> [Continuous volume & boundaries](references/volume.md#check-the-first-few-degrees). Check early yaw changes against held neutral even when endpoints look good.
- **Ghost, flash, or double edge** -> [Isolate the visible edge](references/paired-tests.md#isolate-a-visible-edge) and [`visual_diff.py`](references/rehearsal-visual-qa.md). Compare decoded playback against a fresh single draw; inspect incoming/outgoing ink and alpha tears.
- **Eye pops, mouth glides, or jaw pumps every syllable** -> [Features & lip seal](references/face.md#keep-the-lip-seal-independent). Separate lip-gap ownership (`ParamMouthOpenY`) from chin lowering (`ParamJawOpen`).
- **Smooth control with a stiff result** -> [Trace motion to its driver](references/dynamics.md#trace-visible-motion-to-its-driver), then [assign host control ownership](references/runtime.md#assign-control-ownership).
- **Reported improvement** — Show the same full shot first, failing detail second, and unresolved trade-off. Unchanged pixels cannot prove a repair.

## CLI Quickstart (Python 3.11+ Stdlib)

Security boundary: ancestor workspace directories above your project root or input files may be NTFS junctions or symlinks, while leaf target files, `--out`/`--token-file` targets, non-regular files, and package-internal paths (`..`, anchors, case mismatches, symlinks, NTFS junctions) are strictly rejected (`exit 2`).

1. **PSD Preflight (`scripts/psd_preflight.py`)** — Validate 8-bit RGB `.psd` layers, bounds, clipping bases, symmetry pairs, orphan pixels, and detached alpha fringes:
   ```sh
   python -B scripts/psd_preflight.py character.psd [--strict] [--fringe-alpha-max 16] [--min-orphan-pixels 4] [--min-fringe-pixels 16]
   ```
2. **Model & `.moc3` Audit (`scripts/audit_model.py`)** — Validate `.model3.json`, `.moc3` binary header/sections, `.vtube.json`, `.physics3.json` (`later_physics_input`, `multiple_writers`), PNG atlas sizes, VBridger coverage, and baseline diffs:
   ```sh
   python -B scripts/audit_model.py staged/model.model3.json [--before prev/model.model3.json] [--no-vts]
   ```
3. **Dynamic Pose Plan & Live Probe (`scripts/plan_poses.py`, `scripts/cubism_pose.py`)** — Generate 24–32 poses from inventory, `.cdi3.json`, or `.model3.json` (`--force`/`-f` atomically overwrites an existing regular `--out` file) and probe Cubism (`22033`) or VTS (`8001`):
   ```sh
   python -B scripts/plan_poses.py model.cdi3.json [--map roles.json] --out poses.json [--force|-f]
   python -B scripts/cubism_pose.py target.cmo3 [--runtime cubism|vts] [--standard | --poses poses.json] [--port PORT] [--hold-ms 90] [--tolerance 1e-3] [--token-file .rig_tokens.json] [--allow-idle-drift]
   ```
4. **Pixel Visual QA (`scripts/visual_diff.py`)** — Detect frozen frames, silhouette jumps, L/R asymmetry deviations, and interior alpha tears across PNG frames:
   ```sh
   python -B scripts/visual_diff.py [--neutral neutral.png] [--left left.png --right right.png] [--frames f0.png f1.png ...] [--strict]
   ```

## Local Reference Index

### Pro Rigging Domain Guides
- [Direction & evidence boundary](references/direction.md) — Observable shot goals, evidence hierarchy, clean-restart ledger, handoff record.
- [Art direction & separation](references/artwork.md) — Single master, display-size read, moving-edge witness table, stroke ownership, `#prove-the-import`.
- [Continuous head & hair volume](references/volume.md) — Camera match, parallax, first-few-degrees skin checks, nose silhouette, hair outer mass.
- [Acting face, lip seal & VBridger](references/face.md) — Hierarchy, Cubism keyform failures, lid/brow rhythm, `form x open`, VBridger double-jaw prevention, collisions.
- [Contact, weight & dynamics](references/dynamics.md) — Dynamics-off attachment table, root-mid-tip damping separation, multi-pendulum lag, producer order.
- [Acting beats & recovery](references/acting.md) — Silent substitution, beat contrast, intent vs ornament, unscripted interruption recovery.
- [Runtime ownership & export audit](references/runtime.md) — Control ownership, 5-symptom repair table, clean export, settled vs moving arrival, host parity.
- [Paired measurements & editor probe](references/paired-tests.md) — Measurement rules, `#isolate-a-visible-edge`, sweeps, timestamps, live API probe workflow.
- [Editor rehearsal discipline](references/rehearsal.md) — Copy verification, isolated contact holds, persistence, sampled vs real-time disclosure, limit report.

### Automated Engineering & CLI References
- [PSD & model audit rules](references/model-psd-audit.md) — `psd_preflight.py` and `audit_model.py` flags, `.moc3` checks, JSON schemas, security invariants.
- [Parameters, VBridger & WebSocket probing](references/parameters-vbridger.md) — 18 canonical + VBridger roles, `plan_poses.py --force|-f`, Cubism/VTS setup.
- [Rehearsal capture & pixel visual QA](references/rehearsal-visual-qa.md) — Capture setup, `visual_diff.py` thresholds, PNG limits, leaf-only validation.

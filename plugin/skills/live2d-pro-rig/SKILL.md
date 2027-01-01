---
name: live2d-pro-rig
description: "Use when directing, separating, rigging, auditing, or visually verifying Live2D Cubism, VTube Studio, or VBridger models, 8-bit RGB PSD layers, .moc3/.model3.json exports, parameter sweeps, deformer volume, facial acting, physics chains, or Live2D 원화·파츠 분리·얼굴 회전·표정·물리·리깅 검수."
---

# Live2D Pro Rig

- Judge every rig at audience display size from one selected master illustration; retain visible paint, reconstruct hidden overlap margins, and prove each contact before expanding.
- Diagnosis starts from a reproducible visual or JSON failure and leaves working bindings untouched unless revision was requested.
- All `scripts/*.py` run offline on Python 3.11+ stdlib (with optional NumPy pixel acceleration and optional headless render bridges).

## Entrypoint Routing

| Mode | Entry Contract | Mandatory Gate |
|---|---|---|
| New commission / reset | [Direction & evidence boundary](references/direction.md) | Fresh root, single master, observable shot brief, visible turn endpoint |
| Artwork cut & import | [Art direction & separation](references/artwork.md) | `psd_preflight.py --strict` (`0` orphan/fringe/matte-halo errors) + [import proof](references/artwork.md#prove-the-import) |
| Focused defect repair | [Paired measurements](references/paired-tests.md) | Isolate input vs deformer vs host via [`visual_diff.py`](references/rehearsal-visual-qa.md) |
| Export & host delivery | [Runtime ownership & export](references/runtime.md) | `audit_model.py --before` + `visual_diff.py --strict` clean receipt |

## Production & Diagnostic Stage Matrix

| Stage | Reference | Automated Check / Perceptual Proof |
|---|---|---|
| 1. Direction | [Brief & evidence](references/direction.md) | Crop, display scale, visible endpoint, 2-attempt stop rule, handoff ledger |
| 2. PSD Prep | [Artwork & cuts](references/artwork.md) | Characteristic asymmetry preserved; `psd_preflight.py --strict` |
| 3. Import Proof | [Prove the import](references/artwork.md#prove-the-import) | Contrast-background reassembly; hardest moving-edge reveal and return |
| 4. Volume & Turn | [Head & hair volume](references/volume.md) | [First-few-degrees](references/volume.md#check-the-first-few-degrees) width, far-eye/nose parallax, single outer hair mass |
| 5. Face & VBridger | [Acting face & seal](references/face.md) | 5-hold lid curve, [independent `form x open` seal](references/face.md#keep-the-lip-seal-independent), zero double-jaw drive |
| 6. Dynamics | [Contact & physics](references/dynamics.md) | Dynamics-off attachment, root-mid-tip lag, `later_physics_input` = `0` |
| 7. Acting | [Acting & recovery](references/acting.md) | Silent substitution, opposite readings, mid-beat interruption without neutral snap |
| 8. Rehearsal QA | [Editor rehearsal](references/rehearsal.md) | Save/reopen persistence, isolated holds, `visual_diff.py --strict` |
| 9. Runtime | [Player ownership](references/runtime.md) | [Control ownership](references/runtime.md#assign-control-ownership), fade/mask/5.3 parity, `audit_model.py` |

## Failure Triage Jump Table

| Visible Symptom | Primary Reference | First Discriminating Probe |
|---|---|---|
| Broad face, flat mask, pointed cheek, split skull | [volume.md](references/volume.md#check-the-first-few-degrees) | Sweep `0..5 deg` yaw against held neutral with hair hidden |
| Ghost, flash, colored rim, double contour | [paired-tests.md](references/paired-tests.md#isolate-a-visible-edge) | Toggle incoming/outgoing ink + run `psd_preflight.py` & `visual_diff.py` |
| Eye pop, mouth glide, jaw pumps every syllable | [face.md](references/face.md#keep-the-lip-seal-independent) | Split `ParamMouthOpenY` lip gap from `ParamJawOpen` chin drop |
| Smooth input trace but stiff or lagging hair | [dynamics.md](references/dynamics.md#trace-visible-motion-to-its-driver) | Sweep deformers with physics off, then check `audit_model.py` producer order |
| Works in Cubism editor, breaks in VTS/SDK player | [runtime.md](references/runtime.md#inspect-a-clean-export) | Audit `>36` clipping masks, Cubism 5.3 blends/offscreens, `.cdi3.json` parity |

## CLI Reference (Python 3.11+ Stdlib)

Canonical path security rules live in [PSD & model audit rules](references/model-psd-audit.md#package-and-security-invariants).

```sh
python -B scripts/psd_preflight.py character.psd [--strict] [--fringe-alpha-max 16] [--min-orphan-pixels 4] [--min-fringe-pixels 16] [--min-matte-pixels 16]
python -B scripts/audit_model.py staged/model.model3.json [--before prev/model.model3.json] [--no-vts]
python -B scripts/plan_poses.py model.cdi3.json [--map roles.json] [--profile .rig-atelier/qa_profile.json] --out poses.json [--force|-f]
python -B scripts/cubism_pose.py target.cmo3 [--runtime cubism|vts] [--standard | --poses poses.json | --restore-from-backup] [--backup-file PATH] [--structure] [--renderer live2d-py|p2l-player --render-dir DIR --canvas-size W H] [--allow-live-drive] [--port PORT] [--wait 90] [--hold-ms 90] [--tolerance 1e-3] [--timeout 120] [--token-file .rig_tokens.json] [--allow-idle-drift]
python -B scripts/visual_diff.py [--neutral neutral.png] [--left left.png --right right.png] [--frames f0.png f1.png ...] [--psd character.psd] [--profile .rig-atelier/qa_profile.json | --no-profile] [--record-feedback true_defect|false_positive|false_pass --pose-id ID --pose-json JSON --asymmetric-box x0,y0,x1,y1] [--alpha-threshold 16] [--freeze-threshold 0.001] [--jump-factor 3.0] [--asymmetry-threshold 0.15] [--tear-min-pixels 4] [--strict]
```

## Reference Index

- [Direction & evidence boundary](references/direction.md) — Shot brief, evidence hierarchy, reset isolation, handoff ledger.
- [Art direction & separation](references/artwork.md) — Master selection, cut extension table, straight-alpha edge ownership, import proof.
- [Continuous head & hair volume](references/volume.md) — Camera registration, parallax, early-yaw width, nose crossover, outer hair mass.
- [Acting face, lip seal & VBridger](references/face.md) — Deformer hierarchy, 5-hold lid curve, `form x open` seal, VBridger jaw split.
- [Contact, weight & dynamics](references/dynamics.md) — Dynamics-off attachment, multi-pendulum lag, triangle sign, producer order.
- [Acting beats & recovery](references/acting.md) — Silent substitution, 6-beat opposite readings, mid-beat interruption recovery.
- [Runtime ownership & export audit](references/runtime.md) — Control ownership, 5-symptom player table, clean staging export, host parity.
- [Paired measurements & editor probe](references/paired-tests.md) — Controlled pairs, edge isolation, directional sweeps, live API probe.
- [Editor rehearsal discipline](references/rehearsal.md) — Disposable copy checks, contact holds, reopen persistence, limit disclosure.
- [PSD & model audit rules](references/model-psd-audit.md) — `psd_preflight.py` / `audit_model.py` flags, `.moc3`/5.3/mask rules, path security.
- [Parameters, VBridger & WebSocket probing](references/parameters-vbridger.md) — 18 canonical roles, `plan_poses.py`, `cubism_pose.py` recovery & renderers.
- [Rehearsal capture & pixel visual QA](references/rehearsal-visual-qa.md) — Capture triplets, `visual_diff.py` ROI/IOD ceilings, `3/3` self-test calibration.

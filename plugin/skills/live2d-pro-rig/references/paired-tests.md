# Paired Measurements and Editor Probe

## Anti-Attractor Bounds

- NEVER filter input traces before ruling out competing writers, draw order, and masks -> compare smooth input against rendered edge first.
- NEVER crossfade two aligned `0.5`-alpha strokes (`0.75` coverage leak) -> occlude behind solid backing or weld geometry.
- NEVER record `0` for an unmeasured gap -> recapture at constant frame rate in uniform screen pixels.

## Contrastive Micro-Pairs

- ❌ Inner-canthus delta alone used to clear cheek slide -> ✅ Measure inner corner vs skin AND full head width together.
- ❌ Clean upward pitch endpoint used to approve travel -> ✅ Sweep monotonically through intermediates with neck compensation on/off.

## Select a Measurement

| Question | Paired Capture | Invalid Inference |
|---|---|---|
| Eye sliding on cheek? | Fixed camera, locked gaze; measure corner, skin, head width | Local stability cannot rule out whole-head stretch |
| Blink popping from input? | Native-rate timestamped trace + equal-step sweep | Sparse pose grid cannot prove playback timing |
| Pitch tilt inverting eyes? | Monotonic sweep through key with/without neck compensation | Clean endpoint hides dip just before peak |
| Smooth slit closure? | Track slit height, iris fraction, corners across closure + return | Tiny frame deltas sum into half-blink likeness loss |

## Isolate a Visible Edge

1. Capture frame index, timestamp, viewport, backdrop, input, and post-physics values after draw finishes.
2. Compare decoded playback vs fresh single draw at identical final values with physics and idle off.
3. Toggle outgoing layer off, incoming layer off, and cast shadow off separately while keeping shared mask sources.
4. Report decisive ArtMesh ID, frame span, first 1-to-2 edge split, clean return frame, and control neighbor.

## Directional Sweeps and Uneven Timestamps

- Log forward and reverse sweeps as separate monotonic legs in screen pixels (`+` gap, `-` overlap), normalized by face width or `IOD`.
- Split timestamped segments at seeks/resets; inspect max step `|delta|` and max rate `|delta| / dt`.

## Optional Local Cubism Editor and VTube Studio Probe

- Connect [`scripts/cubism_pose.py`](parameters-vbridger.md) to Cubism (`:22033`) or VTS (`:8001`) on a saved disposable copy.
- Run inventory first (`python -B scripts/cubism_pose.py copy.cmo3`) to write `.rig-atelier/cubism_inventory.json`; add `--structure` for opt-in Cubism 5.4 / VTS tree reads.
- Plan poses via `plan_poses.py`, then probe (`--poses` / `--standard`); atomic `.rig-atelier/last_pose_backup.json` + `finally` restore + `--restore-from-backup` protect baseline values.

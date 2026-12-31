# Distinguish the control from the picture

Use these inspection procedures with any editor. The optional automation commands below run on Python 3.11+ standard library only from this skill directory. Keep fixtures and logs outside the plugin. Substitute private project paths for filenames.

## Select a measurement

| Question | Capture | Avoid this inference |
|---|---|---|
| Does the eye slide on the cheek? | Same screen space, fixed camera, locked gaze and expression. Measure inner corner and adjacent skin, then measure whole head width separately. | Small relative displacement cannot rule out the entire head stretching. |
| Does a sudden blink come from the input? | Timestamped control values plus displayed frames at native rate and an equal-step sweep through the same range. | A sampled pose grid cannot establish a frame-accurate playback claim. |
| Does an upward tilt reverse the eyes? | One-direction input up to and through the suspect key. Inspect neck length, eye line and chin clearance. Repeat with neck compensation off. | A clean upward endpoint cannot rule out downward movement just before it. |
| Does the eye shrink smoothly into a slit? | Compare aperture, visible iris fraction and corners over the complete motion. Check the last visible fragment and first return. | Tiny adjacent steps can sum to a large undesirable change. |

Keep a positive control such as a known blink or a deliberate glance. Compare a passing turn and its mirror. If input is smooth but the displayed edge jumps, isolate competing writers, draw order, clipping and interpolation before filtering the input. If the trace itself jumps, inspect timestamps, resets and mapping before changing the artwork.

## Isolate a visible edge

Choose one marked patch at the first break and a nearby clean patch. Save the actual frame number, elapsed time, viewport, background, input and evaluated values including physics. Capture after the draw finishes. A scheduled callback alone cannot identify the image that reached the screen.

1. Compare the decoded clip, the original rendered frame if available and a fresh single draw with those final values. Clear the target and masks first. Disable additional motion and physics on the replay of final values. If the pose cannot be reproduced, record that gap. A clean redraw alone cannot isolate encoding from a different simulation history.
2. On that same pose render the full stack, then hide the suspected outgoing layer alone, restore it and hide the incoming layer alone. Test a cast shadow or old patch separately. Preserve any shared mask source. If a visibility toggle also changes its consumers, isolate draw contribution while retaining the mask pass or report the ambiguity.
3. If one toggle removes the duplicate, trace that layer's visible ink, parent and order. If either layer can produce the same line alone, inspect baked duplicates. If the fault appears only together, inspect relative motion, clipping and compositing. If only the recorded sequence shows it, inspect accumulation, timing and encoding before repainting.
4. Compare both sides of the transition in both directions at the intended display size. Include the first frame where one edge becomes two and the first clean return. Preserve an intentional opening or translucent accent as a control.

For ordinary source-over, two aligned opaque strokes each faded to one half cover only three quarters of a transparent pixel. Offset strokes can leave two contours even when their opacities sum to one. Follow the actual edge through the transfer. Move a solid contour behind a real occluder or join the shapes before fading a coincident interior. Preserve intentional translucency and antialiasing.

Report the mesh ID, affected region, frame interval, decisive toggle, unaffected neighbor and remaining alternative. An alpha curve or a moving vertex alone cannot prove a visible defect.

## Locate a change in a rendered turn

Sample **measured** data from one uninterrupted, constant-rate render per run, preserving the source frames and overlay showing which contours were sampled. Use a common facial band and the enclosing head at the same level, excluding loose strands. Measure lid separation for one named eye per run. Log signed gaps at the chosen root and cast-shadow contact (positive for space, negative for overlap), and length of visible duplicated ink. Keep all units in screen pixels. Unknown measurements require better capture. Never supply a zero to fill a gap in evidence.

Supply every frame from zero, using separate runs for each side. Each leg travels through an intermediate between neutral and endpoint, or back. Holds are allowed, while a change in direction inside a leg requires a separate trace. Inspect the first, most affected and neighboring frames in the original render, reporting the return in neutral-to-end order. If both face and head widths scale together, check the camera. If the ratio also changes, isolate cheek shape, occlusion and silhouette. Check the largest lid step against the intended beat. A smooth drift can still destroy likeness, and a clean numerical report cannot approve a shot.

For automated pixel comparison of exported PNG frames—detecting frozen frames, silhouette jump anomalies, left/right turn asymmetry, and interior alpha tears—run [`scripts/visual_diff.py`](rehearsal-visual-qa.md).

## Sweep one direction

Evaluate directional sweeps with increasing driver progress, tracking feature `(x, y)` alongside skin `(x, y)` using one coordinate convention throughout. For a reverse trip, define increasing progress from the opposite end, reverse the expected forward vector, and treat it as a separate trace. Split curved paths where the expected direction changes.

Inspect opposing steps where the feature reverses against the intended forward direction and measure slip per driver unit. Compare like units or normalize both tracks by the same reference face width; model-space skin samples cannot be mixed with screen pixels. Use [`scripts/plan_poses.py`](parameters-vbridger.md) with [`scripts/cubism_pose.py`](parameters-vbridger.md) to drive repeatable endpoints and intermediates, then feed rendered PNG sequences to [`scripts/visual_diff.py`](rehearsal-visual-qa.md).

## Measure time, including uneven sampling

Log timestamps in seconds alongside parameter values in field order. Start a new unique segment after a seek, cut or reset, with strictly increasing timestamps per segment. Mark partial acquisitions incomplete and exclude them from acceptance.

Compare both the largest step size and the largest absolute rate of change (`|delta| / dt`) across uneven intervals. Inspect both intervals and their neighbors at normal speed, then frame by frame. Reversals in a known one-way movement deserve inspection, though a deliberate rebound or blink can also explain one.

## Optional local Cubism Editor and VTube Studio probe

`scripts/cubism_pose.py` observes a running Cubism Editor (`--runtime cubism`, `ws://127.0.0.1:22033`) or VTube Studio (`--runtime vts`, `ws://127.0.0.1:8001`) over pure-stdlib RFC 6455 WebSockets and can temporarily drive parameters. It cannot author keyforms, judge rendered pixels or replace a host player test. Open a saved disposable copy with no competing live input, and match the active document (`target()` for Cubism, loaded model for VTS). See [Parameters, VBridger & WebSocket probing](parameters-vbridger.md) for setup details.

1. For inventory only, omit both drive flags and run `python -B scripts/cubism_pose.py copy.cmo3` (or `copy.vtube.json --runtime vts`). Save successful stdout as a new UTF-8 `inventory.json`. Both `--poses` and `--standard` change live inputs; `--standard` generates and applies a 24–32 pose plan immediately, so use it only after checking IDs, ranges and defaults.
2. Plan poses offline with `python -B scripts/plan_poses.py inventory.json --out poses.json` (accepts an inventory JSON, `.cdi3.json`, or `.model3.json`; pass `--force` or `-f` to atomically overwrite an existing regular file). Override any of the 18 canonical Live2D + VBridger roles (`yaw`, `pitch`, `roll`, `body_x`, `body_y`, `body_z`, `look_x`, `look_y`, `eye_l`, `eye_r`, `brow_l`, `brow_r`, `open`, `form`, `jaw`, `pucker`, `funnel`, `cheek`, plus legacy aliases `body`, `look`, `left`, `right`) via `--map roles.json`, setting a role to `null` to disable it. Unmapped axes without defaults or travel are skipped. Check skipped roles, verify polarity visually, and use explicit poses for unusual mappings or a narrow issue.
3. Only for an authorized temporary drive, run `python -B scripts/cubism_pose.py copy.cmo3 --poses poses.json --hold-ms 300 [--token-file .rig_tokens.json]` (add `--allow-idle-drift` if idle animation, auto-blink or physics moves undriven axes during readback). Each pose starts from baseline values for affected IDs; collect rendered frames separately for [`visual_diff.py`](rehearsal-visual-qa.md).
4. Require matching readback and confirmed restoration. `cubism_pose.py` verifies target identity and restores baseline parameters in `finally`, stopping writes on a lost reply or document switch. Compare the live document identity, state and pending job against the saved baseline, keep recovery evidence, and report unresolved changes if verification fails. Do not replay an uncertain write or discard unsaved work to clear a warning.

Without the API, record the palette baseline, set each pose manually, observe the same edges, restore every control and compare the starting pose. Missing player access leaves player behavior unverified.

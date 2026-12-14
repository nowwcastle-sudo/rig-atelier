# Distinguish the control from the picture

Use the manual procedures with any editor. The optional commands below assume Python 3.10 or later and a shell in this skill directory. Keep fixtures and logs outside the plugin. Substitute private project paths for filenames. All examples use synthetic data. The two motion analyzers read JSON and have no renderer.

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

Run `python -B scripts/screen_test.py scan.json` on **measured** data from one uninterrupted, constant-rate render per run. This script does not extract measurements. Preserve the source and overlay showing which contours you sampled. Use a common facial band and the enclosing head at the same level, excluding loose strands. Measure lid separation for one named eye per run. Log signed gaps at the chosen root and cast-shadow contact (positive for space, negative for overlap), and length of visible duplicated ink. Keep all units in screen pixels. Unknown measurements require better capture. Never supply a zero to fill a gap in evidence.

~~~json
{"schema":1,"width":960,"height":1280,"fps":60,"runs":[{"id":"left-near-eye","samples":[
  {"frame":0,"turn":0,"face_width":210,"head_width":430,"root_gap":0,"shadow_gap":0,"double_edge":0,"aperture":25},
  {"frame":1,"turn":0.5,"face_width":233,"head_width":430,"root_gap":2,"shadow_gap":0,"double_edge":19,"aperture":34},
  {"frame":2,"turn":1,"face_width":192,"head_width":421,"root_gap":0,"shadow_gap":0,"double_edge":0,"aperture":21}
]}]}
~~~

Supply every frame from zero. Use separate IDs for each side. Each leg travels through an intermediate between 0 (neutral) and 1 (endpoint), or back. Holds are allowed. A change in direction inside a leg requires a separate trace. Inspect the first, most affected and neighboring frames in the original using `source_frame`. The return is reported in neutral-to-end order. The example has an intermediate width excursion, gap and double edge at frame 1. If both widths scale together, check the camera. If the ratio also changes, isolate cheek shape, occlusion and silhouette. Check the largest lid step against the intended beat. A smooth drift can still destroy likeness, and a clean numerical report cannot approve a shot.

## Sweep one direction

Save this as sweep.json. Each sample contains increasing driver progress, feature x and y, skin x and y. For a reverse trip define increasing progress from the opposite end, reverse the expected forward vector and give it a different ID. Split curved paths where the expected direction changes. Use one coordinate convention throughout.

~~~json
{
  "complete": true,
  "paths": [
    {"id":"rise", "forward":[0,-1],
     "samples":[[0,10,40,12,42],[0.5,10,36,12,38],[1,10,37,12,36]]}
  ]
}
~~~

Run `python -B scripts/check_sweep.py sweep.json`. The second interval opposes the intended motion. Expect `opposingSteps` to contain index 1 and `peakSlipPerUnit` to be 6. Indices start at zero. Slip is measured per driver unit. Compare like units or normalize both tracks by the same reference face width. Model-space skin samples cannot be mixed with screen pixels.

## Measure time, including uneven sampling

Save this as trace.json. Every row starts with seconds followed by values in field order. Start a new unique segment after a seek, cut or reset. Supply strictly increasing timestamps per segment. Mark partial acquisitions incomplete and exclude them from acceptance.

~~~json
{
  "complete":true,
  "fields":["open","yaw"],
  "sequence":[{"id":"squint","samples":[[0,1,0],[0.04,0.8,3],[0.05,0.7,4]]}]
}
~~~

Run `python -B scripts/check_trace.py trace.json --field open`. The largest step occurs first. The second interval has the largest absolute rate, about 10 units per second. Inspect both intervals and neighbors at normal speed, then frame by frame. Reversals in a known one-way movement deserve inspection. A deliberate rebound or blink can also cause one.

## Optional local Cubism Editor probe

This tool observes a running editor and can temporarily drive parameters. It cannot author the model, judge rendered output or replace a player test. For an approved pose check open a saved disposable modeling copy with no competing live input. An editor supporting external integration and Python with the synchronous `websockets` client supporting proxy disabling (15+) are required. Some CLI diagnostics are Korean. Match the active document and the unique registration label shown on stderr. Only allow the intended local connection.

1. For inventory only, omit both drive flags. Run `python -B scripts/cubism_pose.py copy.cmo3`, adding `--port` if needed. Save successful stdout as a new UTF-8 inventory.json. Both `--poses` and `--standard` change live inputs. The latter generates and applies a standard plan immediately. Use it only for a preauthorized sweep whose current IDs, ranges and defaults you already checked.
2. Preview offline with `python -B scripts/plan_poses.py inventory.json --out poses.json` using a new output path. For custom IDs add `--map roles.json`, for example `{"left":"LeftAperture","look":null}`. Roles are yaw, pitch, roll, body, look, left, right, open and form. Null disables a role. Unmapped axes without defaults or travel are skipped. Check skipped roles and verify polarity visually. Turn combinations sample mouth toward maximum and lids toward minimum. A default pinned at that endpoint samples the other direction. Numeric travel alone cannot identify a blink or vowel. Use explicit poses for unusual mappings or a narrow issue, such as `[{"ParamAngleX":0},{"ParamAngleX":8}]` if both values are in range.
3. Only for an authorized temporary drive, run `python -B scripts/cubism_pose.py copy.cmo3 --poses poses.json --hold-ms 300`. Each pose starts from the same initial values for affected IDs. Collect separate image evidence. The query result alone cannot show deformation.
4. Require matching readback and confirmed restoration. On a lost reply or a document switch stop writes. Compare the live document identity, state and pending job against the saved baseline. Restore only on the verified target with a known state. Keep recovery evidence and report unresolved changes if verification fails. Do not replay an uncertain write or discard unsaved work to clear the warning.

Without the API, record the palette baseline, set each pose manually, observe the same edges, restore every control and compare the starting pose. Missing player access leaves player behavior unverified.

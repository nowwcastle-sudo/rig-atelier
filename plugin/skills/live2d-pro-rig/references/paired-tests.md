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

1. Retrieve values without setting a pose using `python -B scripts/cubism_pose.py copy.cmo3`. If the configured port differs, provide `--port`. Save stdout from a successful call as a fresh UTF-8 inventory.json. Keep registration details private.
2. Inspect defaults and bounds. Confirm the polarity of each control. Generate a plan offline using `python -B scripts/plan_poses.py inventory.json --out poses.json`. The output path must be new. For nonstandard IDs add `--map roles.json` with a mapping such as `{"left":"LeftAperture","look":null}`. Supported roles are yaw, pitch, roll, body, look, left, right, open and form. A null entry disables its role. Review skipped roles and the planned values. Implicit axes without defaults or with a fixed range are skipped. Explicitly mapped controls must be usable. Prefer a small explicit array such as `[{"ParamAngleX":0},{"ParamAngleX":8}]` for a narrow issue when both values are valid.
3. Only for an authorized temporary drive, run `python -B scripts/cubism_pose.py copy.cmo3 --poses poses.json --hold-ms 300`. Each pose starts from the same initial values for affected IDs. Collect separate image evidence. The query result alone cannot show deformation.
4. Require matching readback and confirmed restoration. On a lost reply, wrong document or unconfirmed restoration, inspect the editor and reopen the disposable copy without saving if necessary. Never replay an uncertain write against another open document.

Without the API, record the palette baseline, set each pose manually, observe the same edges, restore every control and compare the starting pose. Missing player access leaves player behavior unverified.

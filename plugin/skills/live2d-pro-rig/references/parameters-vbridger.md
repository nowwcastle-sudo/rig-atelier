# Parameters, VBridger and WebSocket Probing

## Canonical Live2D + VBridger Axes

- `plan_poses.py` emits **24–32** unprofiled poses (`frames[0] == frames[-1]`). See [VBridger jaw split](face.md#vbridger-arkit-mapping-and-double-jaw-drive-prevention).

| Role | Default Parameter ID | Alias | Coverage |
|---|---|---|---|
| `yaw`, `pitch`, `roll` | `ParamAngleX`, `ParamAngleY`, `ParamAngleZ` | — | Head XYZ extremes & 4 obliques |
| `body_x`, `body_y`, `body_z` | `ParamBodyAngleX`, `ParamBodyAngleY`, `ParamBodyAngleZ` | `body` -> `body_x` | Counter-turn body follow |
| `look_x`, `look_y` | `ParamEyeBallX`, `ParamEyeBallY` | `look` -> `look_x` | Gaze extremes + gaze-under-turn |
| `eye_l`, `eye_r` | `ParamEyeLOpen`, `ParamEyeROpen` | `left`/`right` | Blink & unilateral winks |
| `brow_l`, `brow_r` | `ParamBrowLY`, `ParamBrowRY` | — | Symmetric & asymmetric brow |
| `open`, `form` | `ParamMouthOpenY`, `ParamMouthForm` | — | `form x open` seal & oblique speech |
| `jaw`, `pucker`, `funnel`, `cheek` | `ParamJawOpen`, `ParamMouthPucker`, `ParamMouthFunnel`, `ParamCheekPuff`/`ParamCheek` | — | VBridger ARKit mouth/cheek |

## Pose Planning (`plan_poses.py`)

```sh
python -B scripts/plan_poses.py model.cdi3.json [--map roles.json] [--profile .rig-atelier/qa_profile.json] --out poses.json [--force|-f]
```

- `--map roles.json` remaps roles (`null` disables); `--force` (`-f`) atomically overwrites regular `--out`.
- `--profile qa_profile.json` deduplicates pinned `false_pass` poses and inserts them **immediately before the closing neutral frame**.

## Live Probe, Crash Recovery & Headless Render (`cubism_pose.py`)

- Pure-stdlib RFC 6455 client for Cubism (`:22033`) and VTS (`:8001`). See [Editor probe](paired-tests.md#optional-local-cubism-editor-and-vtube-studio-probe).

```sh
python -B scripts/cubism_pose.py copy.cmo3 [--structure]
python -B scripts/cubism_pose.py copy.cmo3 --runtime cubism --standard --token-file .rig_tokens.json [--allow-live-drive]
python -B scripts/cubism_pose.py copy.cmo3 --restore-from-backup [--backup-file .rig-atelier/last_pose_backup.json]
python -B scripts/cubism_pose.py model.model3.json --renderer live2d-py --standard --render-dir out_frames [--canvas-size 512 512]
```

| Flag | Contract |
|---|---|
| *(inventory mode)* | Reads bounds/values and writes `.rig-atelier/cubism_inventory.json` (`<30m` hook gate) |
| `--standard` / `--poses PATH` | Writes `.rig-atelier/last_pose_backup.json` before `SetParameterValues`, checks `--tolerance`, restores in `finally` |
| `--restore-from-backup` | Restores live Cubism/VTS parameters from `last_pose_backup.json` (`--backup-file`) after crash |
| `--structure` | Opt-in Cubism 5.4 (`GetParameterStructure`/`GetPartStructure`/`GetDeformerStructure`) or VTS (`ArtMeshListRequest`/`ExpressionStateRequest`) probe |
| `--renderer live2d-py\|p2l-player` | Headless PNG pose render into `--render-dir` (`--canvas-size W H`) for `visual_diff.py --strict` |
| `--allow-idle-drift` / `--token-file` | Checks only driven keys on readback; caches `0o600` runtime tokens (`--port`, `--wait`, `--hold-ms`, `--timeout`) |

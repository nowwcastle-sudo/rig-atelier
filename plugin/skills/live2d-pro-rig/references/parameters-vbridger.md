# Parameters, VBridger & WebSocket Probing

## Canonical Live2D + VBridger Axes

`plan_poses.py` discovers active axes dynamically from a parameter inventory JSON, `.cdi3.json`, or `.model3.json` and emits **24–32** high-signal diagnostic poses (identical neutral baseline at `[0]` and `[-1]`, head XYZ extremes, oblique head+body counter-turns, eye blinks/winks, brow range, gaze extremes + gaze-under-turn, mouth form/open, VBridger jaw/mouth shapes, and speaking-while-turned obliques). See [Acting face & VBridger ownership](face.md#vbridger-arkit-mapping-and-double-jaw-drive-prevention) to separate lip-gap ownership (`ParamMouthOpenY`) from chin lowering (`ParamJawOpen`) and prevent double jaw drive.

| Role | Default Parameter ID | Legacy Alias | Scope |
|---|---|---|---|
| `yaw`, `pitch`, `roll` | `ParamAngleX`, `ParamAngleY`, `ParamAngleZ` | — | Head 3-axis turn |
| `body_x`, `body_y`, `body_z` | `ParamBodyAngleX`, `ParamBodyAngleY`, `ParamBodyAngleZ` | `body` -> `body_x` | Body follow-through |
| `look_x`, `look_y` | `ParamEyeBallX`, `ParamEyeBallY` | `look` -> `look_x` | Pupil gaze |
| `eye_l`, `eye_r` | `ParamEyeLOpen`, `ParamEyeROpen` | `left`/`right` -> `eye_l`/`eye_r` | Blink & wink |
| `brow_l`, `brow_r` | `ParamBrowLY`, `ParamBrowRY` | — | Brow lift & asymmetry |
| `open`, `form` | `ParamMouthOpenY`, `ParamMouthForm` | — | Standard mouth |
| `jaw`, `pucker`, `funnel`, `cheek` | `ParamJawOpen`, `ParamMouthPucker`, `ParamMouthFunnel`, `ParamCheekPuff` (or `ParamCheek`) | — | VBridger ARKit |

## Generating Diagnostic Poses (`plan_poses.py`)

```sh
python -B scripts/plan_poses.py model.cdi3.json --out poses.json
python -B scripts/plan_poses.py inventory.json --map custom_roles.json --out poses.json --force
```

- Override role mappings with `--map roles.json` (set a role to `null` to exclude it).
- **Safe overwrite (`--force` / `-f`)**: By default, `--out` refuses to overwrite an existing file (`exit 2`). Pass `--force` (or `-f`) for iterative reruns to atomically overwrite an existing regular file via a temporary file in the same directory (`flush`, `os.fsync`, `os.replace`).
- **Path boundary**: Ancestor workspace directories above inputs or `--out` may be NTFS junctions or symlinks, while leaf files (inputs, `--map`, `--out`), non-regular targets (directories/junctions/devices), and package-internal assets referenced from `.model3.json` cannot be symlinks or junctions (`exit 2` even with `--force`).

## Live Probing (`cubism_pose.py`)

Built on pure-stdlib RFC 6455 WebSockets (`socket`, `hashlib`, `base64`, `struct`) with zero external dependencies. See [Paired tests & local editor probe](paired-tests.md#optional-local-cubism-editor-and-vtube-studio-probe) for verification and recovery discipline.

### Cubism Editor (`ws://127.0.0.1:22033`)

Enable **Settings -> External Application Integration** in Cubism Editor 5.x, open the target `.cmo3`, and run:

```sh
python -B scripts/cubism_pose.py character.cmo3 --runtime cubism --standard --token-file .rig_tokens.json --tolerance 1e-3 --hold-ms 90 --timeout 120
```

- `target()` is queried once per session and verified on exit, cutting RPC overhead drastically.
- `--token-file` caches runtime-keyed approval tokens (`{"cubism": "...", "vts": "..."}`) with `0o600` permissions (never printed to stdout/stderr). Stale tokens automatically trigger one re-registration within `--wait`. Workspace ancestors may be junctions/symlinks; leaf `--poses`, `--token-file`, and target `.cmo3` files must be regular non-link files.

### VTube Studio (`ws://127.0.0.1:8001`)

Enable the **VTube Studio Public API** on port `8001` with a loaded model, then probe:

```sh
python -B scripts/cubism_pose.py character.vtube.json --runtime vts --standard --token-file .rig_tokens.json --allow-idle-drift
```

- Uses `Live2DParameterListRequest` (`modelLoaded` required, parameter IDs from `"name"` / `"id"`) and `InjectParameterDataRequest` (`mode: "set"`).
- Pass `--allow-idle-drift` when idle animation, auto-blink, or physics moves undriven axes during readback.
- Baseline parameters are restored in `finally` without masking any earlier probe error.

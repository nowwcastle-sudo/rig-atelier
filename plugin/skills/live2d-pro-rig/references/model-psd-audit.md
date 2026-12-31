# PSD & Model Audit Rules

## PSD Prep Standards (`psd_preflight.py`)

Prepare source artwork as **8-bit RGB** `.psd` files (PSB v2, 16/32-bit channels, CMYK, and grayscale are rejected with exit `2`).

```sh
python -B scripts/psd_preflight.py character.psd --strict --fringe-alpha-max 16 --min-orphan-pixels 4 --min-fringe-pixels 16
```

### Layer & Naming Checklist

- **Clean unique layer names**: Avoid empty names, leading/trailing whitespace, control characters, or path-unsafe characters (`/\:*?"<>|`). Section dividers (`lsct`/`lsdk` folders and `</Layer group>`) are automatically excluded from drawable checks.
- **Unicode support**: `luni` UTF-16BE blocks override legacy Pascal names so CJK/Unicode layer names stay intact.
- **Symmetry pairs**: Use explicit separator or CamelCase token boundaries (`_L`/`_R`, `.L`/`.R`, `-L`/`-R`, `_Left`/`_Right`, `EyeL`/`EyeR`, `LeftEye`/`RightEye`). Substrings inside ordinary words (`Copyright`, `Bright`, `All`, `Hair`) are never misclassified.
- **Canvas & bounds**: Keep all drawable layer bounds inside `[0, 0, canvas_w, canvas_h]` (`out_of_canvas`) and remove empty (`<= 0` size) or zero-alpha layers (`empty_layer`, `zero_alpha_layer`).
- **Clipping bases**: Never leave `clipping == 1` at the bottom of the layer stack or clipped onto a folder divider, empty layer, or zero-alpha layer (`orphan_clipping`).
- **Alpha hygiene**:
  - `orphan_pixels`: Isolated non-zero alpha specks whose 8 neighbors are all `alpha == 0` (flagged when count `>= --min-orphan-pixels`, default `4`).
  - `alpha_fringe`: Detached semi-transparent halo pixels (`1 <= alpha <= --fringe-alpha-max`, default `16`) with no opaque core neighbor (`alpha >= 200`) in their 8-neighborhood (flagged when count `>= --min-fringe-pixels`, default `16`). Clean 1px anti-aliased edges next to opaque strokes pass without false positives.

## Model and `.moc3` Audit Rules

Run `audit_model.py` on an exported model package:

```sh
python -B scripts/audit_model.py export/model.model3.json [--before prev/model.model3.json] [--no-vts]
```

### Package & Security Invariants

- All referenced files (`Moc`, `Textures`, `Physics`, `DisplayInfo`, `Expressions`, `Motions`, and matching `.vtube.json`) must reside inside the model root directory with exact case matching.
- Symlinks, NTFS junctions, `..` traversal, drive anchors, colons, and trailing spaces are rejected.
- JSON files are parsed strictly (UTF-8-SIG, <= 16 MB, no duplicate keys, no `NaN`/`Infinity`). Malformed or missing fields produce structured JSON errors on `stdout` (exit `2`) without unhandled tracebacks.

### `.moc3` Binary & Texture Checks

- Validates `b"MOC3"` magic, version (`1`=`3.00` .. `5`=`5.00+`; `>5` emits `unknown_moc3_version` in `review`, `0` fails), endian flag (`0` LE / `1` BE), and `0x40`/`0x44` section offsets for `CountInfo` (parts, deformers, warp/rotation deformers, art meshes, parameters) and `CanvasInfo` (finite `pixels_per_unit > 0`, non-negative `width`/`height`).
- Flags oversized textures (`max(w, h) > 4096` as `oversized_texture`) and non-power-of-two dimensions (`non_pot_texture`) in `review` (`2048x4096` atlases pass cleanly).
- Reports VBridger ARKit core axis coverage (`vbridger.coverage_ratio`, `present_axes`, `missing_core_axes`).

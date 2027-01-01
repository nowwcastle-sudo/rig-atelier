# PSD and Model Audit Rules

## PSD Prep Standards (`psd_preflight.py`)

- Export **8-bit RGB `.psd`** (`version 1`; PSB v2, 16/32-bit, CMYK, grayscale exit `2`). See [Art direction](artwork.md#separate-by-motion-occlusion-and-light).
- Optional NumPy fast-path preserves **100% exact JSON parity** with pure-stdlib scanning.

```sh
python -B scripts/psd_preflight.py character.psd [--strict] [--fringe-alpha-max 16] [--min-orphan-pixels 4] [--min-fringe-pixels 16] [--min-matte-pixels 16]
```

| Warning Code | Predicate | Remediation |
|---|---|---|
| `empty_layer_name` / `invalid_layer_name` | Blank, edge spaces, control chars, or `/\:*?"<>\|` | Rename cleanly (`luni` UTF-16BE supported) |
| `duplicate_layer_name` | Repeated drawable name (dividers excluded) | Give every part a unique name |
| `empty_layer` / `zero_alpha_layer` | Non-positive bounds or all-zero alpha | Remove dead layer before import |
| `out_of_canvas` | Drawable bounds exceed `[0, 0, W, H]` | Trim or enlarge canvas |
| `orphan_clipping` | `clipping == 1` at bottom or over divider/empty/zero base | Clip onto valid non-empty base |
| `unmatched_symmetry_pair` | L/R token (`_L`/`_R`, `EyeL`/`EyeR`, `Left`/`Right`) missing mate | Add counterpart or drop L/R token |
| `orphan_pixels` | Isolated `alpha > 0` specks with 8 zero neighbors (`>= 4`) | Erase stray dust specks |
| `alpha_fringe` | Detached `1..fringe_alpha_max` halo without `>=200` core (`>= 16`) | Clean lasso remnants |
| `rgb_matte_halo` | `1..180` alpha white (`>=235`) or dark (`<=20`) bleed next to contrasting core (`>= 16`) | Unpremultiply / flood foreground RGB |

## Model and `.moc3` Audit Rules

- Audit staged exports (see [Inspect a clean export](runtime.md#inspect-a-clean-export)):

```sh
python -B scripts/audit_model.py export/model.model3.json [--before prev/model.model3.json] [--no-vts]
```

### Package and Security Invariants

- **Allowed**: Workspace ancestor junctions/symlinks and valid read-only leaf file symlinks on offline inputs (`.psd`, `.png`, `.cdi3.json`, `.model3.json`, `poses.json`, `--profile` read).
- **Rejected (`exit 2`)**: Broken/directory symlinks, NTFS junctions as files, linked write targets (`--out`, `--token-file`, `qa_profile.json` write), live `.cmo3` symlinks, and package-internal links/`..`/anchors/case mismatches.
- **Hygiene**: Strict JSON (`<= 16 MB`, no duplicate keys or `NaN`/`Infinity`), `.moc3 <= 128 MB`, zero `.rig-atelier/` creation on read-only runs.

### `.moc3`, Cubism 5.3, Clipping Mask & `.cdi3.json` Checks

| Review / Error Kind | Condition | Action |
|---|---|---|
| `.moc3` header & sections | `MOC3` magic, endian `0\|1`, `CountInfo`/`CanvasInfo`, `ppu > 0` | Corrupt exits `2`; `v > 5` logs `unknown_moc3_version` |
| `oversized_texture` / `non_pot_texture` | `max(w, h) > 4096` or non-POT PNG dimensions | Downscale or pad atlas (`2048x4096` passes) |
| `clipping_mask_cap_exceeded` | Clipping masks `> 36` Cubism SDK default cap | Share parent masks or enable `HighPrecisionMask` |
| `cubism53_runtime_incompatibility` | Cubism 5.3 Offscreen Drawing or extended blend modes | Bake to `Normal`/`Multiply`/`Additive` for VTS/SDK 4.x |
| `cdi3_parameter_count_mismatch` / `absent_from_display_info` | `.cdi3.json` counts or IDs diverge from `.moc3`/VTS | Re-export `.moc3` and `.cdi3.json` together |
| `later_physics_input` / `multiple_writers` | Out-of-order physics chain or colliding parameter writers | Reorder physics groups and split writer ownership |

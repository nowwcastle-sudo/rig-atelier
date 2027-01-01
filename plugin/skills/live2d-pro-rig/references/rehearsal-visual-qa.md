# Rehearsal Capture and Pixel Visual QA

## Capture Triplet Contract

- Capture non-interlaced PNGs (`<= 16384` px/side, `<= 64 MP`, `<= 100 MB`) at identical `[width, height]`, fixed camera zoom, and clean alpha/uniform background:
  1. **Neutral (`neutral.png`)**: Settled default parameters.
  2. **Symmetric L/R (`left.png`, `right.png`)**: Equal opposite turns (e.g., `ParamAngleX = -30` vs `+30`).
  3. **Sweep (`f0.png .. fN.png`)**: Ordered frames across continuous turn, blink, or `cubism_pose.py --renderer` output.

## Spatial ROI/IOD Pixel QA & Closed-Loop Calibration (`visual_diff.py`)

```sh
python -B scripts/visual_diff.py --neutral neutral.png --left left.png --right right.png --frames f0.png f1.png f2.png [--psd character.psd] [--profile .rig-atelier/qa_profile.json | --no-profile] --strict
python -B scripts/visual_diff.py --neutral neutral.png --left left.png --right right.png --record-feedback false_positive --pose-id yaw_30 --asymmetric-box 3000,400,3900,2600
python -B scripts/visual_diff.py --frames f0.png f1.png --record-feedback false_pass --pose-id lip_oblique --pose-json '{"ParamAngleX":24,"ParamMouthOpenY":0.45}'
```

| Check / Ceiling | Threshold / Invariant | Defect Caught |
|---|---|---|
| `frozen_frame` / `frozen_eye_roi` | `--freeze-threshold 0.001` global or 1-sided frozen eye ROI | Broken parameter binding or `Overwrite` wink lock |
| `jump_anomaly` | `--jump-factor 3.0` over median step diff (`>=0.02`) or centroid shift (`>=4px`) | Keyform pop, draw-order snap, or frame skip |
| `asymmetry_warning` | `--asymmetry-threshold 0.15` mirrored across `x_mid` outside `asymmetric_regions` | Unintended L/R warp imbalance (masks side-ponytail/outer parts) |
| **Locked core facial ceilings** | `core_asymmetry <= 0.18`, `eye <= 0.025 IOD`, `mouth <= 0.035 IOD`, `jaw <= 0.045 IOD` | Non-relaxable; catches `20x20` facial glitches on `4096x4096` frames |
| `alpha_tear` | `--alpha-threshold 16`, `--tear-min-pixels 4` bridged by `>=200` opaque neighbors | Mesh seam cracks and lip/neck gaps invisible in neutral |
| `IOD` resolution order | `--profile` eye centroids -> `--psd` eye layers -> `0.25 * min(W, H)` (`canvas_fallback`) | Resolution-independent facial drift normalization |
| **Two-sided `3/3` self-test gate** | Injects `4px` tear, 1-sided frozen eye, and `3.5x` facial jump in-memory before saving `qa_profile.json` | Refuses (`exit 2`) any profile edit that degrades defect recall; logs `<=500` entries in `.rig-atelier/qa_ledger.jsonl` |

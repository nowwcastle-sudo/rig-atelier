# Rehearsal Capture & Pixel Visual QA

## Capture Discipline

Capture PNG frames at fixed canvas resolution and consistent camera zoom against a transparent or uniform background so alpha boundaries remain clean. Follow [Editor rehearsal](rehearsal.md) and [Paired tests](paired-tests.md) for isolation takes, endpoint-to-intermediate sweeps, and sampled vs real-time disclosure:

1. **Neutral baseline (`neutral.png`)**: Default parameter values after physics settles.
2. **Symmetric pair (`left.png`, `right.png`)**: Equal and opposite head/body turns (e.g., `ParamAngleX = -30` vs `+30`).
3. **Sequential sweep (`f0.png f1.png ...`)**: Ordered frames across a continuous turn, blink, or mouth sweep.

## Automated Pixel QA (`visual_diff.py`)

```sh
python -B scripts/visual_diff.py --neutral neutral.png --left left.png --right right.png --frames f0.png f1.png f2.png --strict
```

### CLI Threshold Flags

- `--alpha-threshold 16`: Alpha value at or below which a pixel is treated as empty/torn when surrounded by opaque pixels (`>= 200`).
- `--freeze-threshold 0.001`: Maximum mean absolute RGBA delta (normalized `0..1`) between consecutive frames (or `left`/`right` vs `neutral`) before flagging a frozen frame.
- `--jump-factor 3.0`: Multiplier over median step delta/centroid shift (`>= 3` sequential frames) for flagging silhouette pop/jump anomalies (`min_jump_diff = 0.02`, `min_centroid_px = 4.0`).
- `--asymmetry-threshold 0.15`: Maximum allowed L1 asymmetry between `|left - neutral|` and horizontally mirrored `|right - neutral|`.
- `--tear-min-pixels 4`: Minimum count of interior low-alpha tear pixels bridged by opaque cardinal neighbors (`>= 200`) on opposite sides (or `>= 3` sides) that were opaque in `neutral`.
- `--strict`: Exit `1` instead of `0` if any frozen frame, jump anomaly, asymmetry warning, or alpha tear is found.

### Input & Output Contracts

- Provide at least 2 valid non-interlaced PNG files with identical `[width, height]` (`<= 16384` px per side, `<= 67,108,864` total pixels, `<= 100 MB` file size).
- **Leaf-only file validation**: PNG frames residing inside an NTFS junction or symlinked workspace directory pass (`exit 0`), while symlink/junction leaf files or directories/junctions passed directly as PNG arguments fail (`exit 2`).
- `--left` and `--right` must be supplied together and require `--neutral` (or `--frames` starting with `f0.png` as reference).
- Outputs structured JSON (`ok`, `dimensions`, `frames_analyzed`, `frozen_frames`, `jump_anomalies`, `symmetry`, `alpha_tears`, `warnings`) on `stdout`.

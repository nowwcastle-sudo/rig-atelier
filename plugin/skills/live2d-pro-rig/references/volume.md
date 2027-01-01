# Continuous Head and Hair Volume

## Anti-Attractor Bounds

- NEVER crossfade separate portraits to fake rotation -> deform one continuous surface inventory through overlap and parallax.
- NEVER trust clean `+-30 deg` yaw endpoints alone -> check `0..5 deg` early departure where flat plane sliding starts.
- NEVER split hair into dozens of ribbons before blocking one unified outer skull mass.

## Contrastive Micro-Pairs

- ❌ Dragging outer hair points alone (leaves pasted cap and double crest) -> ✅ Rotate scalp, parting, and outer silhouette around shared skull pivot.
- ❌ Shipping unedited auto-synthesized 4-corner warps -> ✅ Verify all 4 Yaw x Pitch diagonals via X-then-Y, Y-then-X, and direct oblique.

## Match the Camera and Parallax Invariants

- Align guides on ear insertion, eye line, jaw hinge, chin, and neck base using uniform scale and in-plane rotation only.

| Zone | Parallax Invariant | Falsifying Probe | Deformer / Mesh Repair |
|---|---|---|
| Nose vs far cheek | Nose projects past cheek; frontal ink retires into profile edge | Bracket yaw where nose tip touches far cheek outline | Split bridge shading from profile stroke; keep blush off nose tip |
| Far eye vs bridge | Far eye foreshortens horizontally under nasal bridge mask | Sweep deep yaw and return with gaze + blink active | Mask receding eye under bridge/fringe while keeping live lid/pupil hierarchy |
| Ear vs jaw hinge | Ear recedes opposite face front; neck pivots over collar | Hide ear detail and highlights across yaw + pitch | Fix skull/jaw plane depths; distinguish sub-jaw gaps from shadow wedges |
| Outer hair mass | One crown-to-nape envelope reveals inner depth locks | Silhouette view with highlights off across full turn | Align strand flow with silhouette; close unintended scalp holes |
| Painted highlights | Specular band bends with lock without plastic flash | Fixed light across slow yaw reversal | Sync fractional keys between highlight mesh and parent lock |

## Check the First Few Degrees

- Lock posture, gaze, and expression; measure head-local cross-sections below eyes and mouth with hair hidden, then restored.
- **Bare and full face widen together**: fix parent warp scale, jaw-hinge drag, or double mouth translation.
- **Only visible skin widens**: trace retreating side lock, cast shadow, and obsolete underlying contour.
- **Width stable but flat**: stagger Z-order and parallax speed across brow, nose, cheek, and far eye.

## Turn Verification Sequence

- Drive common head parent first, add local skin/feature/scalp depth offsets second, and hold a small smile across turns.
- Sweep multi-axis poses via [`plan_poses.py` and `cubism_pose.py`](parameters-vbridger.md) and check PNGs with [`visual_diff.py`](rehearsal-visual-qa.md) and [edge isolation](paired-tests.md#isolate-a-visible-edge).

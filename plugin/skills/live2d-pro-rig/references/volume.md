# Turn a head with one continuous volume

Turn the [selected illustration](artwork.md) by deforming its surfaces, changing their overlap and revealing hidden paint. Use angle studies to plan the turn. Crossfading separate portraits can double the outline and replace the expression midway. Follow the same eye, cheek and hair root all the way out and back.

## Match the camera first

Register the working drawing and any volume guide at a stable pitch, roll and gaze. Mark the ear insertion, eye line, jaw hinge, chin and neck base. Exclude the disputed feature when aligning. Only translate, rotate in plane and scale uniformly. Keep the untouched outlines beside the registered pair. Note any disagreement in camera, stylization or expression that prevents a comparison.

Use a solid to answer a named question about overlap or volume. Project the useful boundary into the drawing, then decide how to express it in this character's line language. A sculpture at an unmatched pitch cannot settle likeness. Keep the independent comparison out of fitting.

## Choose what must change at the turn

Block the whole head and neck in the model at front, a small departure, the difficult intermediate and the endpoint on each side. Use the eye line and facial centerline to relate the nose, lip seam and chin. Check which contour lengthens, which disappears and where the gaze lands before adding secondary motion.

Build parallax into the turn. Track the projecting nose against the cheek, the far eye against the bridge and the ear against the jaw hinge. As the far eye recedes, shorten its projected span and use the bridge or fringe mask for the part actually covered. Keep gaze and lid closure working beneath the mask. Change the expression while the feature is hidden and reveal its current state on return.

### Check the first few degrees

Hold posture, gaze and expression. Measure the silhouette of the skin with hair hidden, then visible skin at the same poses. Track several short cross-sections below the eyes and around the closed mouth in head-local space. Also record the outer head width and raw displayed widths. For a tilted head, orient sections to its stable landmarks. A fixed row of skin color is only a clue.

- Bare and complete face broaden together → inspect base contour, parent scale and pressure on the near cheek. Check whether the jaw hinge or a displaced mouth is dragging the whole plane.
- Only the visible patch grows → trace the lock that retreats from the cheek, its shadow and any obsolete edge underneath. Check the reverse entry at the same yaw.
- Width looks stable but the face reads flat → check the relative depth and order of brow, nose, cheek and far eye. Compare eye-line tilt with the jaw. A whole plane can slide smoothly and still look wrong.
- A natural cheek lift can widen a section. Repeat the same pose without expression, then restore it. Preserve intentional squash when it belongs to the performance.

## Follow the nose into the silhouette

Hold pitch and gaze. Bracket the first contact of the nose with the far outline, then release it. Compare the full drawing, a version without the interior mark or bridge shading and the silhouette alone. Preserve eye masking during the comparison.

If a point survives on the cheek, smooth only the disputed skin arc on a copy. If the point disappears and an interior mark persists, treat shape and shading separately. Keep cheek tint off the tip. Retire the frontal ink only as its new contour takes over. Avoid two noses, an empty flat patch between nose and mouth and a vertical cut through the last visible lash. A stylized nose may stay inside the face. Recheck a half blink, speech or silent smile and the opposite turn.

## Follow one surface through the turn

Trace from parting over temple and ear into the tie, nape and first free bend. Establish **one outer mass** before splitting locks. A turn should reveal painted depth where another edge recedes. Trace the silhouette with all accent light off. Then trace the internal direction of strands and value changes separately.

A second crest in silhouette calls for a shared geometric boundary. A smooth outside with a dark second outline inside needs a different paint boundary. Carry the stroke into the neighboring hair flow, or end it where the surface becomes internal. Moving the outer points alone can leave a pasted cap. Compare without crown, without gathered hair, without extra light and fully restored. A hair loop can contain an intentional hole. The scalp cannot expose an unintended one.

Check the ear relative to the moving eye line, then the neck relative to the shoulders. Cover ear detail and hold the light still. If the head loses all volume, repair the underlying planes. Inspect beneath the jaw on light and saturated backgrounds. A bright notch matching the new background is uncovered space. A dark wedge following the wrong surface is a shadow problem.

## Separate painted form from reflected light

Compare base color, lock-bound paint and moving accents on the same input. A warm band should bend and break with the lock. Align its value and stroke density across the turn, keeping illumination subordinate to the eyes. Compare a fixed light with a changing view. Reject sliding stripes, duplicate shine, plastic flashes and new hard edges in the middle of a continuous surface. Check fractional keys shared by the accent and its support.

## Turn a drawing into a testable rig

1. Move the head with one common parent. Add local corrections for skin, features, scalp and neck where depths differ. Anchor the hair roots. Hold a small smile through the turn, then test eye, brow and mouth actions at a fixed angle. Watch for the turn itself to erase or exaggerate the expression.
2. With automation disabled sweep yaw, then pitch. Compare parent alone, skin added, local corrections, then restored hair. Where supported, use a parent-only grid edit on a copy with the child visible. Confirm child paint holds still before switching back to ordinary deformation.
3. Check intended X/Y membership and reflection origins before corner synthesis. Preserve deliberate single-axis controls. Treat generated corners as drafts. Approach all four yaw and pitch combinations by X then Y, Y then X and a direct diagonal. Reverse each path through the same intermediate contacts. Investigate unequal outputs at identical static inputs before smoothing.
4. At a kink examine the last intact sample, the first broken one and both adjacent poses. Try a targeted intermediate key or a curved interpolation on one axis. Reject overshoot that reverses the intended travel. Verify the same motion on the opposite side and in the exported host.
5. Freeze the model and mapping. Compare the reserved view with the matching render at audience size and in close-up. Play entry, the held expression change and return without a reset. If a contact fails, isolate the [visible edge](paired-tests.md#isolate-a-visible-edge) and repeat that passage before applying the method elsewhere.

For automated multi-axis turn sweeps and symmetric left/right pixel checks, generate diagnostic poses with [`plan_poses.py` and `cubism_pose.py`](parameters-vbridger.md) and inspect exported frames with [`visual_diff.py`](rehearsal-visual-qa.md).

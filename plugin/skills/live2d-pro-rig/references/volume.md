# Transfer volume into drawable changes

## Match the camera first

Register the master, preferred oblique and guide using stable landmarks from the eye line, chin, ear insertion and neck base. Leave the disputed landmark out of the alignment. For an ear drift test, align on other features and measure the ear afterward. Note screen left versus character left, projection, head pitch and crop. Align with translation, uniform scaling and in-plane rotation. Keep a view of the original silhouettes. Stretching the cheeks or moving each eye to force alignment erases the error under investigation.

Use an existing untextured or painted guide when it answers a specific depth question. Trace cheek tangent, nose tip, philtrum path, ear exposure, jaw over neck, lock over cheek and gathering point. Project those relationships into the PSD coordinate frame. Redraw the revealed shape in the chosen line style. Retain a guided and an art-only version of the same view. Reject the guide correction if it improves one contour but loses the character.

## Choose what must change at the turn

| Break | Test | Local repair |
|---|---|---|
| Face widens while landmarks stay attached | Hide hair, then restore side locks. Compare cheek exposure, chin length and negative space with fixed gaze. | Separate a widening cranium from the extra skin revealed by a departing lock. Repair the silhouette or occlusion that actually changed. |
| Double nose or point on the cheek | [Separate marks and silhouette](#follow-the-nose-into-the-silhouette) through the transition. | Repair the first layer that introduces the extra point. |
| Far eye turns into a slit | Hold aperture and gaze, inspect canthi and the last visible fragment on both sides of occlusion. | Mask the far corner as the nose passes. Preserve the iris curvature and expression without forcing constant visible area. |
| Smile cuts through the side silhouette | Turn off lip line, shadow and outline separately. | Shorten or hide the far corner before contour collision. Keep the speaking aperture and philtrum on the near plane. |
| Hair reads as sculpted clay | Check the unlit masses, ear gaps and taper. | Trace [shape and timing separately](dynamics.md#trace-visible-motion-to-its-driver). For tied hair show compression into the tie before the lengths flare. |
| Side tie drifts across the head | Track its attachment relative to the skull through yaw and pitch. | Preserve the actual tie point and let projection change its apparent position. Derive the back shape from tension and flow when the drawing leaves it unknown. |

## Follow the nose into the silhouette

Hold gaze, pitch and mouth fixed. Bracket the first contact of the tip with the outer face and its release on return. Compare the full drawing, the clean face with nose marks and bridge shading hidden, and the silhouette alone. Preserve the eye masks when suppressing shading.

- A point that survives on the bare cheek belongs to the skin boundary or its deformation. On a copy smooth only that local arc while keeping the jaw and lip keys fixed. If the point goes away but an interior mark remains, correct the two causes independently.
- If the clean boundary is sound, follow the interior highlight, nostril, bridge and far cheek tint one at a time. Keep cheek paint off the projecting tip. Choose the transfer interval from the visible overlap. A front mark and a second profile tip must never describe two noses.
- If the far lid is cut vertically, compare the bridge mask with the overlying fringe independently. Keep the visible lash tangent and pupil direction through a half blink. Recheck the neighboring lip corner, chin and opposite turn. A stylized nose may stay internal for the entire requested range.

## Follow one surface through the turn

Distinguish a transparent hole, a flat drawing and a split that appears only in motion. Use contrasting backgrounds for the first. Freeze at the reported midpoint for the second. For the third keep gaze, shoulder line and camera still, disable secondary motion and sweep through neutral both ways. Hide ear details, decorative shine and accessories in turn. If direction vanishes with one cue, inspect the side plane that cue was carrying.

Trace the parting over the temple, above the ear, around the occiput and into the gathering point or nape. At each view mark the nearer edge, the paint newly exposed under it and which lock hides it on return. Compare the projected attachment in scalp, ear and rear-hair parent spaces. A seam can look hollow while fully opaque. Repair shared attachment and draw the missing transition before adding more occluders. Preserve intentional gaps between free tips. Let the skull silhouette change independently of cheek width.

If the crown reads as two caps, compare the outer silhouette with the painted boundary inside it. Follow both arcs from the part toward the ear. A second crest in silhouette calls for a shared volume or a revised contour. A single silhouette split by an interior highlight calls for a change in the paint or mask. Check at the normal viewing size with each accent off before changing the fringe, then recheck the far lash.

For a guide-assisted change, record a specific projected observation, the resulting change in the drawing or keyform and its visible effect against the unmodified take. Check the opposite side and an intermediate angle. Preserve the strongest exterior if only an internal surface needs repair. A successful projection can still make a poor drawing.

Hold yaw constant and vary pitch, then reverse the test. Compare jaw silhouette alone, a cast shadow on the neck, and the visible underside when the chin lifts. A second chin line, sliding bright wedge or invented fullness is grounds to simplify. At deep yaw check the far lid, nose contour, lip corners and chin as one turned face. Keep their ability to blink and act.

## Separate painted form from reflected light

Compare the same turn with base paint, lock-bound color shapes and the proposed moving accent. Keep the base values and hue relationships of the selected art. Inspect the parting, front band, side planes, occluded roots and cast shadow separately. Clip accents to their owning surfaces. Adjust width, break-up, value and visibility as curvature changes. Watch for double lighting over painted shine, bright mask rims, plastic flashes and a single strip sliding across unrelated locks. Retain the simpler treatment if direction and appeal are equally clear. A shifting color centroid alone cannot establish changing illumination.

## Turn a drawing into a testable rig

Separate fitting the grid from animating the drawing. When the editor offers a parent-only adjustment, try it on a copy with the child ink visible. Prove that the contour stays in place, then switch back to ordinary deformation and verify that the child moves. A curved grid aligned to a cheek is useful only if its intended keyforms and children fit. Check the active handle, tool mode and platform before relying on a shortcut.

1. Draw the facial centerline and eye line in the front and side studies. Identify which parts of the profile protrude, which recede and where the visible front surface ends. Keep the volume behind the ears distinct from the face in front of them. A drawn profile is a hypothesis about depth. Check it against the opposite direction.
2. Disable expression, tracking and dynamics. Try a coherent parent motion for yaw and pitch. Start with horizontal foreshortening in yaw and vertical foreshortening in pitch where the art supports them. Check the relative height of ear attachment and eye line with camera, shoulders and roll fixed. A pivot can move both in screen space. Compare their separation before diagnosing the direction.
3. Inspect the shared motion, then the skin branch, then the local brow, socket, nose and mouth changes. A motion that reads as a flat mask calls for local depth and changing overlap. A feature outrunning the adjacent skin calls for a check of duplicate motion. Preserve the full skull while tuning the front face. A cage can curve deliberately without pinching an unrelated edge.
4. Compare the actual subjects keyed to each axis before synthesizing corners. Resolve missing keys only in the intended shared set. Verify the neutral and reflection origin. Adjust a pushed diagonal at the nearest responsible parent, then check both sides of the centerline. Test yaw then pitch, pitch then yaw, direct diagonal travel and the reverse route. With secondary inputs disabled, different results at the same inputs require investigation before smoothing.

Block center, left, right, up, down and the four diagonals for the intended range. Treat automatic corner forms as drafts. Inspect the inward and outward approaches to each corner. Draw an extra correction where shape changes direction or visibility changes owner. For a curved trajectory compare extended interpolation on one axis against an explicit intermediate key. An overshoot that reverses the eye or shortens the jaw disqualifies the correction.

Reserve a view before fitting and keep it outside the build inputs. Freeze the working camera, pose mapping and candidate before revealing it. A common canvas size and a nominal angle do not establish matched pitch, roll, gaze, expression or crop. When those differ, use only the relationships the guide can support and leave the unmatched comparison open. A view used to tune a repair becomes a regression case. Obtain another independent view for adoption.

Inspect the reserved pose at normal size and in close-up. Test a blink and speech or a silent gaze redirect through the reverse turn. A profile drawing can inform depth even when the requested movement stops earlier. For a full profile also test entry, moving holds and return.

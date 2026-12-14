# Draw the shot before cutting it

## Select the drawing

Read the face first at its actual display size. Identify what makes the character recognizable through a smile, disappointment and a quiet wait. Trace the rhythm of lid and brow, the distance from nose to mouth and chin, the slant of the smile, the outer mass of the hair and the open spaces around it. Record a characteristic asymmetry the rig must keep.

A single illustration can be enough. Draw the important intermediate pose and endpoint as quick whole-head studies from that drawing. Include the neck and shoulders. Decide which eye corner disappears first and what replaces the far cheek edge. Flip between front and oblique at the same scale. Reject a convincing local detail if the whole view feels wide, vacant or like another person. A new study may be used for fitting or for an independent check, never both.

When generating a new illustration for a rig, specify the camera, silhouette, expression, material and crop in plain visual terms. Keep hair tips, crown and shoulder contacts in frame. Do not use labels, panels, effects, extreme perspective or a pre-baked wink to disguise a difficult neutral. Separate the deliverable art from the annotated cut plan.

## Separate by motion, occlusion and light

Keep a layered master. For PSD import prepare a distinct RGB 8-bit copy with the original canvas and color profile. Choose cuts by the movement or occlusion they enable. An existing rig can start from a verified saved revision. Test the smallest change before replacing hand work.

| Moving edge | Extend the hidden drawing | Witness of correct motion |
|---|---|---|
| Fringe and temple | Scalp, skin above brow, ear insertion and nape | Hair and cast move together while the shadow stays on the receiving surface |
| Lid and gaze | Whites, iris, pupil, lower and upper lines, closed lid and skin | The aperture reveals the iris without squeezing it into a line |
| Lips and jaw | Resting skin, lip lines, cavity, teeth and tongue where required | A single opening seals even if the corner stays raised |
| Turn and shrug | Under-jaw shadow, neck, lapel, knot seat and strap roots | The collar follows the torso while the neck can turn above it |
| Hand and prop | Complete cheek, wrist, sleeve and hidden object edges | A hand can release without removing a slice of the face |

## Register alternate views before cutting

Treat a generated part as a proposal. Match the local anatomy at the cut and verify a landmark outside the fit. Trace a point from source canvas to crop, model canvas, atlas texel and UV and back. Identify characters' sides separately from screen sides. Reject a cut that needs independent resizing of both eyes to fit.

Keep original visible opaque pixels when they match the pose. Preserve new hidden paint separately. Avoid sampling the already mixed color of blush, soft edges or cast shadows twice. Inspect near-opaque interiors and partially covered edges on light, dark and saturated fields. Repair the affected fringe without hardening intentional soft coverage.

Temporarily hide hair and its shadows on a copy. Check both turns and changes of pitch. A hairless drawing can help restore the scalp, ear and nape. Do not transfer a second face over live controls. Restore the tied mass, sparse fringe, moving locks, shadows and ornaments in stages under identical input. At each step toggle the incoming and outgoing surfaces independently using the [edge test](paired-tests.md#isolate-a-visible-edge).

## Prove the import

Reassemble neutral with automatic inputs disabled. Alternate it against the selected master at the same scale, then isolate the face, hair, bow and shoulders. A pattern on a moving piece must belong to that piece. A clean neutral can conceal two copies of an outline. Hold the body and turn the head, then reverse the ownership.

Keep stable IDs on reimport. Compare the changed group on a copy with the previous version. Check positions, margins, parents, keyforms, masks, order, opacity and packed textures. If a neighboring item changes, restore the copy and isolate the cause.

## Place the mesh around the failure

Place vertices on changes of curvature, narrow tips, pressure points and shared edges. Support thickness on the inside. Inspect nearby keys and in-between poses for a fold, exposed transparent margin or a thin stretched triangle. More vertices cannot move an unchanged contour.

Fix visible geometry before increasing texture density. Test one close lash and a distant hair tip across resolutions. For a packed-only rim inspect padding, sampling and alpha convention. Extend RGB locally within its own island. Keep the original layout and normalized UVs when substituting denser textures. Regenerate the substitution when the source cut, coverage or packing changes.

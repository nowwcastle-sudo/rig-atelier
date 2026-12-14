# From layered art to a stable neutral

## Separate by motion, occlusion and light

Keep the editable painting and prepare a distinct import PSD. Use RGB, 8 bits per channel and a known color profile. Record canvas bounds and orientation. Flatten a working copy of unsupported dependent effects into the intended moving layer only after checking the mixed color against the master. A highlight crossing several hair masses may need independent masks. Baking a face shadow into hair can darken empty space during a turn.

| Reveal test | Paint behind the visible area | Keep together |
|---|---|---|
| Fringe lifted and head turned | Forehead, brows, temple, scalp tone, inner hair and ear rim | Root with scalp, moving shadow with its caster but clipped to the receiver |
| Half blink and gaze held sideways | Complete iris and whites under both lids, inner corner fill | Lashes with the closing lid, opening mask with the lid contour |
| Smile and first mouth opening | Clean skin under the resting seam, oral cavity, upper teeth and tongue behind one aperture | Tooth origin with upper jaw, bottom lip and chin response with opening |
| Head tilt, shrug and body twist | Neck under chin, collar backing, upper straps and knot base | Knot with garment, cast shadow with its receiving cloth |
| Hand crosses cheek or prop | Uninterrupted cheek, fingers behind the object, cuff lining, back of the visible prop | Sleeve to arm, grip to hand, contact effects to the relevant surfaces |

Inspect hidden paint by removing the front part. Reveal the intended extremes and an intermediate diagonal, then add only enough overscan for the observed path. A transparent margin around an unpainted hole fixes nothing. When painting missing content, match taper, hue and shadow density against the chosen original at target size.

## Prove the import

- Reassemble the neutral with all automatic inputs off. Alternate original and reconstruction under identical scale and color settings. Use a high-contrast background as well as dark and light ones to distinguish fringe contamination, uncovered pixels and clipped paint.
- Hide and reveal each suspect layer on its own. A pale halo that travels with the foreground points to edge color. A hole that follows an extreme suggests insufficient hidden paint. A hard internal edge that changes at one point in a turn suggests a mask or order transition.
- Preserve stable part IDs on reimport. Test one changed group on a versioned copy. Compare canvas position, margins, parent, keyforms, mask membership, opacity, draw order and atlas assignment. A successful import can still replace the wrong part when duplicate names exist.

## Place the mesh around the failure

Use vertices at contour bends, compression zones, corners of the eye and mouth, part junctions and narrow tips. Add interior support for volume. Check the first opening, midpoint and extreme in wire and painted views. Long narrow triangles that flip near the lip corner call for local edge redistribution. If increasing density leaves the contour unchanged, return to the deformer, source paint or mask.

Budget atlas space by the largest on-screen footprint. Compare a close eyelid line and a distant hair tip after export before reallocating. If a thin line disappears only in the runtime, inspect sampling, padding and atlas scale before thickening the source. Preserve resolution where it materially affects the shot.

Move to expressive posing only when neutral reconstruction, visibility and attachment hold. Save the most revealing comparison as a regression view.

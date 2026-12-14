# From layered art to a stable neutral

## Separate by motion, occlusion and light

Keep the editable painting. For PSD import use a separate RGB, 8-bit-per-channel copy with a known color profile. For existing layers preserve their native layout. Record canvas bounds and orientation. Flatten unsupported effects on a copy only after checking the mixed color against the master. Give a cast shadow its caster's movement and its receiver's mask.

| Reveal test | Paint behind the visible area | Keep together |
|---|---|---|
| Fringe lifted and head turned | Forehead, brows, temple, scalp tone, inner hair and ear rim | Root with scalp, moving shadow with its caster but clipped to the receiver |
| Half blink and gaze held sideways | Complete iris and whites under both lids, inner corner fill | Lashes with the closing lid, opening mask with the lid contour |
| Smile and first mouth opening | Clean skin under the resting seam, oral cavity, upper teeth and tongue behind one aperture | Tooth origin with upper jaw, bottom lip and chin response with opening |
| Head tilt, shrug and body twist | Neck under chin, collar backing, upper straps and knot base | Knot with garment, strap shadows follow the straps within the cloth mask |
| Hand crosses cheek or prop | Uninterrupted cheek, fingers behind the object, cuff lining, back of the visible prop | Sleeve to arm, grip to hand, contact effects to the relevant surfaces |

Inspect hidden paint by removing the front part. Reveal the intended extremes and an intermediate diagonal, then add only enough overscan for the observed path. A transparent margin around an unpainted hole fixes nothing. When painting missing content, match taper, hue and shadow density against the chosen original at target size.

## Register alternate views before cutting

On a copy of the rig temporarily hide the hair and its cast shadows. Check both turns and pitch changes against a contrast field. Follow the scalp through the temple, ear insertion and nape. Resolve gaps and folds on the exposed skin. Restore the original visibility in stages and repeat the same reversal.

When an oblique drawing reveals useful material, keep the framing and compare landmarks around the intended cut. A matching eye does not establish the placement of the ear. A hairless version can supply a missing contour or hidden paint. Treat invented anatomy as a proposal. Verify it against the silhouette, independent views and the motion of adjacent parts. Keep the existing acting controls alive under any insert.

For a displaced cutout trace an identifiable point from the source through crop offset, canvas placement, atlas texel and UV, then back to the drawing. Check a second point off the seam and a third outside the fit. Keep screen side and character side explicit. Do not center each cutout independently. If a new registration improves the seam but changes the held landmark or the face, reject it.

At each approved view, preserve original pixels on confidently matched, visible opaque regions. Exclude mixed pixels at soft edges, reflected light, blush and cast shadows. Copying their already composited color onto a moving layer can apply the effect twice. Track newly drawn reveals separately. A lock may span layers, but its exposed outline needs one traceable owner at each pose. Test the [visible handoff](paired-tests.md#isolate-a-visible-edge) wherever that owner changes.

## Prove the import

- Reassemble the neutral with all automatic inputs off. Alternate original and reconstruction under identical scale and color settings. Use a high-contrast background as well as dark and light ones to distinguish fringe contamination, uncovered pixels and clipped paint.
- Hide and reveal each suspect layer on its own. A pale halo that travels with the foreground points to edge color. A hole that follows an extreme suggests insufficient hidden paint. A hard internal edge that changes at one point in a turn suggests a mask or order transition.
- Preserve stable part IDs on reimport. Test one changed group on a versioned copy. Compare canvas position, margins, parent, keyforms, mask membership, opacity, draw order and atlas assignment. A successful import can still replace the wrong part when duplicate names exist.

## Place the mesh around the failure

Use vertices at contour bends, compression zones, corners of the eye and mouth, part junctions and narrow tips. Add interior support for volume. Check the first opening, midpoint and extreme in wire and painted views. Long narrow triangles that flip near the lip corner call for local edge redistribution. If increasing density leaves the contour unchanged, return to the deformer, source paint or mask.

Budget atlas space by the largest on-screen footprint. Test the turn at source resolution before raising texture density. Compare one eyelash and a fine hair tip over light and dark backgrounds at both resolutions. A packed-only rim calls for inspection of padding, alpha convention and sampling. Keep transparent edge color local to its island. Never threshold every soft edge or sharpen a flattened composite to fix a moving seam. For a texture-only substitution verify the original layout and normalized UVs. A changed cut, mask or packing invalidates the previous substitution.

Move to expressive posing only when neutral reconstruction, visibility and attachment hold. Save the most revealing comparison as a regression view.

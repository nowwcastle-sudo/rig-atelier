# Draw the shot before cutting it

## Select the drawing

Build the live character from **one selected illustration**. After a [clean restart](direction.md), draw a new master. Use an explicitly permitted style benchmark only for the approved traits, such as line weight or color. Keep its pixels, cutouts, traces and all retired production assets out of the build.

Read the face first at its actual display size. Identify what makes the character recognizable through a smile, disappointment and a quiet wait. Trace the rhythm of lid and brow, the distance from nose to mouth and chin, the slant of the smile, the outer mass of the hair and the open spaces around it. Record a characteristic asymmetry the rig must keep.

Keep three uses distinct.

| Use | What to inspect |
|---|---|
| Guide | If needed, sketch the difficult intermediate or endpoint, including neck and shoulders. Plan the cuts and decide which eye corner disappears first and which contour replaces the far cheek. |
| Production instance | Follow the chosen revision into its separated layers and the actual imported model. Check the moving face at the same scale as the drawing. |
| Paired proof | Compare the master with the rebuilt neutral. For formal adoption reserve an independent oblique before fitting and compare it with the live model at matching pose, gaze, expression and scale. A fitting study cannot serve as the reserve. |

When generating a new illustration for a rig, specify the camera, silhouette, expression, material and crop in plain visual terms. Keep hair tips, crown and shoulder contacts in frame. Do not use labels, panels, effects, extreme perspective or a pre-baked wink to disguise a difficult neutral. Separate the deliverable art from the annotated cut plan.

## Separate by motion, occlusion and light

For a **flat JPG or PNG**, keep an untouched copy for comparison. Extract visible paint and reconstruct what the composite hides. For **layered art**, toggle each layer and mask to find baked shadows, shared ink and incomplete surfaces. Preserve the editable master and prepare a separate RGB 8-bit PSD for import at the original canvas size and color profile. Run [`scripts/psd_preflight.py`](model-psd-audit.md) (`python -B scripts/psd_preflight.py character.psd --strict`) before import to catch out-of-canvas bounds, duplicate or unsafe layer names, orphan clipping bases, zero-alpha layers, orphan pixels, and detached alpha fringes.

Cut where two surfaces move differently. Draw each part continuously from its attachment through the visible shape and past the furthest reveal. Size the hidden margin by sweeping the intended turn, expression and any motion overshoot together. Check the attachment as carefully as the free edge.

| Moving edge | Extend the hidden drawing | Witness of correct motion |
|---|---|---|
| Fringe and temple | Scalp, skin above brow, ear insertion and nape | Hair and cast move together while the shadow stays on the receiving surface |
| Lid and gaze | Whites, iris, pupil, lower and upper lines, closed lid and skin | The aperture reveals the iris without squeezing it into a line |
| Lips and jaw | Resting skin, lip lines, cavity, teeth and tongue where required | A single opening seals even if the corner stays raised |
| Turn and shrug | Under-jaw shadow, neck, lapel, knot seat and strap roots | The collar follows the torso while the neck can turn above it |
| Hand and prop | Complete cheek, wrist, sleeve and hidden object edges | A hand can release without removing a slice of the face |

## Assign each visible edge

At the hardest contact, name the owner of each stroke, what it covers and where it ends. For example, where a lash crosses in front of a side lock and the lock covers the ear, keep the lash ink on the lid, the hair edge on the lock and the ear rim behind it. Remove any copy baked into the surface below. Follow the actual overlap as it changes. A lock drives the location of its cast shadow. Clip that shadow to the receiving skin and check that it leaves the skin cleanly.

Preserve visible opaque paint. Keep reconstructed areas editable. Avoid applying already composited blush and shadows twice. Inspect soft edges against light, dark and saturated backgrounds. If a colored matte follows the edge across backgrounds, restore the foreground color under partial alpha while preserving the soft coverage.

Register new paint to local anatomy and verify a landmark outside the fit. Distinguish character sides from screen sides. For a displaced detail trace one point from source canvas through crop, model canvas, atlas texel and UV and back. Reject a cut that needs independent resizing of both eyes to fit.

## Prove the import

Import the smallest working group that includes the difficult contact, its backing paint and masks. Disable automatic motion. Alternate the rebuilt region with the same crop of the master. Move the covering part aside, inspect the exposed surface, then return through contact. Toggle each contributor and its shadow separately with the [edge test](paired-tests.md#isolate-a-visible-edge). Check adjacent frames for gaps, doubled ink, colored rims and a displaced root. A failed contact blocks wider separation until the same test and its return pass.

Compare the full reassembly with the master at the same scale. On a copy, hide hair and its shadows. Check the scalp, ears and nape in both turns and changes of pitch. Restore the tied mass, fringe, moving locks, shadows and ornaments in stages under identical input. Hold the body and turn the head, then hold the head and move the body. Patterns must travel with their support.

Keep stable IDs on reimport. Compare the changed group on a copy with the previous version. Check positions, margins, parents, keyforms, masks, order, opacity and packed textures. If a neighboring item changes, restore the copy and isolate the cause.

## Place the mesh around the failure

Place vertices on changes of curvature, narrow tips, pressure points and shared edges. Support thickness on the inside. Inspect nearby keys and in-between poses for a fold, exposed transparent margin or a thin stretched triangle. More vertices cannot restore missing paint. Extend the source if the revealed area reaches the cut.

Fix visible geometry before increasing texture density. Test one close lash and a distant hair tip across resolutions. For a packed-only rim inspect padding, sampling and alpha convention. Extend RGB locally within its own island. Keep the original layout and normalized UVs when substituting denser textures. Regenerate the substitution when the source cut, coverage or packing changes.

# Contact, weight and secondary motion

## Separate attachment from inertia

Disable physics and baked secondary motion. Hold the shoulders still and turn the head, then hold the head and twist the torso. Combine both at the worst diagonal. Manually sweep each downstream deformation. A gap visible with all dynamics off belongs to paint, overlap, draw order, shared parent or local deformation. A gap that appears at maximum manual bend needs a different output shape or a constrained range.

| Contact | What should move | Where to look |
|---|---|---|
| Scalp and fringe | Root follows skull. Fringe curves through its middle. Free tips lag. | Hue discontinuity behind a lifted lock, root splitting at the temple, drifting cast shadow. |
| Side hair and jaw | Cheek turn changes overlap while the lock remains rooted. | Last visible eyelash, gap above the ear, highlight tracing the wrong mass. |
| Gathered hair and tie | Tension converges at the tie. The loop preserves an interior gap as it swings. | Knot anchored to a projected point, mirrored wings, tips crossing shoulders on reversal. |
| Bow and collar | Upper straps stay under the knot. Loops flex less than the tails. | Both upper joints and both tail roots. An intact overlap can still look detached if the strap end or shadow draws above the knot. |
| Hand and cuff | Whole arm establishes pose. Wrist rotates inside the sleeve. Fingers adapt to contact. | Duplicate hands for a single frame, cuff lining exposed, stretched forearm during a shrug. |
| Hand and prop | Preserve grip and local contact. Decide what obeys gravity independently of the hand. | Cup rim versus liquid surface, thumb in front of the book and fingers behind, motion hidden by the presentation crop. |

## Inspect the drawn surface through reversal

Track a single painted streak across a change in depth. Separate the scalp contact, side mass, underlying locks, silhouette breaks and taper. Hide only the outer lock. The newly visible strand must still have a plausible origin, ink rhythm, local color and shading. Play both paths through the same angle. A painted highlight follows the turning surface according to its material. A highlight that doubles, floats in space or slides across a seam can reveal a break even if the edges match. Check the mass at viewing size before adding strand controls.

## Trace visible motion to its driver

At the final crop pick an attached root, a bending middle, a free end and a shoulder-contact lock. Trace each visible mesh through its parents, local keys, masks and actual output writers. Check whether a named deformer even reaches a visible child. Sweep one output at a time. Compare left and right independently. A moving control may spend its range below the crop. Dense meshes sharing one broad bend can still move like a sheet.

Compare a quiet glance with a fast reversal and a held stop. Track the root relative to the skull, the cheek overlap, a gap between locks and the outer mass relative to the shoulder. Inspect after the face settles and again on interruption. Shared roots should hold. Loose tips can continue or change direction while a trapped lock barely moves. Preserve quiet strands. Allow amplitude to vary with impulse, character and contact. Avoid borrowing another hairstyle's excursion.

Where hair looks solid, turn off highlights. Compare the original, the same frame without the detail pass and a diagnostic without the root cover. Follow one lock down its curved length from the tie through the first bend to the tip. Inspect a narrow strip across the tie and preserve real openings. Check where the background, the underpaint and the strand meet.

- If removing detail barely changes the visible ink, inspect the drawn order, clipped region and accumulated opacity. A line confined inside a solid mask cannot break the silhouette. Try one tapered lock spanning the join with a shared root and an independently visible end. Check shoulder contact with the torso turning against the head.
- If the strand is visible but moves as a slab, hold the root, bend the tip directly and check for a hard hinge or stretching just below the tie. Distinguish missing shape keys from synchronized drivers before adding physics. A constrained lock can travel with the body where a free end slips past it.

## Tune one link at a time

Inventory the independent controls, simulation groups, output assignments and visible contours separately. One group can write several controls. Check where each output goes and whether a motion already drives it. Never infer these quantities from a dark mesh screenshot or use another model's count as a quality threshold.

Test two neighboring branches in both opposing manual extremes. Inspect the last shared patch of opaque ink and the first transparent gap. Under a dense lock, check the sign of each triangle's area across the reachable range against its own neutral orientation. A gentle recorded turn can miss a fold reachable by a direct slider. Correct local leverage or the split boundary before reducing the entire response. Then test the exported physics with identical head input and measure visible root travel and tip recovery against a run with secondary motion disabled.

1. Set the input range, neutral and reflection. Distinguish a persistent response to head tilt from a transient displacement after translation. A neutral bias is easier to diagnose before adding pendulums.
2. Observe the simulation alone. A stationary pendulum points to input, normalization or influence. A working pendulum with no artwork response points to the output ID, selected point, output scale or a flat output keyform.
3. Give the midsection and tip distinct manual bends. Vary length, response delay, mobility and damping one change at a time. Judge first departure, peak flex and settling cycles. Random time offsets on identical translations still read as one rigid mass.
4. Test a gentle nod, sudden stop, direction reversal and a long hold. If the output sits at its limit, reduce drive or remap the bend. A peak touching an endpoint briefly can be intentional. If the end folds at mid-travel, inspect duplicated rotation, glue weights and the arc of interpolation.
5. For chained groups inspect producer and consumer order. A consumer reading a value from a later group can lag. Two groups sharing an output can overwrite or compound motion. Isolate each, combine and reverse activation. Shared inputs alone are normal.
6. Compare the same trace at the intended calculation and presentation rates. Measure time spent at a limit while the input keeps changing. Keep simulation state through the loop boundary and compare the last frame with the next evaluated frame. Run a reset as a separate diagnostic. Identical endpoint inputs can conceal a jump in the hair or bow.

Run [`audit_model.py`](model-psd-audit.md#model-and-moc3-audit-rules) on exported packages to flag `later_physics_input` (a physics group reading an input written by a later group) and `multiple_writers` (competing physics or motion writers) automatically.

For a suspected contact failure sweep slow enough to hold the last good and first bad poses. Test contrast backgrounds. A drawn shadow separating from a strap and an uncovered gap can look alike. Hide the shadow, then the foreground. Retain both the failing view and a previously passing opposite turn for regression.

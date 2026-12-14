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

## Tune one link at a time

1. Set the input range, neutral and reflection. Distinguish a persistent response to head tilt from a transient displacement after translation. A neutral bias is easier to diagnose before adding pendulums.
2. Observe the simulation alone. A stationary pendulum points to input, normalization or influence. A working pendulum with no artwork response points to the output ID, selected point, output scale or a flat output keyform.
3. Give the midsection and tip distinct manual bends. Vary length, response delay, mobility and damping one change at a time. Judge first departure, peak flex and settling cycles. Random time offsets on identical translations still read as one rigid mass.
4. Test a gentle nod, sudden stop, direction reversal and a long hold. If the output sits at its limit, reduce drive or remap the bend. A peak touching an endpoint briefly can be intentional. If the end folds at mid-travel, inspect duplicated rotation, glue weights and the arc of interpolation.
5. For chained groups inspect producer and consumer order. A consumer reading a value from a later group can lag. Two groups sharing an output can overwrite or compound motion. Isolate each, combine and reverse activation. Shared inputs alone are normal.
6. Compare the same control trace with the intended physics calculation rate and actual presentation rates. Distinguish physics steps, render frames and input samples. Recheck atlas and runtime settings if a correction survives in the editor alone.

For a suspected contact failure sweep slow enough to hold the last good and first bad poses. Test contrast backgrounds. A drawn shadow separating from a strap and an uncovered gap can look alike. Hide the shadow, then the foreground. Retain both the failing view and a previously passing opposite turn for regression.

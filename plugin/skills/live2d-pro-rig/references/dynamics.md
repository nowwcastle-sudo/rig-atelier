# Contact, Weight and Dynamics

## Anti-Attractor Bounds

- NEVER tune physics to hide broken attachment paint -> disable physics first and fix manual deformer gaps at worst diagonals.
- NEVER drive root, middle, and hair tip from one rigid bend -> stagger length, delay, mobility, and damping down the chain.
- NEVER let an earlier physics group read a later group's output -> keep producer-before-consumer order (`later_physics_input = 0`).

## Contrastive Micro-Pairs

- ❌ Random time offsets on single-bend slabs -> ✅ Anchored skull root + curved midsection + lagging free tip deformers.
- ❌ Strand lines trapped inside immobile solid mask -> ✅ Tapered breakout lock sharing skull root with independently swinging tip.

## Separate Attachment from Inertia (Dynamics Off)

| Contact Zone | Required Kinematics (Physics Off) | Defect Signature |
|---|---|---|
| Scalp and fringe | Root tracks skull; middle curves; tips free | Hue step under lifted lock, split temple root, drifting shadow |
| Side lock and jaw | Cheek turn shifts overlap while root holds | Cut outer lash, ear-top gap, highlight jumping masses |
| Gathered tie / ponytail | Tension meets at knot; loop keeps interior gap | Floating knot, mirrored wings, tips piercing shoulder |
| Bow and collar | Straps stay under knot; loops stiffer than tails | Strap end or cast shadow drawing above knot |
| Hand, cuff, and prop | Arm sets pose; wrist turns in cuff; prop follows gravity | Duplicate hand frame, raw cuff gap, tilted liquid surface |

## Trace Visible Motion to its Driver

- Trace each strand: ArtMesh -> local keys -> parent deformers -> clipping mask -> physics/motion writer (`multiple_writers`).
- Sweep manual outputs to both extremes and verify triangle area signs never invert against neutral (no mid-travel fold or hinge).
- Hide outer locks during depth reversal to verify underlying strands retain valid origins and shading.

## Multi-Pendulum Tuning & Export Audit

1. Verify zero neutral bias and reflection before adding pendulums; separate steady tilt gravity from translation impulse.
2. Separate dead pendulum (input/scale) from live pendulum with dead art (output ID, vertex index, or flat keyform).
3. Test nod, hard stop, fast reversal, and loop-boundary state continuity at target FPS.
4. Run [`audit_model.py`](model-psd-audit.md#model-and-moc3-audit-rules) to confirm `later_physics_input = 0` and clean `multiple_writers`.

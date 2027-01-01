# Acting Face, Lip Seal and VBridger

## Anti-Attractor Bounds

- NEVER bind `ParamMouthOpenY` and `ParamJawOpen` to the same chin deformer -> split lip gap from jaw drop to prevent syllable jaw pumping.
- NEVER place gaze/speech warps above perspective parents -> enforce `Torso -> Neck -> Head Roll -> Face X/Y -> Local Perspective -> Gaze/Lids/Speech`.
- NEVER cap expression weights so hard that `/m/`, `/b/`, `/p/` lip seal or unilateral wink fails to close.

## Contrastive Micro-Pairs

- ❌ Using active pupil as facial attachment landmark -> ✅ Track inner eye corner vs skin and philtrum vs closed lip seam with gaze locked.
- ❌ One linear blink curve for rest and laughter -> ✅ Author 5 lid holds (`seal`, `first slit`, `half`, `rest`, `max`) with cheek-driven lower lid lift.

## Cubism Keyform & Eyelid Isolation Matrix

| Symptom | Falsifying Probe | Structural Repair |
|---|---|---|
| Smooth parent warp, crumpled child | Inspect child vertices vs parent grid at failure | Contain escaping vertices; tune grid vs mesh divisions separately |
| Mirrored side snaps to corner | Test reflected non-neutral key with gaze and blink | Align parent space, reflection axis, and L/R parameter IDs |
| Smile redirects pupil gaze | Fixed yaw; toggle smile, cheek, half-blink at L/C/R gaze | Separate iris mask / lash tangent illusion from cheek-parent pupil drag |
| Eye doubles at half-open | Toggle alternate eye art, shine, and gaze off | Keep single stroke owner across lid handoff during yaw reversal |
| Aperture snaps near default | Equal-step micro-sweep across default value | Fix tight key interval, competing opacity curve, or mismatched default |
| Far iris pinches on deep yaw | Freeze gaze/blink; inspect final receding sliver | Hand off contour to nasal bridge / near lid; check oblique masks |
| Lost smile on one yaw side | Compare editor hold vs host playback at matched values | Check host override/export ([runtime.md](runtime.md)) before local corner warp |

## Keep the Lip Seal Independent

- Author `ParamMouthForm x ParamMouthOpenY` across `{frown, neutral, smile} x {closed seal, first gap, conversational, max open}`.
- Assign one contour to closed seam; clip oral cavity, upper teeth, and tongue inside inner aperture; lock upper teeth to upper jaw; verify `/m/`, `/b/`, `/p/` closure under smile.

### VBridger ARKit mapping and double-jaw-drive prevention

| Parameter Axis | Exclusive Anatomical Owner | Forbidden Overlap |
|---|---|---|
| `ParamMouthOpenY` | Lip separation and oral aperture mask | Must not drop lower face twice with `ParamJawOpen` |
| `ParamJawOpen` | Chin, jaw outline, and sub-jaw shadow drop | Must not duplicate closed-lip seam unzipping |
| `ParamMouthPucker` / `ParamMouthFunnel` | Corner gather and rounded vowel lip flare | Must not break closed seal when `OpenY = 0` |
| `ParamCheekPuff` (`ParamCheek`) | Lower cheek inflation and nasolabial lift | Must not drag pupil centers or block blink seal |

- Probe VBridger + oblique mouth poses via [Parameters, VBridger & WebSocket probing](parameters-vbridger.md) and test release in both orders.

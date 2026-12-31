# Keep features attached while they act

## Separate expression from a change of identity

Start with the full portrait. Mark the first view where the person looks broader, younger, hollow or suddenly alert. Include the reverse pass. In the same render compare exposed cheek width to the head at a fixed anatomical band, then inspect brow-to-lid spacing, iris coverage, cheek pressure and the cheek-to-chin line. Hold gaze constant while turning. Next hold the turn and shift gaze. Compare the opening at adjacent frames with the eye corners attached to skin. An eye may change shape naturally through perspective. A simultaneous jump in iris coverage and outer-corner position needs a different repair from an intentional blink.

## Locate the first wrong transform

A useful authoring hierarchy runs from torso weight through a neck pivot and head roll into common face X/Y transport. Give each eye, nose and mouth a local perspective layer under that transport. Put gaze, lids and speech below local perspective. Let the skull carry the roots of the hair. Give the ear, jaw and neck shadow their own overlap timing. Keep existing hierarchies if they already achieve these responsibilities.

Mark the inner eye corner and a neighboring skin point, then the philtrum and a closed-mouth point. With expression locked, measure how their local separation changes as yaw advances. A leading mouth that moves twice suggests duplicated translation on parent and child. A pupil is a poor attachment landmark when gaze is active.

Run neutral, head only, cheek only and both on the same camera. If cheek-only carries both pupils, inspect parent membership and weights. If the landmarks travel together yet the face becomes broad, inspect the full silhouette. If drift begins near one diagonal, bracket the first bad key and inspect the interpolation into and out of it. Retest a held turn during a phrase or silent change of expression. Locking all local motion hides the very expression the character needs.

## Isolate Cubism keyform failures

| Failure | Smallest discriminating edit |
|---|---|
| Smooth warp, crumpled child | Display the child mesh and parent bounds at rest and at the failure. Check vertices escaping the warp. Vary the control-handle divisions and deformation grid divisions separately. Restore the original if the visible distortion simply moves to the next key. |
| Mirrored side snaps to a corner | Verify parent spaces, reflection axis, origin and the character-side IDs. Mirror one non-neutral key on a copy. Test gaze alone, blink alone and both before propagating it. |
| A multi-key adjustment ruins neutral | Compare the default parameter value, the form at that value, its parent's form and any active override. Preview one change as a delta on an explicit selection. Inspect an unselected neighbor and reopen the saved copy. |
| Automatic face turn improves one cheek but breaks the eyes | Compare the generated parent chain, keyed axes and defaults against a manual oblique. Retain the useful volume correction only if gaze, lip seal and the return through center still work. |

## Smile redirects the gaze

At a fixed head angle, hold the same target left, center and right. For each target test no expression, smile alone, cheek alone and both during a half blink. Measure pupil center relative to both eye corners, then check how much iris the lid hides. If the center holds but the gaze appears to jump, inspect iris masking and the lash tangent before correcting gaze. If it actually moves, inspect cheek membership and the input writer. Include release in both orders, a raised chin and the opposite turn.

## Build a lid that can pause

Design the lash line at full seal, first visible slit, half aperture, typical rest and maximum intentional opening. At each hold inspect lid tangent, iris coverage, white margins, lower lash position, highlight visibility and the line weights near both corners. Use a continuous moving contour with a matched aperture mask. Keep the upper-lid shadow constrained to visible eye tissue. Bring the lower lid up with the cheek during laughter. Give a relaxed blink and a held smile distinct closure curves.

| Symptom | Isolate | Fix and challenge |
|---|---|---|
| Eye doubles at half-open | Disable alternate eye drawings, gaze and shine separately. | Keep one owner of the lid edge. Verify at both sides of the handoff while yaw reverses. |
| Aperture snaps just beyond rest | Step across the default in equal input increments. Compare the actual writer values with the upper-edge trace. | Inspect a tiny key interval, competing opacity curves and mismatched neutral points. Change a single layer and replay real timestamps. |
| Stare looks crossed or vacant | Hold the head and test left, center, right. Cover one eye in the inspection view, then compare the pair. | Aim both eyes at one intended target. Check the white gaps and how much of each pupil the lids cut. Reopen at the original head angle. |
| Far iris pinches during yaw | Freeze gaze and blink, then inspect the last fragment where the far eye recedes. | Hand off visibility to the nearer contour. Test intermediate obliques with the light and shadow masks restored. |
| Surprise replaces the character | Compare the maximum-open pose with the preferred neutral at audience size. | Preserve the eyelid tangent and signature corner while moving the brow and upper lid. A bigger iris can amplify the error. |

## Recover a lost smile

Hold the first failing yaw, lock pitch, scale and gaze, and reproduce the same smile on the good side. If a static hold recovers the lost expression, capture normal-speed frames before and after the break with synchronized readback and use [paired tests](paired-tests.md). If the editor holds and the host loses the smile at identical values, check [runtime](runtime.md) for a stale export, mask or blend change before touching the rig.

1. Compare the commanded and read-back smile values. If the command is lost, isolate idle, expression and host writers in [Runtime](runtime.md). Changing line weight cannot recover a lost input.
2. Hold that value and view the lip edge against the philtrum with cheek lift off. A flattened arc in isolation points to a local parent, corner form or projection. Check the two adjacent poses in both directions before inserting a corrective key.
3. If geometry still curves, reveal masks, overlying skin, shadow and lip stroke separately. A visible near corner with a naturally hidden far corner is a valid control. Disappearance of the near corner as well needs a draw-order or contrast check.
4. Restore cheek lift and the intended expression. Failure only in combination suggests cancellation or double transport. Fix the smallest responsible layer. Recheck the opposite oblique and an interrupted smile under a blink. For speech, include lip closure. For silence, retain the mouth corners during a new gaze cue.

## Keep the lip seal independent

Cross a frown, relaxed form and smile with closed, first gap, conversational and maximum opening. Add width, rounding and asymmetry where the input can actually use them. The same opening signal can control lip separation, chin and cheek displacement with different response curves. Make one contour responsible for the closed seam. Keep oral cavity, upper teeth and tongue clipped by the aperture. Check that the upper row stays with the upper jaw through opening and tilt.

For a speaking character, try a short phrase with a lip closure, rounded sound and broad vowel. At /m/, /b/ and /p/ inspect the seal itself, including speech under a smile. With prerecorded speech use alignment markers when available. For amplitude-driven control check soft onsets, pauses, final silence and noise. Volume alone cannot distinguish equally loud rounded and broad vowels.

For a faint smile compare stroke strength on unchanged geometry first. For a mouth that rotates too far compare the cheek plane, philtrum and lip corners at the first bad yaw. If the far corner disappears on a held turn, inspect draw order and crop before moving it inward. If teeth double only on a first gap, toggle the closed artwork and inside mask independently.

### VBridger ARKit mapping and double-jaw-drive prevention

When supporting VBridger ARKit tracking alongside standard `ParamMouthOpenY` and `ParamMouthForm`, map `ParamJawOpen`, `ParamMouthPucker`, `ParamMouthFunnel`, and `ParamCheekPuff` (or `ParamCheek`) with clear ownership boundaries. Separate lip-gap ownership (`ParamMouthOpenY`) from chin/jaw lowering (`ParamJawOpen`) so amplitude-driven mouth opening, authored visemes, and jaw tracking do not drive the chin deformer twice and cause the jaw to pump with every syllable. Validate both standard mouth combinations and VBridger ARKit axes using [Parameters, VBridger & WebSocket probing](parameters-vbridger.md).

## Test collisions between expressions

Add local corrective forms where a combination breaks an otherwise valid control. For additive smile plus cheek lift, inspect the combined corner trajectory before capping weights. Use blend-shape weight limits when supported and two expressions push the same tissue beyond its designed volume. Preserve necessary asymmetry. A cap that prevents lip closure or a full independent wink fails.

Activate, combine, release in either order and immediately blink and speak or shift attention silently. A held override needs a named owner and an explicit release. Recover to the live pose that would currently be visible, including a new gaze or ongoing syllable.

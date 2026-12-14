---
name: live2d-pro-rig
description: "Direct, build, repair or review a Live2D Cubism VTuber rig. Use for reference breakdowns, recovering art direction, PSD separation, deep turns, hollow heads, hair dynamics, light and occlusion, eye pops, expression and gaze, editor API checks or runtime export regressions. Live2D 제작 기준·레퍼런스 분석·리깅·표정 연기·시선·물리·독립 검수."
---

# Direct a character through a shot

Before changing anything, identify the requested mode (advice, diagnosis, production or review), intended shot, target player, selected artwork, strongest prior take and last hand-edited model. These can be different assets. Freeze their identities. Recover holds and rejected changes from the project before resuming. A question about a paused run leaves it paused.

## Enter where the problem first appears

Load only the relevant rows. A narrow repair can start at its symptom. Use the project record at entry and after context loss. If the project has authorized ongoing capture, the coordinator follows [continuity](references/evidence.md#preserve-decisions-across-sessions) when a consequential fact, decision, reference or failure changes. Do this during the work, without waiting for a reminder. Offline projects keep the same evidence locally.

| Trigger | Read | Decision to make |
|---|---|---|
| New character, restart, expensive reroute or conflicting preferences | [Direction](references/direction.md) | Which visual qualities must survive, and which single change could help? |
| Separation, alternate-angle artwork, missing paint, holes, clipping or mesh defects | [Artwork](references/artwork.md) → [Register alternate views](references/artwork.md#register-alternate-views-before-cutting) | Can neutral alternate with the original, and does the head hold together through the turn with all hair hidden and restored? |
| Ghost, duplicate edge, colored smear or disappearing detail | [Isolate the visible edge](references/paired-tests.md#isolate-a-visible-edge) | Does it exist in a fresh single draw, and which layer actually contributes the offending pixels? |
| Nose becomes a bump on the cheek or two noses appear | [Follow the bridge](references/volume.md#follow-the-nose-into-the-silhouette) | When does the interior mark yield to the outline, and which surface carries the cheek color? |
| Flat or widened head, diagonal judder, lost identity at obliques, 3D guide | [Volume](references/volume.md) → [Build and test XY](references/volume.md#turn-a-drawing-into-a-testable-rig) | Which plane or occlusion changes, and does the correction survive a withheld angle? |
| Front and back separate in motion, solid hair, sliding light | [Turn](references/volume.md#follow-one-surface-through-the-turn) → [Dynamics](references/dynamics.md#trace-visible-motion-to-its-driver) | Can the viewer follow one continuous surface even without light, ear or inertia cues? |
| Smile disappears during a turn | [Face](references/face.md#recover-a-lost-smile) → [Runtime](references/runtime.md) if readback changes or only the host loses the smile | Separate an override, silhouette loss, drawing occlusion and cheek cancellation. |
| Smile redirects the gaze | [Face](references/face.md#smile-redirects-the-gaze) | Separate shifted pupil centers from the illusion caused by a lid mask. |
| Sliding features, eyelid jump, gaze, lip sync, double teeth | [Face](references/face.md) | Separate head transport, local perspective and acting freedom. |
| Hair, bow, sleeves, hands or props | [Contact and dynamics](references/dynamics.md) | Does the attachment hold with physics disabled? |
| Same expression in every take, rigid gestures or abrupt interruption | [Acting](references/acting.md) | Can the same words carry two different intentions? |
| Editor pose readback, trace, frame glitch or skin-relative slip | [Paired tests](references/paired-tests.md) | Did the jump begin in the input, shape, interpolation or playback? |
| Motion conflicts, export loss, VTube Studio or host differences | [Runtime](references/runtime.md) | Which writer owns the axis before, during and after an override? |
| Candidate comparison, revision request or release | [Review](references/review.md) | What changed, at which view, and did a protected quality regress? |
| Showcase comparison, conflicting claims, session handoff or NotebookLM | [Evidence](references/evidence.md) | What did we observe, what remains conjecture and which decision changed? |

## First build and independent review

1. In Direction, separate the identity master, strongest prior take, any external quality floor and the required visible range. A front drawing supports exploration. Reserve an independent angle for adoption.
2. Reassemble neutral in Artwork, then use Volume for the weakest turn. Compare master against neutral and the reserved view against its matched output. Obtain separate appeal and identity readings before expanding motion.
3. Use Acting and Review for two opposing intentions, interruption and return. Apply the [silent substitution](references/acting.md#silent-performance-substitution) throughout a non-speaking project, including handoffs. Check Runtime in the actual host.

For standalone diagnosis, work on a copy. Give independent readers coded views at audience size and capture the first break before disclosing intent. Record missing judgments. A maker's self-check cannot clear a stage.

For managed work, open the full plugin's `CONTROL.md` and `ROLES.md` before dispatch. Use the controller's evidence, veto and carry rules. Without the full package leave formal advancement pending.

## Optional tools

Use [check_sweep](scripts/check_sweep.py) for one-way motion, [check_trace](scripts/check_trace.py) for timing and [audit_model](scripts/audit_model.py) for exports. For editor tests first read the [probe procedure](references/paired-tests.md#optional-local-cubism-editor-probe). [cubism_pose](scripts/cubism_pose.py) can change live inputs. [plan_poses](scripts/plan_poses.py) runs offline.

## Never trade away the performance

- Never transfer a face wholesale to fix a faint lip. Test the stroke alone while holding volume and light fixed.
- Never hide a detached mouth by locking its local acting axes. Retest the held turn under speech or a silent smile and gaze change.
- Never equate tiny adjacent steps with likeness. A far iris can smoothly compress to a stripe.
- Never let a passing contact sheet stand in for playback. Report the frames, intervals and actual playback conditions inspected.
- Never let a newer export replace the strongest take by default. A tie preserves the incumbent.

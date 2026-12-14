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
| Separation, missing paint, holes, clipping, attachment or mesh defects | [Artwork](references/artwork.md) | Can the separated neutral alternate with the original without a visible jump? |
| Flat or widened head, lost identity at obliques, 3D guide | [Volume](references/volume.md) | Which plane or occlusion changes, and does the correction survive a withheld angle? |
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

## Keep direction separate from acceptance

For non-speaking characters use the [silent performance substitution](references/acting.md#silent-performance-substitution) wherever a speech check appears, including agent handoffs. Do not invent phonemes or grade a missing voice.

### First build
1. Read Direction and register the selected artwork even when there is no previous model. Agree on a separate unseen view for testing. A front-only brief allows exploration. Hold adoption until an independent angle reference exists.
2. Read Artwork to reassemble neutral and expose hidden fill. Use Volume for the weakest turn. Compare both pairs (master vs neutral, reserved view vs matched output) without disclosing which is newer.
3. The coordinator obtains separate aesthetic and identity findings before scaling motion. A maker can diagnose a failure but cannot clear it. For managed work use the [visual stage](../../CONTROL.md#review-sequence). For unmanaged work explicitly record whose judgment is missing.
4. Read Acting and Review. Use the same line or silent event with opposing intentions. Interrupt it. Open Runtime for the actual host test. An attractive isolated pose never clears the performance or release stage.

### Handoff and adoption

If only this skill directory is available, assign the relevant craft role to one worker on a copy. Give separate first readers only coded views and the intended screen size. Collect their location, observation, preserved quality, regression, verdict and recommendation. Hold adoption for a missing reference, unsupported playback, a visual veto or a changed file. A single host may record a self-check and prepare a coded handoff. Without another evaluator leave independent review pending. This local advisory path needs no parent directory. For formal review install the complete Rig Atelier plugin.

With the complete plugin, when assigning a specialist, use the [role handoffs](../../ROLES.md) to supply only the relevant evidence. When planning a managed advance, **read the plugin's [control procedure](../../CONTROL.md) first**. Follow its actual stage requirements and refusal path. The producer supplies candidates. A separate reviewer can withhold adoption for lost appeal even after every technical check passes. Record unavailable reviewers as missing. A standalone copy without the controller can diagnose or prepare review material. Leave managed advancement pending.

## Optional tools

For a one-way path or visible pop, follow [paired tests](references/paired-tests.md) with [check_sweep](scripts/check_sweep.py) or [check_trace](scripts/check_trace.py). For editor readback start with [cubism_pose](scripts/cubism_pose.py), then [plan_poses](scripts/plan_poses.py) on a disposable copy only. For export comparisons use [audit_model](scripts/audit_model.py) as described in [Runtime](references/runtime.md). Never infer a visual pass from their exit codes.

## Never trade away the performance

- Never transfer a face wholesale to fix a faint lip. Test the stroke alone while holding volume and light fixed.
- Never hide a detached mouth by locking its local acting axes. Retest the held turn under speech or a silent smile and gaze change.
- Never equate tiny adjacent steps with likeness. A far iris can smoothly compress to a stripe.
- Never let a passing contact sheet stand in for playback. Report the frames, intervals and actual playback conditions inspected.
- Never let a newer export replace the strongest take by default. A tie preserves the incumbent.

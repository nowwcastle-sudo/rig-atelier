# Production and review roles

The coordinator owns scope, assignments, costs, evidence routing and the stop state. Delegate only the work relevant to the current change. No role may lift a pause, authorize payment, change the protected baseline or publish a result. The controller and signing procedure are in [CONTROL.md](CONTROL.md) and [scripts/crew.py](scripts/crew.py).

| Responsibility | Input | Output and limit |
|---|---|---|
| Coordinator | Authorized scope, private evidence and provenance | Assignments and recorded verdicts. Cannot fabricate missing findings. |
| Release auditor | Six independent reports and their evidence | Last specialist verdict. Cannot authorize the release alone. |
| Release officer | Verified signing key and full packet | One final signature. Cannot act as a maker or a reviewer. |

## Dispatch

Claude Code discovers these [plugin subagents](https://code.claude.com/docs/en/sub-agents) under the enabled plugin's scope. Use the registered scoped name if there is a collision. On other hosts, open the linked role file and supply its body to a fresh worker with equivalent permissions. The files are role specifications there unless the host explicitly supports them. A role name gives no evidence that a worker actually ran.

Before dispatch, give the worker only the applicable brief, allowed inputs and outputs, time or attempt ceiling, stop condition and expected handoff. The [production skill](skills/live2d-pro-rig/SKILL.md) supplies technique when needed. Always flag a non-speaking design in the assignment and pass the [silent substitution](skills/live2d-pro-rig/references/acting.md#silent-performance-substitution) to every applicable role. Do not reveal expected emotions to reviewers. For other decisions attach only the selected excerpt. Keep reviewer packets separate from the production brief.

| Production question | Responsible role | Handoff |
|---|---|---|
| Which source resolves a disputed technique? | [researcher](agents/researcher.md) | Evidence, counterexample and separating test |
| Which visible relationships carry this character? | [character-analyst](agents/character-analyst.md) | Invariants, permissible variation and hypotheses |
| What is the one change worth attempting? | [art-director](agents/art-director.md) | Art brief, protected strength and rejection example |
| Where does the first failure arise? | [technical-director](agents/technical-director.md) | Local repair or replacement boundary and rollback plan |
| Is the new angle convincing as a drawing? | [illustrator](agents/illustrator.md) | Matched artwork and hidden fill |
| Does neutral survive separation? | [layer-artist](agents/layer-artist.md) | Import copy, overlay and exposure test |
| Which contour should move behind which? | [volume-artist](agents/volume-artist.md) | Aligned depth study and transferable occlusion |
| Which parent owns the turn? | [cubism-modeler](agents/cubism-modeler.md) | Editable keyforms and paired sweeps |
| Can gaze, lips and expression move independently? | [facial-rigger](agents/facial-rigger.md) | Facial control tests and edge cases |
| What happens at contact and sudden stops? | [physics-artist](agents/physics-artist.md) | Motion with and without dynamics |
| Can one line convey two different intentions? | [animator](agents/animator.md) | Coded takes, private intent mapping and interruptions |
| Does the bundle behave the same in the host? | [runtime-engineer](agents/runtime-engineer.md) | Reopened export, input trace and host proof |
| What change could disprove the suspected cause? | [revision-supervisor](agents/revision-supervisor.md) | One owner, bounded repair and regression test |

Use one writer per editable file at a time. A short visual correction might need only the illustrator and visual reviewers. The selection of production roles never removes a required review.

## Independent reviews

Each reviewer files once per unchanged cycle. Two visual findings carry to performance. The three performance findings and two visual findings carry to release, where technical QA and final audit complete the seven. The controller rechecks the original receipt, evidence hashes and declared conditions on carry. A change invalidates the affected stage and all later stages. Lock first responses before sharing other judgments. The release auditor sees the collected reports only after those independent reads. Use packet --materialize for coded views and keep the private map of view labels and snapshot file hashes. Give each initial reviewer only the media bytes under randomized labels and their neutral prompt. Keep signs of authorship, version order, cost and effort out of blinded material. Strip identifying labels from **review copies**, preserving the originals and a private mapping from evidence identifiers to sources.

| First required at | Role | Supply | Withhold before first response |
|---|---|---|---|
| visual | [aesthetic-reviewer](agents/aesthetic-reviewer.md) | Coded matched views and viewing size | Preferred answer, chronology and technical commentary |
| visual | [identity-reviewer](agents/identity-reviewer.md) | Coded views first, then designated master, protected relationships and unseen angle after the first read | Maker's reasoning, other votes and fix history |
| performance | [performance-reviewer](agents/performance-reviewer.md) | Anonymous takes, literal dialogue or identical silent event and accessible playback | Intent labels and the beat sheet |
| performance | [motion-reviewer](agents/motion-reviewer.md) | Coded takes and frame indices, then synchronized traces | Known defect list and expected failure times |
| performance | [audience-reviewer](agents/audience-reviewer.md) | Ordinary-size anonymous presentation only | Answers, diagnoses, close-ups and production history |
| release | [technical-qa](agents/technical-qa.md) | Bundle inventory, read-only logs, host replay and captures | Unrelated accounts, credentials and private tracking settings |
| release after six reviews | [release-auditor](agents/release-auditor.md) | Collected reports, binding metadata, stop state and applicable proofs | Private keys and irrelevant personal data |

For first reads, send the coded view digest and stage. Never send the raw bundle or baseline hash to a blind reader. Reviewers return findings to the coordinator. They must not write the gate decision themselves. Preserve the controller's binding fields. Fill verdict, locator, observation, preserved, regression and recommendation using the role contract. Use `pass`, `fail` or `unknown` as the verdict. A pass requires `regression` to be exactly `none` and a reasoned, location-specific observation. The playback roles must also declare playback_mode and the release auditor must declare incumbent_delta per [CONTROL.md](CONTROL.md). One release officer signs the complete final packet. It cannot establish that the review was perceptive or genuinely independent.

## Operating boundaries

- Separate the maker's writable candidate from the coordinator's vault, protected inputs and signer credentials using host permissions. A tool allowlist alone does not isolate directories. Keep reviewers in fresh contexts with only their assigned read-only material. Never ask a maker to sign off its own output.
- If the host cannot play a clip, supply a permitted playback channel or record limited coverage. Selected frames can expose a duplicate contour. They cannot establish normal-speed rhythm. An unsupported required observation remains `unknown`.
- A first impression from an AI is a simulated reading. Record real user preferences and audience observations separately. When the two compared takes are distinguishable but their intended meanings are reversed, return for revision even if all technical traces are clean.
- Example: for lip drift on a turn, isolate the head rotation with speech disabled, then test speech at a fixed angle. Ask the modeler to repair shared displacement or the facial rigger to repair the local mouth form according to the first failing case. Retest the untouched case and their combination on the same inputs.

# Production and review roles

The coordinator owns scope, assignments, costs, evidence routing and the stop state. Delegate only the work relevant to the current change. No role may lift a pause, authorize payment, change the protected baseline or publish a result. The controller and signing procedure are in [CONTROL.md](CONTROL.md) and [scripts/crew.py](scripts/crew.py).

| Responsibility | Input | Output and limit |
|---|---|---|
| Coordinator | Authorized scope, private evidence and provenance | Assignments and recorded verdicts. Cannot fabricate missing findings. |
| Release auditor | Six independent reports and their evidence | Last specialist verdict. Cannot authorize the release alone. |
| Release officer | Verified signing key and full packet | One final signature. Cannot act as a maker or a reviewer. |

## Dispatch

Claude Code discovers these [plugin subagents](https://code.claude.com/docs/en/sub-agents) under the enabled plugin's scope. Use the registered scoped name if there is a collision. On other hosts, use a fresh worker with equivalent permissions and the phase-appropriate instructions from the linked file. The files are role specifications there unless the host explicitly supports them. A role name gives no evidence that a worker actually ran.

The coordinator alone handles any authorized [research archive](skills/live2d-pro-rig/references/evidence.md#preserve-decisions-across-sessions). Reviewers and research roles work from designated extracts.

For blind reviews send only the role's **First read** section with the anonymous packet. If the host automatically loads later instructions that could prime the answer, use an isolated reader with that excerpt instead. Keep the dated response verbatim, the coded digest, actual viewing conditions and any gaps in private records. Only then release **After lock** and the authorized comparison material. A different reader cannot repair a contaminated first read by rewriting it.

For makers, agree on the input revision, first failing view, comparison that will distinguish the proposed causes and one neighboring behavior to protect. At handoff, reproduce the return sample using the actual candidate. Route a missing observation back to its owner. A rendered file or a completed assignment alone cannot clear a review.

Give each worker its task, allowed inputs and outputs, limit, stop condition and handoff. For a silent character give makers the [silent substitution](skills/live2d-pro-rig/references/acting.md#silent-performance-substitution). Blind readers initially get only the mode and neutral cues allowed by their role. Never include sample emotions, beat directions or the production brief in the first packet. After each initial response is locked, disclose only what the role needs for comparison.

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

The visual packet covers two pairs and the performance packet covers three anonymous clips, including the interruption. A project can require additional directions, hard poses, incumbent comparisons or external floors. Record a per-role checklist of those obligations and the exact supporting files or intervals, including omissions. Once the first read is locked, give the reviewer the relevant comparisons. A required comparison that is missing blocks advancement. Only the issued packet is checked for complete filename coverage by the controller. If extra evidence changes the decision, reset the affected review and update its scope.

Each reviewer files once per unchanged cycle. Two visual findings carry to performance. The three performance findings and two visual findings carry to release, where technical QA and final audit complete the seven. The controller rechecks the original receipt, evidence hashes and declared conditions on carry. A change invalidates the affected stage and all later stages. Lock first responses before sharing other judgments. The release auditor sees the collected reports only after those independent reads. Use packet --materialize for coded views and keep the private map of view labels and snapshot file hashes. Give each initial reviewer only the media bytes under randomized labels and their neutral prompt. Keep signs of authorship, version order, cost and effort out of blinded material. Remove identifying metadata from review copies before freezing. Preserve originals. Never edit materialized files.

| First required at | Role | Supply | Withhold before first response |
|---|---|---|---|
| visual | [aesthetic-reviewer](agents/aesthetic-reviewer.md) | Coded matched views and viewing size | Preferred answer, chronology and technical commentary |
| visual | [identity-reviewer](agents/identity-reviewer.md) | Both coded pairs first. Then identify the master and withheld control and disclose protected relationships | Maker's reasoning, other votes and fix history |
| performance | [performance-reviewer](agents/performance-reviewer.md) | Anonymous takes, literal dialogue or identical silent event and accessible playback | Intent labels and the beat sheet |
| performance | [motion-reviewer](agents/motion-reviewer.md) | Coded takes and frame indices, then synchronized traces | Known defect list and expected failure times |
| performance | [audience-reviewer](agents/audience-reviewer.md) | Ordinary-size anonymous presentation only | Answers, diagnoses, close-ups and production history |
| release | [technical-qa](agents/technical-qa.md) | Bundle inventory, read-only logs, host replay and captures | Unrelated accounts, credentials and private tracking settings |
| release after six reviews | [release-auditor](agents/release-auditor.md) | Collected reports, binding metadata, stop state and applicable proofs | Private keys and irrelevant personal data |

For first reads, send the coded view digest and stage. Never send the raw bundle or baseline hash to a blind reader. Reviewers return findings to the coordinator. They must not write the gate decision themselves. Preserve the controller's binding fields. Fill verdict, locator, observation, preserved, regression and recommendation using the role contract. Use `pass`, `fail` or `unknown` as the verdict. For a coded pass, cite every issued filename as a separate token and locate the observation in each. A pass requires `regression` to be exactly `none` and a reasoned, location-specific observation. The playback roles must also declare playback_mode and the release auditor must declare incumbent_delta per [CONTROL.md](CONTROL.md). One release officer signs the complete final packet. It cannot establish that the review was perceptive or genuinely independent.

## Operating boundaries

- Separate the maker's writable candidate from the coordinator's vault, protected inputs and signer credentials using host permissions. A tool allowlist alone does not isolate directories. Keep reviewers in fresh contexts with only their assigned read-only material. Never ask a maker to sign off its own output.
- If the host cannot play a clip, supply a permitted playback channel or record limited coverage. Selected frames can expose a duplicate contour. They cannot establish normal-speed rhythm. An unsupported required observation remains `unknown`.
- A first impression from an AI is a simulated reading. Record real user preferences and audience observations separately. When the two compared takes are distinguishable but their intended meanings are reversed, return for revision even if all technical traces are clean.

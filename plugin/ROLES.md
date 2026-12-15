# Route the shot

The coordinator gives each maker one falsifiable assignment and each reviewer a clean reading. Use the [production sequence](skills/live2d-pro-rig/SKILL.md) and [review controller](CONTROL.md) together. Roles are instructions. Verify which worker actually ran, under which model and tools, and what they inspected. A model alias alone proves neither execution nor independence.

## Dispatch

For production use a registered subagent or give a fresh worker the relevant card and authorized files. Blind review needs a separate context. Never load a full role card, this registry or a project history into a first read. If the host automatically loads the card, send the neutral excerpt to a fresh isolated reader instead. Treat a primed reading as diagnostic feedback.

For each maker specify the shot in plain words, input revision, owned output paths, a visible success condition, a counterexample, a behavior to preserve, allowed actions, cost bound and stopping condition. One writer per file. The coordinator reproduces the handoff in the actual build and checks that the edit appears in the final image. If no difference appears in the disputed area, return the change to its owner.

Work on a copy and preserve unrelated work and accepted sources. On an explicit clean restart, use a fresh workspace. If the client expressly allows an earlier illustration for style or design, restrict it to visual reference for the authorized artist. Draw anew. Exclude retired files from construction, including layers, rigs, prompts, settings and recipes. A role cannot purchase, upload assets, publish, unpause, change scope or sign its own work. The coordinator manages [private continuity](skills/live2d-pro-rig/references/evidence.md#preserve-decisions-across-sessions).

One production illustration can supply the rig. Draw missing surfaces on its layers. Keep static angle studies outside the model and reserve independent comparison art outside fitting. Before approval, a bounded motion rehearsal on a copy can diagnose a crossing or a failed return. Record what actually moved and whether the edit reopened. A PSD visibility test or a moving UI alone cannot demonstrate authored motion. Rehearsal grants no adoption.

| Production question | Responsible role | Handoff |
|---|---|---|
| Which source resolves a disputed technique? | [researcher](agents/researcher.md) | Evidence, counterexample and separating test |
| Which visible relationships carry this character? | [character-analyst](agents/character-analyst.md) | Invariants, permissible variation and hypotheses |
| What is the one change worth attempting? | [art-director](agents/art-director.md) | Art brief, protected strength and rejection example |
| Where does the first failure arise? | [technical-director](agents/technical-director.md) | Local repair or replacement boundary and rollback plan |
| What must the turn reveal? | [illustrator](agents/illustrator.md) | Layered master, new hidden paint and separate pose studies as needed |
| Does neutral survive separation? | [layer-artist](agents/layer-artist.md) | Import copy, overlay and exposure test |
| Which contour should move behind which? | [volume-artist](agents/volume-artist.md) | Aligned depth study and transferable occlusion |
| Which parent owns the turn? | [cubism-modeler](agents/cubism-modeler.md) | Small out-and-back turn in Cubism, then broader sweeps |
| Can gaze, lips and expression move independently? | [facial-rigger](agents/facial-rigger.md) | Facial control tests and edge cases |
| What happens at contact and sudden stops? | [physics-artist](agents/physics-artist.md) | Motion with and without dynamics |
| Can one event convey two different intentions? | [animator](agents/animator.md) | Matched takes, interruption, recovery and private intent mapping |
| Does the bundle behave the same in the host? | [runtime-engineer](agents/runtime-engineer.md) | Reopened export, input trace and host proof |
| What change could disprove the suspected cause? | [revision-supervisor](agents/revision-supervisor.md) | One owner, bounded repair and regression test |

## Independent reviews

First qualify the reader on a separate [blind exercise](skills/live2d-pro-rig/references/calibration.md) when their ability to spot defects is unverified. A reader who misses a known break may give diagnostic feedback. Replace them before relying on a formal pass. Record the channel's actual viewing capabilities. AI observations do not replace the client's preferences or human audience evidence.

| Stage | Assignment | Evidence after first impressions are locked |
|---|---|---|
| Visual | [Aesthetic reviewer](agents/aesthetic-reviewer.md) | Full-frame appeal, attention, contour and value at ordinary size |
| Visual | [Identity reviewer](agents/identity-reviewer.md) | Defining relationships across both matched pairs, the turn and its return |
| Performance | [Performance reviewer](agents/performance-reviewer.md) | Intent and residual emotion after interruption |
| Performance | [Motion reviewer](agents/motion-reviewer.md) | Complete real-time excursions plus adjacent frames and driver timing |
| Performance | [Audience reviewer](agents/audience-reviewer.md) | What an unbriefed viewer actually perceived at normal size |
| Release | [Technical QA](agents/technical-qa.md) | Exact deployment folder, requested editor, host and input evidence |
| Release | [Release auditor](agents/release-auditor.md) | Six independent reports, original first reads, findings across revisions and unresolved risks |

For visual and performance reviews, follow this order within each stage.

1. Issue only the text between `## First read` and `## After lock`, neutral viewing conditions, the blank `packet ROLE --first` and that reader's coded media. Give each visual reader five PNGs and each performance reader three clips. Withhold checklists, expected answers, defect examples, source names and other opinions.
2. Save each reader's own distinct observation per filename through `first FILE`. Preserve the original response and actual coverage. Confirm **all affected first reads** are locked before releasing any context. A missing observation stays `null` and blocks a pass.
3. Send the role's second section, second packet and relevant matched comparisons. Ask for an independent finding on every checklist item and agreed minimum, with exact files and locations. Keep prompted discoveries separate from the first read. Missing playback stays unverified.

Use seven independent reviewers in a clean cycle. Of these, only the release auditor sees the collected verdicts. A separate release officer checks the record and signs the final verified packet once. A technical pass cannot cancel a visual veto. Hold formal advancement when a protected comparison fails, coverage is incomplete or permission changes.

# Route the shot

The coordinator gives each maker one falsifiable assignment and each reviewer a clean reading. Use the [production sequence](skills/live2d-pro-rig/SKILL.md) and [review controller](CONTROL.md) together. Roles are instructions. Verify which worker actually ran, under which model and tools, and what they inspected. A model alias alone proves neither execution nor independence.

## Dispatch

For Claude Code use the registered plugin subagents. For a host without native discovery start a fresh worker with only the corresponding card and authorized files. Give blind readers **only the first-read excerpt** until the first record is sealed. Keep the review brief, calibration key, technical commentary and prior verdicts outside their context. An assignment that reveals the defect under test is a diagnostic session.

For each maker specify the shot in plain words, input revision, owned output paths, a visible success condition, a counterexample, a behavior to preserve, allowed actions, cost bound and stopping condition. One writer per file. The coordinator reproduces the handoff in the actual build and checks that the edit appears in the final image. If no difference appears in the disputed area, return the change to its owner.

Work on a copy inside the designated scope. Preserve unrelated work and the accepted source. A clean restart excludes all retired production resources, generation settings and case-specific recipes. Use general procedures and explicitly permitted new inputs. A role cannot purchase, upload assets, publish, unpause, change the agreed scope or sign its own work. The coordinator manages [private continuity](skills/live2d-pro-rig/references/evidence.md#preserve-decisions-across-sessions).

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

For each visual reader issue five coded PNGs, two pairs plus the ordered turn. For each performance reader issue three coded clips. Save one distinct observation per file through `packet ROLE --first` and `first FILE` before any answer key is disclosed. Use the second packet for located checks. An explicit JSON null records unavailable evidence and prevents a pass. Each role's additional required views, intervals and floor comparisons belong in the private assignment, including any gaps. Missing playback stays unverified.

Only the final auditor sees the collected verdicts. Use seven independent reviewers in a clean cycle. The release officer is a separate person who signs the final verified packet once. A technical pass cannot cancel a visual veto. Hold subsequent stages when a protected comparison fails, coverage is incomplete or permission changes.

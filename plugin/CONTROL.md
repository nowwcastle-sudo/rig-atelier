# Review controller

Run [crew.py](scripts/crew.py) for managed review. A [local editor rehearsal](skills/live2d-pro-rig/references/rehearsal.md) can start from a single drawing on a private copy without a vault. The controls, verdicts and release rules below apply to formal adoption. Installation or public distribution of this toolkit does not release any character.

## Before intake

Use Python 3.12+, FFmpeg and a private coordinator directory outside the repository, baseline and submission. Use independent workspaces. Makers can write only their candidate. Reviewers get only the permitted read-only evidence and a blank packet. Only the coordinator writes the vault. Without host isolation call the run a rehearsal. Do not store private keys in a vault. OpenSSH is required for signing the final release and verifying signed history.

Freeze the brief, shot, selected art, project boundary, budget, strongest allowed prior take, visible endpoint, nonnegotiable behaviors, rejection history and remaining coverage in the private record. Confirm the [reviewer qualification](skills/live2d-pro-rig/references/calibration.md) and actual playback capabilities. Do not disclose the private expected answers. Use the [roles](ROLES.md) to assign distinct reviewers and a different final officer.

A baseline contains `control.png` and `held-control.png`. The first is the selected drawing. The second must be an independent, verified reference at the corresponding unseen pose. Check likeness, camera, tilt, framing, scale, expression and gaze before using a pair. A guide able to resolve occlusion can still be inadequate for identity. Keep that case in diagnosis. Never fit the reserve or substitute the candidate for it.

## Evidence by stage

| Stage | Files included in the submission | New decisions |
|---|---|---|
| visual | Both controls, `candidate.png`, `held-out.png`, `turn.png`, `visual.json` | Two independent visual reviews |
| performance | All prior files unchanged, plus `take-a.mp4`, `take-b.mp4`, `return.mp4`, `performance.json` | Three independent readings of the entire set |
| release | All prior files unchanged, plus `runtime.json`, one model descriptor under `delivery/` and all its referenced assets, editable scene or source inventory and replay evidence | Technical QA, release auditor, officer signature |

Match dimensions within each view pair. Prepare [the turn sheet](skills/live2d-pro-rig/references/review.md#build-the-turn-sheet) as a distinct, ordered image. Verify an actual intermediate, extreme and return at readable size. Distinct pixels do not prove this coverage. Provide the prior best for a revision and verify any additional agreed criteria separately.

The three UTF-8 JSON records use descriptive strings. Replace the examples with observed conditions and identify any supplementary evidence by revision or digest in the relevant scope.

~~~json
{"master":"selected reference revision A","camera":"fixed eye level","crop":"head and collar at native size","lighting":"fixed key light","pose":"rest, withheld oblique and both directions with return","criteria":"keep the narrow smile and continuous crown through the turn"}
~~~

~~~json
{"mode":"silent","event":"a listener hesitates","playback":"native presentation rate and size","timing":"same uninterrupted duration","inputs":"same attention cue","criteria":"distinguish the two private intentions and a return without reset"}
~~~

~~~json
{"host":"tested app and loaded revision","input":"recorded controls and live override","reopen":"clean copy and exact source verification","interruption":"first and last affected samples and recovery"}
~~~

In spoken mode both primary takes require decodable audio for the same line. Mute the first playback for an unprompted visual read. In silent mode use the same physical cue. Include a real interruption and recovery in the third clip. FFmpeg verifies decoding and distinct content. Inspect rhythm, continuity and intent in a playback-capable channel. Never replace that decision with an analysis of frame samples.

On a new delivery the controller compares referenced assets, expressions, motions, display IDs and root fades to the incumbent when applicable. An intentional removal requires an exact identifier and reason in the optional `retirements` object in runtime.json. A reason cannot waive regression of a protected quality.

## Prepare a vault

Run these PowerShell examples from the plugin folder with paths to private data. Define external paths for each variable before running. Always use fresh output names. The policy maps seven unique actor IDs to roles. IDs start with a lowercase ASCII letter and may contain lowercase letters, digits or hyphens up to 64 characters. Record actual identities and session provenance separately. Makers, reviewers and officer may not overlap.

~~~json
{"roles":{"aesthetic-reviewer":"r1","identity-reviewer":"r2","performance-reviewer":"r3","motion-reviewer":"r4","audience-reviewer":"r5","technical-qa":"r6","release-auditor":"r7"}}
~~~

~~~powershell
$crew = 'scripts/crew.py'
python -B $crew --vault $vault init --policy $policy --baseline $baseline
python -B $crew --vault $vault status
python -B $crew --vault $vault submit --stage visual --files $submission --maker artist --method projected-contour --change "continuous outer shape" --preserve "half lid and small smile" --limit "one proof and its mirror"
~~~

Repeat `--maker` for each maker. The method tracks a causal approach across cosmetic revisions. The limit records a real bound the coordinator monitors. Keep `--preserve` stable through a cycle. Use `status` to identify the eligible stage, issued ID, first locks, verdicts, missing reviews and any pause. A successful import can record a veto.

## Lock the first read

For each new visual or performance role use a fresh directory and blank JSON path. The following commands illustrate one assignment. Run each command only after completing its preceding step.

~~~powershell
python -B $crew --vault $vault packet identity-reviewer --first --out $first --materialize $codedViews
~~~

Send only the matching neutral first-read prompt, generated first packet and materialized files. Verify the coded digest and actual reader. Fill each value in `reads` with the reader's specific observation at that filename. The object must retain every issued key. Blank text and recycled observations are invalid. Use JSON null for an explicit gap. Keep actor, role, id and view unchanged. Record the unedited response, timestamp, conditions and coverage. Do not disclose the expected intention or prior defects.

~~~powershell
python -B $crew --vault $vault first $first
python -B $crew --vault $vault status
~~~

Verify the role in `pending.first_locked`. The controller checks the individual lock. The coordinator enforces the group order. Wait until every affected reader's first response is sealed before disclosing context. A lock is immutable for the current submission. Resolve a contaminated read as a gap and reissue a fresh assignment on a new submission. The controller cannot determine whether someone actually watched, leaked information or wrote the observations themselves.

## Record the second read

~~~powershell
python -B $crew --vault $vault packet identity-reviewer --out $report
~~~

Leave all bindings, including the `first` digest, unchanged. Provide only the matched references and brief relevant to this reviewer. The first read is already stored. The new observation must explain the comparison, including any disagreement with the first impression.

| Field | Required content |
|---|---|
| verdict | pass, fail or unknown |
| locator | Every issued filename as an exact token with a region or interval on pass. On a hold cite the material actually seen |
| observation | What changed and which comparison supports it |
| preserved | One protected quality still visible |
| regression | Exactly none for a pass. Otherwise the specific loss or coverage gap |
| recommendation | One test that can resolve the finding or expose a regression |
| checks | One distinct located observation per generated key, with an exact issued filename in each non-null value |

Visual checks are `silhouette_appeal`, `intermediate_turn`, `identity`, and `visible_handoff`. Cite the coded turn sheet for both intermediate turn and visible handoff. Acting checks are `interruption_recovery`, `unintended_jumps` and `character_intent`. Cite the coded return clip for interruption and recovery. A pass requires both primary coded filenames in `character_intent`. A blank template, repeated sentence under changed filenames, or substituted file cannot support a pass. Use JSON null for a missing check. A missing first observation or check permits only fail or unknown.

For acting roles set `playback_mode` to `human-realtime` or `verified-video-host` only if the reviewer actually observed all three at normal speed. Otherwise use `unverified` and withhold a pass. An inaccessible comparison is unknown. A proven defect is fail even if additional evidence is missing.

~~~powershell
python -B $crew --vault $vault review $report
python -B $crew --vault $vault status
~~~

Run `advance` without keys only when all required new visual or performance verdicts pass. Submit the next stage preserving the original media, JSON records and preservation terms. The controller carries decisions only inside the same active cycle when the entire relevant scope still matches. A changed turn sheet invalidates visual. Changing any clip requires all three readers to review the entire set again.

## One final signature

~~~powershell
python $crew --vault $vault bind --signer officer --public-key $officerPublicKey
~~~

The key is pinned once per vault. The officer must be distinct from makers and the seven reviewers. Retain the public-key fingerprint independently. Submit the release bundle and import the technical-qa report alongside the five carried findings. Set `$auditCopy` to a fresh JSON path outside the vault and export the private dossier.

~~~powershell
python $crew --vault $vault dossier --out $auditCopy
~~~

This exposes scope, original filenames, mappings, recorded reviews and prior decisions. Give the copy, its first_reads records, and read-only evidence to the auditor in a separate context. Never send it to blind reviewers. Import the release-auditor report last. Missing, failed or unknown findings block the release packet. The final auditor checks all prior reviews and their mapping. When complete, export the packet.

~~~powershell
python $crew --vault $vault seal --out $seal
~~~

Confirm the command succeeded before using the packet. The designated officer must independently check the frozen bundle, source identity, scope, expected public key, report provenance, actual media, findings and history. Reproduce the packet from a trusted copy of the controller state. Only the officer runs the following signing command with their own approved key. Never transfer the secret to the coordinator.

~~~powershell
ssh-keygen -Y sign -f $approvedSigner -n live2d-review-v1 $seal
~~~

Return only the packet and signature for the coordinator to verify with these commands.

~~~powershell
python $crew --vault $vault advance --seal $seal --signature "$seal.sig"
python $crew --vault $vault status
~~~

The signature covers the exact packet bytes, binding the bundle digest, project, submission, prior best, brief, policy, all locked findings and history. A successful transition changes only the vault's best pointer. External publication remains a separate decision. The implementation cannot stop an administrator who controls the vault and its trusted configuration. Use an independently protected key and verify the expected fingerprint outside the vault.

## Holds and recovery

Check `status` before choosing one action. Status is a lock-free read of the last committed state. If `busy` is true, wait for the writer and read again. For a stranded `.busy` verify its owner PID and UTC start, confirm no controller is running and preserve state before clearing the marker.

| Situation | Action using `python $crew --vault $vault` |
|---|---|
| User stops work | `pause`. Separately stop and verify any other jobs. Only an explicit resumption instruction permits `resume --reason "recorded direction"`. Export a fresh seal after resuming. |
| Current submission fails or lacks evidence | `reject --reason "first observed failure or gap"` archives the immutable receipts and adds one strike. Submit fresh evidence at the same stage if earlier approvals still match. |
| Only performance clips or acting conditions changed | With no active job and a valid visual approval in the current cycle, use `restart --stage performance --reason "new timing"`. This preserves both visual pairs and the turn sheet. |
| Previously approved visual material, visual criteria or protected scope changed | With no active job, use `restart --stage visual --reason "revised comparison"`. Use a new vault for a changed anchor. |
| Starting a revision after complete | Restart at visual. The last signed best and history remain intact. |
| An open job predates locked first readings, even if all filenames were cited | With a pending older submission, use `upgrade` to archive it without a creative strike and reissue from visual. Resolve an existing fail or unknown through rejection first. With no pending submission and an older active approval, use `restart --stage visual --reason "<why>"`. Keep completed signed history intact. |

Never edit a receipt. Resolve an active job before restarting. A restart retains method strikes. Two rejections retire that method, including its identical rejected snapshots under another label. Keep the same method ID through seed and cosmetic changes. When a changed control requires a new vault, link the previous decisions in the private project record. The controller counts only within its own vault. The coordinator enforces the cumulative stop across them. Restore damaged snapshots only from an exact backup.

A process exit of 0 describes only the command requested. An accepted fail receipt is still a veto. A blocked operation exits nonzero. Confirm the stage, pending ID, verdicts and current best via status.

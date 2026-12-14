# Review controller

Use this when preparing a formal advance. Editing and diagnosis can run offline without a controller. The [role map](ROLES.md) names who makes, inspects and signs off. The [skill](skills/live2d-pro-rig/SKILL.md) explains what to inspect. Never confuse a signed report with a measurement of beauty.

## Scope and responsibilities

For a release candidate budget space for a complete snapshot per distinct submission and transient copies. Avoid bundling large working files when a signed local checksum inventory is enough. After a rejected submission the snapshot stays in history for audit. No automatic pruning runs.

Before a submission, record the permitted action, shot, strongest take, protected qualities, rejected approaches, unknowns, ceiling and stop conditions in the project's own private record. The coordinator verifies actual authority and cost and stores the resulting decision. A pause overrides all queued work. Neither a valid packet nor a completed stage permits purchases, uploads, publication or another production job.

Use Python 3.12+ and FFmpeg. Bind an Ed25519 public key. Use OpenSSH to sign the final packet and verify signatures. Once a release has been signed, history checks such as `status` and `dossier` also need verification support. Use a private controller directory outside the repo, baseline and submissions. Give the coordinator exclusive write access to that directory. Makers have only candidate workspaces. Each reviewer sees only their assigned material and returns a finding. The coordinator checks the origin of each report before import. A single release officer signs the final evidence and verdict bundle. No agent needs access to a signing secret. Do not commit policy, key material, packets, logs, review clips or model files.

The controller enforces its own transitions. It cannot stop a separate Cubism job, keep an administrator from editing state, verify a human identity, make independent opinions out of one person or know what was actually watched. Enforce workspace separation at the host. If that is unavailable, call it a rehearsal. The controller will never change the source model or publish a repository.

## Review sequence

The clean path needs seven independent assessments (two, three, two). Include any designated quality floor, visible endpoint and distinguishing behavior in the applicable criteria. Keep answer keys private. A change to the comparison criteria changes the scope digest. The coordinator assembles evidence, the release auditor judges the review record, and a different officer verifies and signs that record.

| Stage | Add to a private submission folder | Required reviews |
|---|---|---|
| visual | control.png vs candidate.png, held-control.png vs held-out.png. Match yaw, crop, gaze and scale within each pair. Exclude the second view from fitting. | aesthetic-reviewer, identity-reviewer |
| performance | The same stills plus take-a.mp4 and take-b.mp4 with the same line (or the same physical event for silent characters) and contrasting intent, and return.mp4 showing interruption and recovery | performance-reviewer, motion-reviewer, audience-reviewer |
| release | Preserve the stills and clips. Add runtime.json and delivery/ containing one `<name>.model3.json` descriptor and its referenced files | technical-qa, then release-auditor |

Every submission contains visual.json. Starting at performance, include performance.json as well. Keep the files byte-identical in later submissions whenever the conditions are unchanged. Each value is a required descriptive string. Use the real conditions, not this illustration.

~~~json
{"master":"approved concept revision B","camera":"fixed reference camera","crop":"chest up 720p","lighting":"warm front","pose":"eye level and held yaw 18","criteria":"preserve the drooping lid and smile"}
~~~

~~~json
{"mode":"silent","event":"notice a familiar visitor","playback":"native 60 fps","timing":"same six second beat","inputs":"matched silent gaze cue","criteria":"distinguish guarded from delighted"}
~~~

Set performance.json mode to spoken or silent. A spoken pair must each carry a decodable audio stream. The controller verifies stream presence and decoding, not audibility, speech alignment or emotional intent. For a nonverbal character use silent and evaluate attention transfer at the same physical event.

A new cycle begins at visual. The first approval locks both still pairs, the visual conditions and the text of --preserve. The next approval also locks the three clips and the acting conditions. Reuse is valid only within this cycle with the same baseline, project, policy and matching scope digests. Changed camera, master, reference, criteria or playback must be described honestly. A fresh cycle cannot borrow the last cycle's reviews. If protected master art changes, initialize a new vault. Never hide a change by keeping obsolete condition metadata.

Include the editable scene or a checksum inventory of all source inputs in the bundle. Anything outside the snapshot has no integrity guarantee. The baseline contains the original art in control.png and an independently accepted drawing or verified separate view in held-control.png. Before intake, check that each control can answer the assigned question. A sculpture can establish which surface occludes another while leaving character likeness untested. When pose, gaze or expression cannot be matched for a required comparison, use the guide for diagnosis and keep formal intake open. Never substitute the candidate or an invented angle.

For the first build the brief defines the intended performance. For subsequent releases also supply the incumbent under the same conditions. The strongest take may change while the original anchor stays fixed. The runtime record must describe host, input, reopen and interruption as four nonempty strings. Include the actual replay evidence. FFmpeg checks full video decode, distinct frames and takes, and paired image dimensions. Check timing, shot coverage, audio and acting with a playback-capable independent evaluator. A text-only role may inspect provenance and decoded frames, never certify motion from them. Do not expand a reviewer's shell permissions to work around a missing player.

If there is a previous runtime in the incumbent, submission compares declared and present assets, expressions, motions, display IDs and root fades. Missing items block release intake. For a deliberate removal, add a retirements object to runtime.json with each exact reported identifier as a key and a nonempty reason as its value. This exception is part of the frozen bundle. The final auditor must withhold a pass for a loss of a protected quality even if it has a written justification. A restart after complete keeps the last signed best and the original controls.

Before first impressions, shuffle candidate order and give reviewers neutral labels. Keep the mapping, expected intentions and author details away from them. Log each independent first read before showing intent. Compare with previous best, report any loss precisely. Expose collected reviews only to the final auditor. Never fabricate an independent signer when a role is missing.

Here is a sample runtime record.

~~~json
{
  "host": "Test player, matching model revision and viewport",
  "input": "Same recorded controls, sampled at 60 Hz",
  "reopen": "Clean folder import, compared held view and first talk",
  "interruption": "Canceled mid-reaction and recovered gaze at frame 42",
  "retirements": {}
}
~~~

Record real observations. Do not submit the example. The host record and reviewed media do not replace project-level permission checks.

## Local review without keys

The private policy.json maps seven different authorized reviewers to the seven roles. Reviewer IDs use 1–64 characters beginning with a lowercase ASCII letter and continuing with lowercase letters, digits or hyphens. These illustrative IDs must represent actual distinct reviewers or isolated sessions with recorded provenance. An alias does not verify independence. Store a private record of each actual session and coverage. Missing review means hold. The coordinator records first reads before disclosing reference labels. Contributors cannot also be reviewers.

~~~json
{"roles":{"aesthetic-reviewer":"r1","identity-reviewer":"r2","performance-reviewer":"r3","motion-reviewer":"r4","audience-reviewer":"r5","technical-qa":"r6","release-auditor":"r7"}}
~~~

From the plugin directory, use PowerShell 7 for the examples. Set $vault to a new private directory, $baseline to the two controls, $policy to the reviewer map, $submission to the evidence directory, $report and $seal to new JSON paths and $codedViews to an unused directory. Bind using $officerPublicKey, the path to the authorized OpenSSH public .pub file. The officer alone supplies $approvedSigner to ssh-keygen. Both packet and seal support --out for shell-independent UTF-8 output. Paths under the vault are controller-only. Use one active coordinator per vault.

~~~powershell
$crew = 'scripts/crew.py'
python $crew --vault $vault init --policy $policy --baseline $baseline
python $crew --vault $vault status
python $crew --vault $vault submit --stage visual --files $submission --maker artist --method lid-curve --change "upper lid arc" --preserve "half-lid gaze" --limit "one pair"
python $crew --vault $vault packet identity-reviewer --out $report --materialize $codedViews
~~~

Use an isolated review workspace. The optional --materialize for visual and acting roles exports only randomized front/angle pairs or coded takes. Keep the report path outside that folder. The private coordinator retains the assignment map under job.views in state.json. Share only the coded views, the packet and an appropriate role brief. File content and embedded metadata may reveal identity. Sanitize review copies before freezing and assess contamination explicitly. Use --out to write a new UTF-8 packet without shell redirection. Never accept a report from a partial export.

Use --method as a stable approach ID across revisions, --change for the one intervention, --preserve for its protected quality and --limit for the explicit bound monitored by the coordinator. The bound is recorded, not a running cost meter. Repeat --maker for each contributor. Submit at the stage returned by status. The vault saves a content-addressed copy. A changed working file will not change that copy. The pending bundle in status is the reviewed object under objects/. Blind packets expose a random submission ID, project, role, actor, stage and the digest of coded names and their media hashes. They omit guessable source mappings, the original bundle, prior best and brief digests. The private record and final seal link these to the reviewed files. The brief identifies the scope recorded by the coordinator. Do not edit those fields.

### Two reads, one recorded verdict

Return a packet with missing files or inconsistent binding data to the coordinator before intake. If a valid packet cannot be fully observed, keep the actual coverage and any known defect. Record a demonstrated failure as `fail` and an unresolved required observation as `unknown`. Neither can advance.

1. Distribute only the relevant coded evidence and neutral prompt. Ask for a private, timestamped first impression with coded filenames and frame intervals before showing the expected intent. Keep it with the session provenance outside the reviewer's view. An identity reviewer can then see which drawing is the master. The final auditor gets the private mapping only after the first responses are locked.
2. Disclose only the intended comparison needed to judge that role. Preserve the original observation verbatim in the observation field before appending the second read. A missing or contaminated first read cannot support a pass. For a coded pass put every issued filename in `locator` as its own token, each followed by a region or interval. The coordinator collects the response without rewriting its verdict. Order and actual exposure are a human / host obligation.
3. The controller generates the project and submission identifiers and hashes the intent into the internal brief. Do not type these values manually. Edit only the six fields below and applicable role-specific fields in the generated packet. This partial example must be merged into the packet, never imported by itself.

~~~json
{
  "verdict": "fail",
  "locator": "angle-01abcde23456.png, far eye",
  "observation": "First read: looking away. After comparison: doubled iris edge.",
  "preserved": "Jaw length and near eye stayed consistent",
  "regression": "Second iris contour",
  "recommendation": "Check mask against lid at same yaw"
}
~~~

Fill verdict with pass, fail or unknown. Supply locator (file and frame or region), observation, preserved, regression and recommendation. The controller rejects a coded pass unless locator contains every issued filename. A repeated name cannot stand in for a missing view. A fail or unknown may cite the material seen before stopping. The coordinator checks each named location against the actual observation. A list alone proves no inspection. Use exactly none as the regression only on a clean pass. For fail or unknown name the loss or coverage gap in regression. Use specific findings with letters or digits. Empty text, punctuation alone and placeholders such as tbd, unknown or n/a are rejected. For performance-reviewer, audience-reviewer and motion-reviewer, also set playback_mode to human-realtime or verified-video-host only when the evaluator actually saw normal-speed playback. Otherwise leave it unverified and withhold a pass. An agent limited to still-image reads needs a separate capable evaluator. For release-auditor use incumbent_delta of initial on first adoption or improves on subsequent adoptions. A tie or regression blocks replacement. The coordinator checks that the findings refer to the inspected material. Store the report as UTF-8 and preserve all packet fields. Reviewers have no direct write access to the vault. Local review provenance is procedural, not cryptographic.

~~~powershell
python $crew --vault $vault review $report
~~~

Request fresh packets only for the roles first required at the current stage. Run `python $crew --vault $vault advance` for local visual and performance decisions. Each new stage binds its own bundle and revalidates the evidence and pass records carried from earlier stages. Check carried_roles in status. A changed visual must return to visual. A changed clip must repeat its performance review. To prevent profile changes mid-review, bind the release officer's public key without an active submission, before submitting release.

## One final signature

~~~powershell
python $crew --vault $vault bind --signer officer --public-key $officerPublicKey
~~~

The key is pinned once per vault. The officer must be distinct from makers and the seven reviewers. Retain the public-key fingerprint independently. Submit the release bundle and import the technical-qa report alongside the five carried findings. Set `$auditCopy` to a fresh JSON path outside the vault and export the private dossier.

~~~powershell
python $crew --vault $vault dossier --out $auditCopy
~~~

This exposes scope, original filenames, mappings, recorded reviews and prior decisions. Give the copy and read-only evidence to the auditor in a separate context. Never send it to blind reviewers. Import the release-auditor report last. Missing, failed or unknown findings block the release packet. The final auditor checks all prior reviews and their mapping. When complete, export the packet.

~~~powershell
python $crew --vault $vault seal --out $seal
~~~

Confirm the command succeeded before using the packet. The designated officer must independently check the frozen bundle, source identity, scope, expected public key, report provenance, actual media, findings and history. Reproduce the packet from a trusted copy of the controller state. Only the officer runs the following signing command with their own approved key. Never transfer the secret to the coordinator.

~~~powershell
ssh-keygen -Y sign -f $approvedSigner -n live2d-review-v1 $seal
~~~

Return only the packet and its signature. The coordinator runs:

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
| Only performance clips or acting conditions changed | With no active job and a valid visual approval in the current cycle, use `restart --stage performance --reason "new timing"`. This preserves the visual pair. |
| Previously approved visual material, visual criteria or protected scope changed | With no active job, use `restart --stage visual --reason "revised comparison"`. Use a new vault for a changed anchor. |
| Starting a revision after complete | Restart at visual. The last signed best and history remain intact. |
| A packet or prior approval predates complete filename coverage | With a pending older submission, use `upgrade` to archive it without a creative strike and reissue from visual. Resolve an existing fail or unknown through rejection first. With no pending submission and an older active approval, use `restart --stage visual --reason "<why>"`. Keep completed signed history intact. |

Never edit a receipt. Resolve an active job before restarting. A restart retains method strikes. Two rejections retire that method, including its identical rejected snapshots under another label. Keep the same method ID through seed and cosmetic changes. When a changed control requires a new vault, link the previous decisions in the private project record. The controller counts only within its own vault. The coordinator enforces the cumulative stop across them. Restore damaged snapshots only from an exact backup.

A process exit of 0 describes only the command requested. An accepted fail receipt is still a veto. A blocked operation exits nonzero. Confirm the stage, pending ID, verdicts and current best via status.

# Review controller

Use this when preparing a formal advance. Editing and diagnosis can run offline without a controller. The [role map](ROLES.md) names who makes, inspects and signs off. The [skill](skills/live2d-pro-rig/SKILL.md) explains what to inspect. Never confuse a signed report with a measurement of beauty.

## Scope and responsibilities

For a release candidate budget space for a complete snapshot per distinct submission and transient copies. Avoid bundling large working files when a signed local checksum inventory is enough. After a rejected submission the snapshot stays in history for audit. No automatic pruning runs.

Before a submission, record the permitted action, shot, strongest take, protected qualities, rejected approaches, unknowns, ceiling and stop conditions in the project's own private record. The coordinator verifies actual authority and cost and stores the resulting decision. A pause overrides all queued work. Neither a valid packet nor a completed stage permits purchases, uploads, publication or another production job.

Use Python 3.12+ and FFmpeg. Only final sign-off requires OpenSSH with Ed25519 signature support. Use a private controller directory outside the repo, baseline and submissions. Give the coordinator exclusive write access to that directory. Makers have only candidate workspaces. Each reviewer sees only their assigned material and returns a finding. The coordinator checks the origin of each report before import. A single release officer signs the final evidence and verdict bundle. No agent needs access to a signing secret. Do not commit policy, key material, packets, logs, review clips or model files.

The controller enforces its own transitions. It cannot stop a separate Cubism job, keep an administrator from editing state, verify a human identity, make independent opinions out of one person or know what was actually watched. Enforce workspace separation at the host. If that is unavailable, call it a rehearsal. The controller will never change the source model or publish a repository.

## Review sequence

The clean path needs seven independent assessments (two, three, two). The coordinator assembles evidence, the release auditor judges the review record, and a different officer verifies and signs that record.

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

Include the actual editable scene or a local checksum inventory of all source inputs in the bundle. Anything outside the snapshot has no integrity guarantee. The baseline directory must include control.png and held-control.png. Use the original art for the anchor. For a first build with no previous take, the brief defines the intended performance. Obtain an independently accepted drawing of the held-out angle or a separate verified view before formal comparison. Do not substitute the candidate or an invented angle. If only a front drawing exists, continue local exploration and record the gap. For subsequent releases provide the incumbent at the same conditions in addition to the two fixed controls. The protected best may later change, but the anchor remains fixed. For a new anchor, start a distinct project. The runtime record must describe host, input, reopen and interruption as four nonempty strings. Include the actual replay evidence. FFmpeg decodes the video stream through the end of the file and requires at least two distinct decoded frames per clip, different takes and matched pixel dimensions within still pairs. A valid decode cannot prove timing, completeness of the intended shot, audio parity or acting quality. Check these with a playback-capable independent evaluator. A text-only role may inspect provenance and decoded frames, never certify motion from them. Do not expand a reviewer's shell permissions to work around a missing player.

If there is a previous runtime in the incumbent, submission compares declared and present assets, expressions, motions, display IDs and root fades. Missing items block release intake. For a deliberate removal, add a retirements object to runtime.json with each exact reported identifier as a key and a nonempty reason as its value. This exception is part of the frozen bundle. The final auditor must withhold a pass for a loss of a protected quality even if it has a written justification. A restart after complete keeps the last signed best and the original controls.

Before first impressions, shuffle candidate order and give reviewers neutral labels. Keep the mapping, expected intentions and author details away from them. Log each independent first read before showing intent. Compare with previous best, report any loss precisely. Expose collected reviews only to the final auditor. Never fabricate an independent signer when a role is missing.

For example, a release record might contain:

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

Set $codedViews to an unused directory in an isolated review workspace. The optional --materialize for visual and acting roles exports only randomized front/angle pairs or coded takes. Keep the report path outside that folder. The private coordinator retains the assignment map under job.views in state.json. Share only the coded views, the packet and an appropriate role brief. Identify the master for the identity reviewer without disclosing which variant is newer. File content and embedded metadata may reveal identity. Sanitize review copies before freezing and assess contamination explicitly. Use --out to write a new UTF-8 packet without shell redirection. Never accept a report from a partial export.

Use --method as a stable approach ID across revisions, --change for the one intervention, --preserve for its protected quality and --limit for the explicit bound monitored by the coordinator. The bound is recorded, not a running cost meter. Repeat --maker for each contributor. Submit at the stage returned by status. The vault saves a content-addressed copy. A changed working file will not change that copy. The pending bundle in status is the reviewed object under objects/. Blind packets expose a random submission ID, project, role, actor, stage and the digest of coded names and their media hashes. They omit guessable source mappings, the original bundle, prior best and brief digests. The private record and final seal link these to the reviewed files. For submissions still pending from a build without coded views, use the upgrade command and submit a fresh packet. This preserves the previous attempt without counting migration as an artistic rejection. Existing signed decisions retain their original verification format. The brief identifies the scope recorded by the coordinator. Do not edit those fields.

### Two reads, one recorded verdict

1. Distribute only the relevant coded evidence and neutral prompt. Ask for a private, timestamped first impression with coded filenames and frame intervals before showing the expected intent. Keep it with the session provenance outside the reviewer's view. An identity reviewer can then see which drawing is the master. The final auditor gets the private mapping only after the first responses are locked.
2. Disclose only the intended comparison needed to judge that role. Preserve the original observation verbatim in the observation field before appending the second read. A missing or contaminated first read cannot support a pass. Use the coded filename in locator. The coordinator collects the response without rewriting its verdict. Order and actual exposure are a human / host obligation.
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

Fill verdict with pass, fail or unknown. Supply locator (file and frame or region), observation, preserved, regression and recommendation. A pass on a coded view must cite an issued filename in locator. Use exactly none as the regression only on a clean pass. For fail or unknown name the loss or coverage gap in regression. The controller rejects empty or placeholder findings. Do not use question marks alone, tbd, todo, pass, unknown, none, n/a, ok or an ellipsis as findings. For performance-reviewer, audience-reviewer and motion-reviewer, also set playback_mode to human-realtime or verified-video-host only when the evaluator actually saw normal-speed playback. Otherwise leave it unverified and withhold a pass. An agent limited to still-image reads needs a separate capable evaluator. For release-auditor use incumbent_delta of initial on first adoption or improves on subsequent adoptions. A tie or regression blocks replacement. The coordinator checks that the findings refer to the inspected material. A tie with the incumbent is insufficient for replacement. Store the report as UTF-8 and preserve all packet fields. Reviewers have no direct write access to the vault. Local review provenance is procedural, not cryptographic.

~~~powershell
python $crew --vault $vault review $report
~~~

Repeat packet and review for every required role before advance. Run `python $crew --vault $vault advance` for local visual and performance decisions. Each new stage binds its own bundle and revalidates the evidence and pass records carried from earlier stages. Check carried_roles in status. A changed visual must return to visual. A changed clip must repeat its performance review. To prevent profile changes mid-review, bind the release officer's public key without an active submission, before submitting release.

## One final signature

~~~powershell
python $crew --vault $vault bind --signer officer --public-key $officerPublicKey
~~~

The key is pinned once per vault. The officer must be distinct from makers and the seven reviewers. Retain the public-key fingerprint independently. Submit the release bundle and import the technical-qa report alongside the five carried findings. Now export a private audit copy to a new path outside the vault:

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

~~~powershell
python $crew --vault $vault pause
python $crew --vault $vault status
python $crew --vault $vault resume --reason "explicit project instruction recorded"
python $crew --vault $vault reject --reason "far lid doubles at the first turn"
python $crew --vault $vault restart --reason "the approved silhouette must change"
~~~

These commands describe separate decisions. On pause, also halt and verify any other jobs separately. Only resume after an actual instruction. A fail or unknown holds the submission. A recorded receipt cannot be replaced. Reject before changing the sample. Reject clears the active job, stays on the same stage and counts one failure for that method. Record the repair and submit fresh evidence. If a correction changes previously accepted stills or clips, use restart after rejection to re-enter visual. Use restart after complete for the next revision. Neither case resets strike counts. Two rejections retire the method ID. An identical retired snapshot cannot be relabeled. Keep the same ID across name, seed and parameter changes for the same cause. Only a coordinator can recognize a renamed approach with different bytes. Restart defaults to visual while retaining the prior best, history and failure counts. If only a clip or performance condition changed, use restart --stage performance --reason "new timing" to keep the current cycle’s visual pair. If an old vault has no cycle record, restart at visual. A lock-free status query reads the last committed state. If busy is true, this may predate a current change. An interrupted controller may leave .busy. Verify that no controller is running and preserve state before removing a stale owner.json and clearing that lock directory. The marker records the local PID and UTC start time. A pause and resume invalidates any unaccepted final signature, so export a new packet after resumption. Repair a damaged snapshot from an exact backup, never by editing a receipt.

A process exit of 0 describes only the command requested. An accepted fail receipt is still a veto. A blocked operation exits nonzero. Confirm the stage, pending ID, verdicts and current best via status.

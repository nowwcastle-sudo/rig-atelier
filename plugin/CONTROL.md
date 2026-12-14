# Review controller

Use this when preparing a formal advance. Editing and diagnosis can run offline without a controller. The [role map](ROLES.md) names who makes, inspects and signs off. The [skill](skills/live2d-pro-rig/SKILL.md) explains what to inspect. Never confuse a signed report with a measurement of beauty.

## Scope and responsibilities

Before a submission, record the permitted action, shot, strongest take, protected qualities, rejected approaches, unknowns, ceiling and stop conditions in the project's own private record. The coordinator verifies actual authority and cost and stores the resulting decision. A pause overrides all queued work. Neither a valid packet nor a completed stage permits purchases, uploads, publication or another production job.

Use Python 3.12+ and FFmpeg. Only final sign-off requires OpenSSH with Ed25519 signature support. Use a private controller directory outside the repo, baseline and submissions. Give the coordinator exclusive write access to that directory. Makers have only candidate workspaces. Each reviewer sees only their assigned material and returns a finding. The coordinator checks the origin of each report before import. A single release officer signs the final evidence and verdict bundle. No agent needs access to a signing secret. Do not commit policy, key material, packets, logs, review clips or model files.

The controller enforces its own transitions. It cannot stop a separate Cubism job, keep an administrator from editing state, verify a human identity, make independent opinions out of one person or know what was actually watched. Enforce workspace separation at the host. If that is unavailable, call it a rehearsal. The controller will never change the source model or publish a repository.

## Review sequence

| Stage | Add to a private submission folder | Required reviews |
|---|---|---|
| visual | control.png vs candidate.png, held-control.png vs held-out.png. Match yaw, crop, gaze and scale within each pair. Exclude the second view from fitting. | aesthetic-reviewer, identity-reviewer |
| performance | The same stills plus take-a.mp4 and take-b.mp4 with the same line (or the same physical event for silent characters) and contrasting intent, and return.mp4 showing interruption and recovery | Visual pair plus performance-reviewer, motion-reviewer, audience-reviewer |
| release | Preserve the stills and clips. Add runtime.json and delivery/ containing one model3.json descriptor and its referenced files | All five plus technical-qa, then release-auditor |

Include the actual editable scene or a local checksum inventory of all source inputs in the bundle. Anything outside the snapshot has no integrity guarantee. The baseline directory must include control.png and held-control.png. Use the original art for the anchor. For a first build with no previous take, the brief defines the intended performance. Obtain an independently accepted drawing of the held-out angle or a separate verified view before formal comparison. Do not substitute the candidate or an invented angle. If only a front drawing exists, continue local exploration and record the gap. For subsequent releases provide the incumbent at the same conditions in addition to the two fixed controls. The protected best may later change, but the anchor remains fixed. For a new anchor, start a distinct project. The runtime record must describe host, input, reopen and interruption as four nonempty strings. Include the actual replay evidence. Header checks and decoding the start of a clip cannot judge its full duration.

Before first impressions, shuffle candidate order and give reviewers neutral labels. Keep the mapping, expected intentions and author details away from them. Log each independent first read before showing intent. Compare with previous best, report any loss precisely. Expose collected reviews only to the final auditor. Never fabricate an independent signer when a role is missing.

## Local review without keys

The private policy.json maps seven different authorized reviewers to the seven roles. These illustrative IDs must represent actual distinct reviewers or isolated sessions with recorded provenance. An alias does not verify independence. Store a private record of each actual session and coverage. Missing review means hold. The coordinator records first reads before disclosing reference labels. Contributors cannot also be reviewers.

~~~json
{"roles":{"aesthetic-reviewer":"r1","identity-reviewer":"r2","performance-reviewer":"r3","motion-reviewer":"r4","audience-reviewer":"r5","technical-qa":"r6","release-auditor":"r7"}}
~~~

From the plugin directory, the following PowerShell example assumes project-local private paths supplied by the operator. Paths under the vault are controller-only. Use one active coordinator per vault.

~~~powershell
$crew = 'scripts/crew.py'
python $crew --vault $vault init --policy $policy --baseline $baseline
python $crew --vault $vault status
python $crew --vault $vault submit --stage visual --files $submission --maker artist --method lid-curve --change "upper lid arc" --preserve "half-lid gaze" --limit "one pair"
python $crew --vault $vault packet identity-reviewer | Set-Content -Encoding utf8 $report
~~~

Repeat --maker for each contributor. Submit at the stage returned by status. The vault saves a content-addressed copy. A changed working file will not change that copy. The pending bundle in status is the reviewed object under objects/. A packet binds the project, submission, stage, bundle, prior best, role, actor and brief digest. The brief identifies the scope recorded by the coordinator. Do not edit those fields.

Fill verdict with pass, fail or unknown. Supply locator (file and frame or region), observation, preserved, regression and recommendation. Use exactly none as the regression only on a clean pass. The coordinator checks that the findings refer to the inspected material. A tie with the incumbent is insufficient for replacement. Store the report as UTF-8 and preserve all packet fields. Reviewers have no direct write access to the vault. Local review provenance is procedural, not cryptographic.

~~~powershell
python $crew --vault $vault review $report
~~~

Repeat packet and review for every required role before advance. Run `python $crew --vault $vault advance` for local visual and performance decisions. New stages bind a new bundle and require fresh reviews. A changed visual must return to visual. A changed clip must repeat its performance review. To prevent profile changes mid-review, bind the release officer's public key without an active submission, before submitting release.

## One final signature

~~~powershell
python $crew --vault $vault bind --signer officer --public-key $officerPublicKey
~~~

The key is pinned once per vault. The officer cannot be a maker. Retain the public-key fingerprint independently. Submit the release bundle, import the six specialist reports and then the release-auditor report. Missing, failed or unknown findings block the release packet. The final auditor checks all prior reviews and their mapping. When complete, export the packet.

~~~powershell
python $crew --vault $vault seal | Set-Content -Encoding utf8 $seal
~~~

Use PowerShell 7 and confirm the command succeeded before using redirected output. The designated officer must independently check the frozen bundle, source identity, scope, expected public key, report provenance, actual media, findings and history. Reproduce the packet from a trusted copy of the controller state. Only the officer runs the following signing command with their own approved key. Never transfer the secret to the coordinator.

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

These commands describe separate decisions. On pause, also halt and verify any other jobs separately. Only resume after an actual instruction. A fail or unknown holds the submission. A recorded receipt cannot be replaced. Reject before changing the sample, record the repair, then submit fresh evidence. Two rejections retire the method ID. Keep the same ID across name, seed and parameter changes for the same cause. Restart returns to visual while retaining the prior best, history and failure counts. An interrupted controller may leave .busy. Verify that no controller is running and preserve state before clearing that empty lock directory. Repair a damaged snapshot from an exact backup, never by editing a receipt.

A process exit of 0 describes only the command requested. An accepted fail receipt is still a veto. A blocked operation exits nonzero. Confirm the stage, pending ID, verdicts and current best via status.

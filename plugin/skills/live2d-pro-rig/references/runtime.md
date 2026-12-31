# Audit the player as a separate system

## Assign control ownership

For rigs supporting direct and automatic behavior, repeat one gesture with automatic responses off, attenuated and fully active. Verify direct targeting, a partial override and a clean release during a head reversal. Check that idle, gaze, blink and hair respond once, preserve deliberate asymmetry and can be muted without freezing the user's controls. Keep external adapters outside the rig unless commissioned. Mark host behavior unverified when only the editor or a synthetic trace was tested.

For each visible action trace the target ID through input mapping, curves, expression blend mode, automatic groups, physics and final value. Record its rest value, range, current owner, temporary owner and release condition. The same control may participate in multiple effects. An overlap needs a behavioral test.

| Symptom | Discriminating sequence | First repair |
|---|---|---|
| Mouth freezes in a greeting | Speak, enter the greeting, change vowel, exit it and keep speaking. Repeat in reverse activation order. | Inspect the greeting curves for a sustained mouth opening. Preserve the original cinematic clip and make a separate live variant with only intended ownership. |
| Wink disables later blinking | Activate wink and smile, release each separately, test a bilateral blink. | Isolate the relevant overwrite entry. Keep intentional one-eye control only for its declared interval. |
| Lip stays open after input loss | Drop input midway through an open vowel. Observe the current value, idle, first returning sample and release. | Compare hold versus return behavior on a test profile. Close the mouth when speech is canceled while preserving expression. |
| Jaw pumps with every syllable | Replay the same quiet onset, closure and long vowel with amplitude, authored visemes and body movement isolated. | Route lip opening through one owner and avoid adding jaw drive twice. |
| Only the player shows gaps or stale motion | Match viewport, background, tracking values and simulation timing. Compare the exact loaded assets against the editor export. | Check stale runtime files, host-only mappings, unsupported blend modes, atlas sampling and clipping order before revising keyforms. |

## Inspect a clean export

Identify the contracted output. A runtime built directly from code can support a playback study. It cannot establish native project editability. For an editable delivery, reopen the saved copy in the intended editor, inspect a real binding and exercise it with a temporary input. Restore the input on the verified copy. Keep the strongest runtime and the user's launch profile untouched.

Export into an empty staging directory. Record the source revision, export action, settings, output inventory and hashes of the bytes staged. Identical exports can have identical hashes. Preserve a separate record when combining motions or expressions from another revision. Reopen the staged descriptor away from the work tree. Resolve every referenced texture, binary, display file, simulation, expression, motion, sound and auxiliary asset there. Check the revision the host actually loaded.

With Python 3.11+ from this skill directory, run `python -B scripts/audit_model.py staged/avatar.model3.json --before protected/avatar.model3.json` for a matched folder audit. Omit `--before` for a new model. Include `--no-vts` only when the same-stem VTube Studio profile is outside scope. All referenced assets must stay inside the package root with exact case matching and no package-internal symlinks or junctions (see [Model and `.moc3` Audit Rules](model-psd-audit.md#model-and-moc3-audit-rules)).

- A nonzero exit may mean the baseline is invalid. Inspect both error lists. File signatures and PNG dimensions cannot establish successful decoding or visual quality.
- Compare declared motions and expressions even when a host hotkey still reaches a removed file. Inspect changes to fades, profile availability, group membership, hashes, texture sizes and output IDs. Automatic retirement checks cover removed motion-root fade fields. For a changed duration or per-entry FadeInTime/FadeOutTime in the model descriptor, compare both files by hand and replay start, interruption and release. Treat a changed file hash as a lead, never as proof that fade timing survived. Check renames against the active player configuration.
- Join automatic blink and lip-sync group IDs with motion curves, even when there is no host profile. The audit's writer list does not prove all automatic groups are active. Check manual mappings in the player.
- A physics output feeding an earlier group can produce delayed updates. Compare producer order with a known input trace. Shared inputs with independent outputs alone do not prove interference.

## Compare a settled pose with a moving arrival

Feed identical final controls by direct entry and by turning through the vulnerable interval. Hold, release, reverse and re-enter. Repeat from a clean launch. Compare the decoded output with a fresh render at the matched pose. Preserve input timing and any simulation history. A duplicate visible only during playback calls for isolating blending, retained frames and host processing before touching the illustration. Re-run the original event after the change.

## Prove parity

Load the staged package in the requested host. Confirm its path or revision. Replay the same eye, mouth, diagonal, gesture and recovery inputs with idle off, then on. Repeat a long hold and abrupt reversal under the expected workload. Check the live picture as well as the frame capture. A normal capture with a stuttering player calls for a scheduling or presentation check. A frame jump visible in the actual source parameter trace calls for an input check.

Keep the editable project, artwork and runtime bundle separate. State which environment, inputs and intervals were observed. Synthetic inputs validate mapping and transitions only. Do not claim camera calibration, microphone response or tracking latency from them.

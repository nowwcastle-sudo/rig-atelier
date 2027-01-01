# Runtime Ownership and Export Audit

## Anti-Attractor Bounds

- NEVER edit `.cmo3` keyforms for a player-only bug before checking stale exports, `.vtube.json` mappings, `>36` clipping masks, and Cubism 5.3 blends.
- NEVER let cinematic greeting motions hold `Overwrite` curves on live speech axes -> split cinematic clips from additive live-tracking variants.
- NEVER export into a dirty worktree -> stage into an empty folder and run `audit_model.py --before` against the protected baseline.

## Contrastive Micro-Pairs

- ❌ File hash change treated as proof that motion fade timing survived -> ✅ Inspect `removed_root_fades`, per-entry `FadeInTime`/`FadeOutTime`, and replay interruption.
- ❌ Synthetic WebSocket trace claimed as camera/mic tracking sign-off -> ✅ Synthetic probes validate parameter mapping only; disclose untested live sensors.

## Assign Control Ownership

- Test every shared parameter with automatic idle/blink/breath off, attenuated, and active to confirm single primary ownership and clean release.

| Runtime Symptom | Discriminating Replay Sequence | Root-Cause Repair |
|---|---|---|
| Mouth freezes during greeting | Speak -> trigger greeting -> change vowel -> exit greeting (and reverse) | Remove sustained mouth curve from live greeting `.motion3.json` |
| Wink blocks bilateral blink | Trigger wink + smile -> release each -> test bilateral blink | Scope `Overwrite` blend in `.exp3.json` strictly to active wink duration |
| Mouth hangs open on tracking drop | Cut tracking mid-vowel; observe idle fallback and first recovery frame | Configure tracking-lost return to close `ParamMouthOpenY` without wiping mood |
| Jaw pumps every syllable | Isolate amplitude audio, visemes, and `ParamJawOpen` tracking separately | Route lip gap to `ParamMouthOpenY` and chin drop to `ParamJawOpen` once |
| Player-only gaps, flicker, or flat blend | Match viewport/values against Cubism editor; run `audit_model.py` | Bake Cubism 5.3 Offscreen/extended blends; keep unique mask permutations `<= 36` |

## Inspect a Clean Export

- Run [`scripts/audit_model.py`](model-psd-audit.md#model-and-moc3-audit-rules) (`python -B scripts/audit_model.py staged/avatar.model3.json --before prev/avatar.model3.json`).
- Verify `errors == []`, check `missing_from_new` (`declared_expressions`, `declared_motions`, `display_ids`, `files`), and resolve `later_physics_input`, `multiple_writers`, `clipping_mask_cap_exceeded`, `cubism53_runtime_incompatibility`, and `cdi3_parameter_count_mismatch`.
- Compare direct pose entry against moving arrival through vulnerable obliques from a cold player launch to separate retained-frame/blend bugs from geometry.

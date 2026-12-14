# Calibrate a first reader

**Coordinator only.** This is one small, offline test of noticing and locating visible breaks. Use an unprimed reader with no access to this guide, the generator, project history or prior answers. Exposure to the exercise invalidates a fresh read, even with new codes.

## Issue and lock

From the skill directory, choose a new path under an existing, access-controlled private parent. Run `python scripts/calibrate.py issue PRIVATE_ROOT`. The [generator](../scripts/calibrate.py) refuses an existing destination. It draws original geometric fixtures and reads no project art. Keep the entire root private. Give the reader only the six PNGs from `public/` with their coded filenames. Isolate the reader from the parent directory and the project. A folder name provides no access control.

Show the complete strips at native size (1070 × 176). Use only this prompt.

> Read each strip from left to right, counting 1 through 7. Begin each observation with its filename code. Use each code once. Describe the first thing, if anything, that breaks continuity. Give the first affected panel, where on screen it happens and what changes compared with its neighbors. If nothing breaks, say so. If you cannot tell, say so. Use your own words.

Save the verbatim response as UTF-8 `PRIVATE_ROOT/read.txt` with every code present as a separate token. Freeze the original, reader identity, display conditions and SHA-256 in a private dated record **before** coding or revealing any targets. In PowerShell, use `(Get-FileHash PRIVATE_ROOT/read.txt -Algorithm SHA256).Hash.ToLowerInvariant()`. Keep the key closed until scoring. The digest checks byte consistency. It cannot prove chronology, independence or faithful coding.

## Code after lock

Copy the blank `answers.json` to `coded.json` outside `public/`. Set `read_sha256` to that lowercase digest. Leave exactly the six original keys in the `answers` object. Replace each null with **one** object using the locked observation, with left and right from the viewer's seat.

| First observation | `finding` | `region` |
|---|---|---|
| Face broadens between stable endpoints | `widening` | `face` |
| A second faded lock appears | `ghost` | `left_hair` or `right_hair` |
| One eye jumps open during the blink | `pop` | `left_eye` or `right_eye` |
| Neck separates from collar | `gap` | `collar` |

For a localized break, include the exact first affected `frame` as an integer from 1 through 7. “A pale copy of the lock appears on our left at 4 and vanishes at 5” maps to `{"finding":"ghost","frame":4,"region":"left_hair"}`. An explicit no-break read maps to `{"finding":"clear"}`. A persistent hair loop and gradual fringe occlusion can be intact.

“Maybe something in the hair” has no location in time. Code it as `{"finding":"unresolved"}`. Use the same for missing specificity, ambiguous lists of guesses or an unclassifiable report. Never infer a side, choose a favorable item from a list or upgrade a read after feedback. `{"finding":"ghost"}`, `{"finding":"clear","frame":3}`, arrays of alternatives and duplicate IDs are invalid.

## Interpret once

Run `python scripts/calibrate.py score PRIVATE_ROOT PRIVATE_ROOT/coded.json`. Archive the original coded response and JSON result together. The scorer checks the issued files, transcript digest and complete ID set. A hit needs the effect, frame and region. A wrong localized report counts as a miss and a false positive. A flag on a clean strip adds a false positive. An unresolved read fails its sheet without inventing a flag.

Exit 0 requires recall 1.0 (all four hits) and both controls explicitly clear. Exit 1 records a shortfall. Exit 2 indicates unusable input. Preserve failures and use a fresh reader before relying on an independent pass. These conspicuous still-strip events do not measure subtle appeal, identity, playback timing or host behavior. No score clears an artistic or production gate. Continue with [review](review.md) on the actual authorized material.

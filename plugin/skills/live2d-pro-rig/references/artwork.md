# Art Direction and Separation

## Anti-Attractor Bounds

- NEVER symmetrize signature hair parts, moles, or smile slants -> record characteristic asymmetry before cutting and preserve it in `qa_profile.json`.
- NEVER leave white/black cutout matte under soft edges -> flood straight-alpha foreground RGB through semi-transparent margins (`rgb_matte_halo = 0`).
- NEVER add vertices to fix missing paint -> extend PSD paint beyond max turn plus physics overshoot.

## Contrastive Micro-Pairs

- ❌ Cast shadow baked onto moving hair lock -> ✅ Lock moves freely while separate shadow clips onto receiving skin.
- ❌ Independent L/R eye rescaling to force fit -> ✅ Trace source canvas -> crop -> model canvas -> atlas UV to fix registration.

## Select the Drawing

| Role | Purpose | Constraint |
|---|---|---|
| Master illustration | Single source of truth for neutral paint | Keep hair tips, crown, and shoulder contacts inside frame |
| Cut-plan guide | Overlap sketch for neck, far cheek, eye corner | Keep guide layers out of deliverable 8-bit RGB PSD |
| Reserved oblique | Untouched likeness check held outside fitting | Never trace or warp directly from reserved proof art |

## Separate by Motion, Occlusion and Light

- Keep an untouched flat master; prepare import art as **8-bit RGB `.psd`** at original canvas scale and run [`scripts/psd_preflight.py`](model-psd-audit.md) (`--strict`).

| Moving Contact | Hidden Paint Extension | Correct Motion Witness |
|---|---|---|
| Fringe and temple | Scalp, supra-brow skin, ear root, nape | Lock and shadow move together; shadow clips to skin |
| Lid and gaze | Full sclera, iris, pupil, lid lines, closed skin | Aperture reveals iris without squashing into a slit |
| Lips and jaw | Closed skin, lip strokes, oral cavity, teeth, tongue | Seam seals cleanly even while corners stay raised |
| Neck turn and shrug | Sub-jaw shadow, neck column, collar seat, straps | Collar tracks torso while neck turns above it |
| Hand and prop | Complete cheek, wrist, sleeve interior, prop back | Hand releases without removing a slice of face |

## Assign Each Visible Edge

- Give each crossing stroke one owner (lash on lid, hair edge on lock, ear rim behind) and erase duplicate ink below.
- Test soft edges over light, dark, and saturated backdrops; extend island RGB locally before atlas packing.

## Prove the Import

- Import the smallest contact group (covering part + backing skin + mask) with automatic motion off before wider separation.
- Sweep covering part aside and back through neutral with the [edge toggle test](paired-tests.md#isolate-a-visible-edge), checking gaps, double ink, and root slip.
- Hide hair/shadows on a copy to verify bare scalp, ears, and nape across yaw/pitch, then restore masses in stages.
- Keep ArtMesh IDs stable on reimport; place vertices along curvature breaks, narrow tips, and seams before increasing texture size.

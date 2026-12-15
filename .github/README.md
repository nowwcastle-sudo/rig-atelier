# Rig Atelier

An independent production toolkit for Live2D Cubism characters. A coordinator routes one shot to the specialists it needs. Makers work on copies. Reviewers judge actual views, acting and recovery before a release officer signs a final evidence packet.

**Start with the [skill](../plugin/skills/live2d-pro-rig/SKILL.md)** · [20 roles](../plugin/ROLES.md) · [Review controller](../plugin/CONTROL.md) · [Glossary](../GLOSSARY.md) · [Architecture decision](../docs/adr/0001-public-toolkit-private-reviews.md)

## Start a production

One illustration is enough to start. Choose the production drawing, then reconstruct any ear, skin or hidden line the first movement will expose. Rehearse that crossing and return in Cubism before expanding the cut. Extra poses can resolve an uncertain angle. Keep them out of the live image sequence. See [how to record a native rehearsal](../plugin/skills/live2d-pro-rig/references/rehearsal.md).

A clean restart can preserve a client-authorized style while replacing every construction asset. Reserve an independent view before formal comparison. The [direction guide](../plugin/skills/live2d-pro-rig/references/direction.md) describes the first drawing decision.

For a revision, ask a focused question.

> The mouth drifts on a three-quarter turn. Compare the head-only, speech-only and combined cases. Keep the strongest existing smile. Give me the first failing pose, one reversible intervention and the held-out test. Do not edit anything yet.

Begin exploration with the selected drawing and intended viewing size. Reserve an independent angle for formal comparison. Record any external quality floor separately from the improvement you want to demonstrate. Within an authorized revision, preserve the strongest accepted take. Try the same line with two different intentions, or one silent event with different reactions. Check the interruption and return before multiplying expressions. The [evidence workflow](../plugin/skills/live2d-pro-rig/references/evidence.md) supports offline records and ongoing NotebookLM capture when authorized for that project.

## Install

Clone this repository and open its root. The plugin lives in `plugin/`. For Codex, register the local marketplace and install the skill:

~~~sh
codex plugin marketplace add .
codex plugin add rig-atelier@rig-atelier-market
~~~

For Claude Code, try `claude --plugin-dir ./plugin` for a session or install from the repository root:

~~~sh
claude plugin marketplace add ./
claude plugin install rig-atelier@rig-atelier-market
~~~

To install directly from GitHub, replace the local marketplace path with the repository slug in `owner/rig-atelier` format. Restart or reload your host after installation. Confirm the skill and selected role are available before assigning work. Claude Code can discover native agent definitions. On other hosts, use the role instructions through your host's delegation mechanism. A role file alone does not start another agent. A standalone copy of the skill folder supports diagnosis and local probes. Keep the full plugin together for managed reviews.

## What runs

- The skill and roles work as local instructions. They do not ship an editor, art, model weights, commercial references, agent subscriptions or a connected notebook.
- Use the [offline diagnostic tools](../plugin/skills/live2d-pro-rig/references/paired-tests.md) to locate changes in feature transport, timing, face proportions, contact and doubled edges. The screen test reads measurements supplied by the operator. It cannot detect defects in an arbitrary movie by itself. The [scripts](../plugin/skills/live2d-pro-rig/scripts) also cover model references, pose planning and temporary Editor probes. Editor probes need a running Cubism Editor with [external application integration](https://docs.live2d.com/en/cubism-editor-manual/external-application-integration/) enabled, a matching modeling document, local connection approval and Python `websockets>=15`. Verify the available methods and port in the installed edition. No active editor is required to use the written procedures. The remaining helpers work offline.
- Run a [blind rehearsal](../plugin/skills/live2d-pro-rig/references/calibration.md) with synthetic faults and intact examples. In managed review, the controller locks each reader's separate observations on coded files before issuing their decision form. The visual evidence includes a turn sheet with intermediate and return poses. Reviewers inspect actual playback for motion. The clean cycle uses two visual judgments, three acting judgments and two release checks. Only unchanged media and conditions may carry within that cycle. Local reviews need no keys. The release step verifies one authorized OpenSSH signature on the packet covering the frozen assets and recorded findings. This is an internal approval, never an upload command.
- Use Python 3.12+, FFmpeg and OpenSSH for the full test suite. No paid tool or account is needed. The tests use synthetic files and throwaway keys. No input from the artist’s project is accessed. Run `python -B -m unittest discover -s tests -v` from the repository root.

## Boundaries

Roles and local IDs cannot prove separate human identities. Keep evidence and the coordinator's vault private, use fresh review contexts, and authenticate the officer's public key independently. Reviewers may withhold a verdict for missing playback. A passing suite does not certify illustration quality, tracking or a particular host.

MIT covers the original code and documentation in this repository. Artwork, model data and third-party products are excluded. Rig Atelier is independent of Live2D Inc.

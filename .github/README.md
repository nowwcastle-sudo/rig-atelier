# Rig Atelier

An independent production toolkit for Live2D Cubism characters. A coordinator routes one shot to the specialists it needs. Makers work on copies. Reviewers judge actual views, acting and recovery before a release officer signs a final evidence packet.

**Start with the [skill](../plugin/skills/live2d-pro-rig/SKILL.md)** · [20 roles](../plugin/ROLES.md) · [Review controller](../plugin/CONTROL.md) · [Glossary](../GLOSSARY.md) · [Architecture decision](../docs/adr/0001-public-toolkit-private-reviews.md)

## Try a small repair

Ask for a bounded diagnosis, for example:

> The mouth drifts on a three-quarter turn. Compare the head-only, speech-only and combined cases. Keep the strongest existing smile. Give me the first failing pose, one reversible intervention and the held-out test. Do not edit anything yet.

Begin exploration with the selected drawing and intended viewing size. Reserve an independent angle for formal comparison. Record any external quality floor separately from the improvement you want to demonstrate. Preserve the strongest prior take when available. Try the same line with two different intentions, or one silent event with different reactions. Check the interruption and return before multiplying expressions. The [evidence workflow](../plugin/skills/live2d-pro-rig/references/evidence.md) supports offline records and ongoing NotebookLM capture when authorized for that project.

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
- The five helpers in [scripts](../plugin/skills/live2d-pro-rig/scripts) handle model reference checks, pose planning, temporary Editor parameter probes, motion traces and paired sweeps. Editor probes need a running Cubism Editor with [external application integration](https://docs.live2d.com/en/cubism-editor-manual/external-application-integration/) enabled, a matching modeling document, local connection approval and Python `websockets>=15`. Verify the available methods and port in the installed edition. No active editor is required to use the written procedures. The remaining helpers work offline.
- The optional controller takes snapshots and locks decisions to file hashes. The clean cycle uses two visual judgments, three acting judgments and two release checks. Only unchanged media and conditions may carry within that cycle. Local reviews need no keys. The release step verifies one authorized OpenSSH signature on the packet covering the frozen assets and recorded findings. This is an internal approval, never an upload command.
- Use Python 3.12+, FFmpeg and OpenSSH for the full test suite. No paid tool or account is needed. The tests use synthetic files and throwaway keys. No input from the artist’s project is accessed. Run `python -B -m unittest discover -s tests -v` from the repository root.

## Boundaries

Roles and local IDs cannot prove separate human identities. Keep evidence and the coordinator's vault private, use fresh review contexts, and authenticate the officer's public key independently. Reviewers may withhold a verdict for missing playback. A passing suite does not certify illustration quality, tracking or a particular host.

MIT covers the original code and documentation in this repository. Artwork, model data and third-party products are excluded. Rig Atelier is independent of Live2D Inc.

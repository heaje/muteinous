> **Repository authority and historical context:** This version-controlled log is the self-contained implementation reference for work based on this repository. **Adoption:** With the merge of PR #1, this repository copy becomes the adopted, synchronized canonical decision log, satisfying D160's condition for superseding the earlier planning-workspace log. The header "Status", "No repository changes are authorized", and the closing "Process rules" record the pre-adoption planning phase. The original decision text below is preserved as recorded; earlier status lines, process instructions and private-planning-system references describe their historical context, **not** current contributor access requirements or a requirement to halt implementation. The current contribution and decision-change process is in [repository documentation governance](../development.md#architecture-documentation-governance), and current release phasing is in [initial-release scope](../release-scope.md). Change decisions only through an approved, reviewed amendment; do not silently rewrite the history.

# Architecture decision log

**Project:** Muteinous v2 — redesign of the profanity-filtering application. First supported content: video games; future content types should be possible without building speculative interfaces now.

**Status:** Architecture exploration in progress. This is a record of decisions made in conversation, not a finalized architecture or implementation plan.

**Platform direction:** Windows first, with eventual support for Linux and macOS. Preserve portability in domain models, shared scanning, audio editing, and installation safety. Keep OS-specific game discovery, GPU backends, native tool execution, case/encoding/path behavior, and packaging behind narrow boundaries. Support for any specific game, mod technique, external tool, or GPU on Linux/macOS will require separate verification; cross-platform UI/runtime support does not imply all games are supported. **Primary implementation language: Python (D25).**

**Source repositories:** [Existing implementation](https://github.com/heaje/hushpatch) · [Target repository](https://github.com/heaje/muteinous)

**Record opened:** November 20, 2026. No repository changes are authorized by this log.

## Agreed decisions

## Working boundaries (not independently finalized)

- The plugin supplies decoded audio when needed, while analysis services may derive lower-rate copies for transcription/alignment.

- The core owns filtering policy, word matches, user choices and edit decisions; game plugins own format details.

- A shared set of audio editing functions performs sample edits, while plugins invoke them in an asset-appropriate order.

- Shared installation utilities must be narrow; avoid a general-purpose transaction framework.

## Process rules

- Discuss and settle one substantial architectural decision at a time.

- Separate **agreed**, **working proposal**, and **open question** clearly. Do not silently promote a proposal into a decision.

- Favor simple, readable, testable code; preserve safety/fidelity outcomes rather than old implementation mechanisms.

- No repository edits or implementation until the architecture is explicitly agreed.

- Update this decision log as new decisions are confirmed. When the architecture is approved, consider committing a Markdown/ADR version to the new repository as the version-controlled long-term source of truth.

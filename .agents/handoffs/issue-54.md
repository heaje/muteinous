# Issue #54 implementation checkpoint

Base: `9355c58b286f6ddfe92775a0b58b1e993029dab2` (merged PR #67). Branch: `feat/54-local-speech-recognition`. Issue: [#54](https://github.com/heaje/muteinous/issues/54).

## Status

Maintainer approved ASR-D01 through ASR-D05 on 2026-11-29; the proposed canonical amendment and affected coverage notes are in this checkpoint. No implementation, dependencies, native qualification, downloads or independent review are complete. No CI or local checks were run in the session creating the checkpoint. The repository connector permits remote edits but the session has not established an isolated locked checkout, the selected native runtime environment, or an independent requested-model reviewer. Do not treat this checkpoint as acceptance or merge readiness.

## Focused work sequence

1. Finish task-start discovery at the pinned base/updated branch, including applicable decisions, scan/scheduler/source contracts, findings and baseline locked checks. Consult the retained [investigation](https://github.com/heaje/muteinous/blob/a65a97a9c94ce2243ca498f0ea63599afda0ed24/spike/asr50/REPORT.md) and [handoff](https://github.com/heaje/muteinous/issues/54#issuecomment-7232397941). Validate the approved documentation amendment.
2. Qualify exact runtime builds and model files under D164 and D167–D171; verify provenance, actual placement, native dependencies, permissions and licenses. Establish reproducible candidate evidence (including natural-speech timing and gate misses). Do not invent hashes or claim broader hardware support. Obtain approval for any new material decision or out-of-scope download; the three specified model sets are authorized conditional on provenance.
3. Implement generic source-bound proportional candidate assessment and coverage, keeping native, inferred and unmatched evidence distinct; no deferred manual confirmation workflow. Reuse shared audio readers, PCM and source verification without altering native audio.
4. Implement the narrow built-in recognition/alignment/gate seams, managed pinned model assets, staged integrity/approval/offline reuse, separate update activation and job-pinned inputs. Reuse shared scheduling and bounded external execution. Implement actual device guards, auto GPU then CPU, explicit GPU refusal, bounded recognizer output, no clip carryover, default no-op gate and qualified optional detector. Respect bounded applicable retry and cancellation until physical work stops.
5. Integrate validated recognition and ordered partial alignment into scan results using existing `SpeechAnalysisResult` and `WordTiming`, actual decoded duration and separate source/analysis-input signatures. Distinguish failure, skipped/unknown coverage and successful empty recognition. No edits, persistence work or automatic rescans.
6. Add contract-based deterministic tests plus separate real-runtime qualification; run locked required Windows checks and Linux/macOS portable checks. Record exact revision, environment, commands, evidence and limitations. Preserve D161 time budgets and the existing outstanding verification register.
7. Obtain genuinely independent read-only review at the exact proposed revision; confirm actionable findings, correct minimally, rerun validation and review. Document remaining externally blocked evidence without marking it passed. Leave acceptance/merge to the maintainer.

Remove this temporary handoff before merge once superseded by actual implementation/review evidence. Do not modify other work branches.

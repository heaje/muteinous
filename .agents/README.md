# Agent knowledge and workflows

This directory houses [permanent reusable workflows](workflows/README.md) and a **time-limited knowledge exchange between coding agents**, not a second architecture decision log, task tracker, or permanent diary. Notes are version-controlled and shared through discoverable branches and task handoffs, without depending on an individual agent's conversation history.

## Task-start discovery

The [documentation portal](../docs/README.md) provides task-oriented navigation to full decision records, policy, implementation guidance, research and qualification evidence. It does not supersede this discovery checklist.

Tools do not necessarily discover Markdown files in `.agents/` automatically. On **every new or resumed full task**, after opening [`AGENTS.md`](../AGENTS.md), select the applicable workflow and:

1. Read the [coordination snapshot](current-state.md), then verify potentially stale status against the assigned Issue/PR and checked-out code.
2. **Enumerate the files** under [`findings/`](findings/README.md), not just its README, and read findings relevant to the assigned work. Verify their evidence against the current implementation before using them.
3. If resuming unfinished work, use the task's provided branch/ref and handoff path to locate the relevant note under [`handoffs/`](handoffs/README.md). If the pointer is absent, obtain it from the coordinator; a note on another branch is not visible automatically.
4. Before pausing or completing work, consult the [finding lifecycle](#reusable-findings), [handoff rules](#unfinished-work-handoffs) and [cleanup guidance](#coordination-and-cleanup) as applicable.

For a focused delegated investigation or correction, follow the [scoped discovery rules](../docs/development.md#delegation-and-independent-review). The supervisor completes full-task discovery and passes relevant findings, coordination constraints and handoff pointers to the delegate. Do not load unrelated notes or workflows.

## Where information belongs

| Kind | Home | Lifetime |
| --- | --- | --- |
| Architectural contract and release policy | [`docs/architecture/decisions.md`](../docs/architecture/decisions.md); [`docs/release-scope.md`](../docs/release-scope.md) | Permanent |
| Live task ownership, progress and acceptance | GitHub Issue / PR | Per task; retained by GitHub |
| Incomplete implementation handoff | Issue / PR; optionally a branch-local `handoffs/<task>.md` ([handoff guidance](handoffs/README.md)) | Until work resumes/completes |
| Reusable, nonobvious technical discovery | `findings/<topic>.md` ([finding guidance](findings/README.md)) | Until incorporated, disproved or irrelevant |
| Cross-task priorities, blockers and deferred verification index | [`current-state.md`](current-state.md) | Reconciled at milestone/acceptance transitions |
| Reusable agent workflow | [`workflows/`](workflows/README.md) | Permanent |
| Enduring setup, tooling or testing procedure | [`docs/development.md`](../docs/development.md); [`docs/testing.md`](../docs/testing.md) | Permanent |

Temporary notes never override the [architecture decision log](../docs/architecture/decisions.md) or infer that an unverified suggestion is implemented. Read only findings relevant to the task and verify against the code. Use the D-number lookup to open relevant detailed definitions, their controlling amendments, and corresponding coverage records; navigation headings do not replace the full requirements.

## Retained experiments and reusable harnesses

| Experiment | Issue/PR | Location | Purpose | Open obligations/status |
| --- | --- | --- | --- | --- |
| Oodle decoder investigation | [#65](https://github.com/heaje/muteinous/issues/65) | [`experiments/oodle/`](../experiments/oodle/README.md) | Retained evidence for Oodle-compatible archive decompression candidates | Research only; point-in-time E1 measured 12,306 Oodle audio entries in PAK and zero audio-suffix IoStore chunks among 1,027,034 with paths (15,262 chunks lack paths). E3's 2,560 sampled IoStore chunks all matched container hashes with all three decoders. E6 tested all 23,155 PAK Oodle entries: stored SHA-1 matched, output lengths matched and decoders agreed byte-for-byte, with `.wem`/`.bnk` signatures matching; PAK lacks an output hash here, so decoded correctness is not proven. No decoder adopted; #253 should report Oodle unsupported until an adoption decision. |
| Native formats PoC | [#20](https://github.com/heaje/muteinous/issues/20), [PR #61](https://github.com/heaje/muteinous/pull/61) | [pinned branch snapshot](https://github.com/heaje/muteinous/tree/ccaf315096509037e3784f1d73dca0d25841fdda) (`experiments/native_ast`, `experiments/native_ogg`) | Native AST/Ogg reconstruction experiments | Retained snapshot; qualification and licensing follow-ups remain. |
| Audiobook PoC | [#72–#74](https://github.com/heaje/muteinous/issues/72) | [on-hold branch](https://github.com/heaje/muteinous/tree/poc/audiobooks-m4b) | Audiobook workflow exploration | On hold for further work; PR #132 synchronization and PR #133 AB5 fallback harness/evidence merged into the PoC branch only. No production adoption. |
| Context-model research | [#50](https://github.com/heaje/muteinous/issues/50) | [pinned research snapshot](https://github.com/heaje/muteinous/tree/a65a97a9c94ce2243ca498f0ea63599afda0ed24) | Preliminary context-model evaluation | Research only; qualification and adoption separate. |
| Fingerprinting harness | [#17](https://github.com/heaje/muteinous/issues/17), [#52](https://github.com/heaje/muteinous/issues/52) | [`benchmarks/fingerprinting/`](../benchmarks/fingerprinting/README.md) | Source-hash measurements | Retained; platform/cold-cache obligations remain. |
| Context-model harness | [#93](https://github.com/heaje/muteinous/issues/93) | [`benchmarks/context_model/`](../benchmarks/context_model/README.md) | Reproduce context-model scoring and systems experiments | Research only; separate adoption and qualification obligations remain. |
| Speech-throughput harness | [#82](https://github.com/heaje/muteinous/issues/82) | [`benchmarks/speech_throughput/`](../benchmarks/speech_throughput/README.md); [evaluation](../docs/speech-throughput-evaluation.md) | Measure speech-analysis stage cost and concurrency candidates using aggregate-only retained results | Research merged (#111); retained in-job worker/settings/preparation decisions implemented in [PR #119](https://github.com/heaje/muteinous/pull/119). One real-installation run and its limits are recorded in the [speech guide](../docs/speech-recognition.md#real-installation-throughput-2026-12-07-installation-a); other-hardware CPU measurements ([#123](https://github.com/heaje/muteinous/issues/123)) and word-timing comparison remain unverified. PR #131 revised worker and audio-in-flight limits; GPU recognition was removed. |
| Speech reference qualification harness | [#104](https://github.com/heaje/muteinous/issues/104), [#162](https://github.com/heaje/muteinous/issues/162) | [`benchmarks/speech_reference/`](../benchmarks/speech_reference/README.md); [protocol](../docs/speech-qualification-protocol.md) | Human-reference qualification of natural-speech recognition, coverage and cut usability using private local data and aggregate-only outputs | Offline tools merged in PR #136; interface in PR #166; #162 closed after interface acceptance, CI remediation in PR #181, and maintainer acceptance of the independent-review coverage limit. #104 closed completed 2026-12-21 as limited scope closure, not qualification: 32 English clips vs 60 target (28 slots unfilled); ASR/reference-aligned clean cut 10/32 and 21/32, residue 10/32 and 7/32, neighbor damage 14/32 and 5/32, ASR WER 11/181. Separate unpaired target selection, one not-blinded judge, no timing assessment; incomplete duplicate check and unknown overlap with earlier material. No pass/fail, adoption, or production change. [Study and limits](../docs/speech-boundary-research-2026-12.md#104-limited-study-closure-2026-12-21). Remaining qualification scope includes #188/#189 CPU throughput/peak memory, #200 overlap/multiple speakers, #201 unsupported-language and silence/non-speech false positives, unmeasured coverage, and broader human-reference qualification; no further rerun decided. #120 is closed not planned; its NeMo gate and reviewer confirmation are historical. #124 owned margins until its research ended on 2026-12-22. |
| Aligner comparison harness | [#116](https://github.com/heaje/muteinous/issues/116), [PR #117](https://github.com/heaje/muteinous/pull/117) | [`benchmarks/aligner_replacement/`](../benchmarks/aligner_replacement/README.md); [evaluation](../docs/aligner-replacement-evaluation.md) | Compare candidate word aligners using local aggregate-only research | Research complete; plan accepted, but nothing adopted and implementation is not authorized. Existing real-audio aggregates were approved and published. Open obligations: complete [#104](https://github.com/heaje/muteinous/issues/104) and research-first readiness/other gates in the [adoption proposal](../docs/aligner-adoption-proposal.md); see the 2026-12-07 interview amendment. Censorship research [#124](https://github.com/heaje/muteinous/issues/124), runtime consolidation [#125](https://github.com/heaje/muteinous/issues/125) completed without adoption; separate published CPU runtimes retained. Any further real-audio aggregates need maintainer approval before publication. |
| Word-catalog harness | [#92](https://github.com/heaje/muteinous/issues/92) | [`benchmarks/word_catalog/`](../benchmarks/word_catalog/README.md); [v1 quality status](../docs/word-catalog-qualification.md); [historical results](../docs/word-catalog-results.md) | Validate project catalog identity, explicit regional/preset membership, reference matching and benign regression sets | Catalog v1 is included in wheel/sdist with required notices and loaded by production matching; it remains unqualified. #92 is closed. WC-D20 uses zero unconditional benign hits; contextual referrals are reported separately. |

## Reusable findings

Create a separate focused Markdown file in [`findings/`](findings/README.md) only when a discovery would save another agent meaningful investigation. Prefer an actionable conclusion and **reproducible evidence** over a transcript of attempts.

Suggested structure:

```markdown
# Short topic
Status: active | resolved | superseded
Last verified: YYYY-MM-DD
Related: issue/PR, decision IDs, code or test paths
Retire/promote when: a concrete fix, verification, or date/event occurs

## Finding and limitations
What is known; where it applies; what is still uncertain.

## Reproduction / evidence
Commands, conditions, measurements, failure text, and links as appropriate.

## Recommendation
The next investigation or implementation step.
```

Do not commit passwords, keys, personal details, machine-specific confidential paths, private game assets, or giant logs. A finding can be unverified, but label it **hypothesis**, not conclusion.

**Cross-branch visibility:** A finding committed only on one feature branch is not visible on other branches. When a discovery may affect other active work, promptly post a short notice in an existing relevant shared Issue/PR discussion: symptom, reproduction/evidence, affected tasks, and the branch/commit containing the detailed finding. If another agent cannot access those discussions, the coordinator must pass the notice and the relevant ref in that agent's task assignment. Do not open a new tracking Issue for every small observation.

## Unfinished-work handoffs

When pausing incomplete work, write a short handoff on the related Issue or PR. For repository-only agents, commit a **task-specific branch-local file** in [`handoffs/`](handoffs/README.md) so the next agent can recover without needing the original chat or GitHub comments. A branch-local file cannot be found merely by inspecting `main`: **the incoming agent must receive the exact pushed branch/ref and handoff path** through an accessible Issue/PR or its task assignment. When GitHub discussions are inaccessible, the coordinator supplies this pointer directly. The branch note is a portability fallback, **not a competing global status source**.

Include:
- Task/Issue and PR link (if present); **exact branch name**, and the last **tested or predecessor** commit SHA when useful. A committed handoff file cannot know the SHA of the commit containing itself: verify actual branch HEAD with `git rev-parse HEAD` after checkout, and put the final pushed SHA in the Issue/PR comment after pushing.
- Implemented changes and files touched; decisions or acceptance criteria already addressed.
- Remaining concrete steps, known blockers and unresolved risks.
- Reproduction commands, test outputs and tests **not** run.
- Relevant findings and any assumptions that still need verification.

Before handing off, push a checkpoint commit if safe and possible; uncommitted local work is not transferable. Verify that the branch/ref was pushed and that the incoming agent has its pointer; do not claim that a handoff file on another branch is visible on `main`. Remove obsolete branch-local handoffs before merge or when the task is completed; Git history preserves them.

## Coordination and cleanup

The coordinator reconciles [`current-state.md`](current-state.md) after substantial merges/milestone reviews, not after each agent action; avoid concurrent edit conflicts. Keep it a short index of active priorities, scheduling constraints and unresolved obligations. Live issue/PR status, exact review/CI checkpoints, issue counts, detailed measurements and completed history belong in their authoritative sources, not duplicated in this index. At those reviews, verify Issue/PR statuses and the latest branch evidence. Transfer externally blocked verification to the snapshot before closing implementation issues under the [work-unit policy](../docs/development.md#work-unit-and-review-policy); retain exact source links and do not mark unrun checks as passed. A PR that fixes a documented workaround should retire/delete its temporary finding, or mark it resolved/superseded with a link to the fix, so stale advice is not left active. At each reconciliation, retire notes whose actionable lessons are incorporated into permanent docs, accepted implementation/tests or tracking issues. Preserve unique evidence and every unresolved obligation with a stable source link before deleting or condensing a note; check affected references and heading anchors. Keep retained experiment snapshots pinned rather than rewriting them as live status. Close corresponding Issues/PRs only under the work-unit acceptance policy; retirement alone is not acceptance. Keep the temporary notes small; permanent workflows are maintained separately; **a discovery is valuable, not its chronological investigation log**.

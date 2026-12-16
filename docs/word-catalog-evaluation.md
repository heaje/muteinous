# Word-catalog comparative evaluation protocol

> **Current direction (2026-12-11):** The maintainer-approved [regional catalog and qualification amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) supersedes the earlier research-only decisions in its stated scope. The original research, exposure history and old measurements remain historical; no formal qualification or catalog admission has occurred.

**For new project-catalog qualification:** follow the [revised qualification protocol](word-catalog-qualification.md). The old protocol and approval ledger below are historical; their thresholds and blocked replacement-T1 direction do not control future qualification. The prior corpus is development/regression only; no reuse as independent TEST.

Status: the written planning protocol and corpus v1 were committed before candidate data was consulted; the evaluation harness was not frozen. The maintainer subsequently approved research acquisition of five pinned external candidate files with their `LICENSE` and `README` files, plus read-in-place Hushpatch access. Candidate inputs were loaded after the v1 freeze; none were copied into this repository or adopted. T1 TEST aggregates were inadvertently exposed while the harness was unfrozen, so v1 is not a clean independent final check; T1 TEST look-alike decoys were also scored in a later exploratory run. Replacement T1 draft/authoring is blocked; the current v2 corpus and harness remain unfrozen. No candidate has been adopted or formally qualified, and no real-dialogue evaluation has been done; see the correction below. Results and an adoption recommendation for maintainer decision are in the [Issue #92 results report](word-catalog-results.md).

This is research only under [D172, D183](architecture/decisions.md). Research, acquisition, adoption and integration are separate approvals. Nothing here approves a download, distribution, production use, external post, merge or issue closure.

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

## Purpose, boundaries, and approvals

The objective is to compare candidate catalog data using a reference matcher to be frozen before valid final evaluation, not to select a matcher or authorize production use. The task supports the catalog and filtering decisions in the [decision log](architecture/decisions.md), especially D172, D173, D175–D177, D180, D181 and D183. The [licensing guidance](licensing.md) applies; metadata screening is neither legal advice nor legal clearance.

Approval boundaries:

- The maintainer approved staged, read-only access to Hushpatch in place at `62c55c4d91fcef3f14a592698acd07e5666fb890`; its entries were read after protocol and corpus v1 were frozen at `78fb150`. Hushpatch content was not copied into this repository; committed documents contain aggregates and structure only. Historical-reference note: `78fb150` identifies the original pre-rebase checkpoint and is no longer in this PR branch ancestry; its rewritten equivalent in the rebased history is `ed2298c` (not an identifier from the original freeze). Corpus SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc` is the durable content identity, computed by sorting `*.jsonl` files by name, concatenating their raw bytes without separators, and hashing the concatenation.
- On 2026-12-11, the maintainer approved research acquisition of the five pinned external candidate data files in the [pinned candidate table](word-catalog-evaluation-candidate-evidence.md#pinned-candidate-table-metadata-phase-evidence-2026-12-11), plus each corresponding `LICENSE` and `README`, held outside the checkout. The acquisition worker verified file sizes and Git blob SHA-1 values for the five candidate data files and their corresponding `LICENSE`/`README` files, and recorded SHA-256 values outside the checkout in `~/.cache/word-catalog-evaluation/candidates/manifest.json`. These inputs and Hushpatch were loaded for research after v1 froze at `78fb150`. Acquisition and evaluation do not imply rights clearance, adoption, or permission to copy entries into this repository.
- A seeded label-review sample of approximately 60 items is approved before the corpus is frozen.
- Regional filtering is selectable for this research: entries carry the set of regions where they are objectionable (and may carry per-region severity), and the effective filter is evaluated over the user's selected regions. By default, the user's own region is selected; other regions can be enabled or disabled globally and per content, consistent with D172's layered preferences. This is maintainer direction for this research, pending a D172 amendment decision.
- Catalog adoption, integration, external posts, merge and issue closure are not approved; the maintainer retains those decisions.

These approvals and reservations are recorded in the [approval ledger](#approval-ledger).

## Candidate screen (initial metadata phase)

[Read the full retained section](word-catalog-evaluation-candidate-evidence.md#candidate-screen-initial-metadata-phase).

## Pinned candidate table (metadata-phase evidence, 2026-12-11)

[Read the full retained section](word-catalog-evaluation-candidate-evidence.md#pinned-candidate-table-metadata-phase-evidence-2026-12-11).

### Approved research acquisition and handling

[Read the full retained section](word-catalog-evaluation-candidate-evidence.md#approved-research-acquisition-and-handling).

## Task contract and reference matcher

[Read the full retained section](word-catalog-evaluation-protocol-detail.md#task-contract-and-reference-matcher).

## Initial adapter rules (preliminary; subsequently corrected)

[Read the full retained section](word-catalog-evaluation-candidate-evidence.md#initial-adapter-rules-preliminary-subsequently-corrected).

## Probe corpus protocol

[Read the full retained section](word-catalog-evaluation-protocol-detail.md#probe-corpus-protocol).

## Label guide and review

[Read the full retained section](word-catalog-evaluation-protocol-detail.md#label-guide-and-review).

### Amendment record

[Read the full retained section](word-catalog-evaluation-protocol-detail.md#amendment-record).

## Metrics and frozen decision gates

[Read the full retained section](word-catalog-evaluation-protocol-detail.md#metrics-and-frozen-decision-gates).

## Comparison dimensions

[Read the full retained section](word-catalog-evaluation-protocol-detail.md#comparison-dimensions).

## Reproducibility record

[Read the full retained section](word-catalog-evaluation-protocol-detail.md#reproducibility-record).

## Open items and limits

Synthetic probes are not real-dialogue evidence. No real game text is used (D132, D133). Rights evidence is not legal clearance; see [licensing guidance](licensing.md).

Open items:

1. Is the maintainer sole copyright holder of Hushpatch's own additions and willing to relicense them under Apache-2.0 if adopted?
2. What are Ofcom material reuse terms?
3. Should false-positive rates use public-domain benign text or synthetic text only?
4. Supported regions for this evaluation are assumed to be US and UK/Commonwealth.
5. How is the user's region determined for #94?
6. Is posting coordination notes on #94/#95 permitted?
7. What rights apply to game-text-derived words?
8. UK-leaning tier and region labels remain unvalidated by a human reviewer.

## Approval ledger

| Approval / reservation | Maintainer instruction |
| --- | --- |
| Hushpatch access | Read-only access to Hushpatch in place at `62c55c4d91fcef3f14a592698acd07e5666fb890` approved; entries loaded after v1 freeze commit `78fb150`. Nothing copied into repository; documents carry aggregates and structure only. |
| Alternatives research and acquisition | 2026-12-11 report: maintainer approved and research loaded five pinned external candidate data files plus their corresponding `LICENSE` and `README`, and Hushpatch in place. The acquisition worker verified file sizes and Git blob SHA-1 values for the five candidate data files and their corresponding `LICENSE`/`README` files, and recorded SHA-256 values outside the checkout in `~/.cache/word-catalog-evaluation/candidates/manifest.json`. All six were loaded after v1 freeze commit `78fb150`. Candidate entries remain outside this repository; acquisition does not authorize adoption. |
| Label review | 2026-12-10: seeded sample of approximately 60 items approved. Round 1 (seed 9401, n=60) and round 2 (seed 9402, n=60) results and rulings are recorded in [Label guide and review](word-catalog-evaluation-protocol-detail.md#label-guide-and-review); round 2 included 14 coordinator-selected items. |
| Regional handling | 2026-12-11: selectable regional filtering directed for this research, pending a D172 amendment decision. Supported evaluation regions remain US and UK/Commonwealth; user's own region is selected by default, with other regions selectable globally and per content. |
| T8 size amendment | 2026-12-11: T8 total, per-direction TEST, and DEV-share minima are targets, not gates; report the actual pooled T1/T8 regional partition and empty direction as a finding. |
| T2 subtype counts | 2026-12-11 report: spelling-variant (15), inflection-er and adverb-adjective figures are internal authoring targets/counts, not protocol gates; the T2 family and positive-TEST minima remain in force. |
| Corpus and TEST exposure | Historical v1 froze at commit `78fb150`, SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc`. After freeze, approved candidate inputs were loaded and initial DEV scoring was done. Before harness freeze, a coordinator sanity script ran `find` over T1 positive rows in both splits across six catalogs, producing pooled counts per tier and a catalog union. This violated the rule barring TEST use before harness freeze and exposed T1 TEST aggregates. A later exploratory run also scored 15 DEV and 38 TEST T1 look-alike decoys; the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). No other family TEST rows were scored in that run. Following independent code review, adapters, runner, scorer, validation and freezing safeguards were substantively corrected; the corrected code is committed in a checkpoint, but the matcher and harness remain unfrozen. No candidate TEST aggregates were rerun to tune those corrections; DEV was rerun. No formal TEST runner was used; to the best of observed evidence, no other family was scored on TEST. Current v2 DRAFT retains the exposed T1 TEST rows only temporarily for bookkeeping; replacement T1 drafting/authoring is blocked, and the corpus is not fit for clean G2. A fresh holdout must be independently authored and residual dependence reported; migration/relabel details remain undecided. No candidate adoption or formal qualification; no real-dialogue evaluation. |
| Adoption and integration | **Not approved; maintainer retains decision.** |
| External posts | **Not approved; maintainer retains decision.** |
| Merge and closure | **Not approved; maintainer retains decision.** |

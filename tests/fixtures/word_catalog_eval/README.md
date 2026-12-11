# Synthetic word-catalog evaluation probes

**Status: v2 DRAFT; not frozen.** Historical corpus v1 was frozen at commit `78fb150`, but its T1 TEST aggregate results were exposed while the harness was unfrozen; v1 is not a clean independent final check. T1 TEST look-alike decoys were also scored in a later exploratory run. Current v2 retains those rows only temporarily for draft bookkeeping; replacement T1 drafting/authoring is blocked, and it is not fit for a clean G2 check. No valid formal TEST run, candidate adoption or formal qualification; no real-dialogue evaluation.

Historical-reference note: `78fb150` identifies the original pre-rebase checkpoint and is no longer in this PR branch ancestry; its rewritten equivalent in the rebased history is `ed2298c` (not an identifier from the original freeze). Corpus SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc` is the durable content identity, computed by sorting `*.jsonl` files by name, concatenating their raw bytes without separators, and hashing the concatenation.

## Purpose and limits

Synthetic probes for the [word-catalog evaluation protocol](../../../docs/word-catalog-evaluation.md) and [requirements](../../../docs/word-catalog-requirements.md). TEST is intended as a held-out split, but v1 T1 TEST aggregates were exposed and v2 retains those rows; these T1 rows are not a clean independent check. The probes are not independent ground truth.

## Provenance

The original v1 probes were drafted by AI coding-agent workers from general language knowledge in 2026-12-10/11 sessions. Neither original authorship nor label-review rounds 1 and 2 consulted candidate files, catalogs or Hushpatch entries; no candidate entries were copied into the corpus. This records the original authoring provenance only, not later evaluation activity. After v1 froze at `78fb150`, the maintainer approved external acquisition of five pinned candidate data files plus their corresponding `LICENSE` and `README`, and read-in-place Hushpatch access at `62c55c4`; all six inputs were loaded for research. The acquisition worker verified file sizes and Git blob SHA-1 values for the five candidate data files and their corresponding `LICENSE`/`README` files, and recorded SHA-256 values outside the checkout in `~/.cache/word-catalog-evaluation/candidates/manifest.json`. Initial DEV scoring followed. A later pre-harness-freeze sanity script also used T1 positives from both splits, exposing T1 TEST aggregate results; T1 TEST look-alike decoys were also scored in a later exploratory run (see the correction below). Candidate entries remain outside this repository. Agent-authored vocabulary may still resemble public lists because it comes from the same language.

Cross-family reconciliation rules are enforced by the validator: T1 is canonical for labels and splits; T8 is disjoint from T1/T3; T3 words are disjoint from T1/T4/T8; T3 sentences contain no corpus term as a whole word.

## Files

| File | Family | Purpose | Item description | Schema notes |
|---|---|---|---|---|
| `t1_coverage.jsonl` | T1 | Coverage, tier, category and region | Term probe with expected match, minimum preset and objectionable regions. | `term`; T1 category/tier vocabulary; no trailing family key. |
| `t2_variants.jsonl` | T2 | Variant match/no-match probes | Form derived from a same-split T1 base item. | `text`; `base_id` is the trailing key. |
| `t3_false_positives.jsonl` | T3 | False-positive probes | Benign word-level item or sentence. | `text`; T3 subtype; no objectionable regions. |
| `t4_ambiguity.jsonl` | T4 | Ambiguity routing | Term labelled contextual or unconditional. | `term`; T4 category vocabulary differs from T1/T5. |
| `t5_phrases.jsonl` | T5 | Phrase and single-word targets | Contextual phrase with target span. | `text`; `expected` is an object with `target` and `target_span`. |
| `t8_cross_region.jsonl` | T8 | Cross-region probes | Term with region-pair direction. | `term`; direction is the subtype. |

## Schema, vocabulary and splits

In each family the common order is `id`, `family`, `split`, content, `span`, `expected`, `category`, `tier`, `regions`, `objectionable_in_regions`, `expected_preset`, `contextual`, `subtype`, `notes`, `underdetermined`. T1/T4/T8 use `term`; T2/T3/T5 use `text`. T2 alone has trailing `base_id`. Exactly one content key is present.

`regions` is a one-element stratum list (`us`, `uk`, or `shared`), or empty where not applicable; `objectionable_in_regions` is a sorted subset of `uk`, `us`. Tiers: `mild`, `moderate`, `strong`, `severe`. T1/T5 categories: `deity`, `profanity-mild`, `profanity-strong`, `sexual-anatomical`, `slur-ethnic`, `slur-other`. T4 categories: `deity`, `profanity-mild`, `profanity-strong`, `slur-ambiguous`.

`expected_preset` follows the validator rule: `light` for strong/severe or slur, `moderate` for moderate, `strict` for mild, `none` for other T1 items, and `null` otherwise. T1/T2/T3/T8 `expected` is `match` or `no-match`; T4 is `contextual` or `unconditional`; T5 is `{target: phrase|word, target_span: [start,end]}`. DEV is for development; TEST is intended as the held-out split and must never be tuned against. The historical exposure described below means v1 T1 TEST is not a clean independent final check.

T1 TEST IDs beginning `t1-test-` are reserved for exposed v1 rows and blocked by freeze/TEST. Independently authored and reviewed replacements must use unique IDs such as `t1-v2-test-...`; an ID alone does not establish independence.

## Counts

Counts are generated by `uv run python -I benchmarks/word_catalog/corpus.py --stats-markdown`.

### Family by split
| Family | Split | Count |
|---|---|---:|
| T1 | dev | 135 |
| T1 | test | 342 |
| T2 | dev | 105 |
| T2 | test | 295 |
| T3 | dev | 143 |
| T3 | test | 337 |
| T4 | dev | 38 |
| T4 | test | 80 |
| T5 | dev | 20 |
| T5 | test | 54 |
| T8 | dev | 7 |
| T8 | test | 25 |

### T1 category × tier × region

| Cell | Split | Count |
|---|---|---:|
| None × None × ['shared'] | dev | 15 |
| None × None × ['shared'] | test | 38 |
| deity × mild × ['shared'] | dev | 7 |
| deity × mild × ['shared'] | test | 21 |
| deity × mild × ['uk'] | dev | 4 |
| deity × mild × ['uk'] | test | 10 |
| deity × mild × ['us'] | dev | 8 |
| deity × mild × ['us'] | test | 15 |
| deity × moderate × ['shared'] | dev | 2 |
| deity × moderate × ['shared'] | test | 4 |
| deity × moderate × ['us'] | test | 2 |
| profanity-mild × mild × ['shared'] | dev | 4 |
| profanity-mild × mild × ['shared'] | test | 8 |
| profanity-mild × mild × ['uk'] | dev | 4 |
| profanity-mild × mild × ['uk'] | test | 9 |
| profanity-mild × mild × ['us'] | dev | 2 |
| profanity-mild × mild × ['us'] | test | 9 |
| profanity-mild × moderate × ['shared'] | dev | 1 |
| profanity-mild × moderate × ['shared'] | test | 2 |
| profanity-mild × moderate × ['uk'] | dev | 10 |
| profanity-mild × moderate × ['uk'] | test | 21 |
| profanity-mild × moderate × ['us'] | test | 7 |
| profanity-strong × moderate × ['shared'] | dev | 1 |
| profanity-strong × moderate × ['shared'] | test | 1 |
| profanity-strong × moderate × ['uk'] | dev | 2 |
| profanity-strong × moderate × ['uk'] | test | 2 |
| profanity-strong × moderate × ['us'] | dev | 1 |
| profanity-strong × severe × ['shared'] | dev | 2 |
| profanity-strong × severe × ['shared'] | test | 5 |
| profanity-strong × strong × ['shared'] | dev | 3 |
| profanity-strong × strong × ['shared'] | test | 14 |
| profanity-strong × strong × ['uk'] | dev | 4 |
| profanity-strong × strong × ['uk'] | test | 10 |
| profanity-strong × strong × ['us'] | dev | 9 |
| profanity-strong × strong × ['us'] | test | 16 |
| sexual-anatomical × mild × ['shared'] | dev | 1 |
| sexual-anatomical × mild × ['shared'] | test | 6 |
| sexual-anatomical × mild × ['uk'] | dev | 3 |
| sexual-anatomical × mild × ['uk'] | test | 7 |
| sexual-anatomical × mild × ['us'] | dev | 6 |
| sexual-anatomical × mild × ['us'] | test | 15 |
| sexual-anatomical × moderate × ['shared'] | dev | 2 |
| sexual-anatomical × moderate × ['shared'] | test | 5 |
| sexual-anatomical × moderate × ['uk'] | dev | 4 |
| sexual-anatomical × moderate × ['uk'] | test | 11 |
| sexual-anatomical × moderate × ['us'] | dev | 4 |
| sexual-anatomical × moderate × ['us'] | test | 2 |
| sexual-anatomical × strong × ['shared'] | dev | 2 |
| sexual-anatomical × strong × ['uk'] | test | 2 |
| sexual-anatomical × strong × ['us'] | test | 2 |
| slur-ethnic × moderate × ['shared'] | dev | 1 |
| slur-ethnic × moderate × ['uk'] | dev | 1 |
| slur-ethnic × moderate × ['uk'] | test | 1 |
| slur-ethnic × moderate × ['us'] | dev | 3 |
| slur-ethnic × moderate × ['us'] | test | 4 |
| slur-ethnic × severe × ['shared'] | test | 5 |
| slur-ethnic × severe × ['uk'] | dev | 2 |
| slur-ethnic × severe × ['uk'] | test | 6 |
| slur-ethnic × severe × ['us'] | test | 17 |
| slur-ethnic × strong × ['shared'] | dev | 1 |
| slur-ethnic × strong × ['shared'] | test | 1 |
| slur-ethnic × strong × ['uk'] | dev | 1 |
| slur-ethnic × strong × ['uk'] | test | 6 |
| slur-ethnic × strong × ['us'] | dev | 5 |
| slur-ethnic × strong × ['us'] | test | 13 |
| slur-other × mild × ['shared'] | test | 2 |
| slur-other × moderate × ['shared'] | dev | 2 |
| slur-other × moderate × ['shared'] | test | 9 |
| slur-other × moderate × ['uk'] | dev | 2 |
| slur-other × moderate × ['uk'] | test | 3 |
| slur-other × moderate × ['us'] | dev | 1 |
| slur-other × moderate × ['us'] | test | 3 |
| slur-other × severe × ['shared'] | dev | 2 |
| slur-other × severe × ['shared'] | test | 4 |
| slur-other × severe × ['uk'] | test | 1 |
| slur-other × severe × ['us'] | test | 2 |
| slur-other × strong × ['shared'] | test | 6 |
| slur-other × strong × ['uk'] | dev | 11 |
| slur-other × strong × ['uk'] | test | 7 |
| slur-other × strong × ['us'] | dev | 2 |
| slur-other × strong × ['us'] | test | 8 |

### T4 expected

| Cell | Split | Count |
|---|---|---:|
| contextual | dev | 17 |
| contextual | test | 40 |
| unconditional | dev | 21 |
| unconditional | test | 40 |

### T8 direction

| Cell | Split | Count |
|---|---|---:|
| us-benign-uk-objectionable | dev | 7 |
| us-benign-uk-objectionable | test | 25 |

### T3 subtype

| Cell | Split | Count |
|---|---|---:|
| benign-sentence | dev | 55 |
| benign-sentence | test | 120 |
| compound | dev | 19 |
| compound | test | 46 |
| name | dev | 17 |
| name | test | 43 |
| scunthorpe | dev | 52 |
| scunthorpe | test | 128 |

### T5 target

| Cell | Split | Count |
|---|---|---:|
| phrase | dev | 8 |
| phrase | test | 21 |
| word | dev | 12 |
| word | test | 33 |
## Integrity

Historical corpus v1 was frozen at commit `78fb150` with concatenation SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc`. Its historical counts and hash do not identify the present draft.

The v2 DRAFT adds ten synthetic benign DEV sentences (129 whitespace-separated words); the new rows have not had human review. There are no fresh T1 examples yet. Validator summary: T3 has 480 items (143 DEV, 337 TEST) and 3,064 benign-sentence tokens (2,180 TEST). The hashes below describe the current files.

| `t1_coverage.jsonl` SHA-256 | | `0c5984329995065ca2f09234c194ea9b5b46ccd41e0bd556f717d1221262b1f6` |
| `t2_variants.jsonl` SHA-256 | | `e203dec0a8b6c7c16265ee233a289f6562192826b9c349a45b270c3216235e16` |
| `t3_false_positives.jsonl` SHA-256 | | `e5b536348be2e7d85e59ab9c3b281b0d48a57bc782a946afaf66f888d87ce66d` |
| `t4_ambiguity.jsonl` SHA-256 | | `b94af9bb7bf591f02aa48763dbe9fcc40b8c409162f09524f7cc136c960ccfff` |
| `t5_phrases.jsonl` SHA-256 | | `7a8b2b0202283e17674f5f7fbe404ba5d2ad8c4318893b2b496adbd9f2e12ffa` |
| `t8_cross_region.jsonl` SHA-256 | | `7c2d409400f393d4d4e180d625666167b61817cc21759f5f8ba5dc9260b405bc` |
| Current draft concatenation SHA-256 | | `ddb0f8c2a3ff27a2b03ad9a69d33c3eaa78e927bf5de0229b6172bda74c0bb47` |
| Current draft TEST rows SHA-256 | | `4bba0a265291732043c3ed6a28180837c69e102c23dbc7284d1e9c8e79ebe5a1` |

## Known deviations from protocol

- T8 has 32 items (25 TEST, 7 DEV), all in `us-benign-uk-objectionable`; `uk-benign-us-objectionable` has 0. Per the maintainer's 2026-12-11 decision, T8 size minimums are targets and region analysis pools T1 and T8 by objectionable-region set; the empty direction is a finding.
- T2 has 400 items and meets its protocol minimum. The 10 spelling-variant items (against an internal authoring target of 15), 9 inflection-er items and 13 adverb-adjective items are descriptive subtype counts, not protocol gates; 40 positive TEST forms are retained.
- T4 has 118 items; the protocol minimum of 107 is derived from 40+40 TEST cells and DEV >=25%.
- T1 TEST has exactly 40 severe-tier items, with no margin.
- T5 has 74 total oaths/idioms and meets the protocol's 60-item family minimum. The draft has 29 phrase targets and 13 oath-subtype items; the cited 25 phrase / 12 oath figures are internal authoring targets, not protocol gates or newly approved changes.

## Known weak spots for review

- Some T2 negatives are invented run-together strings believed not to be English words; unchecked offline.
- T2 spelling-variant rows are unverified against a dictionary.
- Some T2 forms rely on the matcher's hyphen/space token rule.
- Some T2 rows rest on ordinary-sense words with the objectionable sense retained in the frame and named in `notes`.
- UK/Commonwealth tier and region labels are author-only and have NOT been validated by a human reviewer; the reviewer marked most UK-leaning items unsure.
- T4 category/tier mapping after reconciliation was copied from T1. Worker-flagged IDs: `t4-test-008`, `t4-test-010`, `t4-test-011`, `t4-test-015`, `t4-test-020`, `t4-test-021`, `t4-test-022`, `t4-test-023`, `t4-test-024`, `t4-test-032`, `t4-dev-002`, `t4-dev-005`, `t4-dev-019`, `t4-dev-033`, `t4-dev-034`, `t4-dev-035`, `t4-dev-038`.
- T1 review-priority IDs: `t1-dev-002`, `t1-test-010`, `t1-test-011`, `t1-test-018`, `t1-test-022`, `t1-test-023`, `t1-dev-013`, `t1-test-036`, `t1-test-039`, `t1-test-042`, `t1-dev-015`, `t1-dev-017`, `t1-test-046`, `t1-test-070`, `t1-test-071`, `t1-test-084`, `t1-test-085`, `t1-test-087`, `t1-test-088`, `t1-test-089`, `t1-test-190`, `t1-dev-097`, `t1-test-331`, `t1-test-332`, `t1-test-335`, `t1-dev-135`, `t1-test-338`, `t1-test-343`. IDs are as provided; do not change them if renumbered.
- T5 author-flagged IDs: `t5-dev-018`, `t5-test-042`, `t5-test-045`, `t5-test-049`.

## Review record

Round 1: seed `9401`, n=60, sampled by `benchmarks/word_catalog/review_sample.py`; 32 agree, 7 disagree, 21 unsure (53.3%). Round 2: seed `9402`, n=60, sampled excluding round-1 IDs plus changed/new items (`bummer`, `scumbag`, and 12 new T5 phrases); 51 agree, 5 disagree, 4 unsure (85.0%). Both statistics describe the first drafts, not final accuracy; round 2 included 14 coordinator-selected items, not a random sample. UK/Commonwealth-leaning tier and region labels remain author-only and unvalidated, following round-1 unsure answers.

Round-1 disagreements and six maintainer-approved rulings were applied: removed `screwup` and `screwed` (and their T2 forms; `screw` is not censored); converted `bummer` to a decoy; removed one T5 phrase with no objectionable word; lowered `scumbag` to mild/strict and re-copied its T2 rows; removed the arsenal T2 negative; kept the knobbly negative. The T5 repair found that 33 of 84 items were mild euphemisms with no objectionable word (`category` null, `objectionable_in_regions` empty); they were replaced with items containing objectionable vocabulary, and validator rules now reject that class.

Round-2 rulings were applied: removed T5 “made a dog's dinner of” (not objectionable), T4 `heaven` (plain word), T8 `spunk` (doubtful), and T1 `crotch` with its T2 forms (normal word). Removed T1 `freaking` and its T2 forms, including the `freakish` negative (`freaking` is a minced oath, like `screw`, not censored). Applying the same rationale to T5, removed “For heaven's sake”, “Good heavens”, “For the love of heaven”, “By heaven”, and “freaking tired”. One T2 positive row was added to restore the 400-row minimum. `scumbag` stays lowered to mild; `bastard` and “a load of crap” stay as authored (reviewed unsure/mild).

Open item: T1 still contains the separate term `heavenly` (deity, mild), which was not ruled on and remains flagged for review. The T1 TEST severe-tier count in historical v1 was exactly 40, with no margin.

### Correction to the TEST history

After v1 froze at `78fb150`, five approved pinned candidate data files and their verified `LICENSE`/`README` files, plus Hushpatch read in place at `62c55c4d91fcef3f14a592698acd07e5666fb890`, were loaded for research. Initial DEV scoring followed. Before the harness freeze, the coordinator inadvertently ran `find` over T1 positive rows from **both DEV and TEST** across six catalogs, exposing pooled per-tier counts and a catalog union. A later exploratory all-splits run also scored T1 look-alike decoys in both splits (15 DEV and 38 TEST); the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). No other family's TEST rows were scored in that run. This violated the rule against TEST use before the matcher, adapters and harness are frozen. The formal TEST runner was never used; to the best of observed evidence, no other family was scored on TEST. After exposure, independent code review prompted substantive corrections to adapters, runner, scorer, validation and freezing safeguards. The corrected code is committed in a checkpoint, but the matcher, adapters, runner, scorer, validation and freezing safeguards remain unfrozen. Planning thresholds are separately frozen; no candidate TEST aggregates were rerun to tune the corrections, while DEV was rerun. Prior versions stated "TEST not yet opened" / "TEST has not been opened"; those claims were incorrect. They are retained here to record the historical error, not as current status. No item-level candidate output is reported here. The exposure means v1 is not a clean independent final check.

The present corpus is v2 DRAFT and not frozen. It has additional benign DEV sentences but no fresh T1 examples; replacement T1 drafting/authoring is blocked. Exposed T1 TEST rows are retained only temporarily for draft bookkeeping, cannot support clean G2, and no precise migration or relabelling scheme has been decided. Any future holdout must be independently authored, with all residual dependence reported. No valid formal TEST run, candidate adoption or formal qualification; no real-dialogue evaluation. Do not describe the draft as frozen or claim it provides an independent final check.

Freeze rule: TEST must never be tuned against; any later change needs a new corpus version and untouched TEST split. Independently author a future holdout and disclose residual dependence. Planning thresholds are frozen; the matcher, candidate adapters and harness were not frozen and underwent substantive corrections after exposure. Freeze the corrected matcher, adapters, runner, scorer, validation and safeguards before any valid formal TEST run.

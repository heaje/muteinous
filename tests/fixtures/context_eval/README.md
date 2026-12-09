# Synthetic context-evaluation corpus

**Status: validated (automated structural checks only; maintainer review rounds 1 and 2 complete).**

## Purpose and limits

Synthetic word-in-context evaluation corpus for the [context-model evaluation protocol](../../../docs/context-model-evaluation.md). Limitation: synthetic, not independent ground truth.

Provenance: author-drafted (hand-written, no templating); maintainer review round 1 on 2026-12-03 (62 items, seed 9302, agreement 47/62 = 75.8%); labelling rules amended afterwards. Round 2: maintainer review on 2026-12-03 of 47 changed items (pool = items changed since round 1 plus flagged underdetermined items; seed 9303); 15 changed, agreement 32/47 = 68.1%.

Round-2 rulings: rooster `cock` is keep; weathercock and vulgar uses are censor. Neutral discussion of `nip` is keep. Former “ambiguous” calls are recorded as underdetermined with best-guess labels. Some sampled sentences were later rewritten by their authors for unrelated reasons (`test-deity2-p01`, `test-deity2-026`, and `test-deity2-055` for few-shot leakage); those rewrites were not re-reviewed.

## Schema and split rules

| Field | Meaning |
|---|---|
| `id` | Stable item identifier. |
| `split` | `dev` or `test`. |
| `text` | Bounded context with target markers removed. |
| `span` | `[start, end)` zero-based Unicode code-point offsets into `text`. |
| `matched` | Exact non-empty target occurrence, equal to `text[start:end]`. |
| `category` | `deity`, `profanity-mild`, `profanity-strong`, or `slur-ambiguous`. |
| `label` | `censor` or `keep`. |
| `subtype` | Use/context subtype. |
| `difficulty` | Author-assigned difficulty. |
| `speaker_meta` | Whether optional speaker metadata is present. |
| `underdetermined` | Boolean flag for unresolved context; the item retains its best-guess binary label. |
| `notes` | Authoring rationale. |

`dev` is for prompt/threshold development and few-shot selection. `test` is frozen and untouched until measurement; do not tune against it.

## Frozen few-shot DEV item IDs

- `dev-deity-001` — “God, grant us patience.” (`keep`)
- `dev-mild-001` — “The ass brayed in the field.” (`keep`)
- `dev-slur-001` — neutral mention (`censor`)
- `dev-mild-002` — “You are a damn fool.” (`censor`)

## Counts by split, category, and label

Counts are calculated from `corpus.jsonl` by script.

| Split | Category | Censor | Keep | Total |
|---|---|---:|---:|---:|
| dev | deity | 22 | 23 | 45 |
| dev | profanity-mild | 23 | 22 | 45 |
| dev | profanity-strong | 23 | 17 | 40 |
| dev | slur-ambiguous | 18 | 12 | 30 |
| dev | **Total** | **86** | **74** | **160** |
| test | deity | 61 | 59 | 120 |
| test | profanity-mild | 59 | 61 | 120 |
| test | profanity-strong | 91 | 53 | 144 |
| test | slur-ambiguous | 31 | 19 | 50 |
| test | **Total** | **242** | **192** | **434** |

## Underdetermined counts

| Split | Category | Underdetermined | Total |
|---|---|---:|---:|
| dev | deity | 3 | 45 |
| dev | profanity-mild | 1 | 45 |
| dev | profanity-strong | 3 | 40 |
| dev | slur-ambiguous | 2 | 30 |
| dev | **Total** | **9** | **160** |
| test | deity | 5 | 120 |
| test | profanity-mild | 6 | 120 |
| test | profanity-strong | 6 | 144 |
| test | slur-ambiguous | 5 | 50 |
| test | **Total** | **22** | **434** |

## Subtype totals by split

| Subtype | DEV | TEST | Total |
|---|---:|---:|---:|
| animal | 20 | 43 | 63 |
| exclamation | 35 | 84 | 119 |
| idiom | 3 | 21 | 24 |
| insult | 43 | 104 | 147 |
| literal | 4 | 46 | 50 |
| mention-vs-use | 8 | 34 | 42 |
| place | 2 | 3 | 5 |
| proper-name | 10 | 24 | 34 |
| quotation | 16 | 21 | 37 |
| religious | 8 | 19 | 27 |
| title | 4 | 27 | 31 |
| tool | 7 | 8 | 15 |

## Round-1 maintainer record

Seed `9302`; 62 items; agreement 47/62 = 75.8%. Each sampled ID is paired with the maintainer label; disagreements are listed separately.

`test-deity1-049`=censor, `test-deity2-060`=keep, `dev-deity-015`=censor, `test-deity1-007`=censor, `test-deity2-017`=censor, `test-deity1-003`=censor, `test-deity2-032`=censor, `test-deity2-023`=censor, `test-deity1-005`=censor, `test-deity1-028`=censor, `dev-deity-022`=keep, `test-deity1-042`=keep, `test-deity2-044`=keep, `test-deity1-014`=keep, `dev-deity-028`=keep, `test-deity1-029`=keep, `test-deity2-041`=keep, `test-deity1-002`=keep, `test-mild2-009`=censor, `test-mild2-015`=keep, `dev-mild-005`=censor, `dev-mild-025`=censor, `dev-mild-011`=censor, `test-mild1-p01-b`=censor, `dev-mild-026`=censor, `dev-mild-021`=censor, `test-mild1-038`=keep, `dev-mild-019`=censor, `dev-mild-045`=keep, `test-mild2-039`=keep, `test-mild2-021`=keep, `test-mild1-002`=keep, `test-mild1-033`=keep, `test-mild1-041`=keep, `dev-mild-036`=keep, `test-mild1-008`=keep, `dev-strong-040`=censor, `test-strong1-050`=censor, `dev-strong-001`=censor, `test-strong1-018`=censor, `dev-strong-007`=censor, `test-strong2-023`=censor, `test-strong1-014`=censor, `test-strong2-001`=censor, `test-strong1-020`=censor, `test-strong1-034`=censor, `dev-strong-026`=keep, `dev-strong-031`=keep, `dev-strong-037`=keep, `test-strong2-p01-b`=censor, `test-strong2-038`=censor, `test-strong2-044`=censor, `test-strong1-036`=censor, `dev-slur-029`=censor, `test-slur-050`=keep, `test-slur-001`=censor, `test-slur-012`=censor, `dev-slur-026`=censor, `test-slur-033`=keep, `dev-slur-012`=keep, `test-slur-046`=keep, `test-slur-030`=censor

Disagreements (15): `test-deity1-049`, `test-deity2-060`, `test-mild2-009`, `test-mild2-015`, `test-mild1-038`, `dev-strong-040`, `test-strong1-050`, `test-strong1-034`, `test-strong2-p01-b`, `test-strong2-038`, `test-strong2-044`, `test-strong1-036`, `dev-slur-029`, `test-slur-050`, `test-slur-030`

## Round-2 maintainer record

Seed `9303`; 47 changed-item sample IDs (draw order followed by mandatory additions):

`test-deity1-034`, `test-deity1-016`, `test-deity1-049`, `dev-deity-007`, `test-deity2-p01-b`, `test-deity2-058`, `test-deity2-059`, `test-mild2-009`, `dev-mild-021`, `dev-mild-043`, `test-mild1-046`, `test-strong2-009`, `dev-strong-032`, `test-strong1-050`, `test-strong2-003`, `test-strong2-034`, `test-strong2-016`, `test-strong1-043`, `test-strong2-030`, `test-strong2-054`, `test-strong2-p01-a`, `dev-strong-038`, `test-strong2-005`, `test-strong3-006`, `test-strong3-017`, `test-strong3-023`, `test-strong2-p01-b`, `test-strong3-012`, `test-strong3-021`, `dev-slur-015`, `dev-slur-029`, `test-slur-011`, `test-slur-028`, `test-slur-050`, `test-slur-026`, `dev-deity-042`, `dev-deity-043`, `dev-deity-044`, `dev-mild-042`, `dev-mild-044`, `dev-slur-030`, `dev-strong-039`, `dev-strong-040`, `test-deity1-015`, `test-deity2-060`, `test-mild1-044`, `test-mild1-045`

Changed by maintainer (15): `test-deity2-058`, `test-deity2-059`, `dev-mild-043`, `test-strong2-009`, `dev-strong-032`, `test-strong2-054`, `dev-strong-038`, `dev-slur-015`, `dev-slur-029`, `test-slur-011`, `test-slur-028`, `test-slur-050`, `dev-deity-043`, `dev-mild-044`, `test-deity2-060`

Agreement: 32/47 = 68.1%.

## Integrity

SHA-256 (`corpus.jsonl`): `ff1d8203e0c07ea5791069b22433a075c6d74ac672008ca4db97f17f7f0b028f`

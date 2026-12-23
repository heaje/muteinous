# Language-heuristic measurement protocol — Issue #153

**Status: the count step has run; the protocol sample has not been drawn or labelled, and no results are published. After the count run, the maintainer spot-checked a handful of hand-picked file pairs by ear in the local interface; this was not the protocol's random sample, and no metrics were computed. [#153](https://github.com/heaje/muteinous/issues/153) stays open.** This document does not itself authorize access to any installation or private data. The maintainer's choices of 2026-12-23 are [recorded below](#maintainer-decisions-2026-12-23).

## Question

When no explicit language metadata exists, how often do the [shared language heuristics](language-assessment.md#heuristics-and-limits) wrongly treat real installed audio? A wrong `UNSUPPORTED` leaves English audio unanalyzed and unfiltered ([speech job](language-assessment.md#persisted-evidence-and-speech-job-eligibility-179)). A wrong `ENGLISH` reports non-English audio as verified English. Non-English audio left `UNKNOWN` is attempted by the English pipeline with an unverified-coverage warning ([D52](architecture/decisions-language.md#d52--attempt-english-filtering-for-unknown-language-content-with-coverage-warning)).

Background: [D54](architecture/decisions-language.md#d54--establish-content-language-from-reliable-metadata-plus-cautious-heuristics), [D174](architecture/decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) and the [2026-12-10 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

## Signals

All of these are in scope. Two cannot be measured until something supplies their input.

| Signal | Input today | State |
| --- | --- | --- |
| Locale pair with region allowlist | Scanned relative path | Measurable |
| Bare language-code directory | Scanned relative path | Measurable |
| Language-name token | Scanned relative path | Measurable |
| Conflicting path signals (`UNKNOWN` / `CONFLICT`) | Scanned relative path | Measurable |
| Source-text script signal | None: no reader or plugin supplies source text | Needs extraction, not built ([#223](https://github.com/heaje/muteinous/issues/223)) |
| Language tags, including the three-letter catch-all | None: no reader or plugin supplies hints or portions | Needs extraction, not built ([#223](https://github.com/heaje/muteinous/issues/223)) |

The AST reader accepts only a fixed header with no text or language field. The WAV reader skips every chunk except `fmt ` and `data`. A WAV file can hold language tags or text in other chunks (`LIST`/`INFO` `ILNG`, `adtl`, `bext`, `iXML`); whether real installations use them is unknown. Path heuristics never reach the three-letter catch-all and never produce `MIXED`.

Each run counts, per installation, the WAV files carrying each of those chunks (counts only, contents not retained), to show whether tag extraction would have any input.

The path and name baseline runs first, without waiting for extraction. Extraction is separate work, tracked in [#223](https://github.com/heaje/muteinous/issues/223). Before text or tags are measured, a reviewed amendment to this document defines their strata (including any `MIXED` verdicts) and how labels apply, within the same per-installation clip limit.

## Installations and sampling

- The maintainer names the installations, or asks the coordinator to pick a representative set, in the separate run authorization. Suggested mix: at least three, at least two of them with non-English voice audio installed, and at least one English-only install. Titles stay private; the report identifies installations only by letter.
- Only occurrences the current scanner produces are covered (the WAV and AST formats). Files it cannot read are counted, not sampled. The scan root is the folder the application would select, because heuristics see only paths relative to it.
- Each installation is scanned read-only with no hints. Every occurrence is assessed, and exact counts are taken by verdict, basis and matched rule.
- At most 170 clips are labelled per installation, drawn uniformly at random, with a recorded seed, from each verdict stratum. A stratum smaller than its sample size is taken whole.

| Stratum | Clips per installation |
| --- | --- |
| `UNSUPPORTED` (skipped) | 60 |
| `ENGLISH` | 30 |
| `UNKNOWN` / `NONE` | 60 |
| `UNKNOWN` / `CONFLICT` | 20 |

For short voice lines this is roughly 15–20 minutes of listening per installation (an estimate, not measured). No clips are added or replaced after labelling starts.

## Ground truth

The maintainer labels by ear. Sampled clips are presented in one shuffled list under opaque names, with path, title, verdict and matched rule hidden, so the label does not depend on the evidence being tested. Listen only until the language is clear, then choose one:

| Label | Meaning |
| --- | --- |
| `english` | Speech, all English |
| `not-english` | Speech, no English |
| `mixed` | Speech with both |
| `no-speech` | Effects, music, silence, grunts and other sounds with no language |
| `unsure` | Speech whose language cannot be judged |

There is no transcription and no second labeller. These are one person's judgments.

## Metrics

Per installation, for each stratum `s`: `N_s` is its occurrence count; `n_s` is the sampled clips excluding `unsure`; `e_s` is those labelled `english` or `mixed`; `f_s` is those labelled `not-english` or `mixed`. Estimated occurrences containing English are `E_s = N_s × e_s / n_s`, and containing non-English are `F_s = N_s × f_s / n_s`. A stratum with no occurrences contributes zero; one whose sampled clips are all `unsure` leaves every metric that uses it not measured.

| ID | Metric | Numerator | Denominator |
| --- | --- | --- | --- |
| M1 | False-skip rate for English content | `E_skipped` | Sum of `E_s` over all strata |
| M2 | English share of skips | `e_skipped` | Skipped clips labelled `english`, `not-english` or `mixed` |
| M3 | False verified-English share | `f_english` | `ENGLISH`-verdict clips labelled `english`, `not-english` or `mixed` |
| M4 | Non-English not skipped | Sum of `F_s` over all strata except skipped | Sum of `F_s` over all strata |

M4 is also split into the part classified `ENGLISH` and the part classified `UNKNOWN`. The `UNKNOWN` part is the issue's false unknowns. Label counts are reported for every stratum, so English left `UNKNOWN` (filtered, but unverified) is visible too. `mixed` counts in both directions: skipping it loses English, and calling it verified English is wrong.

## Reporting, with no pass mark

The first run is a baseline of the path and name signals. It has no thresholds and no pass or fail. The maintainer's note of 2026-12-23: "Let's evaluate what the current performance is like before coming up with arbitrary values".

- Each metric is reported per installation with its raw sample counts, including `unsure` clips. A zero denominator is "not measured", not zero. Errors are also counted by matched rule.
- M1–M4, including the two parts of M4, are also computed with every `unsure` clip included and counted against the heuristic: as `english` in the skipped stratum and as `not-english` in every other stratum.
- Installations are not pooled, because one large installation would hide the others. If fewer than two have skipped occurrences, the report says the skip path was barely observed.
- The samples are small. No English clip among 60 sampled skips is still compatible, at 95% confidence, with up to about 5% of skips being English even if draws were independent, and files in one folder are correlated. A small wrongly-read folder can be missed.

Thresholds are decided after the maintainer sees the baseline, and recorded in a reviewed change. Testing the heuristics against them needs a fresh sample, since the baseline figures informed the choice.

## Private data

- Installations are read-only. No downloads, network use or speech models are needed.
- Paths, file and folder names, titles, audio, chunk contents, hashes, the clip-to-path map and per-clip labels stay in a private directory outside the repository and the installations. Delete the copied clips once the report is accepted.
- The repository receives only counts and rates per anonymous installation, after the maintainer approves the exact figures and wording. No per-token counts, which would reveal which languages a game ships.

## Before any measurement

Real data comes first (maintainer decision of 2026-12-23): the count step may run with a rough local script, with no synthetic tests and no reviewed PR beforehand. The script is cleaned up, tested and reviewed later only if it proves worth keeping.

1. The maintainer separately authorizes the run and which installations it reads.
2. The script reuses the existing scan and `assess_language`, attributes each verdict to a matched rule, stops if that attribution disagrees with the verdict, and counts WAV chunks. [`scripts/validate_installation.py`](../scripts/validate_installation.py) does not do this today.
3. The protocol revision, code revision, rules signature and seed are recorded before labelling.

Drawing the sample, presenting clips blind and computing the metrics are not built.

### Count run of 2026-12-23

With the maintainer's authorization, a rough script outside the repository read four installations picked by the coordinator, called A–D. Code revision `b3854391b1b0ac318c6f137284679d023cc0dd0b`, rules signature `9ebc18463065304ed9dc3ddbf04e760fde28f2204c9dfb32711866f2cb88f23f` (`path-language-v1`). It scanned read-only with no hints, assessed every scanned occurrence, counted verdicts, bases and matched rules, counted WAV chunks, and counted the files the scanner could not read. Files it could not read were not assessed, so the counts cover only what the scanner could read. The script run itself did not sample, play or label clips, and M1–M4 were not computed. The output stays private; publishing any figure needs the maintainer's approval. After that run, the maintainer spot-checked a handful of hand-picked file pairs by ear in the local interface; this was not the protocol's random sample, and no metrics were computed.

## From results to changes

The results and their limits are reported in a new document in the repository. A measurement never changes behavior by itself.

- If a change is wanted, a separate reviewed PR proposes it, for example narrowing or removing a token or rule, or no longer skipping speech analysis on a heuristic-only verdict. It must stay generic ([D132](architecture/decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase)), add synthetic tests, change the rules signature when rules change, update the [guide](language-assessment.md), and record a decision amendment if it changes a decided behavior.
- After a change, the measured samples are development evidence. Confirming the fix needs a fresh sample, preferably from installations not used before.
- Whether the results close #153 is the maintainer's call.

Unsupported-language behavior of speech recognition itself belongs to [#201](https://github.com/heaje/muteinous/issues/201), not this protocol.

## Maintainer decisions (2026-12-23)

| Choice | Decision |
| --- | --- |
| Signals | Measure path and name signals, the source-text script signal and language tags. |
| Order | Run the path and name baseline first, without waiting for extraction, which is tracked in [#223](https://github.com/heaje/muteinous/issues/223). |
| Pass mark | None for now. Run a baseline first and decide thresholds from the results. |
| Sample | Up to 170 clips per installation. |
| Publication | Only counts and rates. |
| Tooling | Run on real installations first with a rough script, with no synthetic tests or reviewed harness PR before the run. Clean it up and test it later only if it proves worth keeping. |
| Count run | Authorized: read-only scanning of installed games, with the coordinator picking a representative set. |

Not decided: drawing and labelling the listening sample, and which figures, if any, to publish.

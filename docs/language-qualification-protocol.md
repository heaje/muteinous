# Language-heuristic measurement protocol — Issue #153

**Status: proposed. The thresholds and choices under [Maintainer decisions](#maintainer-decisions) are not yet decided, nothing has been measured, and this document authorizes no access to any installation or private data.** [#153](https://github.com/heaje/muteinous/issues/153) stays open.

## Question

When no explicit language metadata exists, how often do the [shared language heuristics](language-assessment.md#heuristics-and-limits) wrongly treat real installed audio? A wrong `UNSUPPORTED` leaves English audio unanalyzed and unfiltered ([speech job](language-assessment.md#persisted-evidence-and-speech-job-eligibility-179)). A wrong `ENGLISH` reports non-English audio as verified English. Non-English audio left `UNKNOWN` is attempted by the English pipeline with an unverified-coverage warning ([D52](architecture/decisions-language.md#d52--attempt-english-filtering-for-unknown-language-content-with-coverage-warning)).

Background: [D54](architecture/decisions-language.md#d54--establish-content-language-from-reliable-metadata-plus-cautious-heuristics), [D174](architecture/decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) and the [2026-12-10 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

## Signals

| Signal | Measured | Reason |
| --- | --- | --- |
| Locale pair with region allowlist | Yes | Reads the scanned relative path. |
| Bare language-code directory | Yes | Same. |
| Language-name token | Yes | Same. |
| Conflicting path signals (`UNKNOWN` / `CONFLICT`) | Yes | Same. |
| Source-text script signal | No | No scan or plugin supplies source text, so it has no real input. |
| Tag classification, including the three-letter catch-all | No | No plugin supplies hints or portions. Path heuristics never reach the catch-all. |

Unmeasured signals stay qualified on synthetic fixtures only, and the report says so. Heuristics never produce `MIXED`.

## Installations and sampling

- The maintainer names the installations in the separate authorization. Proposed: at least three, at least two of them with non-English voice audio installed, and at least one English-only install. Titles stay private; the report calls them A, B, C.
- Only occurrences the current scanner produces are covered (the WAV and AST formats). Files it cannot read are counted, not sampled. The scan root is the folder the application would select, because heuristics see only paths relative to it.
- Each installation is scanned read-only with no hints. Every occurrence is assessed, and exact counts are taken by verdict, basis and matched rule.
- Listening samples are drawn uniformly at random, with a recorded seed, from each verdict stratum of each installation. A stratum smaller than its sample size is taken whole.

| Stratum | Clips per installation |
| --- | --- |
| `UNSUPPORTED` (skipped) | 60 |
| `ENGLISH` | 30 |
| `UNKNOWN` / `NONE` | 60 |
| `UNKNOWN` / `CONFLICT` | 20 |

That is at most 170 clips per installation, roughly 15–20 minutes of listening for short voice lines (an estimate, not measured). No clips are added or replaced after labelling starts.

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

Per installation, for each stratum `s`: `N_s` is its occurrence count; `n_s` is the sampled clips excluding `unsure`; `e_s` is those labelled `english` or `mixed`; `f_s` is those labelled `not-english` or `mixed`. Estimated occurrences containing English are `E_s = N_s × e_s / n_s`, and containing non-English are `F_s = N_s × f_s / n_s`. A stratum with no occurrences contributes zero; one whose sampled clips are all `unsure` leaves every metric that uses it inconclusive.

| ID | Metric | Numerator | Denominator |
| --- | --- | --- | --- |
| M1 | False-skip rate for English content | `E_skipped` | Sum of `E_s` over all strata |
| M2 | English share of skips | `e_skipped` | Skipped clips labelled `english`, `not-english` or `mixed` |
| M3 | False verified-English share | `f_english` | `ENGLISH`-verdict clips labelled `english`, `not-english` or `mixed` |
| M4 | Non-English not skipped | Sum of `F_s` over all strata except skipped | Sum of `F_s` over all strata |

M4 is also split into the part classified `ENGLISH` and the part classified `UNKNOWN`. The `UNKNOWN` part is the issue's false unknowns. Label counts are reported for every stratum, so English left `UNKNOWN` (filtered, but unverified) is visible too. `mixed` counts in both directions: skipping it loses English, and calling it verified English is wrong.

Each metric is reported with its raw sample counts, including `unsure` clips. A zero denominator is "not measured", not zero. Errors are also counted by matched rule. Installations are not pooled for pass or fail, because one large installation would hide the others.

## Proposed thresholds

| Metric | Proposed rule, per installation |
| --- | --- |
| M1 | At most 1% |
| M3 | At most 2% |
| M2, M4 | Reported only |

The result is `pass`, `fail` or `inconclusive`. M1 and M3 are computed on the point estimate, then again with every `unsure` clip included and counted against the heuristic: as English in the skipped stratum and as `not-english` in every other stratum. If the two computations disagree on pass or fail, the metric is `inconclusive`. The skip path is inconclusive overall unless at least two installations have skipped occurrences.

These samples screen for gross errors; they do not prove a rate. No English clip among 60 sampled skips is still compatible, at 95% confidence, with up to about 5% of skips being English even if draws were independent, and files in one folder are correlated. A small wrongly-read folder can be missed.

## Private data

- Installations are read-only. No downloads, network use or speech models are needed.
- Paths, file and folder names, titles, audio, hashes, the clip-to-path map and per-clip labels stay in a private directory outside the repository and the installations. Delete the copied clips once the report is accepted.
- The repository receives only counts, rates and matched-rule totals per anonymous installation, after the maintainer approves the exact figures and wording. No per-token counts, which would reveal which languages a game ships.

## Before any measurement

1. The maintainer decides the items below, and the decisions are recorded here in a reviewed change.
2. A small measurement harness is written with synthetic tests and reviewed in its own PR. It reuses the existing scan and `assess_language`, attributes each verdict to a matched rule, stops if that attribution disagrees with the verdict, samples, presents clips blind and writes aggregates. [`scripts/validate_installation.py`](../scripts/validate_installation.py) does not do this today.
3. The maintainer separately authorizes the run and names the installations.
4. The protocol revision, code revision, rules signature and seed are recorded before labelling.

## From results to changes

The results and their limits are reported in a new document in the repository. A measurement never changes behavior by itself.

- **Pass:** the report may say the path signals met these thresholds on the sampled installations, and nothing wider. Whether that closes #153 is the maintainer's call.
- **Fail:** a separate reviewed PR proposes a fix, for example narrowing or removing a token or rule, or no longer skipping speech analysis on a heuristic-only verdict. It must stay generic ([D132](architecture/decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase)), add synthetic tests, change the rules signature when rules change, update the [guide](language-assessment.md), and record a decision amendment if it changes a decided behavior.
- **After a change:** the measured samples are now development evidence. Confirming the fix needs a fresh sample, preferably from installations not used before.

Unsupported-language behavior of speech recognition itself belongs to [#201](https://github.com/heaje/muteinous/issues/201), not this protocol.

## Maintainer decisions

| Decision | Recommendation |
| --- | --- |
| Measure path signals only, leaving the script signal and tags unqualified | Yes. Measuring them needs text or metadata extraction that does not exist. |
| Thresholds | M1 at most 1%, M3 at most 2%, M2 and M4 report only. |
| Sample size and installations | The table above, on at least three installations. |
| Publication | Aggregates per anonymous installation, approved before commit. |

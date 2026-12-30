# Shared language assessment — Issue #96

This guide describes the current implementation in [`core/filtering/language/`](../src/muteinous/core/filtering/language/). It is not a claim of production qualification.

## Purpose and status

Issue [#96](https://github.com/heaje/muteinous/issues/96) implements shared language assessment for the M3.5 filtering scope, following [D51–D65](architecture/decisions-language.md#d51--english-only-initial-filtering-with-language-extensible-foundations) and [D174](architecture/decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation). The implementation is qualified only with generic synthetic tests, not on real installations. It adds assessment and target-isolation APIs, not Apply, native reconstruction, or UI. Issue [#179](https://github.com/heaje/muteinous/issues/179) added [persisted evidence and speech-job eligibility](#persisted-evidence-and-speech-job-eligibility-179).

## API and ownership

The package is [`src/muteinous/core/filtering/language/`](../src/muteinous/core/filtering/language/):

- [`evidence.py`](../src/muteinous/core/filtering/language/evidence.py) defines `LanguagePortion`, the immutable value stored in the per-segment portions mapping, and `with_language_evidence`, which binds evidence to a scan.
- [`rules.py`](../src/muteinous/core/filtering/language/rules.py) defines tag interpretation, source-bound heuristics, and `RulesSignature`.
- [`isolation.py`](../src/muteinous/core/filtering/language/isolation.py) defines `EditGuard` and conservative audio frame calculations.
- [`outcome.py`](../src/muteinous/core/filtering/language/outcome.py) defines verdicts, outcomes, coverage, fingerprints, `assess_language`, classification, and `resolve_targets`.
- [`__init__.py`](../src/muteinous/core/filtering/language/__init__.py) exports the public package API.

Exports include `CoverageStatus`, `EditGuard`, `Eligibility`, `EvidenceBasis`, `LanguageAssessment`, `LanguageClass`, `LanguageCoverage`, `LanguageOutcomeFingerprint`, `LanguagePortion`, `LanguageVerdict`, `RulesSignature`, `SegmentLanguageOutcome`, `TargetDisposition`, `TargetResolution`, `assess_language`, `classify_tag`, `edit_extent_frames`, `language_rules_signature`, `resolve_targets`, and `with_language_evidence`.

The entry point is `assess_language(scan, *, asset_hints=None, segment_hints=None, portions=None, source_texts=None)`. Pass the optional evidence as plain asset-/segment-scoped mappings, as required by D64. An omitted (`None`) hint or portion mapping uses the evidence stored in the scan; an empty mapping ignores it. In `portions`, tuple/list values are read element by element; a value that is not a tuple/list is treated as one malformed, unclassified portion with no usable ranges. `LanguagePortion` is the only evidence value type; the maintainer accepted its use as a mapping value on 2026-12-10 (96-D02 in the [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96)). `source_texts` contains exact source-backed text. ASR output is not an input: an English-looking transcript is not evidence that source material is English ([D174](architecture/decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation)). Audio targets use segment-relative seconds ([D22](architecture/decisions-native-boundaries.md#d22--audio-instructions-use-time-ranges-shared-pcm-editor-resolves-sample-frames), [D32](architecture/decisions-audio-editing.md#d32--floating-point-seconds-for-segment-relative-word-timings)); native-text targets use exact source-text Python code-point ranges ([D23](architecture/decisions-native-boundaries.md#d23--text-edit-ranges-use-python-unicode-string-indices-into-exact-source-text)).

Example:

```python
assessment = assess_language(
    scan,
    asset_hints={asset_id: "ja"},
    segment_hints={"line-1": "en"},
    portions={"line-2": (LanguagePortion("en", audio=(0.0, 0.4)),)},
    source_texts={"line-2": "hello"},
)
```

## Evidence interpretation

Assessment applies these tiers in order:

1. Segment metadata: a recognized segment hint or recognized language tags on portions.
2. Asset metadata: recognized hints for associated source assets.
3. Heuristics: asset path signals and a source-text script signal.

The first tier with a usable signal wins. At segment tier, an English hint/portion together with unsupported-language portions yields `MIXED`. If there is no classified segment-tier evidence but one or more unclassified portions, asset metadata and then heuristics are still evaluated: a lower-tier `UNSUPPORTED` result is preserved (with its original basis), while `ENGLISH` or `UNKNOWN`/`NONE` becomes `UNKNOWN`/`CONFLICT`; an existing `UNKNOWN`/`CONFLICT` remains unchanged. An English segment classification combined with an unclassified portion is `UNKNOWN`/`CONFLICT`; `{UNSUPPORTED}` remains `UNSUPPORTED`, and both classified language classes yield `MIXED`. Unclassified portions have usable protected ranges only inside a `MIXED` occurrence; in an `UNKNOWN` occurrence nothing is protected. Conflicting asset-language hints and conflicting heuristic signals yield `UNKNOWN` with `CONFLICT` basis; that result is final for the occurrence and lower tiers do not override it. Weak, ambiguous, and unrecognized hints add no classification. Heuristics never override usable explicit evidence.

A segment-scoped hint or portion overrides an asset-scoped hint for that occurrence; disagreement *between* asset hints of one occurrence is a conflict (unknown). The maintainer chose this precedence on 2026-12-10; it is recorded as 96-D01 in the [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96).

| Verdict | Audio/text eligibility | Coverage status | Meaning |
| --- | --- | --- | --- |
| `ENGLISH` | `FULL` / `FULL` | `VERIFIED_ENGLISH` | Identified as English. |
| `UNSUPPORTED` | `SKIPPED` / `SKIPPED` | `SKIPPED_UNSUPPORTED` | Known unsupported language; not filtered. |
| `UNKNOWN` | `FULL` / `FULL` | `UNVERIFIED` | Attempt English filtering, but warn that language coverage is unverified. |
| `MIXED` | `PARTIAL` per modality with valid isolation, otherwise `SKIPPED` | `PARTIAL` if either modality is isolated, else `SKIPPED_INCOMPLETE_ISOLATION` | Isolate supported English ranges only. |

Unknown-language warnings are non-blocking; they are not a claim of English coverage ([D52](architecture/decisions-language.md#d52--attempt-english-filtering-for-unknown-language-content-with-coverage-warning), [D57](architecture/decisions-language.md#d57--language-coverage-warnings-do-not-block-otherwise-safe-installation)).

## Heuristics and limits

Tags are lowercased, underscores are treated as hyphens, and classification uses the primary subtag. `en`/`eng` classify as English. Recognized ISO 639-1 / ISO 639-2/T codes classify as English or unsupported; any other three-ASCII-letter primary (ISO 639-3-shaped code, such as `cmn`, `yue`, or `fil`) is unsupported. `und`, `mul`, `zxx`, `mis`, empty, and private-use `qaa`–`qtz` primaries are weak/special and do not classify. Two-letter codes outside the table (such as `xx`, including country code `jp`), long names (`latin`, `english`), digits, and other malformed tags are unclassified. Path heuristics recognize locale pairs using a region allowlist, and bare codes only as whole directory components (never the final path component), case-insensitively. Bare directory codes are restricted to `de es fr ja ko pt ru zh pl cs nl sv tr` and these ISO 639-2/T equivalents: `deu fra jpn kor por rus zho ces nld swe tur`. `spa` and `pol` are intentionally omitted because they collide with common path words; bare codes outside the allowlist are ignored. The directory name `jp` is a country code, not an ISO 639 language code; it is handled as a single explicit exception with the same whole-directory, non-final-component terms as bare codes, and no other country codes are recognized ([2026-12-23 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-treat-a-jp-directory-as-japanese-153)). A `jp` folder may denote a Japan region and hold English audio, which would then be skipped by speech analysis and therefore left unfiltered. The skip is reported, and an English segment or asset hint overrides the heuristic. Delimited names from a fixed language-name table are also recognized; `polish` is not a language-name token. The text signal uses `TEXT_MIN_LETTERS = 4` and `TEXT_NON_LATIN_SHARE = 0.8`; it can indicate unsupported language from script but never indicates English.

Any three-letter alphabetic primary subtag other than `eng` and the weak-special/private-use codes is treated as a known non-English language without a table of assigned ISO 639-3 codes. Consequently, a non-language placeholder or region token in a language field (for example `unk`, `xxx`, or `USA`) is classified as unsupported; when it is the only classified evidence the occurrence is skipped, and next to English evidence the occurrence is mixed and that portion is protected. The maintainer decided on 2026-12-10 to keep this rule (96-D03 in the [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-10-language-evidence-precedence-and-tag-classification-96)), which avoids maintaining a table of assigned codes; the placeholder consequence remains a known limitation. Language tags are supplied by caller-trusted metadata.

These heuristics can miss languages absent from the tables, tags hidden by unrecognized naming conventions, short or mixed-script source text, and non-Latin text below the threshold. They can also produce false positives when path tokens happen to resemble locale/name signals or source text is predominantly non-Latin but not a language sample. Tables and heuristics are generic, not title-specific ([D132](architecture/decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase)). They are qualified **only against generic synthetic fixtures**, not real installations. This remains an open qualification limit: the [count-only run](language-qualification-protocol.md#count-run-of-2026-12-23) read installation data but measured no error rate.

## Mixed-language isolation (D55/D174)

`LanguagePortion` can associate a language tag with segment-relative audio seconds, native-text code-point ranges, or both. Audio and native text are assessed independently ([D179](architecture/decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities)). English audio ranges are converted inward to whole sample frames. For `MIXED` verdicts, a `PERMITTED` audio target requires its outward edit extent (padding/fade/frame rounding) to lie within one English inward-frame range; `LANGUAGE_EXCLUDED` requires the raw target to lie wholly inside a protected portion; everything else is `NOT_ISOLATED`. These isolation extent checks apply only to `MIXED` verdicts. Non-`MIXED` verdicts do not perform range checks: eligible `FULL` audio/text targets are `PERMITTED`, while skipped modalities are excluded. `EditGuard` carries effective before/after padding and fade ([D34–D39](architecture/decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)). `edit_extent_frames` reserves `max(padding, fade)` on each side, conservatively relative to the real PCM editor, which keeps fades inside padding.

`TargetDisposition` is `PERMITTED`, `LANGUAGE_EXCLUDED`, or `NOT_ISOLATED`. `resolve_targets` is atomic over the targets it is given — any `NOT_ISOLATED` target skips that whole call and returns no partial edit list, with `coverage=SKIPPED_INCOMPLETE_ISOLATION` and `skipped=True` under D55/D24. The planners work one side at a time: text planning gives it only the text targets, and audio planning checks its own targets with `classify_audio_target`, so a failure skips only that side, the other side's edits still apply, and the line is still reported as incomplete coverage ([2026-12-28 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-28-mixed-language-isolation-is-independent-per-modality-d55)). `LANGUAGE_EXCLUDED` targets are not a failure. `assess_language` coverage is independent of guards and targets (it is `PARTIAL` when an English portion can be isolated); #248's `effective_language_fingerprint` recomputes effective coverage after target-level isolation skips. The actual-edit outcome fingerprint records required edits separately. In mixed audio with no valid audio portions, audio is skipped while independently isolated native text may still be partial.

The integration contract checks the real PCM editor across rates, padding, fades, and boundary rounding: [`test_language_isolation_edit.py`](../tests/integration/filtering/test_language_isolation_edit.py).

## Coverage summary and fingerprint (D56/D61/D65/D63)

`LanguageCoverage` counts statuses and associated segment IDs for the segments present in the supplied scan only. `verified_complete` is true only when that nonempty set is entirely `VERIFIED_ENGLISH`. Warnings are non-blocking per D57. Failed/uninspected assets are a separate coverage dimension, not part of this segment denominator ([D182](architecture/decisions-filtering.md#d182--safe-preview-service-and-multidimensional-coverage)).

The outcome fingerprint is compact sorted JSON with separators `(",", ":")`, ASCII escaping, and SHA-256 over UTF-8 bytes. Its top-level keys are `schema` (integer `1`) and `segments`. Segment records are sorted by `id` and contain `id`, `audio`, `text`, `coverage`, `audio_rate`, `audio_frames`, and `text_ranges`. Audio coordinates are integer `[start, end]` frame pairs with an integer sample rate; text coordinates are integer code-point pairs. `audio_rate` is `null` unless the audio modality is `PARTIAL`. Range arrays preserve effective range order. It excludes source text, transcripts, verdict/basis, guard/padding/targets, content ID, and the rules signature. The separate D63 rules signature payload contains `schema`, `codes`, `three_letter_classification_rule`, `region_codes`, `ambiguous_bare`, `bare_directory_languages`, `country_code_directory_aliases`, `names`, `text_min_letters`, `text_non_latin_share`, and `path_rules_version`. A rules-signature change alone does not make installed filtering outdated: compare effective outcomes as required by D59–D60.

## Persisted evidence and speech-job eligibility (#179)

`submit_scan` and `InstallationPersistence.start_scan` take optional `asset_hints`, `segment_hints` and `portions`. Nothing requires them, and no plugin supplies them yet. The scan result stores them as supplied, in `asset_language_hints`, `segment_language_hints` and `language_portions`, and the [scan payload](../src/muteinous/infrastructure/storage/scan_payloads.py) persists the non-empty ones. Verdicts are not cached in scan metadata: they are recomputed from the stored evidence with the current rules, so a rule change applies without a rescan.

Stored evidence is bound to the scan's source fingerprints and segment dependencies:

- A supplied mapping replaces the previous scan's mapping; an empty mapping withdraws it.
- An omitted mapping keeps previous entries only for an asset whose fingerprint is unchanged, or a segment whose dependencies and fingerprints are unchanged.
- Entries for anything the scan did not verify are dropped. A source that is temporarily unreadable therefore loses its evidence, which the caller must supply again. A scan without a previous result (`reuse=False`, or a changed scan configuration) retains none.
- The speech job verifies the source again before using a verdict; a changed source is `stale-source`.

The [speech job](speech-recognition.md#assessment-and-coverage-meaning) assesses each segment from this evidence and the path heuristics (it has no source text):

| Verdict | Speech job |
| --- | --- |
| `UNSUPPORTED` | Not analyzed: `skipped-unsupported-language`, not a failure, at any clip length. |
| `UNKNOWN` | Analyzed; the assessment records `unknown`, counted as `language-unverified`. |
| `ENGLISH`, `MIXED` | Analyzed (the whole clip); the assessment records the verdict. |

A skip is never reused, so a segment that new evidence or rules make eligible is analyzed by the next speech job. Publishing a result that skips a previously analyzed clip drops that analysis from the current speech bundle, so making the clip eligible again repeats recognition.

**Heuristic skips are unqualified.** A skip follows any `UNSUPPORTED` verdict, including one from path or name heuristics alone, which have not been evaluated on real installations ([#153](https://github.com/heaje/muteinous/issues/153)). A wrong guess (for example an English file under a directory named for another language) leaves English audio unanalyzed and therefore unfiltered. The skip is reported, and an English segment or asset hint overrides the heuristic.

Saved scan and speech results from before #179 remain readable. Their speech assessments carry no language verdict, which means "not recorded", not "English".

## Integration contracts for other work units

The following are cross-work-unit integration boundaries, not implemented application wiring:

- **#95 (M3.4):** supply matched targets as segment-relative seconds for audio and D23 code-point ranges for text, then pass them to `resolve_targets` / `classify_*`.
- **#94 (M3.3) / #99 (M3.8):** the merged effective configuration (`EffectiveConfiguration.audio` in [`effective.py`](../src/muteinous/core/filtering/effective.py), an `AudioSettings` from [`settings.py`](../src/muteinous/core/filtering/settings.py); see the [censorship configuration guide](censorship-configuration.md)) exposes `before_seconds`, `after_seconds` and `fade_seconds`. The EditGuard wiring and final planned-extent check now exist in [audio planning](audio-edit-planning.md), which the developer diagnostic calls for current-run previews; writing edits into the game remains deferred.
- **#100 (M3.9):** #248 implements an edit-basis record and effective-language fingerprint comparison; the developer diagnostic compares and saves the last complete record. No prepared-plan integration or M4 installation-manifest record exists. Rules signatures signal reassessment but are not themselves stale reasons.
- **#101 / #102:** the diagnostic reports the [#249 coverage service](filtering-coverage.md), which passes `LanguageCoverage` through unchanged. It also compares and saves the last complete #248 edit-basis record; there is no prepared-plan or M4 installation-manifest integration.

Plugin-supplied hints are not implemented; callers pass the mappings to the scan.

## Extension path for additional languages

Today, assessment distinguishes English from unsupported languages under D51; only `en`/`eng` tags identify supported content (path and name heuristics can also indicate English). Other recognized language tags are non-English by construction; unknown tags remain unclassified. The three-letter catch-all needs neither upkeep nor an assigned-code table.
When further languages are supported (planned), the local change is to use canonical supported-language IDs and a small curated alias table for each, such as ISO 639-1/639-2/639-3 codes and common tags. Other well-formed tags remain unsupported.
Each language addition is a reviewed data change tied to D51's required end-to-end validation, not a commitment to maintain the full ISO tables.
Mixed-language portions, explicit-evidence tiers, and `EditGuard` isolation are language-agnostic.
Outcomes and the D65 fingerprint would need to record which supported language each isolated range belongs to, requiring a fingerprint schema change; path and script heuristic tables would also need per-language review.
None of this extension is implemented or approved here; this records intended direction, not a permanent two-way model.

## Unverified / open items

Heuristic thresholds and tables are unqualified on real data; no plugin produces evidence; the #248 edit-basis store persists the language rules signature, but no M4 installation-manifest record exists and speech results keep the verdict from their own run until speech runs again; and locale pairs such as `it_IT` / `no_NO` with ambiguous base codes fall back to unknown. Canonical-encoding choices (frame-plus-rate audio coordinates, region/tag tables, and script threshold) are implementation-level and await maintainer review.

The measurement plan for real installations is the [language-heuristic measurement protocol](language-qualification-protocol.md) ([#153](https://github.com/heaje/muteinous/issues/153)); only its count step has run, and no results are published.

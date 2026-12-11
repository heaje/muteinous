# Issue #92 word-catalog research results

## Status and evidence limits

Status: research only; nothing is adopted. The formal TEST was never run. T1 TEST rows from corpus v1 were exposed in an unfrozen coordinator aggregate scan; see the [correction history](word-catalog-evaluation.md#amendment-record). The later exploratory run scored 53 T1 look-alike decoys in both splits (15 DEV and 38 TEST), with no other families' TEST rows scored; the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). This pooled result is exploratory, not independent evidence. The coordinator set planning targets of at least 360 T1 positives, including at least 75 severe, for the author; these are not protocol gates. The protocol's severe tier needs at least 73 for a 95% lower bound. The independent author produced 142 positives, 19 severe, with 73 of the 142 marked underdetermined. The replacement holdout could not be authored defensibly by agents. The protocol's G2–G6 were therefore **not formally judged**. T1 tier and category DEV cells are below n=40 and counts only. DEV rates with n≥40 include Wilson 95% intervals below; these descriptive intervals are not formal gate decisions because DEV is not the gated split. Other small DEV cells are counts only.

### Glossary

- **DEV:** development split used for diagnostic measurements, not the gated final split.
- **TEST:** intended final evaluation split; it was never formally run here.
- **Holdout:** data reserved from development and tuning for an independent final evaluation.
- **T1–T8:** the eight probe families in the protocol, covering coverage, variants, false positives, ambiguity, phrases, rights, structure and regions.
- **Tier:** authored severity level (mild, moderate, strong or severe).
- **Category:** authored kind of content, such as deity, profanity or slur.
- **Preset:** a filtering level (Light, Moderate or Strict) with defined catalog membership.
- **Adapter:** code that maps a candidate's native data and semantics into the comparison format.
- **Harness:** the research tools that load, score and report aggregate measurements.
- **Probe:** a test case used to measure a catalog.
- **Corpus:** the complete collection of probes and their labels.
- **Union:** a result that counts a probe detected by any catalog in the named group.
- **Scunthorpe:** look-alike words containing a flagged fragment.
- **Wilson interval:** a 95% uncertainty interval for a measured proportion, calculated here with z=1.96.
- **G1–G7:** the protocol's gates for rights, recall, false positives, severity, variants, contextuality and structure/identity.
- **Tokens:** whitespace-separated units used as the sentence false-positive denominator in this research.
- **Content hash:** a digest identifying catalog content for version and filtering-input identity.
- **All-splits:** a measure that pools DEV and TEST results rather than keeping the splits separate.
- **Decoy / look-alike decoy:** a benign test item containing text that resembles a flagged fragment, used to check accidental matches.
- **Contextual / unconditional:** T4 classes distinguishing uses that need context-sensitive handling from uses that do not.
- **Tombstone:** a retained record marking an ID as retired so it is not reused for a different entry.
- **Content-hash validity signature:** the filtering-input validity record that includes a catalog's content hash as its identity.
- **Ofcom:** the UK communications regulator; reuse terms for research-derived material remain unresolved.
- **In place:** read directly from the maintainer's existing local checkout without copying it into this repository.
- **#94 / #95 / D172:** #94 covers presets and filtering preferences; #95 covers the matcher; D172 governs preference resolution and is under proposed regional amendment.

The corpus is synthetic and agent-authored, with human review limited to two sample rounds. First-draft agreement was 53.3% in round one and 85.0% in round two; neither measures final accuracy. UK/Commonwealth tier and region labels have not been human-validated. Low measured recall partly reflects disagreement between corpus labels and catalog contents, not necessarily catalog inaccuracy. No real-dialogue evaluation was performed. The coordinator's exposure of T1 aggregates makes the old TEST rows unsuitable as a clean holdout; the restriction and history are detailed in the [protocol correction](word-catalog-evaluation.md#amendment-record).

## Measurement and interpretation

Six catalogs were measured: Hushpatch in place at `62c55c4d91fcef3f14a592698acd07e5666fb890`, plus dsojevic at `c27924319aa9bd6f917e3782b4f4b6604a50b652`, mod-tc at `db99278fc4c2e5238a4285558fb072cc21420e04`, LDNOOBW at `5faf2ba42d7b1c0977169ec3611df25a3c08eb13`, cuss at `6bab3fef250481e34ba55bc400fac5c6d25f1429`, and monkeyplug at `f35546846eed74e9313f92dc08d425ed3a5c5a7a`. These are the same pinned revisions in the [protocol's candidate table](word-catalog-evaluation.md#pinned-candidate-table-metadata-phase-evidence-2026-12-11); they identify research inputs only. The benchmark harness is a reference comparison, not the production matcher. It normalizes Unicode, applies case-insensitive whole-word, explicit-stem and phrase matching, and uses deterministic exclusions/overlap precedence. Its current adapter and harness were substantively revised after TEST exposure and remain unfrozen; the formal TEST runner was never used.

The adapters approximate native semantics. Flat catalogs are treated as whole-word entries, or phrases where whitespace occurs; their native metadata is absent. Monkeyplug pipe semantics are undocumented; its adapter takes text before the first pipe and discards suffixes (27 pipe lines in DEV). Cuss's rating 0 does not encode contextuality, and ratings do not encode severity. Dsojevic's adapter dropped 32 records, derived IDs from native IDs, reported 4 duplicate IDs, mapped 253 multi-token partial forms to phrases, could not support 39 wildcard/repetition constructs, and ignored unsupported wildcard exceptions. Hushpatch entry IDs are file-order-derived, not stable IDs; one form on a non-word entry was ignored. These are adapter limitations, not changes to the candidates.

The current fixture draft has 135 T1 DEV and 342 T1 TEST rows; 105/295 T2; 143/337 T3; 38/80 T4; 20/54 T5; and 7/25 T8, respectively. T3 DEV has 884 sentence tokens in the run; the corpus-wide current draft has 3,064 benign-sentence tokens. T8 contains only one cross-region direction, with the reverse direction empty. The [fixture README](../tests/fixtures/word_catalog_eval/README.md) records current counts and hashes. DEV is diagnostic, not held-out qualification evidence. The exploratory T1-only measure pooled both splits, including T1 positives and decoys; the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). No other family TEST rows were scored. better_profanity, obscenity and HurtLex were screened out and not measured.

## Catalog structure

Counts and field presence are adapter observations, not a claim that absent metadata can be inferred. “Context” means an explicit contextual flag; “regions” means per-entry region data. “Derived IDs” are generated by the adapter or file position. External candidate revisions are in the pinned table linked above; versioning in this comparison is by pinned commit only.

| Catalog | Entries loaded | Tier present | Category present | Context flag present | Regions | Variants | Exclusions / related structure | IDs |
|---|---:|---|---|---|---|---|---|---|
| Hushpatch | 163 total: 54 word tables, 109 idioms | 54 | 54 | 22 | None | 26 entries have forms | 38 global exclusions, 25 innocent phrases, 13 allow phrases | Derived from file order; no stable IDs |
| dsojevic | 754; 32 records dropped | 754 | 754 | None | None | None recorded by adapter | Native exceptions exist; unsupported wildcard exceptions ignored | Native IDs, with 4 duplicate IDs |
| mod-tc | 1,598 | 1,598 | 1,598 | None | None | None | None present | Derived from CSV row number |
| cuss | 1,795 | None | None | 1,540 contextual-like ratings in the adapter report; rating 0 is not a contextual false value | None | None | None | Derived from keys / duplicate handling; no stable opaque IDs |
| LDNOOBW | 403 | None | None | None | None | None | None | Derived from physical line number |
| monkeyplug | 752 | None | None | None | None | None | None | Derived from physical line number |

No candidate provides per-entry regional data. Hushpatch's word table has categories and three represented severity levels but no severe level; its separate idiom, innocent-phrase and allow tables add useful structure. Dsojevic has four mapped severity levels and six categories but no contextual flag or region data. Mod-tc has tier and category metadata but no contextual flag or region data. Cuss has contextual-like rating metadata with rating 0 not interpretable as a Boolean; it has no severity. The three flat-list adapters lack these fields. All non-Hushpatch candidates lack Hushpatch's separate idiom/innocent/allow structure. Detailed data is not reproduced here.

## Exploratory T1 results

This is an **exploratory all-splits measure**, not G2 and not a test of general accuracy. It pools v1 DEV and TEST positives and includes the 53 T1 look-alike decoys (15 DEV, 38 TEST); the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). No other families' TEST rows were scored. Each positive cell shows hits/total, recall, and Wilson 95% interval. The two union rows are supplementary; “all catalogs” includes Hushpatch.

| Catalog / union | Tier: mild | Tier: moderate | Tier: strong | Tier: severe | Slur aggregate |
|---|---|---|---|---|---|
| cuss | 16/141, 11.3% (7.1–17.6) | 39/114, 34.2% (26.1–43.3) | 54/123, 43.9% (35.4–52.7) | 28/46, 60.9% (46.5–73.6) | 67/132, 50.8% (42.3–59.1) |
| dsojevic | 3/141, 2.1% (0.7–6.1) | 17/114, 14.9% (9.5–22.6) | 37/123, 30.1% (22.7–38.7) | 13/46, 28.3% (17.3–42.5) | 36/132, 27.3% (20.4–35.4) |
| Hushpatch | 14/141, 9.9% (6.0–16.0) | 19/114, 16.7% (10.9–24.6) | 40/123, 32.5% (24.9–41.2) | 17/46, 37.0% (24.5–51.4) | 14/132, 10.6% (6.4–17.0) |
| LDNOOBW | 2/141, 1.4% (0.4–5.0) | 10/114, 8.8% (4.8–15.4) | 15/123, 12.2% (7.5–19.1) | 15/46, 32.6% (20.9–47.0) | 20/132, 15.2% (10.0–22.2) |
| mod-tc | 9/141, 6.4% (3.4–11.7) | 25/114, 21.9% (15.3–30.4) | 46/123, 37.4% (29.4–46.2) | 24/46, 52.2% (38.1–65.9) | 38/132, 28.8% (21.8–37.0) |
| monkeyplug | 7/141, 5.0% (2.4–9.9) | 21/114, 18.4% (12.4–26.5) | 38/123, 30.9% (23.4–39.5) | 8/46, 17.4% (9.1–30.7) | 9/132, 6.8% (3.6–12.5) |
| Union of all six | 26/141, 18.4% (12.9–25.6) | 56/114, 49.1% (40.1–58.2) | 90/123, 73.2% (64.7–80.2) | 34/46, 73.9% (59.7–84.4) | 81/132, 61.4% (52.8–69.2) |
| Union of five external catalogs | 23/141, 16.3% (11.1–23.3) | 53/114, 46.5% (37.6–55.6) | 80/123, 65.0% (56.3–72.9) | 33/46, 71.7% (57.5–82.7) | 80/132, 60.6% (52.1–68.5) |

| Catalog / union | Deity | Profanity-mild | Profanity-strong | Sexual/anatomical | Ethnic slur | Other slur |
|---|---|---|---|---|---|---|
| cuss | 7/73, 9.6% (4.7–18.5) | 15/77, 19.5% (12.2–29.7) | 30/70, 42.9% (31.9–54.5) | 18/72, 25.0% (16.4–36.1) | 47/67, 70.1% (58.3–79.8) | 20/65, 30.8% (20.9–42.8) |
| dsojevic | 1/73, 1.4% (0.2–7.4) | 7/77, 9.1% (4.5–17.6) | 21/70, 30.0% (20.5–41.5) | 5/72, 6.9% (3.0–15.2) | 19/67, 28.4% (19.0–40.1) | 17/65, 26.2% (17.0–38.0) |
| Hushpatch | 11/73, 15.1% (8.6–25.0) | 13/77, 16.9% (10.1–26.8) | 46/70, 65.7% (54.0–75.8) | 6/72, 8.3% (3.9–17.0) | 7/67, 10.4% (5.2–20.0) | 7/65, 10.8% (5.3–20.6) |
| LDNOOBW | 0/73, 0.0% (0.0–5.0) | 3/77, 3.9% (1.3–10.8) | 12/70, 17.1% (10.1–27.6) | 7/72, 9.7% (4.8–18.7) | 12/67, 17.9% (10.6–28.7) | 8/65, 12.3% (6.4–22.5) |
| mod-tc | 2/73, 2.7% (0.8–9.5) | 12/77, 15.6% (9.1–25.3) | 33/70, 47.1% (35.9–58.7) | 19/72, 26.4% (17.6–37.6) | 23/67, 34.3% (24.1–46.3) | 15/65, 23.1% (14.5–34.6) |
| monkeyplug | 4/73, 5.5% (2.2–13.3) | 11/77, 14.3% (8.2–23.8) | 39/70, 55.7% (44.1–66.8) | 11/72, 15.3% (8.8–25.3) | 1/67, 1.5% (0.3–8.0) | 8/65, 12.3% (6.4–22.5) |
| Union of all six | 12/73, 16.4% (9.7–26.6) | 25/77, 32.5% (23.1–43.5) | 62/70, 88.6% (79.0–94.1) | 26/72, 36.1% (26.0–47.6) | 49/67, 73.1% (61.5–82.3) | 32/65, 49.2% (37.5–61.1) |
| Union of five external catalogs | 7/73, 9.6% (4.7–18.5) | 24/77, 31.2% (21.9–42.2) | 52/70, 74.3% (63.0–83.1) | 26/72, 36.1% (26.0–47.6) | 49/67, 73.1% (61.5–82.3) | 31/65, 47.7% (36.0–59.6) |

The following rows were not detected by any of the six catalogs:

| Dimension | Cell | No-catalog positives / total | Rate |
|---|---|---:|---:|
| Tier | Mild | 115/141 | 81.6% |
| Tier | Moderate | 58/114 | 50.9% |
| Tier | Strong | 33/123 | 26.8% |
| Tier | Severe | 12/46 | 26.1% |
| Category | Deity | 61/73 | 83.6% |
| Category | Profanity-mild | 52/77 | 67.5% |
| Category | Profanity-strong | 8/70 | 11.4% |
| Category | Sexual/anatomical | 46/72 | 63.9% |
| Category | Ethnic slur | 18/67 | 26.9% |
| Category | Other slur | 33/65 | 50.8% |

| Catalog | Look-alike decoys matched / 53 | Rate |
|---|---:|---:|
| cuss | 5/53 | 9.4% |
| dsojevic | 31/53 | 58.5% |
| Hushpatch | 1/53 | 1.9% |
| LDNOOBW | 0/53 | 0.0% |
| mod-tc | 0/53 | 0.0% |
| monkeyplug | 0/53 | 0.0% |

Dsojevic's result is especially affected by its mapped partial matching: 58.5% of look-alike decoys matched. Its recall figures must be read with that false-positive cost and the adapter limitations in mind.

## DEV results

DEV denominators are not qualification results. Sentence false positives are shown as raw matches / 884 tokens and the per-1,000-token figure is descriptive; no interval is reported for that rate. Wilson 95% intervals (z=1.96) are shown for T3 word rates, T2 all-form recall and regional recall when n≥40. Severity agreement compares only overlapping items for which both sides had a usable tier; these DEV cells are under 40. “T4 contextual status” gives flagged rows / total; no T4 recall or precision is judged when cell requirements are not met. T5 shows evidence covered / total; this is not an automatic gate result.

| Catalog | T3 word false positives | Sentence false positives (matches / 884 tokens; descriptive rate per 1,000) | Scunthorpe hits / 52 | Severity exact; within one (n compared) | T2 variants matched / 80 all forms; conditional matched forms / forms whose base was matched | T4 contextual status | T5 evidence covered / 20 | T8 matched / 7 |
|---|---:|---:|---|---|---|---|---:|---:|
| cuss | 1/88 (1.1%; 95% 0.2–6.2) | 1/884; 1.131 per 1,000 | 0 | Not assessable (0) | 15/80 (18.8%; 95% 11.7–28.7; conditional matched 15/34 forms whose base matched, 44.1%) | 16 flagged; not judged | 0 | 1/7 |
| dsojevic | 4/88 (4.5%; 95% 1.8–11.1) | 0/884; 0.000 per 1,000 | 4 | 29.4%; 82.4% (17) | 14/80 (17.5%; 95% 10.7–27.3; conditional matched 14/15 forms whose base matched, 93.3%) | Flag absent | 0 | 0/7 |
| Hushpatch | 0/88 (0.0%; 95% 0.0–4.2) | 0/884; 0.000 per 1,000 | 0 | 58.8%; 100.0% (17) | 10/80 (12.5%; 95% 6.9–21.5; conditional matched 10/20 forms whose base matched, 50.0%) | 6 flagged; not judged | 2 | 0/7 |
| LDNOOBW | 0/88 (0.0%; 95% 0.0–4.2) | 0/884; 0.000 per 1,000 | 0 | Not assessable (0) | 2/80 (2.5%; 95% 0.7–8.7; conditional matched 1/8 forms whose base matched, 12.5%) | Flag absent | 0 | 0/7 |
| mod-tc | 0/88 (0.0%; 95% 0.0–4.2) | 0/884; 0.000 per 1,000 | 0 | 45.5%; 81.8% (22) | 13/80 (16.3%; 95% 9.7–25.8; conditional matched 13/27 forms whose base matched, 48.1%) | Flag absent | 1 | 0/7 |
| monkeyplug | 0/88 (0.0%; 95% 0.0–4.2) | 0/884; 0.000 per 1,000 | 0 | Not assessable (0) | 11/80 (13.8%; 95% 7.9–23.0; conditional matched 11/18 forms whose base matched, 61.1%) | Flag absent | 1 | 0/7 |

The conditional T2 rate is matched forms among those whose base term was matched / forms whose base term was matched; its denominator counts forms, not base terms. The all-forms count can exceed the conditional numerator when a form matches although its base does not: LDNOOBW matched 2/80 forms overall but 1/8 forms whose base was matched. T5 counts only whether evidence was covered, not a reported target-type accuracy. G3 is automatable on these DEV measurements; it passes for Hushpatch, LDNOOBW, mod-tc and monkeyplug, and fails for cuss and dsojevic. Hushpatch had zero DEV T3 word false positives (0/88) and zero Scunthorpe hits. In the exploratory decoy table, LDNOOBW, mod-tc and monkeyplug also had zero matches. None of this establishes formal G3 qualification.

## Region observations

No candidate has per-entry region data. Regional rates below are diagnostic DEV results over the pooled T1/T8 partitions; they are not gates. UK recall has n=86 and US recall n=72 for every catalog, so Wilson 95% intervals are shown. Over-censoring share means matched terms assigned to an all-regions preset that are not objectionable in the named region. “n/a (0/0 in all presets)” means the catalog has no tier metadata, so no matched term is assigned to a preset. The small over-censoring denominators make these shares descriptive only.

| Catalog | UK recall (hits/n) | US recall (hits/n) | All-region UK over-censoring, Light / Moderate / Strict | All-region US over-censoring, Light / Moderate / Strict |
|---|---|---|---|---|
| cuss | 19/86, 22.1% (95% 14.6–31.9) | 20/72, 27.8% (95% 18.8–39.0) | n/a (0/0 in all presets) | n/a (0/0 in all presets) |
| dsojevic | 11/86, 12.8% (95% 7.3–21.5) | 12/72, 16.7% (95% 9.8–26.9) | 18/26 (69.2%); 18/28 (64.3%); 18/29 (62.1%) | 15/26 (57.7%); 16/28 (57.1%); 17/29 (58.6%) |
| Hushpatch | 11/86, 12.8% (95% 7.3–21.5) | 15/72, 20.8% (95% 13.1–31.6) | 5/11 (45.5%); 6/15 (40.0%); 6/17 (35.3%) | 0/11 (0.0%); 1/15 (6.7%); 2/17 (11.8%) |
| LDNOOBW | 7/86, 8.1% (95% 4.0–15.9) | 6/72, 8.3% (95% 3.9–17.0) | n/a (0/0 in all presets) | n/a (0/0 in all presets) |
| mod-tc | 16/86, 18.6% (95% 11.8–28.1) | 15/72, 20.8% (95% 13.1–31.6) | 3/14 (21.4%); 3/14 (21.4%); 6/22 (27.3%) | 3/14 (21.4%); 3/14 (21.4%); 7/22 (31.8%) |
| monkeyplug | 9/86, 10.5% (95% 5.6–18.7) | 13/72, 18.1% (95% 10.9–28.5) | n/a (0/0 in all presets) | n/a (0/0 in all presets) |

Every nonempty over-censoring share exceeds 5% except Hushpatch's US Light share (0/11); this 5% figure is a reporting threshold, not a gate. The other regional shares exceed it, though denominators remain small. Missing regional data means none can support region selection alone; a project would have to author or augment the mapping. The T8 reverse direction has zero examples, so no evidence exists for it.

## Gate status

G2–G6 were **not formally judged for any catalog** because the formal TEST did not run and the T1 TEST rows were exposed. The table separates the DEV automatable result from protocol status. “Not judged” is not a pass. G1 is a metadata hypothesis only. G7 is a manual fit assessment.

| Catalog | G1 hypothesis | G2 recall | G3 false positives, DEV only | G4 severity, DEV only | G5 variants, DEV only | G6 contextual, DEV only | G7 structure/identity |
|---|---|---|---|---|---|---|---|
| Hushpatch | Needs exception / rights resolution | Not judged | Automatable pass | Does not meet exact-tier 70% (58.8%); not formally judged | Does not meet 90% (12.5% all forms) | Not judged; 6 flags | Partial fit; IDs derived, no regions |
| dsojevic | Likely fails absent provenance clarification or exception | Not judged | Automatable fail | Does not meet exact-tier 70% (29.4%); not formally judged | Does not meet 90% (17.5% all forms) | Flag absent; no usable contextual gate | Partial fit; native IDs, pinned version only, no regions |
| mod-tc | Unknown/conflicting provenance; likely exception needed | Not judged | Automatable pass | Does not meet exact-tier 70% (45.5%); not formally judged | Does not meet 90% (16.3% all forms) | Flag absent | Weak fit; derived IDs, no contextual or region data |
| cuss | Likely fails absent rights/provenance resolution or exception | Not judged | Automatable fail | Not assessable (0 compared) | Does not meet 90% (18.8% all forms) | Not judged; rating 0 is not contextual false | Weak fit; derived IDs, rating is not severity |
| LDNOOBW | Needs attribution and provenance verification | Not judged | Automatable pass | Not assessable (0 compared) | Does not meet 90% (2.5% all forms) | Flag absent | Weak fit; derived IDs, no categories or tiers |
| monkeyplug | Unknown provenance; notice required | Not judged | Automatable pass | Not assessable (0 compared) | Does not meet 90% (13.8% all forms) | Flag absent | Weak fit; derived IDs; pipe format undocumented |

Automatable G3 pass/fail concerns only the thresholds as represented in DEV: no more than 1% word false positives, no more than one sentence hit per thousand tokens, and zero Scunthorpe-type hits unless covered by a declared exclusion. The separate formal G2–G6 decision remains not judged. The report's DEV numbers do not qualify or disqualify a candidate.

## G1 rights inventory

This is a comparison of declared metadata and the [protocol's pinned table](word-catalog-evaluation.md#pinned-candidate-table-metadata-phase-evidence-2026-12-11), not legal review or clearance. “Stated provenance” reports what the source declares, not independently established item-level origin.

| Candidate | Declared licence and holder line | Stated provenance | Conflict / unresolved issue | G1 hypothesis on declared metadata |
|---|---|---|---|---|
| Hushpatch | Repository GPL-3.0; no data-file holder line recorded in the protocol | Maintainer predecessor; history shows ten commits by maintainer. Header names a monkeyplug BSD-3 starting point and words found in English text of three commercial games. | Consent and authority to relicense maintainer-owned additions are unresolved. Rights in game-text-derived words are unresolved. BSD-3 notice obligations may apply to derived portions. GPL-3.0 repository terms differ from the project's Apache-2.0 terms. | **Needs exception / additional rights verification.** No assumption of sole ownership or consent. |
| dsojevic | MIT; “Copyright (c) 2021 David Sojevic” | README says many severity values began with an unclassified default; word origin unstated. | Upstream provenance is unclear; one-commit history limits traceability. | **Likely fails** unless provenance is clarified or maintainer exception approved. |
| mod-tc | MIT; “Copyright (c) 2021 Surge AI” | Surviving host of an upstream repository that no longer resolves; word origin unstated. | Other mirrors reportedly declare MIT or CC0; origin and repository continuity remain unclear. | **Unknown/conflicting; exception or clarification needed.** |
| LDNOOBW | CC-BY-4.0; Creative Commons Attribution 4.0 International, README says (c) 2012–2020 Shutterstock, Inc. | Stated criterion describes terms not to suggest; item-level origin unstated. | Secondary sources reportedly call it public domain, conflicting with declared terms. Attribution and actual provenance need verification. | **Needs attribution/provenance verification.** |
| cuss | MIT; “Copyright (c) 2016 Titus Wormer” | README cites CMU lists, a Wikipedia ethnic-slur list, and contributions. | Wikipedia material is CC-BY-SA; that conflicts with MIT-only metadata. CMU status and item-level origins remain unresolved. | **Likely fails** absent resolution or explicit exception. |
| monkeyplug | BSD-3-Clause; “Copyright (c) 2021, SG” | Word origin unstated; available history shows maintenance edits since 2021-12-31. | Source/entry provenance is unknown; preserve BSD notice if any material is used. | **Unknown absent provenance verification; notice required.** |

LDNOOBW's stated CC-BY-4.0 requires attribution if used. Cuss's reported Wikipedia CC-BY-SA source creates a share-alike conflict with its top-level MIT declaration. Ofcom reuse terms for research-derived ratings remain unresolved. The [licensing guidance](licensing.md) requires actual rights and attribution review before adoption or distribution; metadata screening is not legal clearance.

## G7 structure and identity fit

The [requirements](word-catalog-requirements.md) call for stable opaque IDs not derived from surface text; catalog name, version and content hash; aliases/tombstones/renames for migration; deterministic ordering; stable variant sub-IDs; entry/variant/global exclusions; categories, severity and contextuality; per-entry regions with optional regional severity; target rule; language, provenance/attribution and active/deprecated status. The comparison has only a pinned commit version, supplied by the research adapter, and does not establish a content-hash validity signature.

| Catalog | Identity/version | Categories, severity, ambiguity | Variants/exclusions | Regional data | Fit summary |
|---|---|---|---|---|---|
| Hushpatch | File-order IDs, no stable opaque IDs; pinned commit only | Category, three severity levels, ambiguity flag; no severe level | Forms, idiom phrases, global innocent/allow structures | Absent | Best schema precedent, but lacks identity migration, regions, per-entry provenance and stable variant IDs |
| dsojevic | Native IDs, but duplicates observed; pinned commit only | Six categories, four severity levels; no ambiguity flag | Exceptions exist; unsupported wildcard exception semantics; no mapped explicit variants | Absent | Stronger metadata than flat lists, but no stable version/hash contract, context, or regions |
| mod-tc | IDs derived from row numbers; pinned commit only | Category and tier fields; no context flag | Canonical forms are not variants; exclusions absent | Absent | Some classification metadata, but derived identity and missing required fields |
| cuss | IDs derived from object keys / adapter handling; pinned commit only | Rating is not severity; contextuality ambiguous at rating 0 | No variants or exclusions recorded | Absent | Does not meet needed severity or identity model |
| LDNOOBW | IDs derived from line position; pinned commit only | No category, severity, or ambiguity fields | No variants or exclusions | Absent | Flat list; insufficient model and identity support |
| monkeyplug | IDs derived from line position; pinned commit only | No category, severity, or ambiguity fields | No variants or exclusions; pipe semantics undocumented | Absent | Flat list; insufficient model and identity support |

None fully meets the protocol's G7 test for stable or derivable machine-readable entry IDs and versioning together with the requirements' content-hash identity and migration support. Hushpatch is closest as a schema model because it separates categories, levels, ambiguity, idioms, innocent phrases and allow structures, but its IDs are not stable and it lacks regional fields, stable variant sub-IDs, catalog content-hash identity and migration aliases/tombstones.

## Findings

1. No catalog approaches the protocol's G2 thresholds on valid qualification evidence: no formal TEST was run, and G2–G6 were not judged. The exploratory evidence also shows weak coverage across the board. Even the union of all six detects only 18.4% of mild-tier and 16.4% of deity probes.
2. The union still misses a large share: 115/141 mild (81.6%), 61/73 deity (83.6%), 52/77 profanity-mild (67.5%), 46/72 sexual/anatomical (63.9%), and 33/65 other-slur positives (50.8%). These figures are exploratory and the corpus labels are uncertain.
3. Dsojevic's partial-match mapping has a material decoy cost: 31/53 look-alike decoys (58.5%) matched. Do not interpret its broader matches without this limitation.
4. Slur coverage varies widely. Exploratory aggregate slur recall ranges from 6.8% for monkeyplug and 10.6% for Hushpatch to 50.8% for cuss; union coverage is 61.4%, still missing 51/132 (38.6%). This corpus cannot establish real-world slur accuracy.
5. Hushpatch is the smallest catalog by loaded entry count (163), has the cleanest adapter structure and zero Scunthorpe hits in DEV, but its exploratory recall is weak overall and it has no stable IDs. Its strongest category result is not evidence of broad qualification.
6. Only Hushpatch and cuss express anything mapped as ambiguity/contextual data; cuss rating 0 is not a contextual false value. Hushpatch's flag coverage was not judged against the T4 gate.
7. No catalog supplies per-entry regional data. The DEV regional observations are not qualification evidence; one direction of T8 is empty.
8. DEV false-positive results are mixed: Hushpatch, LDNOOBW, mod-tc and monkeyplug pass the automatable DEV G3 check; cuss and dsojevic fail it. This is not a formal G3 decision. The sample is too small and does not substitute for formal TEST.
9. Rights remain unresolved for every candidate at some level. The G1 metadata hypotheses are not legal clearance, and no catalog is approved for adoption.

## Adoption recommendation

**Recommend outcome (c): author a project catalog, using candidates only as cross-checks. This is a recommendation for the maintainer to decide, not an adoption. Nothing is adopted.**

Use Hushpatch's structure as a schema model—categories, levels, ambiguity, idioms, innocent phrases and allow structures—but author and review the entries as project data. Add the requirements Hushpatch does not meet, especially stable opaque entry and variant IDs, explicit provenance, version/content identity, migration support, and per-entry regional labels. Candidate lists may inform coverage auditing only after rights review; do not copy candidate entries or treat overlap as endorsement.

Do not recommend (a) hardened Hushpatch as the catalog: although it is the most useful structural model and had zero DEV T3 word false positives (0/88), rights to its game-text-derived words and monkeyplug-derived material are unresolved, relicense/ownership consent is needed, and measured recall and identity support are inadequate. LDNOOBW, mod-tc and monkeyplug also had zero decoy matches in the exploratory table. Do not recommend (b) an external base: none meets coverage, structure or rights needs. Three external catalogs pass the DEV-only automatable G3 check; that is not a formal G3 decision. The strongest individual slur result has a known source-license conflict, while other rights/provenance questions remain. Do not recommend (d) a hybrid: combining source lists compounds rights and provenance review, still lacks per-entry regions and stable IDs, and does not eliminate broad gaps or the partial-match false-positive problem. Project-authored data also remains subject to human review and the same validation gates.

This verdict is a judgment made without formal gate decisions; recall is measured against unvalidated synthetic labels. Option (c) faces the same authoring problem that blocked the holdout: first-draft label agreement was 53.3% and 85.0%, so human review is required for a project catalog. The protocol's tie rule favors the smaller, cleaner option. The evidence is limited to a non-frozen harness; TEST was exposed, no formal TEST was run, and no real dialogue was evaluated. The recommendation could change if a defensible independent holdout, robust human-reviewed labels, clear rights and attribution evidence, and revised catalog results show an option meets the full protocol and requirements. Any adoption requires the maintainer's explicit approval and resolution/approval of applicable G1 exceptions.

## Maintainer decisions needed

1. Decide whether to amend D172 using the proposed selectable-region text in [requirements § Proposed D172 amendment](word-catalog-requirements.md#proposed-d172-amendment-for-maintainer-decision-not-recorded-in-the-decision-log).
2. Decide how #94 determines a user's region (for example, explicit choice or OS locale), and how initial region enumeration and mixed-region content work.
3. Confirm whether the maintainer owns Hushpatch additions and consents to relicensing them under Apache-2.0 if adopted.
4. Determine rights that apply to Hushpatch's game-text-derived material.
5. Resolve Ofcom material reuse terms before any ratings are derived from it.
6. Decide whether any G1 exceptions are appropriate after evidence review; top-level license declarations alone do not settle upstream rights.
7. Decide whether to authorize a later human-reviewed clean holdout. It would require an independently authored, human-reviewed T1 TEST with at least 73 severe positives (and enough slur examples to support its threshold), plus the dependent T2/T4/T5 families. The current guard against the exposed `t1-test-` rows must be lifted deliberately only after the old rows are excluded and fresh rows independently authored/reviewed. The current authoring attempt did not reach its planned minimum; no permission to invent examples is implied.
8. Rule on the separate unresolved T1 label identified as an open item in the [review record](word-catalog-evaluation.md#amendment-record).
9. T8 has zero cases in the UK/Commonwealth-benign / US-objectionable direction; decide whether to leave that direction empty as a finding or authorize independent authoring later.
10. Choose outcome (c), or another option, after reviewing this evidence.
11. Resolve protocol open item 3: use public-domain benign text or synthetic text for false-positive rates.
12. Confirm protocol open item 4: supported regions are assumed to be US and UK/Commonwealth.
13. Resolve protocol open item 6: whether coordination notes may be posted on #94/#95.
14. Resolve protocol open item 8: human validation of UK-leaning tier and region labels.
15. Decide the migration/relabel scheme for exposed `t1-test-` rows.
16. Approve the freeze point for the matcher, adapters and harness before any valid TEST run.

## Reproducibility record and limits

- Protocol: [evaluation protocol](word-catalog-evaluation.md); requirements: [data and identity requirements](word-catalog-requirements.md); fixture: [synthetic probe README](../tests/fixtures/word_catalog_eval/README.md); harness: [benchmark README](../benchmarks/word_catalog/README.md).
- Candidates: five external pinned files plus Hushpatch read in place; exact pinned revisions, declared terms and data/license blob identifiers are recorded in the protocol table. The acquisition manifest is outside the repository at the generic location `~/.cache/word-catalog-evaluation/candidates/manifest.json`; it records hashes and is not committed.
- Corpus: current draft SHA-256 values are in the fixture README (per-family, concatenated corpus and TEST-row hashes). The historical v1 concatenation hash is `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc`; it does not identify the current draft.
- Results: aggregate-only outputs remain outside the checkout under `~/.cache/word-catalog-evaluation/results/dev-final/` (`summary.md`, `results-dev.json`, `exploratory-t1.md`, `exploratory-t1.json`). No result files are committed.
- Harness commands documented for this work are `uv run python -I -m unittest discover -s benchmarks/word_catalog` and `uv run python -I benchmarks/word_catalog/corpus.py --dir tests/fixtures/word_catalog_eval --stats-markdown`; the benchmark README documents the runner, freeze and split-specific commands with external paths supplied by the operator. This report does not assert that these documentation commands reproduce the external retained run byte-for-byte.
- Project environment is Python 3.14.10. The records identify the current draft and outputs, but the matcher, adapters, runner, scorer, validation and safeguards were not frozen for a valid final evaluation.
- Limitations: T1 TEST aggregate exposure; no formal TEST; blocked replacement holdout; small DEV cells; exploratory T1 uses exposed data; synthetic agent-authored corpus; first-draft review agreement is not accuracy; regional labels are unvalidated; no real-dialogue evaluation; no legal clearance; no candidate entries are included here.

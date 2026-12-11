# Word-catalog comparative evaluation protocol

Status: the written planning protocol and corpus v1 were committed before candidate data was consulted; the evaluation harness was not frozen. The maintainer subsequently approved research acquisition of five pinned external candidate files with their `LICENSE` and `README` files, plus read-in-place Hushpatch access. Candidate inputs were loaded after the v1 freeze; none were copied into this repository or adopted. T1 TEST aggregates were inadvertently exposed while the harness was unfrozen, so v1 is not a clean independent final check; T1 TEST look-alike decoys were also scored in a later exploratory run. Replacement T1 draft/authoring is blocked; the current v2 corpus and harness remain unfrozen. No candidate has been adopted or formally qualified, and no real-dialogue evaluation has been done; see the correction below. Results and an adoption recommendation for maintainer decision are in the [Issue #92 results report](word-catalog-results.md).

This is research only under [D172, D183](architecture/decisions.md). Research, acquisition, adoption and integration are separate approvals. Nothing here approves a download, distribution, production use, external post, merge or issue closure.

## Purpose, boundaries, and approvals

The objective is to compare candidate catalog data using a reference matcher to be frozen before valid final evaluation, not to select a matcher or authorize production use. The task supports the catalog and filtering decisions in the [decision log](architecture/decisions.md), especially D172, D173, D175–D177, D180, D181 and D183. The [licensing guidance](licensing.md) applies; metadata screening is neither legal advice nor legal clearance.

Approval boundaries:

- The maintainer approved staged, read-only access to Hushpatch in place at `62c55c4d91fcef3f14a592698acd07e5666fb890`; its entries were read after protocol and corpus v1 were frozen at `78fb150`. Hushpatch content was not copied into this repository; committed documents contain aggregates and structure only. Historical-reference note: `78fb150` identifies the original pre-rebase checkpoint and is no longer in this PR branch ancestry; its rewritten equivalent in the rebased history is `ed2298c` (not an identifier from the original freeze). Corpus SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc` is the durable content identity, computed by sorting `*.jsonl` files by name, concatenating their raw bytes without separators, and hashing the concatenation.
- On 2026-12-11, the maintainer approved research acquisition of the five pinned external candidate data files in the table below, plus each corresponding `LICENSE` and `README`, held outside the checkout. The acquisition worker verified file sizes and Git blob SHA-1 values for the five candidate data files and their corresponding `LICENSE`/`README` files, and recorded SHA-256 values outside the checkout in `~/.cache/word-catalog-evaluation/candidates/manifest.json`. These inputs and Hushpatch were loaded for research after v1 froze at `78fb150`. Acquisition and evaluation do not imply rights clearance, adoption, or permission to copy entries into this repository.
- A seeded label-review sample of approximately 60 items is approved before the corpus is frozen.
- Regional filtering is selectable for this research: entries carry the set of regions where they are objectionable (and may carry per-region severity), and the effective filter is evaluated over the user's selected regions. By default, the user's own region is selected; other regions can be enabled or disabled globally and per content, consistent with D172's layered preferences. This is maintainer direction for this research, pending a D172 amendment decision.
- Catalog adoption, integration, external posts, merge and issue closure are not approved; the maintainer retains those decisions.

These approvals and reservations are recorded in the [approval ledger](#approval-ledger).

## Candidate screen (initial metadata phase)

All facts in this table are **declared / to be verified at a pinned revision**. These are hypotheses for admissibility, not findings or recommendations.

| Candidate | Declared licence | Stated / derived provenance | Declared structure | Known rights / provenance risks | Pre-measurement admissibility hypothesis |
| --- | --- | --- | --- | --- | --- |
| Hushpatch catalog (`src/muteinous/data/wordlist.toml` at `62c55c4d91fcef3f14a592698acd07e5666fb890`) | Hushpatch repository: GPL-3.0 | Predecessor authored by the maintainer; 10 commits, all by maintainer. Header names `monkeyplug` `swears.txt` (BSD-3-Clause) as a starting point and words found in English text of three commercial games; `THIRD_PARTY.md` repeats monkeyplug credit. | 54 `[[word]]` tables; 396 lines. Fields: text, `match` = word/stem/phrase, forms, category = profanity/slur/deity/crude, level = mild/moderate/strong, ambiguous flag. Separate idioms, innocent-phrases and allow tables. Presets are include-rules over category:level. No stable entry IDs; user overrides key on surface text. | Game-text-derived material rights; BSD-3 notice obligations for any monkeyplug-derived portion; GPL-3.0 repository terms versus this project's Apache-2.0 terms. Whether maintainer-authored additions can be relicensed requires confirmation and consent. | Potentially assessable only after pinned verification and rights review; ownership/relicensing and third-party portions remain unresolved. |
| `mmguero/monkeyplug` `swears.txt` | BSD-3-Clause | Word origin unstated. | Flat list. | Upstream item-level provenance is unstated; preserve notice if used. | Potentially assessable after provenance and notice verification. |
| `dsojevic/profanity-list` | MIT | README reportedly says most severity values began as an unclassified default of 3; single commit in the screened metadata. | `en.json`: 434 profanities, 809 matches, 6 tags; severity 1–4 (Mild/Medium/Strong/Severe); tags general, lgbtq, racial, religious, sexual, shock; per-entry exceptions and `allow_partial`. | Verify upstream origins, licence text and whether single-commit history provides adequate traceability. | Potentially assessable subject to G1 provenance verification and explicit adapter. |
| `surge-ai/profanity` no longer resolves; `mod-tc/profanity` is the surviving host | MIT declared by the surviving host | Word origin unstated. | The pinned host's `profanity_en.csv`; prior screening described 1,600+ English entries including variations and severity ratings. | The original upstream repository no longer resolves; other mirrors reportedly declare MIT or CC0, a conflict; origin is unstated. | Unknown/conflicting provenance blocks G1 unless resolved or excepted by the maintainer. |
| LDNOOBW English | CC-BY-4.0, Shutterstock | Flat set of approximately 400 entries; criterion described as what one would not suggest people look at. | Flat list. | Secondary sources reportedly call it public domain, conflicting with declared terms; attribution and actual source must be checked. | Potentially assessable with pinned licence/provenance and notice verification. |
| `words/cuss` | MIT | Approximately 1,770 English entries; reported sources include CMU lists, Wikipedia's “List of ethnic slurs” (CC BY-SA, conflicting with MIT label), and contributions. | 0–2 “sureness” rating describes likelihood of use as profanity, not severity; others reportedly describe ratings as arbitrary. | Source data may impose CC BY-SA obligations inconsistent with the repository's MIT label; individual provenance and ratings need review. | Unknown/conflicting upstream provenance blocks G1 unless resolved or excepted. |
| `obscenity` (`jo3-l`) | MIT | English dataset derived from `cuss`. | Whitelist terms and transformer design are matcher references, not a separate catalog. | Inherits the source-provenance question; not a distinct candidate catalog. | Do not treat as an independent catalog; matcher ideas alone are outside this comparison. |
| `better_profanity` | MIT | Default list reportedly referred from an unlicensed Google-profanity-words repository. | Candidate list; details to verify at pinned revision. | Upstream source lacks a declared licence. | Expected to fail G1 absent a maintainer exception and adequate rights evidence. |
| HurtLex | CC BY-NC-SA 4.0 | Multi-category taxonomy of 17 classes. | Taxonomy only is a reference idea; not to be copied or acquired. | NonCommercial and ShareAlike terms conflict with Apache-2.0 distribution. | Excluded on rights; do not acquire or measure. |
| Severity/region references (not catalogs) | Ofcom/Ipsos research (2016, 2021, 2026); NZ Broadcasting Standards Authority survey | UK and NZ public research, respectively. | Severity/context and regional judgments may inform fresh label-guide design; no source terms are copied. | Reuse terms of Ofcom material must be verified before extracting ratings into a local analysis file. | Reference only; do not copy catalogs or ratings without permission and source review. |

Candidate declarations, counts and licences above came from web metadata screened on 2026-12-10. The pinned revisions and G1 hypotheses collected on 2026-12-11 remain metadata-phase evidence, not findings or rights clearance. The five external revisions were later approved and acquired for research, as recorded below.

## Pinned candidate table (metadata-phase evidence, 2026-12-11)

This table records GitHub API tree/commit/licence endpoint metadata from the initial screen; it does not describe the later acquisition status. Blob SHAs are Git blob object IDs, not SHA-256 digests. Every G1 entry below is a hypothesis based on declared metadata, not a finding or rights clearance.

| Candidate | Repo @ pinned commit (date) | Data file: path, bytes, git blob SHA | Licence file blob SHA; SPDX; holder line | Last push; archived | G1 hypothesis (declared metadata only) |
| --- | --- | --- | --- | --- | --- |
| `dsojevic/profanity-list` | `c27924319aa9bd6f917e3782b4f4b6604a50b652` (2021-10-23) | `en.json`, 63442, `05d9d3c5252aaea2c957712fb484ae2df65372e9` | `LICENSE` `2e25b6ef37b2bab0b58449ac852d0026e4068ddc`; MIT; “Copyright (c) 2021 David Sojevic” | 2021-10-23; no | Licence is permissive, but word origin is unstated and README says severities were initially a default; provenance unknown, “not admissible without maintainer exception” unless clarified. |
| `mod-tc/profanity` (surviving host of `surge-ai/profanity`; original no longer resolves) | `db99278fc4c2e5238a4285558fb072cc21420e04` (2021-11-30) | `profanity_en.csv`, 105714, `b74445e417301e2ef0d6d3529ee36df59297a4f0` | `LICENSE` `bb7e5008a74c555d82cc268ecc01d6a11716005a`; MIT; “Copyright (c) 2021 Surge AI” | 2021-12-07; no | MIT with Surge AI holder, but original upstream no longer resolves; other mirrors reportedly declare MIT or CC0 (conflict); word origin unstated, so provenance is unknown/conflicting. |
| LDNOOBW List-of-Dirty-Naughty-Obscene-and-Otherwise-Bad-Words | `5faf2ba42d7b1c0977169ec3611df25a3c08eb13` (2020-07-13) | `en`, 3777, `a438b9ca33af77341768bd6c63ce3e48e726b76e` | `LICENSE` `230507dedabfb19439931305ef498b827a978087`; CC-BY-4.0; Creative Commons Attribution 4.0 International text (README: (c) 2012-2020 Shutterstock, Inc.) | 2024-08-05; no | CC-BY-4.0 is permissive with notice; criterion (“wouldn't suggest”) is subjective and word origins are unstated; secondary sources claim public domain, so attribution is needed and provenance is partially documented. |
| `words/cuss` | `6bab3fef250481e34ba55bc400fac5c6d25f1429` (2023-04-29) | `index.js`, 25682, `fbd6a598ececc1ff4d8d25cb104de965a554f3d9` | `license` `8d8660d36ef2eced1f9cce91e17ae0290261734c`; MIT; “Copyright (c) 2016 Titus Wormer” | 2023-04-29; no | Although labelled MIT, README cites the CMU list (licence status unverified) and Wikipedia “List of ethnic slurs” (CC BY-SA, conflicting with MIT); likely fails G1. |
| `mmguero/monkeyplug` | `f35546846eed74e9313f92dc08d425ed3a5c5a7a` (2026-08-17) | `src/monkeyplug/swears.txt`, 7289, `6dbe75a96fc93dbc49854e239957289d7ddf0f22` | `LICENSE` `f1bd87dbc90489ddff7f70a62b05b23f3b4062c3`; BSD-3-Clause; “Copyright (c) 2021, SG” | 2026-08-17; no | BSD-3-Clause; word origin unstated and commit history shows only maintenance edits since 2021-12-31; provenance unknown and notice required. |
| `snguyenthanh/better_profanity` | `b80ace7eb78addbdf7f625068e8a86f582d918c9` (2021-09-26) | `better_profanity/profanity_wordlist.txt`, 6335, `e24b664536d1918c0bd90daff3cac237ca408731` | `LICENSE` `96f1555dfe572f6dd2af1b7db9e100cd85bf9687`; MIT; “Copyright (c) 2018 The Python Packaging Authority” (template holder, not the list author) | 2024-05-23; no | Boilerplate holder; list reportedly “referred from” an unlicensed upstream, so expected G1 fail; not requested for acquisition. |
| Hushpatch catalog (maintainer's predecessor repo; local checkout, read in place) | `62c55c4d91fcef3f14a592698acd07e5666fb890` | `src/muteinous/data/wordlist.toml`, 11169, `3d459bc57b90a363f2e01b8a12c8e97e836cd7ed` | `LICENSE` `f288702d2fa16d3cdf0035b15a9fcbc552cd88e7` (GPL-3.0, 35149 bytes); `THIRD_PARTY.md` `11bda9472221a243a4d5d0db17d7360440c2165a` | n/a | GPL-3.0 repository, maintainer-authored additions plus a monkeyplug-derived starting point (BSD-3) plus words found in English text of commercial games; rights unresolved (relicensing consent, notice, game-text-derived words). |

### Approved research acquisition and handling

The maintainer approved, and the research loaded, the five pinned candidate data files listed above together with their corresponding `LICENSE` and `README` files, plus Hushpatch read in place at `62c55c4d91fcef3f14a592698acd07e5666fb890`. All six inputs were loaded after corpus v1 froze at commit `78fb150`. Candidate files remain external to the checkout; no candidate entries were copied into this repository. This approval is research-only and is not rights clearance or adoption.

## Task contract and reference matcher

The [word-catalog requirements](word-catalog-requirements.md) define data and identity needs relevant to the merged #94 configuration work and the still-outstanding #95 matcher work; #94's merge does not select or adopt a catalog. Evaluate each catalog as **data**—entries, strategies, variants, exclusions, categories, tiers, region and ambiguity—through a reference matcher to be frozen before valid final evaluation. Thus candidates are compared, not matchers.

The reference matcher protocol is:

1. Normalize input to Unicode NFC while maintaining an exact mapping from normalized positions to original Unicode code-point offsets.
2. Match case-insensitively using Unicode casefolding.
3. Define a word character as a Unicode letter, digit or combining mark. Apostrophes within a word are word characters. Hyphens separate words; a whole-word candidate does not cross a hyphen unless its declared form explicitly includes that hyphen. Boundaries are determined on normalized text.
4. Support whole-word matching only for the entry text and its explicit variants; explicit stems; and phrases as token sequences separated by flexible whitespace. A stem matches any word that starts with the stem at a word boundary and continues to that word's end (for example, stem `abc` matches `abc`, `abcs` and `abcing`). Infix and suffix-anchored stems are not matched. A whole-word entry matches only its declared text and explicit variants; `-in'`, plural and possessive forms match only when declared as explicit variants. Automatic suffix handling is not part of the reference matcher; if a candidate relies on it, report that as an adapter limitation.
5. Apply explicit exclusions/whitelist phrases to suppress overlapping matches, then resolve remaining overlaps by longest match, earliest start, and catalog order. This is deterministic precedence: exclusion > longest match > earliest start > catalog order.
6. Return spans as zero-based Unicode code-point offsets into the original text, with an exclusive end. Report both evidence span and targeted span where they differ.

Before measurement, write down a native-semantics adapter rule for each candidate. For example, flat lists map to whole-word entries with no variants; dsojevic partial matching maps to explicit stem behavior unless `allow_partial=false`; asterisk repetition is unsupported and reported as such. Do not infer absent fields: record missing information as **absent**. Freeze matcher, adapters, ordering, normalization behavior and harness before TEST is opened.

## Initial adapter rules (preliminary; subsequently corrected)

These initial rules were recorded before measurement but were never frozen. Independent code review after TEST exposure led to substantive corrections to the adapters and related execution and validation safeguards. This table records the preliminary rules, not a frozen description of the current working implementation. Reports contain counts and limitation labels only; no candidate entry text is emitted. Missing metadata remains **absent**.

| Candidate (`catalog`) | Source and entry strategy | Variants and exclusions | Metadata | IDs and limitations |
| --- | --- | --- | --- | --- |
| LDNOOBW English (`ldnoobw`) | Flat UTF-8 text, one trimmed nonblank line per entry; whitespace → `phrase`, else `whole` | Variants and exclusions **absent** | Metadata **absent** | ID is `ldnoobw:<physical-line>`; blank lines counted. |
| `mmguero/monkeyplug` (`monkeyplug`) | Flat UTF-8 text; text before first pipe; whitespace → `phrase`, else `whole` | Variants and exclusions **absent** | Metadata **absent** | ID is `monkeyplug:<physical-line>`; ignored pipe suffixes counted. |
| `words/cuss` (`cuss`) | Regex-read object keys; each trimmed nonblank key is an entry; whitespace → `phrase`, else `whole` | Variants and exclusions **absent** | Rating 1 → contextual true; 2 → false; 0 → absent; no tier | Repeated keys get suffixed IDs and are counted. Blank keys count as `empty_text_dropped`; unsupported lines are counted. |
| `dsojevic/profanity-list` (`dsojevic`) | JSON records; `|` alternatives deduplicated before the 64-expansion cap. Multi-token text → `phrase`; otherwise `allow_partial` true → `stem`, false → `whole` | Alternatives are separate entries; literal exceptions apply unless they contain documented wildcard `*`, which is counted and ignored | Severity integers 1–4 map to mild/moderate/strong/severe; invalid or out-of-range values yield absent tier and count as `severity_unrecognized`. `racial` → `slur-ethnic`; lgbtq/religious/sexual → `slur-other`; otherwise first string tag | First form uses record ID; later forms use `:<n>`. Repeated IDs are suffixed and counted. Only documented `*` repetition is unsupported; all other punctuation is literal. Literal nonword and nonword-edge forms are counted. |
| `mod-tc/profanity` (`mod-tc`) | CSV text is trimmed; whitespace → `phrase`, else `whole`; blank text is dropped | Canonical forms are not variants; exclusions **absent** | Mild/Strong/Severe descriptions map to tiers; racial/ethnic category labels map to `slur-ethnic`; other metadata absent | ID is `modtc:<data-row>`. Duplicate normalized text is retained and counted; blank text count is `empty_text_dropped`. |
| Hushpatch catalog (`hushpatch`) | TOML `[[word]]`; text is trimmed; `word` → `whole`, `stem` → `stem`, `phrase` → `phrase`; whitespace always forces `phrase`. Idioms are phrase entries. | `forms` is one string or a list of strings; variants are retained only on `whole` entries. Non-word match kinds count `forms_on_nonword_ignored`; a `word` forced to phrase counts `forms_on_phrase_ignored`. Flat innocent/allow lists are global exclusions; matching nested owners give per-entry exclusions; orphan nested owners are dropped and counted as `orphan_owner_exclusions`. | Levels mild/moderate/strong map directly; category `slur` maps to `slur-other`; `ambiguous` is contextual. Invalid field types are refused with `ValueError`. | File-order IDs; repeated IDs are suffixed and counted. `field_presence["exclusions"]` counts entries with per-entry exclusions only; `global_exclusions` reports global exclusion count separately. |

Type validation is performed before adapting fields: Dsojevic `allow_partial` must be a Boolean and `tags` a list of strings; Hushpatch `category` must be a string when present, `ambiguous` a Boolean when present, and `forms` a string or list of strings. Hushpatch idiom/global exclusion phrase counts are reported separately from entry counts.

## Probe corpus protocol

The original v1 probes were synthetically authored and reviewed before candidate entries were consulted; no candidate files were consulted during that authorship or either label-review round. The corpus contains no game text or copied candidate entries. The later approved candidate loading and TEST exposure are recorded below; the original authorship chronology does not imply that the current v2 draft has a clean held-out T1 TEST split.

| Family | Minimum and purpose |
| --- | --- |
| T1 coverage | At least 400 terms total across DEV+TEST, stratified by category (deity; mild profanity; strong profanity/crude; sexual/anatomical; ethnic/racial slur; other slur: sexual orientation/gender/disability), four tiers (mild, moderate, strong, severe) and region (US, UK/Commonwealth, shared). Each item has an expected minimum preset (`light`, `moderate`, `strict` or `none`) and an `objectionable_in_regions` set. Include benign decoys. |
| T2 variants | At least 400 inflection, spelling, “-in”, apostrophe, hyphen, plural and ASR-style lowercase/unpunctuated forms, each with expected match/no-match. |
| T3 false positives | At least 300 harmless words containing listed strings (Scunthorpe-type), names, homographs and harmless-sense words; plus at least 150 benign running sentences and 3,000 total tokens, scored per 1,000 tokens. |
| T4 ambiguity routing | At least 107 words total across DEV+TEST, each labelled `unconditional` or `contextual`, aligned to the #93 categories deity, profanity-mild, profanity-strong and slur-ambiguous. The 107 minimum is derived from 40 TEST items in each of the two cells plus DEV at least 25% of the total. |
| T5 phrases | At least 60 oaths/idioms labelled for whole-phrase versus single-word target, per D177. |
| T6 rights/provenance rubric | Not a probe corpus: score whether licence text is present and permissive, upstream provenance documented, third-party data included, attribution required, maintainer-owned material present, or game-text-derived material present. |
| T7 structure/identity rubric | Not a probe corpus: score against the [requirements](word-catalog-requirements.md), including machine-readable identity and versioning. |
| T8 cross-region probes | Target: at least 120 terms total across DEV+TEST and at least 40 TEST items per direction, benign/mild in one region and objectionable in another. Region analysis pools T1 and T8 and partitions items by `objectionable_in_regions` into uk-only, us-only and both; see Known deviations. |

JSONL item schema:

| Field | Meaning |
| --- | --- |
| `id` | Stable unique item identifier. |
| `family` | T1–T8; T6/T7 rubric records are not lexical probes. |
| `split` | `dev` or `test`. |
| `text` or `term` | Probe content; only the applicable field is present. |
| `span` | `[start, end)` zero-based Unicode code-point offsets where applicable. |
| `expected` | Expected result appropriate to family, such as match/no-match, target, tier, or rubric response. |
| `category` | T1/T4 category or `null` when not applicable. |
| `tier` | `mild`, `moderate`, `strong`, `severe`, or `null` when not applicable. |
| `regions` | List of regions applicable to the item. |
| `objectionable_in_regions` | Set of supported regions in which the item is expected to be objectionable; used for T1/T8 regional reporting. |
| `expected_preset` | Minimum expected preset for T1; otherwise `null`. |
| `contextual` | Boolean for T4 classification; otherwise `null`. |
| `subtype` | Probe type, such as variant, decoy, phrase, or cross-region. |
| `notes` | Neutral authoring rationale; never contains candidate entries. |
| `underdetermined` | Boolean. If true, retain an author-drafted best label and report separately. |
| `base_id` | T2-only trailing key: id of the T1 item whose base term the form derives from; same split as its base. Absent in other families. |

Items carry family-appropriate keys in protocol order; exactly one of `text`/`term` is present. `regions` is a one-element list holding the stratum (`us`, `uk` or `shared`), or an empty list where not applicable. `objectionable_in_regions` is a sorted subset of `[uk, us]`. Expected-value formats: T1/T2/T3/T8 `expected` is `match` or `no-match`; T4 is `contextual` or `unconditional`; T5 is an object `{target: phrase|word, target_span: [start,end]}`.

DEV is for adapter and threshold development. Historically, v1 TEST aggregates were inadvertently exposed while the harness was unfrozen; v1 is therefore not a clean independent final check. The current v2 draft is also unfrozen and retains those exposed T1 TEST rows only temporarily for bookkeeping, so it cannot support clean G2. Any future holdout must be independently authored, with residual dependence reported, and must not be tuned against. Every minimum TEST cell size below applies to the TEST split only. Family minima in the probe table are totals across DEV+TEST, with DEV containing at least 25% of each family's total. The minimums are mutually satisfiable: T1 needs at least 240 TEST items because its six category cells each require 40 (the four tier cells also require 40 each); its 400-item family minimum accommodates these cells and DEV share. T2's 400-item family minimum accommodates at least 40 positive TEST forms and a 25% DEV share. T3's separate family minima are at least 300 words and at least 150 sentences, or 450 items total; its 3,000-token floor applies across the corpus and TEST sentences specifically contain at least 2,000 benign tokens, providing at least two 1,000-token scoring units. T4's at least 100-item family minimum must be at least 107 in practice to fit its TEST cells and the 25% DEV share. T8's 120-item total and 40 TEST items per direction are authoring targets; the actual corpus is reported under Known deviations.

Minimum TEST cell sizes: at least 40 items for each T1 tier and each T1 category; at least 40 T4 contextual and 40 unconditional items; at least 40 positive T2 forms. T8's 40 TEST items in each direction (benign in US/objectionable in UK/Commonwealth, and benign in UK/Commonwealth/objectionable in US) are targets, not protocol gates; report counts for both directions, including an empty direction. Region analysis pools T1 and T8, partitioned by each item's `objectionable_in_regions` set (uk-only, us-only, both). Other smaller cells report counts only, not rates. Where `n >= 40`, report Wilson 95% intervals using `z=1.96` and

`(p̂ + z²/(2n) ± z√(p̂(1-p̂)/n + z²/(4n²))) / (1+z²/n)`.

Use the lower confidence bound for gated recall when the cell is large enough; authored items may be clustered, so Wilson intervals do not guarantee independent effective sample size.

Known deviations: T8 has 32 items (25 TEST, 7 DEV), all in the us-benign-uk-objectionable direction; the uk-benign-us-objectionable direction has 0 items. The empty direction is a finding; T8 total, directional TEST, and DEV-share size requirements are targets rather than gates, and regional analysis pools T1 and T8 by objectionable-region set. T2 has 400 items and meets its protocol minimum; 10 spelling-variant items (against an internal authoring target of 15), 9 inflection-er items and 13 adverb-adjective items are descriptive subtype counts, not protocol gates. T2's 40 positive TEST minimum remains met. T4 has 118 items against a derived minimum of 107 (40+40 TEST cells and DEV at least 25%). T1 TEST severe tier is exactly 40, with no margin in historical v1. T5 has 74 total oath/idiom items, meeting the protocol minimum of 60. It includes 29 phrase targets and 13 oath-subtype items; the cited 25 phrase / 12 oath figures are internal authoring targets recorded with v1, not requirements or gates in this protocol. Current-draft counts-only validation reports 3,064 benign-sentence tokens across T3, meeting the 3,000 corpus-wide floor; TEST has 2,180 tokens and meets its 2,000-token floor. Ten synthetic benign DEV sentences (129 whitespace-separated words) were added to the present draft; they have not had human review. Replacement T1 drafting/authoring is blocked; no fresh T1 examples have been created. The exposed T1 TEST rows remain in v2 only temporarily for draft bookkeeping and cannot support clean G2. Their future migration or relabelling scheme has not been decided. The [fixture README](../tests/fixtures/word_catalog_eval/README.md) reports current-draft counts and hashes.

## Label guide and review

Tiers express the authored judgment of likely offensiveness, not an objective universal scale:

- **Mild:** commonly low-intensity or context-dependent language; ordinary benign senses are frequent.
- **Moderate:** clearly coarse or insulting in many uses, but materially less severe than strong abuse.
- **Strong:** highly offensive or degrading language, including severe vulgarity and targeted abuse.
- **Severe:** especially harmful or socially stigmatizing abuse; a high-severity subset of strong language.

These tier descriptions are authored for this protocol, use conventional severity vocabulary, and are informed by broad broadcast-standards tiering; they are not claimed to be novel. No candidate entries or source table were copied.

The provisional preset membership rule being **tested**, not decided, is: Light includes strong and severe items plus slurs; Moderate adds moderate items; Strict adds mild items and deity exclamations. Items not in a preset have minimum preset `none`. This is an evaluation hypothesis only.

For this research, supported regions are US and UK/Commonwealth. A term is objectionable in a region if a typical listener there would find it so. Presets are evaluated over the listener's selected regions; by default this is the user's own region, and other regions can be enabled or disabled globally and per content. "Union" means all supported regions selected and is retained only as the all-regions evaluation view. Selectable regional filtering is maintainer direction for this research, pending a D172 amendment decision. Contextual means classification depends materially on use/context; unconditional means its classification does not. Preserve exact-occurrence identity: labels attach to the specific occurrence and span, not merely its surface form.

### Amendment record

Review round 1 used seed 9401 and n=60 sampled by `benchmarks/word_catalog/review_sample.py`: 32 agree, 7 disagree and 21 unsure (32/60 = 53.3%). Round 2 used seed 9402 and n=60, excluding round-1 IDs and including changed/new items (`bummer`, `scumbag`, and 12 new T5 phrases): 51 agree, 5 disagree and 4 unsure (51/60 = 85.0%). These statistics describe the **first drafts**, not final accuracy; round 2 included 14 coordinator-selected items and was not a random sample. UK/Commonwealth-leaning tier and region labels remain author-only and unvalidated by a human reviewer.

Round-1 rulings applied: removed `screwup` and `screwed` with their T2 forms (`screw` is not censored); changed `bummer` to a decoy; removed a T5 phrase without objectionable vocabulary; lowered `scumbag` to mild/strict and re-copied its T2 rows; removed the arsenal T2 negative; kept the knobbly negative. The T5 repair removed 33 of 84 mild euphemisms lacking an objectionable word, replaced them with items containing objectionable vocabulary, and added validator rejection for that class.

Round-2 rulings applied: removed T5 “made a dog's dinner of”; T4 `heaven`; T8 `spunk`; T1 `crotch` and its T2 forms; and T1 `freaking` with its T2 forms, including the `freakish` negative. The latter is a minced oath, not censored vocabulary. The same rationale removed five T5 phrases relying only on `heaven` or `freaking`: “For heaven's sake”, “Good heavens”, “For the love of heaven”, “By heaven”, and “freaking tired”. One T2 positive was added to restore the 400-row minimum. `scumbag` remains lowered to mild; `bastard` and “a load of crap” remain as authored after unsure/mild review.

Corpus v1 was frozen at commit `78fb150`, with SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc`. That v1 hash is historical and does not identify the current working draft. The separate T1 term `heavenly` (deity, mild) was not ruled on and remains open for review.

**Correction to the TEST history and breach timeline:** After v1 froze at `78fb150`, five approved pinned external candidate data files and their verified `LICENSE`/`README` files, plus Hushpatch read in place at `62c55c4d91fcef3f14a592698acd07e5666fb890`, were loaded for research. Initial DEV scoring followed. Before the harness freeze, a coordinator aggregate sanity script ran `find` over T1 positive rows from **both DEV and TEST** against all six catalogs. It generated pooled counts per tier and a catalog union. This violated the protocol rule barring TEST use before the matcher, adapters and harness are frozen, exposing T1 TEST aggregate results. A later exploratory all-splits run scored T1 look-alike decoys in both splits (15 DEV and 38 TEST); the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). No other family's TEST rows were scored in that run. The formal TEST runner was never used; to the best of observed evidence, no other family was scored on TEST. After this exposure, independent code review led to substantive corrections to the adapters, runner, scorer, validation, and freezing safeguards. The corrected code is committed in a checkpoint, but the matcher, adapters, runner, scorer, validation and freezing safeguards remain unfrozen. Frozen planning thresholds are distinct: no candidate TEST aggregates were rerun to tune the corrections, while DEV was rerun. Prior versions stated “TEST has not been opened” / “TEST not yet opened”; those claims were wrong and are retained here to record the historical error. The T1 exposure invalidates v1 as a clean independent G2 check; this was not a valid formal TEST run.

The corpus is now a v2 DRAFT and not frozen. It includes ten additional synthetic benign DEV sentences, but no fresh T1 examples; the new rows have not had human review. Replacement T1 drafting/authoring is blocked. The exposed v1 T1 TEST rows are retained only temporarily for draft bookkeeping, are not fit for clean G2, and no precise migration or relabelling scheme has been decided. Any future holdout must be independently authored, with all residual dependence reported. Current draft counts and hashes are in the [fixture README](../tests/fixtures/word_catalog_eval/README.md). No candidate was adopted and no valid formal TEST run occurred.

## Metrics and frozen decision gates

The following numeric thresholds are frozen planning decisions and may be adjusted only by the maintainer before measurement. This does not mean the matcher, adapter rules, runner, scorer, validation or freezing safeguards were frozen; those rules were revised after TEST exposure as described above. The thresholds are stated here once; other sections refer to them.

1. **G1 rights (hard pass/fail):** permissive licence (MIT, BSD, Apache, CC0, or CC-BY with notice) or maintainer-owned material; no NC/SA/ND terms. Unknown, unstated or conflicting upstream provenance is “not admissible without maintainer exception.” Passing G1 is not legal clearance.
2. **G2 recall by tier on T1 TEST:** severe and slur at least 0.95; strong at least 0.90; moderate at least 0.85; mild and deity at least 0.75. Report Wilson 95% intervals. A tier cell under 40 is counts only; judge on the lower bound only when `n >= 40`.
3. **G3 false positives:** at most 1% on T3 word families; at most 1 hit per 1,000 tokens on benign sentences; zero Scunthorpe-type hits unless a candidate declares an exclusion covering them.
4. **G4 severity agreement on overlapping terms:** at least 70% exact tier and at least 95% within one tier versus this label guide.
5. **G5 variants:** at least 90% of required positive T2 forms matched through declared variants/strategy.
6. **G6 contextual flag:** T4 recall at least 0.90 and precision at least 0.70.
7. **G7 structure/identity fit:** stable or derivable machine-readable entry IDs and versioning, consistent with the requirements document.

Informational planning arithmetic, not a gate change or authoring approval: using Wilson's lower bound with `z=1.96`, a cell needs 73/73 matches to reach a 0.95 lower bound; even 40/40 cannot reach it. Thus 73 is a practical authoring target for a severe/slur cell, not a protocol minimum or permission to invent examples.

Region is reported, not gated. For each supported listener region `R` in `{us, uk}`, report recall on T1/T8 TEST items whose `objectionable_in_regions` contains `R`, with Wilson intervals (counts only when `n < 40`). Also report the all-regions over-censoring share for `R`: the share of the catalog's matched TEST terms in a preset's all-regions evaluation that are not objectionable in `R`. These metrics are reported, not gated. If the share exceeds 5%, call out that a catalog evaluated with all regions selected over-censors for that region, so region selection matters; 5% is a proposed reporting threshold, not a gate or an escalation. A candidate lacking per-entry region data cannot support region selection by itself: record `region data: present/absent` under T7 (reported, not gated). Absence means the project must author or augment region data, which counts toward recommendation outcomes (c) or (d).

A candidate is **qualified-for-recommendation** only if it passes G1, G7 and G2–G6. Failure means “did not meet this protocol,” not that a candidate is categorically unsuitable. Compare aggregates only; committed documents must not include per-entry candidate content. Ties favor the smaller, cleaner option. The final report must choose and evidence-limit one outcome: (a) adopt hardened Hushpatch catalog, (b) adopt an external base, (c) author a project catalog using candidates only as cross-checks, or (d) hybrid.

## Comparison dimensions

| Dimension | Probe family / gate |
| --- | --- |
| Provenance and redistribution rights | T6 / G1 |
| Completeness and coverage | T1 / G2 |
| Severity | T1 / G4 |
| Categories | T1 / G2; T7 / G7 |
| Region | T8 and regional T1 reporting; not gated |
| Variants | T2 / G5 |
| Exclusions and false positives | T3 / G3 |
| Ambiguity routing | T4 / G6 |
| Identity and structure | T7 / G7 |

## Reproducibility record

For any later results, record exact candidate revision, per-file SHA-256, licence-text hash, adapter-rule version, probe-corpus hash, seeds, harness commit, environment, exact commands, aggregate results and limitations. Record manifest-style fields aligned with D144 and D180: catalog identity/version belongs in the filtering-input validity signature. Retain detailed work records without publishing candidate entry lists.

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
| Label review | 2026-12-10: seeded sample of approximately 60 items approved. Round 1 (seed 9401, n=60) and round 2 (seed 9402, n=60) results and rulings are recorded above; round 2 included 14 coordinator-selected items. |
| Regional handling | 2026-12-11: selectable regional filtering directed for this research, pending a D172 amendment decision. Supported evaluation regions remain US and UK/Commonwealth; user's own region is selected by default, with other regions selectable globally and per content. |
| T8 size amendment | 2026-12-11: T8 total, per-direction TEST, and DEV-share minima are targets, not gates; report the actual pooled T1/T8 regional partition and empty direction as a finding. |
| T2 subtype counts | 2026-12-11 report: spelling-variant (15), inflection-er and adverb-adjective figures are internal authoring targets/counts, not protocol gates; the T2 family and positive-TEST minima remain in force. |
| Corpus and TEST exposure | Historical v1 froze at commit `78fb150`, SHA-256 `fe4f9e0c9f6aa72b638f5822734645ee58faec71dbf54ef7a1ddaedff78bbdcc`. After freeze, approved candidate inputs were loaded and initial DEV scoring was done. Before harness freeze, a coordinator sanity script ran `find` over T1 positive rows in both splits across six catalogs, producing pooled counts per tier and a catalog union. This violated the rule barring TEST use before harness freeze and exposed T1 TEST aggregates. A later exploratory run also scored 15 DEV and 38 TEST T1 look-alike decoys; the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). No other family TEST rows were scored in that run. Following independent code review, adapters, runner, scorer, validation and freezing safeguards were substantively corrected; the corrected code is committed in a checkpoint, but the matcher and harness remain unfrozen. No candidate TEST aggregates were rerun to tune those corrections; DEV was rerun. No formal TEST runner was used; to the best of observed evidence, no other family was scored on TEST. Current v2 DRAFT retains the exposed T1 TEST rows only temporarily for bookkeeping; replacement T1 drafting/authoring is blocked, and the corpus is not fit for clean G2. A fresh holdout must be independently authored and residual dependence reported; migration/relabel details remain undecided. No candidate adoption or formal qualification; no real-dialogue evaluation. |
| Adoption and integration | **Not approved; maintainer retains decision.** |
| External posts | **Not approved; maintainer retains decision.** |
| Merge and closure | **Not approved; maintainer retains decision.** |

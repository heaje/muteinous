# Project catalog development — #92

[Requirements](word-catalog-requirements.md) · [Qualification](word-catalog-qualification.md) · [Research harness](../benchmarks/word_catalog/README.md)

**Draft development only.** The project catalog at `benchmarks/word_catalog/project_data/catalog.json` is not production data, not independently validated, not comprehensive, and not admitted. Its identity is `muteinous-english-research / 0.2.0-draft`; the loader reports SHA-256 of exact bytes. IDs are assigned opaque sequential strings, not regenerated from text or file order; never reuse removed IDs. Draft 0.2.0 retains the old evidence-only phrase entry as a tombstone, with explicit entry/variant alias into its base entry so a word preference also controls its evidence-only idiom. Alias migration is research-only, not a production settings migration. JSON is a research representation, with explicit preset memberships on regional profiles. Each variant has its own ID, matching strategy and optional phrase target token. The reference adapter preserves applicable classifications and routes differences to contextual judgment. It uses existing historical reference matching, not #95 production matching. Explicit enable of a variant otherwise lacking applicable regional profiles falls back to its declared profiles; this draft choice requires checking against #167/#95 before adoption. No production settings changed.

## Provenance and limits

Hushpatch was accessed at commit `62c55c4d91fcef3f14a592698acd07e5666fb890` via repository access; catalog blob `3d459bc57b90a363f2e01b8a12c8e97e836cd7ed`, LICENSE blob `f288702d2fa16d3cdf0035b15a9fcbc552cd88e7` (GPL-3.0), THIRD_PARTY.md blob `11bda9472221a243a4d5d0db17d7360440c2165a`. The catalog header credits monkeyplug and vocabulary encountered in commercial game text; the notice confirms monkeyplug as the starting point. The author's own reuse is expressly authorized by WC-D07, but the source has no per-entry origin mapping. This draft reuses ordinary individual lexical forms and useful schema concepts, with independently authored classifications, rule structure, explicit variants and selected generic exclusions; it does not import the predecessor TOML, wholesale arrangement, game dialogue or third-party compiled dataset. The `hushpatch-ordinary-vocabulary` tag identifies overlap for follow-up rights review; it is not proof of clearance. Do not admit the catalog until upstream provenance and any applicable BSD-3 notice/other obligations are resolved. No new dependencies.

`original-lexical-judgment` marks original provisional author judgment, not authority or independent label validation. The other source keys are research references to individual lexical facts, not copied dictionary text or imported severity data:

| Source key | Reference and limitation |
| --- | --- |
| cambridge-asshole | [Cambridge](https://dictionary.cambridge.org/dictionary/english/asshole), mainly US offensive. Not exclusive to US. |
| cambridge-ass | [Cambridge](https://dictionary.cambridge.org/us/dictionary/english/ass), US offensive sense; distinguish animal and other meanings. |
| cambridge-jack-off | [Cambridge](https://dictionary.cambridge.org/dictionary/english/jack-off), US offensive. |
| cambridge-arsehole | [Cambridge](https://dictionary.cambridge.org/dictionary/english/arsehole), contrast US form; Australian/NZ applicability requires further evidence. |
| cambridge-bollocks | [Cambridge](https://dictionary.cambridge.org/dictionary/english/bollocks) and [bollocking](https://dictionary.cambridge.org/dictionary/english/bollocking), UK offensive. Irish usage requires further evidence. |
| anu-australian-swearing | [Australian National University](https://reporter.anu.edu.au/all-stories/strewth-are-aussies-the-worlds-most-virulent-swearers); [recent Australian study](https://doi.org/10.1080/07268602.2025.2548469) indicates lower present-day offensiveness of some traditional words. NZ and UK/Ireland applicability and tier judgments remain provisional. |
| dchp-shit-disturber | [Dictionary of Canadianisms on Historical Principles](https://dchp.arts.ubc.ca/entries/shit%20disturber); regional usage supported, tier and inflections provisional. |
| dsae-kak | [Dictionary of South African English](https://dsae.co.za/entry/kak/e03606), colloquial coarse senses. |
| dsae-doos | [DSAE](https://dsae.co.za/entry/doos/e10057), vulgar borrowing. |
| dsae-tsek | [DSAE](https://www.dsae.co.za/entry/tsek/e10071), derogatory slang. |
| dsae-kaffir | [DSAE K index](https://dsae.co.za/filter?fl=K), offensive historical term; context and benign botanical usage require review. |

These references were consulted 2026-12-11 local. Severity, inflections, context and preset memberships are original provisional judgments; the regional evidence does not establish representative coverage. Core uses explicit whole forms and phrases rather than unrestricted predecessor substring stems. Some core terms have region-specific meanings not yet modeled. No linguistic labels or false-positive datasets have been independently validated.

## Outstanding development and qualification

The draft is a starting seed, not comprehensive. Expand coverage across every region, verify actual upstream rights and notices, review all classifications (including ambiguous slurs, deity and regional boundaries), resolve regional conflicts and stable-ID migration, review remaining historical labels, implement complete revised scoring and freeze, and gather new independently authored evidence. Do not relabel self-authored development examples as independent TEST. Do not use regional sample counts as evidence of recall.

Development unit tests: `uv run python -I -m unittest discover -s benchmarks/word_catalog -p test_project_catalog.py`. Existing reference matcher limitations (Unicode normalization clusters, phrase punctuation, exclusion breadth and source-coordinate mapping) require further review and qualification. No full repository local tests executed in this environment.

## Historical regression and gate implementation

The historical fixture files are unchanged. `regression.py` exposes copies of every legacy DEV/TEST row as historical regression, retaining IDs and original split and correcting the standalone heavenly label. It rejects original IDs and normalized exact-content copies in a new holdout. This is a conservative duplicate guard, not proof of isolation. Other historical labels still need systematic review. `qualification_metrics.py` implements numeric cell helpers for retained and strengthened G2–G6 thresholds; no end-to-end qualification runner or formal claim. The historical executable runner used Wilson lower bounds for G5 and G6 recall; the original draft qualification document incorrectly described G5 as a point-rate gate, now corrected. A lightweight pytest contract test runs the two focused standard-library test modules; no external models, large benchmark or live qualification in CI.

## External holdout and evaluator

`project_evaluate.py` accepts an externally authored `manifest.json` and `cases.json` directory outside the worktree. The dataset author must not receive catalog or development content; declaration fields are necessary but do not prove independence. Review the actual author/reviewer roles and evidence separately. The manifest carries dataset identity/version, authors, catalog authors, label reviewers, access declaration, independence and label-review evidence, and per-source kind/rights/edition/reference records. The cases carry unique IDs, family, TEST split, text, expected label, optional evidence span, uncertainty, and family-specific fields as validated in `project_holdout.py` (including explicit region/preset labels and distinctive-region evidence). Do not author formal cases in this catalog-authoring session. The validator rejects old IDs and normalized exact-content copies; semantic similarity and sample diversity require manual review.

Commands (run by the authorized evaluator on a clean exact checkout; paths outside worktree):

```text
uv run python -I -B benchmarks/word_catalog/project_evaluate.py regression --out <development-output.json>
uv run python -I -B benchmarks/word_catalog/project_evaluate.py freeze --dataset <external-dir> --marker <freeze.json>
uv run python -I -B benchmarks/word_catalog/project_evaluate.py test --dataset <external-dir> --marker <freeze.json> --out <result.json>
```

The freeze binds the repository revision, exact catalog and holdout bytes, criteria, historical fixture hashes, harness modules, Python/Unicode/SQLite/platform identity. TEST checks exact bindings and coverage, then atomically reserves all normalized case-content fingerprints in a local SQLite database before scoring. A full new run must use fresh cases; if execution aborts after reservation the cases remain consumed. This is a local one-use guard, not proof against out-of-band disclosure or cross-machine replay. Preserve the claims database and external exposure history. Incremental affected-gate requalification is not implemented; current runner evaluates all gates. Manual G1/G7/independence review is always required; the evaluator never declares adoption or qualification automatically. G3 counts lexical candidates, including contextual candidates, following historical reference semantics, not actual production censor decisions. Legacy region labels are not mapped onto the five new regions or used as fresh evidence.

New holdout minimum checks retain the historical 40-item tier/category, variant and contextual reporting minima and require 40 distinctive positives per region. The earlier 100 TEST benign-sentence and 2,000 TEST benign-token floors are applied separately to each false-positive source; each source also needs at least 40 word cases and substring traps. This interpretation is intentionally conservative and should be reviewed before freeze; do not adjust it after results. The retained DEV/regression rows can support legacy family-wide development totals, not independent TEST counts. All required recall confidence bounds remain unchanged; 40 cases are not enough to pass a 95% bound even at perfect recall. The dataset must document nonredundancy and evidence quality beyond these mechanical minima.

## Coverage expansion and regional evidence update

Draft 0.2.0 expands commonly used whole forms, inflections, insults, slurs, sexual/anatomical expressions and religious exclamations. Historical probes were consulted as development gap indicators, not as authority. Exclude ordinary minced oaths and benign terms (including heavenly, gosh and darn); do not add rare, invented or harmless labels merely to improve old-corpus scores. Scope/classification of context-sensitive slurs and ordinary anatomy remains provisional. The draft's coverage is not comprehensive; Canadian distinctive vocabulary is especially sparse, and many UK/Ireland, Australia/NZ and South Africa entries still need per-form evidence. Current seed does not support a claim of a 40-item independent distinctive regional cell. Core North American forms are not counted as Canadian-distinctive evidence.

Additional source keys (individual lexical research, no definitions or compiled severity data copied):

| Source | Reference and limitation |
| --- | --- |
| cambridge-jerk-off | [Cambridge](https://dictionary.cambridge.org/dictionary/english/jerk-off), offensive sense; regional distribution still provisional. |
| cambridge-sod | [Cambridge](https://dictionary.cambridge.org/dictionary/english/sod-off), UK offensive phrase; noun and other senses contextual. |
| cambridge-bellend | [Cambridge](https://dictionary.cambridge.org/dictionary/english/bellend), UK informal offensive. |
| cambridge-wog | [Cambridge](https://dictionary.cambridge.org/dictionary/english/wog?q=wogs), offensive Australian usage; UK meaning differs. |
| collins-hori | [Collins](https://www.collinsdictionary.com/dictionary/english/hori), NZ offensive sense; also a name, route context. |
| dchp-shit-kicking | [DCHP-3](https://dchp.arts.ubc.ca/entries/shit%20kicking), Canadian frequency; sense varies, not exclusive. |
| dsae-poes | [DSAE](https://www.dsae.co.za/entry/poes/e10130), offensive vernacular usage. |
| dsae-bliksem | [DSAE](https://www.dsae.co.za/entry/bliksem/e00852), insult and literal sense; contextual. |
| dsae-voetsak | [DSAE](https://dsae.co.za/entry/voetsak/e07721), dismissal; spelling evidence also [footsack](https://www.dsae.co.za/entry/footsack/e02443). |
| dsae-soutie | [DSAE](https://dsae.co.za/entry/soutie/e06731) and [soutpiel](https://www.dsae.co.za/entry/soutpiel/e06732); meaning, relative offensiveness and context differ. |
| dsae-donder | [DSAE](https://dsae.co.za/entry/donder/e02047), exclamation and other senses. |

Conflicting evidence: [Te Ara](https://teara.govt.nz/en/english-language-in-new-zealand/page-1) documents acceptance of some traditionally rude expressions in New Zealand; keep mild/contextual treatment provisional, not an assumption that all speakers find them objectionable. DCHP's [methods](https://dchp.arts.ubc.ca/how-to-use) describe semantic amelioration of Canuck; no automatic objectionable entry. The contested Newfie label is not admitted pending evidence (some dictionaries mark informal, some speakers find it derogatory); do not manufacture Canada coverage using everyday regional labels. DCHP distinguishes frequency from exclusivity; no entry text or published definitions copied.

Pinned monkeyplug license directly reverified: [LICENSE](https://github.com/mmguero/monkeyplug/blob/f35546846eed74e9313f92dc08d425ed3a5c5a7a/LICENSE), blob `f1bd87dbc90489ddff7f70a62b05b23f3b4062c3`. The full notice is retained alongside research data as a conservative attribution measure for possible predecessor-derived vocabulary selection. No monkeyplug list was imported; no evidence clears its unknown original data provenance. Hushpatch file history at the pinned revision identifies two edits by the maintainer, including a rename, not a per-form chain of rights; game-derived compilation rights remain unresolved. No claim of legal clearance.

## Public-domain development controls

The catalog author selected and inspected *Pride and Prejudice* (1813), Standard Ebooks [pinned edition](https://github.com/standardebooks/jane-austen_pride-and-prejudice/tree/91ffbebc833e7e4d06730afbb81a6024dc92e7cc); its [license](https://github.com/standardebooks/jane-austen_pride-and-prejudice/blob/91ffbebc833e7e4d06730afbb81a6024dc92e7cc/LICENSE.md) documents US public-domain text and CC0 edition contributions. The exact edition, chapter blobs, conservative paragraph exclusions and extracted word cases are recorded in `project_data/public_domain_dev.json`. The source is historically narrow (early nineteenth-century British fiction), not representative of all regions or contemporary speech. Paragraph units are counted by whitespace tokens; the retained benign labels are self-reviewed, not independent. The formal holdout rejects exact copies and IDs from these controls, and freeze binds the source file. No public-domain qualification gate is claimed.

Historical-only development run [48926748016](https://github.com/heaje/muteinous/actions/runs/48926748016) at `b6f74d0216fca82c34c33c0ffca6cc8e47b45bfd` measured 1,581 cases, with catalog SHA-256 `a8d8de60c2d7cdad4a8412493c8b371b4d06cdf49a67357390d5d723d7d63e53`. Recall severe 30/46, strong 59/123, moderate 55/114, mild 22/140, deity 13/72, slur 56/132; variants 120/340; context recall 27/57; phrase targets 2/74. Synthetic T3 0/305 words, 0/3064 running tokens, 0/180 traps. These are development failures/observations, not qualification. Regional cells empty. Exact-head required CI [48926756680](https://github.com/heaje/muteinous/actions/runs/48926756680) passed. No formal TEST executed.

Targeted policy review preparation: [maintainer review draft](word-catalog-maintainer-review-draft.md). No new maintainer judgment is represented as approved; this is not independent test material.

Combined development-only run [48926991317](https://github.com/heaje/muteinous/actions/runs/48926991317) at `1c99d1ecbe8950fce42c8d50cde91b5f45384dba`: 1,682 cases, unchanged catalog digest. Public-domain controls: 0 hits / 3,148 tokens in 77 paragraphs; 0/24 word/name controls (insufficient for word gate); 0/8 substring traps. Synthetic results unchanged. No formal gate result. The prior Windows CI failed only at Conventional Commits due to a nonconforming message on the public-domain-control commit. The two author-owned tip commits are consolidated with a compliant message, preserving content and these exact run references; the one-off measurement workflow is removed. Final exact-head CI must be checked.

## Further development correction (0.3.0-draft)

The prior 0.2.0-draft measurements above remain unchanged evidence. At `a16144bdbf4efd9444752051f4f91a58bf1eee5e`, required [CI 48927254994](https://github.com/heaje/muteinous/actions/runs/48927254994) passed after correcting historical regression-only labels and separating exact phrase target scoring from evidence coverage. Original fixtures remain unchanged; corrected negatives and uncertain cases are reported separately. The old label corrections are author judgments, not independent adjudication.

Three new stable entries have provisional regional profiles; existing IDs and variants are retained. Individual lexical sources, not imported lists:

- [Cambridge gobshite](https://dictionary.cambridge.org/dictionary/english/gobshite): offensive UK usage, provisionally UK/Ireland moderate; distribution and severity need further evidence.
- [DCHP square head](https://dchp.arts.ubc.ca/entries/square%20head): derogatory Canadian sense; contextual because literal or other senses are possible. Distinctiveness and severity remain provisional.
- [DSAE moer](https://www.dsae.co.za/entry/moer/e04825) and [moer koffie](https://www.dsae.co.za/entry/moer-koffie/e04827): contextual South African usage, with a specific benign coffee exclusion.
- [Cambridge abo](https://dictionary.cambridge.org/dictionary/english/abo): existing Australian slur profile source supplemented, with specific benign blood-group contexts excluded.

These are development decisions, not independently reviewed labels. The Canada cell is still sparse; no distinctive regional adequacy or qualification claim. No thresholds changed.

## 0.4.0-draft development expansion

Continues the gap audit, ordinary-vocabulary and explicit inflection expansion, Hushpatch-derived idiom concepts, and contextual controls. Stable existing IDs are preserved; new IDs are appended. The project does not reuse predecessor unrestricted substring matching, ambiguous universal idiom rules, harmless minced oaths or full compiled arrangements. The original fixtures are unchanged. Additional clearly non-objectionable historical T4/T2 cases (ordinary anatomy, literal substances, names and tired/injured senses) are relabeled only in the development view; disputed lexical senses remain flagged. The audit is not complete.

Individual research references consulted on 2026-12-11 (not imported dictionary definitions or severity ratings):

- [Cambridge feck](https://dictionary.cambridge.org/dictionary/english/feck) and [fecking](https://dictionary.cambridge.org/dictionary/english/fecking): Irish coarse usage; distinguish literal/historical senses, and do not count as severe profanity or assert universal offensiveness.
- [Cambridge pillock](https://dictionary.cambridge.org/dictionary/english/pillock): UK insult, provisionally mild.
- [DCHP peasouper](https://dchp.arts.ubc.ca/entries/peasouper): Canadian historical ethnic abuse and separate Australian use; contextual, literal food sense is not a target. The source documents historical evidence, not present-day frequency.
- [DCHP chug](https://dchp.arts.ubc.ca/entries/chug): Canadian ethnic insult, but also ordinary movement/drinking verb; context and narrow exclusions. [DCHP usage guidance](https://dchp.arts.ubc.ca/how-to-use) distinguishes Canadianism types and copyright restrictions. No dictionary compilation, quotations or definitions imported.
- [DSAE befok](https://dsae.co.za/entry/befok/e00685), [bosbefok](https://www.dsae.co.za/entry/bosbefok/e01129), [poephol](https://dsae.co.za/entry/poephol/e05702), [gat](https://dsae.co.za/entry/gat/e02567), [poep](https://dsae.co.za/entry/poep/e05701): individually attested South African vernacular; severity and contemporary applicability remain provisional. Some sources describe older or military use. Keep regional and contextual distinctions; do not assume a literal Afrikaans translation is enough.
- [Te Ara, Bugger](https://teara.govt.nz/en/video/40317/bugger-offensive-no-more): evidence of semantic weakening in NZ; existing profile remains contextual and provisional rather than treating it as always objectionable.

Catalog version 0.4.0-draft: 240 entries, 834 forms. The broader expansion is self-authored and provisional; further label/provenance review is necessary. Prior 0.3.0 development measurements and CI remain historical. No new external compiled list or severity data was imported. No new independent qualification data was created. No admission, threshold change or production behavior change.

The 0.4.0 diagnostic [48929616626](https://github.com/heaje/muteinous/actions/runs/48929616626) at diagnostic revision `08c22e448a0317addbfe861da6d2afbd7be511e8` (only an added diagnostic workflow beyond `41c341eac81a62031bf5ff040d8034974349821a`) produced a development report with catalog SHA-256 `3bd9708adcddd85fb80ad37831efb2957c65b6a8196496273f19754ffbbb1d24`. Severe 35/46, strong 71/123, moderate 71/114, mild 29/93, slur 74/132, deity 15/37 insufficient; variants 165/331; contextual recall 32/47, precision 32/41. Exact targets 51/69; full evidence 18/69. Synthetic/public-domain negatives unchanged (zero lexical hits); public-domain sample size insufficient. 76 benign corrections (zero hits), 30 unresolved historical labels. Severity exact 145/206, within one 204/206. All recall gates remain below requirements; no fresh regional evidence. The diagnostic's focused tests failed because a prior T5 test used an expression now explicitly declared as an evidence phrase. Change the fixture to a still-undeclared phrase and preserve both assertions. The following checkpoint also strengthens TEST misuse protection, evaluator role declarations and pass-capable preflight minima. No formal run.

### Diversified development controls

Added individually inspected running-text paragraphs from L. Frank Baum's *The Wonderful Wizard of Oz* (1900) and L. M. Montgomery's *Anne of Green Gables* (1908), using pinned Standard Ebooks editions. Source text was published long before the current US public-domain cutoff; each edition's LICENSE.md identifies US public-domain text and CC0 editorial contributions. Record source-specific exact chapter and license blobs, selected paragraph indices and links in `project_data/public_domain_dev.json`. No source is an independent holdout. The expanded development set has 117 running-text paragraph units, 44 word/name/trap cases, and 5846 whitespace tokens. Paragraph units are not interchangeable with the formal 100-sentence requirement. US/Canadian/UK older fiction still does not represent contemporary speech or all five regions.

Thirty author-written ambiguity/benign controls explicitly test innocent religious, medical, animal, name, food, identity, botanical and regional senses. These are deliberately difficult development controls, not an independent corpus. The G3 lexical-candidate counting rule is unchanged; separately report contextual and unconditional candidate hits for diagnosis. A contextual candidate is not by itself a final censorship decision, so these diagnostics must not be presented as production false-positive measurements. The formal holdout refuses normalized exact-content copies from both public-domain and synthetic development controls and binds both source files.

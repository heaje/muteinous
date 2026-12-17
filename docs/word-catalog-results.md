# Issue #92 word-catalog research results

> **Historical status (as of PR #149):** The maintainer-approved [regional catalog and qualification amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) superseded earlier research-only decisions in its stated scope. The original research, exposure history and old measurements remain historical; at that time, no formal qualification or catalog admission had occurred.
>
> **Current status:** [WC-D19/WC-D20](architecture/decisions-amendments-december.md) governs current catalog status and v1 scope.

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

## Status and evidence limits

> Historical research record only. WC-D20 supersedes the former qualification process. Evaluation fixtures and harness have been removed; measurements below are not current v1 quality evidence.

As of PR #149, status was research only; nothing was adopted and the formal TEST had not been run. T1 TEST rows from corpus v1 were exposed in an unfrozen coordinator aggregate scan; see the [correction history](word-catalog-evaluation-protocol-detail.md#amendment-record). The later exploratory run scored 53 T1 look-alike decoys in both splits (15 DEV and 38 TEST), with no other families' TEST rows scored; the 38 TEST decoy rows were newly scored in this run (T1 only; previously only T1 positives had been exposed). This pooled result is exploratory, not independent evidence. The coordinator set planning targets of at least 360 T1 positives, including at least 75 severe, for the author; these are not protocol gates. The protocol's severe tier needs at least 73 for a 95% lower bound. The independent author produced 142 positives, 19 severe, with 73 of the 142 marked underdetermined. The replacement holdout could not be authored defensibly by agents. The protocol's G2–G6 were therefore **not formally judged**. T1 tier and category DEV cells are below n=40 and counts only. DEV rates with n≥40 include Wilson 95% intervals below; these descriptive intervals are not formal gate decisions because DEV is not the gated split. Other small DEV cells are counts only.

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

The corpus is synthetic and agent-authored, with human review limited to two sample rounds. First-draft agreement was 53.3% in round one and 85.0% in round two; neither measures final accuracy. UK/Commonwealth tier and region labels have not been human-validated. Low measured recall partly reflects disagreement between corpus labels and catalog contents, not necessarily catalog inaccuracy. No real-dialogue evaluation was performed. The coordinator's exposure of T1 aggregates makes the old TEST rows unsuitable as a clean holdout; the restriction and history are detailed in the [protocol correction](word-catalog-evaluation-protocol-detail.md#amendment-record).

## Measurement and interpretation

[Read the full retained section](word-catalog-results-measurements.md#measurement-and-interpretation).

## Catalog structure

[Read the full retained section](word-catalog-results-measurements.md#catalog-structure).

## Exploratory T1 results

[Read the full retained section](word-catalog-results-measurements.md#exploratory-t1-results).

## DEV results

[Read the full retained section](word-catalog-results-measurements.md#dev-results).

## Region observations

[Read the full retained section](word-catalog-results-measurements.md#region-observations).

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

[Read the full retained section](word-catalog-results-rights-structure.md#g1-rights-inventory).

## G7 structure and identity fit

[Read the full retained section](word-catalog-results-rights-structure.md#g7-structure-and-identity-fit).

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
5. Resolve Ofcom material reuse terms before any ratings are derived from it (agent-reviewed 2026-12-12 for individual rating facts; maintainer confirmation outstanding: Ofcom's copyright and information re-use page permits reproduction when accurate, not used in a misleading context and acknowledged, and no rating table is reproduced; the 2016 ratings cited in review C remain unverified and flagged in the development guide).
6. Decide whether any G1 exceptions are appropriate after evidence review; top-level license declarations alone do not settle upstream rights.
7. Decide whether to authorize a later human-reviewed clean holdout. It would require an independently authored, human-reviewed T1 TEST with at least 73 severe positives (and enough slur examples to support its threshold), plus the dependent T2/T4/T5 families. The current guard against the exposed `t1-test-` rows must be lifted deliberately only after the old rows are excluded and fresh rows independently authored/reviewed. The current authoring attempt did not reach its planned minimum; no permission to invent examples is implied.
8. Rule on the separate unresolved T1 label identified as an open item in the [review record](word-catalog-evaluation-protocol-detail.md#amendment-record).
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
- These are historical harness commands and are no longer executable after the qualification harness trim. The current focused test command is in the [retained harness README](../benchmarks/word_catalog/README.md); this historical report does not assert that current tests reproduce an old external run.
- Project environment is Python 3.14.10. The records identify the current draft and outputs, but the matcher, adapters, runner, scorer, validation and safeguards were not frozen for a valid final evaluation.
- Limitations: T1 TEST aggregate exposure; no formal TEST; blocked replacement holdout; small DEV cells; exploratory T1 uses exposed data; synthetic agent-authored corpus; first-draft review agreement is not accuracy; regional labels are unvalidated; no real-dialogue evaluation; no legal clearance; no candidate entries are included here.

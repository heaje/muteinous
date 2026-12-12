# Project-owned word catalog qualification — Issue #92

[Canonical amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [Historical research](word-catalog-results.md) · [Historical protocol](word-catalog-evaluation-protocol-detail.md)

Status: approved maintainer direction ([WC-D01–WC-D18](https://github.com/heaje/muteinous/issues/92#issuecomment-7643096459)), documented as a draft pending independent review. A preliminary research catalog exists; no new independent dataset, freeze or formal qualification exists. The old comparative protocol remains evidence of the exploratory research, not a qualification result.

## Gates for the new catalog

| Gate | Requirement |
| --- | --- |
| G1 rights | Verify permissive or maintainer-owned material, upstream rights and notices under the retained G1 criteria and licensing policy. No additional compiled-list or severity-dataset imports; unresolved provenance blocks admission, no blanket exception. |
| G2 overall recall | Severe, slur, strong, moderate and objectionable deity/religious usage: each ≥95%; mild ≥90%. Retain Wilson 95% lower-bound decision for cells with n ≥40; smaller cells are counts only and insufficient evidence, not a pass. |
| G2 regional recall | Each of US, Canada, UK/Ireland, Australia/New Zealand and South Africa independently ≥90% on distinctive regional positive vocabulary, using the same Wilson lower-bound and small-cell reporting rules. Report actual region/category/severity cells and gaps. Retain benign cross-region negatives in activation reporting; label positive distinctive cases with category and tier. |
| G3 false positives | ≤1% innocent-word false positives; ≤1 false-positive sentence hit per 1,000 tokens; zero accidental Scunthorpe-type matches except under the retained declared-exclusion contract. Evaluate synthetic and rights-verified public-domain benign evidence separately; both meet applicable limits. Retain the historical 100 TEST benign-sentence and 2,000 TEST benign-token minima for each source (conservative application of the original minima). |
| G4 severity | ≥70% exact and ≥95% within one tier on overlapping terms; preserve retained denominator and label guide. |
| G5 variants | ≥95% of required positive variants matched through declared variants/strategy; retain the historical required-positive denominator, n ≥40 reporting minimum and Wilson 95% lower-bound gate used by the historical runner. |
| G6 context | ≥90% contextual classification recall using the Wilson 95% lower bound and ≥70% precision using the point estimate; both denominators must be ≥40, as in the retained runner. Report both intervals. |
| G7 structure/identity | Stable entry/variant/preset identities, content and catalog version identity, migration, explicit membership, applicability, deterministic mapping, evidence/target distinctions and rights/provenance traceability. |

All applicable gates must pass for recommendation. Existing G2 Wilson methodology uses z=1.96; 73/73 is the smallest all-success cell capable of a 95% lower bound, and 40/40 clears 90%. These are arithmetic implications, not permission to pad data. Do not change confidence methods or other gate denominators without explicit maintainer amendment. If legacy label taxonomy differs from newly approved categories, settle and document its mapping before measurement, never post hoc. Retain existing T-family requirements and statistical/reporting distinctions where applicable; replace only superseded regional rules and thresholds. Retain historical point-rate gates only where the historical executable protocol used them (G3, G4, and G6 precision). The historical runner applies Wilson lower bounds to G2, G5 and G6 recall; the earlier draft incorrectly described G5 as a point-rate gate. No formal TEST was performed under that draft.

## Data and roles

Catalog authors may consult the prior corpus for development/regression after review/relabel, including the approved heavenly correction; all old cases are disallowed as fresh independent evidence, including previously unscored rows. Preserve original breach history and original corpus identity. Review synthetic cases and verify public-domain status for text source/edition; screen objectionable passages before using benign denominators. Report source-specific results, not pooled passes.

Separate independent holdout authors from catalog authors and evaluators; do not supply catalog, exposed rows or development artifacts to holdout authors. Independent reviewers validate label quality, regional meaning, severity, ambiguity and variants against authoritative research; targeted maintainer review covers representative and disputed classifications. No requirement to recruit unavailable native regional reviewers. Record uncertainty and unresolved disagreements; insufficient diversity is not a pass. Include all categories, regions, variants, phrases, exclusions, context, substring traps and effective preset/activation behavior. No duplicated examples or common-English padding to manufacture regional counts.

## Formal execution

Before scoring freeze exact catalog version and content digest, independent corpus digest, matcher, adapters, harness, validators, scorer, criteria, environment and dependency revisions. Verify TEST isolation, refuse all historical corpus rows, prevent premature results and record one-time exposure. Evaluate reference matcher/catalog data only, not end-to-end production matcher qualification (#95). The project evaluator implements a separate external freeze and one-use claim flow, with source-specific metrics. It must be reviewed and validated before formal use; see [development guide](word-catalog-development.md). The old comparative runner is not a substitute.

On failure identify cause, fix and independently re-review; exposed cases become development/regression evidence. Independently author fresh evidence for affected requirements, assess invalidation of previous passes, refreeze and repeat. Never tune on an exposed holdout and call the rescore independent. Keep exact revisions, commands, test results, confidence intervals, counts, insufficient cells, rights inventory, review evidence, failures and adoption recommendation in the final evidence package. Final production adoption, acceptance, merge and issue closure remain separate explicit gates.

## Outstanding implementation and verification

See [development evidence](word-catalog-development.md) for the draft schema/catalog. No independent holdout, formal freeze or qualification result exists. The external runner and schema are development implementations, not validated evidence of qualification. Independent review and full repository validation are required before relying on these amendments. #167 production regional configuration and #95 matcher are separately authorized work. Existing PR #149 research evidence is unchanged.

# Word catalog v1 development

[Quality status](word-catalog-qualification.md) · [Requirements](word-catalog-requirements.md) · [Reference harness](../benchmarks/word_catalog/README.md) · [Historical results](word-catalog-results.md)

The project-owned catalog is `benchmarks/word_catalog/project_data/catalog.json`, currently `0.8.0-draft`. Its data and semantics are unchanged by harness maintenance. It retains the US, Canada, UK/Ireland, Australia/New Zealand and South Africa regions and all Hushpatch-derived entries.

## Current v1 bar

WC-D20 governs: maintainer spot-check of representative preset assignments and regional terms; separate-agent review first; passing catalog validity/regression tests; and no false positives in the retained synthetic and public-domain benign sets. Report and track recall without a minimum. The old formal-run, holdout, freeze/replay, candidate-comparison and reviewer-sample machinery is retired. Historical measurements and decisions are retained in [the results report](word-catalog-results.md) and Git history.

## Kept data and code

- `project_catalog.py` loads and validates catalog data and resolves explicit region/preset applicability.
- `matcher.py` and `model.py` provide the research reference matcher; no code under `src/` imports it.
- `project_provenance.py`, `project_data/provenance.json`, `NOTICES.md` and the license copies support source references and attribution.
- `project_data/synthetic_dev.json` and `project_data/public_domain_dev.json` are the benign regression sets; they are exposed development controls, not independent evidence.
- The focused regression suite checks stable identities, explicit membership, variants, exclusions, F-ruling behavior and benign matching.

No candidate catalog adapter or formal evaluation workflow is retained. Production matcher behavior belongs to #95; production region selection/configuration belongs to #167. This harness does not claim production integration or catalog adoption.

## Historical references

Prior qualification protocols, author/reviewer runbooks, holdout attempts, exposure controls and comparative measurements are historical only. Short retired-document pointers remain at the former protocol paths where needed by older records. The catalog's content has not been modified in this harness trim.

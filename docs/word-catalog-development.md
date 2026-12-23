# Word catalog v1 development

[Quality status](word-catalog-qualification.md) · [Requirements](word-catalog-requirements.md) · [Retained catalog data](../benchmarks/word_catalog/README.md) · [Historical results](word-catalog-results.md)

The project-owned catalog is `src/muteinous/core/filtering/data/word_catalog/catalog.json`, version `1.1.0`. It is v1, expected to improve, not qualified. It retains the US, Canada, UK/Ireland, Australia/New Zealand and South Africa regions and all Hushpatch-derived entries. Production loads this shipped catalog under the [2026-12-23 #95 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95); this changes no qualification requirement. The catalog tracking work in #92 is complete under the [2026-12-17 clarification](architecture/decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92).

Current identity: SHA-256 `aa9e713794b6ae02ccb37a9a0e60603d7e21d7ee979652ce29e83c115b25757a`; Git blob `33870d015ab7f39fae34c129f89e10788ec45222`. The catalog has 307 entries, 1,170 forms and 1,227 profiles; preset entry counts are Light 183, Moderate 273 and Strict 307. Regional entry counts are US 7, Canada 8, UK/Ireland 49, AU/NZ 18 and South Africa 20. This identity is included in the effective policy fingerprint.

## V1 changelog

- Bumped the version to `1.0.0`; retired `e0018` (`scumbag`), `e0199` (`screw you` / `screw-you`), `e0280` (`nork`) and `e0282` (`quim`).
- Made `e0011/v025–v026` (`piss-poor` / `piss poor`) contextual and removed only the AU/NZ profile from `e0235` (`peasouper`).
- Left `e0016`, `e0195`, `e0196` and `e0277` unchanged. The provenance scan identified more than ten additional entries with explicit regional-applicability caveats, so no other entries were removed: `e0053` (`jack off`), `e0054` (`arsehole`, `arse`), `e0055` (`bollock`), `e0056` (`bloody`), `e0153` (`arse`), `e0156` (`sod`), `e0157` (`bell-end`), `e0165` (`wog`), `e0167` (`abo`), `e0175` (`gobshite`), `e0233` (`feck`), `e0234` (`pillock`), `e0274` (`slag`), `e0275` (`piss take`), `e0278` (`trailer trash`) and `e0281` (`schlong`).

## Current v1 bar

WC-D20 governs: maintainer spot-check of representative preset assignments and regional terms; separate-agent review first; passing catalog validity/regression tests; and zero unconditional benign hits in each retained synthetic and public-domain benign set. Contextual referrals may occur and are reported separately; the current counts are 13 synthetic and 2 public-domain. Judge outcomes are not established. Report and track recall without a minimum. The old formal-run, holdout, freeze/replay, candidate-comparison and reviewer-sample machinery is retired. Historical measurements and decisions are retained in [the results report](word-catalog-results.md) and Git history. PR #177 succeeded after a timing failure; the timing failure is retained as execution history, not treated as a v1 gate failure.

## Kept data and code

- Production [`word_catalog.py`](../src/muteinous/core/filtering/word_catalog.py) loads and validates the shipped catalog; [`matching.py`](../src/muteinous/core/filtering/matching.py) implements production matching and profile applicability.
- The former reference matcher modules (`project_catalog.py`, `matcher.py` and `model.py`) have been removed; production behavior is covered by unit tests under `tests/unit/core/filtering/`.
- Provenance data and package `data/word_catalog/NOTICES.md`/license copies support source references and attribution.
- `project_data/synthetic_dev.json` and `project_data/public_domain_dev.json` are the benign regression sets; they are exposed development controls, not independent evidence.
- The focused regression suite checks stable identities, explicit membership, variants, exclusions, F-ruling behavior and benign matching.

No candidate catalog adapter or formal evaluation workflow is retained. Production matcher behavior belongs to #95; production region selection/configuration belongs to #167.

## Historical references

Prior qualification protocols, author/reviewer runbooks, holdout attempts, exposure controls and comparative measurements are historical only. Short retired-document pointers remain at the former protocol paths where needed by older records.

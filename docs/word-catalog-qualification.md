# Word catalog v1 quality status

[Current clarification](architecture/decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92) · [Current scope (WC-D20)](architecture/decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20) · [Historical results](word-catalog-results.md) · [Catalog requirements](word-catalog-requirements.md)

The project catalog is v1, expected to improve, version `1.1.0`. It is included in the wheel and sdist and loaded by production matching under the [2026-12-23 #95 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95). It remains unqualified; loading it changes no qualification requirement. This is not a legal-clearance or downstream judge-outcome claim.

Before shipping v1:

1. The maintainer personally spot-checks representative Light, Moderate and Strict assignments and regional terms.
2. A separate agent reviews the catalog first.
3. The retained catalog validity/regression tests pass.
4. Each retained synthetic and public-domain benign set has zero unconditional benign hits. Contextual referrals are allowed but reported separately; they are not final censor decisions.

On the current `1.1.0` revision, retained validity/regression and benign-set checks pass: remeasured results are zero unconditional benign hits, with 13 contextual referrals in the 30-row synthetic set and 2 in the 401-row public-domain set. The catalog has 307 entries, 1,170 forms and 1,227 profiles. These bounded results do not establish judge outcomes or qualify the catalog. The #95 catalog update changes no qualification requirement.

Recall is reported and tracked without a minimum. Formal TEST, holdout, freeze/replay, independence and numerical gates are superseded by WC-D20. Historical measurements remain in the results report and are not evidence that the current v1 checks pass. #92 catalog tracking is complete; it is not an open qualification or production-adoption gate.

Catalog text is shipped with the WC-D20 credit line in `NOTICES.md` and copies of upstream licenses. Production matcher coverage is in `tests/unit/core/filtering/`. No judge outcomes or production qualification are claimed.

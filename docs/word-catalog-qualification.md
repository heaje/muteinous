# Word catalog v1 quality status

[Current clarification](architecture/decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92) · [Current scope (WC-D20)](architecture/decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20) · [Historical results](word-catalog-results.md) · [Catalog requirements](word-catalog-requirements.md)

The project catalog is v1, expected to improve, version `1.0.0`, with 307 entries. It is not qualified and is not wired into production. Its text is not included in the wheel or sdist. This is not a legal-clearance or downstream judge-outcome claim.

Before shipping v1:

1. The maintainer personally spot-checks representative Light, Moderate and Strict assignments and regional terms.
2. A separate agent reviews the catalog first.
3. The retained catalog validity/regression tests pass.
4. Each retained synthetic and public-domain benign set has zero unconditional benign hits. Contextual referrals are allowed but reported separately; they are not final censor decisions.

On the current `1.0.0` revision, the retained validity/regression and benign-set checks pass: there are zero unconditional benign hits, with 13 contextual referrals in the synthetic set and 2 in the public-domain set. These bounded test results do not establish what a context judge would decide and do not qualify the catalog. PR #177 succeeded after a timing failure; see the current [amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92) for how that execution history is treated.

Recall is reported and tracked without a minimum. Formal TEST, holdout, freeze/replay, independence and numerical gates are superseded by WC-D20. Historical measurements remain in the results report and are not evidence that the current v1 checks pass. #92 catalog tracking is complete; it is not an open qualification or production-adoption gate.

If catalog text is shipped, include the WC-D20 credit line in `NOTICES.md` and copies of upstream licenses. The focused tests validate catalog data, identities, explicit preset/region membership, variants, exclusions, F-ruling behavior and benign sets. They exercise the reference matcher only; production matching and regional settings remain separate downstream work. No judge outcomes or production qualification are claimed.

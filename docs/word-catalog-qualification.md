# Word catalog v1 quality status

[Current scope (WC-D20)](architecture/decisions-amendments-december.md#amendment-2026-12-16-ship-catalog-v1-scope-wc-d20) · [Historical results](word-catalog-results.md) · [Catalog requirements](word-catalog-requirements.md)

The catalog is v1, expected to improve, version `1.0.0`; this is not a qualification claim. All five regions and all Hushpatch-derived entries remain.

Before shipping v1:

1. The maintainer personally spot-checks representative Light, Moderate and Strict assignments and regional terms.
2. A separate agent reviews the catalog first.
3. The retained catalog validity/regression tests pass.
4. Under D173, the existing synthetic and public-domain benign sets have no unconditional hits; contextual hits are referrals to the context judge, not false positives or automatic censor decisions.

On the current `1.0.0` revision, the validity/regression and benign-set checks pass: there are no unconditional benign hits, with 13 contextual referral matches in the synthetic set and 2 in the public-domain set. These bounded test results do not qualify the catalog.

Recall is reported and tracked without a minimum. Formal TEST, holdout, freeze/replay, independence and numerical gates are superseded by WC-D20. Their detailed historical harness and process documents were removed; Git history retains them. Historical measurements remain in the results report and are not evidence that the current v1 checks pass.

The focused tests validate catalog data, identities, explicit preset/region membership, variants, exclusions, F-ruling behavior and benign sets. They exercise the reference matcher only; production matching and regional settings remain owned by downstream work.

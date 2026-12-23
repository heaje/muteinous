# Word-catalog production handoff

> **Non-normative handoff.** Under WC-D20, the project-owned catalog is
> version `1.1.0` (SHA-256
> `c1bffda699153a590394c28474959ebfc2147608ec17fd8de61c80ba156d267a`;
> Git blob `0b1906c506252a1b716bdcab6c2245f3b1816700`): v1, expected to
> improve, not qualified. V1 includes all five regions and every
> Hushpatch-derived entry.
> Catalog text may ship with the required credit line and upstream license
> copies. The v1 quality bar and attribution requirements are in WC-D20;
> the 2026-12-17 clarification specifies that the benign gate is zero
> unconditional hits in each retained set, with contextual referrals reported
> separately. Earlier qualification and release gates are historical where
> superseded. #92 catalog tracking is complete; v1 remains unqualified.
> Before shipping, the maintainer spot-checks representative preset assignments
> and regional terms, a separate agent reviews first, existing catalog
> regression and validity tests pass, and each retained benign set has zero
> unconditional hits, with contextual referrals reported separately; no recall
> minimum applies. Wheel and sdist inclusion is done (#178, closed
> 2026-12-22); the frozen-bundle check is open with #140.
> Production loads the shipped catalog under the 2026-12-23 #95 amendment;
> this changes no qualification requirement. This document records handoff
> context; amendments and downstream decisions control.

## Semantics inventory

Production matching is implemented in `src/muteinous/core/filtering/matching.py`
and `word_catalog.py`; the former reference matcher has been removed.

| Rule family | Controlling amendment | Production code and test evidence | Consumer | Status |
| --- | --- | --- | --- | --- |
| Target sets and spans | [#108](architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108); [#95](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95) | Production [`matching.py`](../src/muteinous/core/filtering/matching.py); [tests](../tests/unit/core/filtering/test_matching.py). | #95 matcher; #97 judge | Production constructs separate evidence and target spans, coalesces same-target matches and preserves distinct overlapping targets. #108 selects phrase/word targets, absorbs nested targets and equates spellings; #95 implements this. No new evaluation; phrase marking remains untested and unqualified. |
| Contextual routing | [#95](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95) | Production [`matching.py`](../src/muteinous/core/filtering/matching.py); [tests](../tests/unit/core/filtering/test_matching.py). | #95 matcher; #97 judge | Profile classification routes contextual versus unconditional candidates; unresolved contextual conflicts go to judgment. No judge inference or outcome is established. |
| Presets and scope | [#95](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95) | Production [`matching.py`](../src/muteinous/core/filtering/matching.py) and [`effective.py`](../src/muteinous/core/filtering/effective.py); [tests](../tests/unit/core/filtering/test_matching.py). | #167 regional config; #95 matcher | Explicit enable activates all forms regardless of preset. Each form uses applicable regional profiles or all declared profiles when none apply. Explicit disable suppresses all forms; contextual rules and exclusions remain in force. |
| Identity | [#95](architecture/decisions-amendments-december.md#amendment-2026-12-23-production-word-matcher-choices-95) | Production [`word_catalog.py`](../src/muteinous/core/filtering/word_catalog.py) and [`effective.py`](../src/muteinous/core/filtering/effective.py); [tests](../tests/unit/core/filtering/test_matching.py). | #100 catalog identity; #167 regional config; #95 matcher | Stable opaque IDs; retired IDs are not reused. Shipped catalog SHA-256 is part of the effective policy fingerprint. |

### Evidence notes

- Production matching groups by entry/form and evidence span, derives targets
  from each form's target-token declaration, and retains distinct target spans.
- For each declared multi-part form, spaced, hyphenated and joined spellings
  are equivalent; joined-only forms cannot be split.
- Contextual candidates remain referrals; this matcher does not run a judge or
  make a final keep decision.

## Remaining open questions

1. Should #167/#95 adopt the exact reference mechanics—preset filtering is
   bypassed for every profile of an explicitly enabled variant, while region
   filtering is bypassed only when no profile applies—or use a different rule
   for fallback profiles? F1b already leaves contextual judging and exclusions
   unchanged for explicitly enabled forms.
2. How should catalog categories map to judge categories, including crude,
   sexual/anatomical and regional categories, and absent or mixed category
   information?
3. Decided 2026-12-23 ([#108 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108)): a longer phrase target absorbs a target nested inside it, and spaced, hyphenated and joined spellings are treated the same. Six compounds classified differently by spelling in v1 go to the judge in every spelling. The amendment also sets when the whole phrase or only the word is targeted. Catalog data and matcher changes belong to #95; implemented by #95 without new evaluation or qualification. Marking remains untested and unqualified; judge input is #97's concern, and interaction with the #99 tail rule and margins remains open.
4. How should per-variant profile, region and contextual data fit the accepted
   #94 `Catalog` interface in `src/muteinous/core/filtering/catalog.py`?
5. What are the production content-hash and canonicalization rules, variant-ID
   format and storage format?
6. How should tombstone/alias mapping fit #94 retired-ID behavior and the #100
   signature?

## Discrepancies found

No contradiction between the inspected reference behavior and the cited
amendment clauses was found. The nested-target probe below demonstrates the
decided coexistence case: the full phrase and its constituent target both
survive; the unconditional phrase is not marked contextual or conflicting,
while the contextual constituent remains contextual.
The 2026-12-23 #108 decision superseded this observed coexistence behavior; #95 implements nested-target absorption.

### Target-selection variation (observed, not a contradiction)

An all-entry comparison of variants equal after hyphen-to-space normalization
found no differing `target_token` values. Other observed reference choices
vary: `jack off`, `jerk off` and `toss off` target the whole phrase
(`target_token=None`), while `piss off`, `fuck off` and `bugger off` target the
first token (`target_token=0`). The phrase probes target `hell` in `what the
hell` and `holy hell`, `god` in `oh my god`, and `shit` in `holy shit`.
`son of a bitch` returns both the whole-phrase target and `bitch`; neither has
a conflict flag. This variation does not establish an amendment violation.
Production #95 implements the choices decided by #108; phrase marking remains untested and unqualified.

## Packaging and downstream adoption

### Current state

The current catalog is version `1.1.0`, with 307 entries, 1,169 forms and
1,226 profiles.

- The five release files live at
  `src/muteinous/core/filtering/data/word_catalog/` and are package data in
  both wheel and sdist. Development-only provenance and benign sets remain
  under `benchmarks/word_catalog/project_data/`.
- Root `.gitattributes` excludes only that development directory from Git
  archives; package data is not excluded.
- `scripts/check_package.py:validate_catalog` checks all five files in both
  artifacts byte-for-byte against repository source, verifies the v1 digest
  and checks upstream credit names in `NOTICES.md`.
- `scripts/check_package.py:main` builds exactly one wheel and one sdist,
  verifies their version metadata and Apache-2.0 license metadata/files,
  invokes the catalog-inclusion check, then installs the wheel in an isolated
  environment and smoke-tests its import and installed version. It copies the
  artifacts to `dist/`.
- `tests/unit/test_check_package.py` covers complete artifact contents and
  rejects missing or altered data in wheel and sdist archives. Neither the
  checker nor its tests inspect a frozen bundle or installer. The root `NOTICE`
  and `LICENSE` are checked; retained
  catalog notices are not wired into `NOTICE` or a licensing inventory by this
  checker.

### V1 publication and downstream work

WC-D20 permits catalog text in a release with one short credit line in
`NOTICES.md` naming the upstream projects Hushpatch borrowed from and copies
of the upstream licenses. G1 is not a publication blocker for this v1 scope.
The current catalog is version `1.1.0`, is included in the wheel and sdist, and
is loaded by production matching. It remains unqualified. The retained benign
checks found zero
unconditional hits, with 13 contextual referrals in the synthetic set and 2 in
the public-domain set. These are catalog regression results, not judge outcomes
or downstream qualification. #92 catalog tracking is complete.
[#178](https://github.com/heaje/muteinous/issues/178) closed on 2026-12-22 with
wheel/sdist inclusion, notices and artifact-level tests
([PR #182](https://github.com/heaje/muteinous/pull/182)). Verification of the
same files in the exact frozen release bundle is open and unverified under
[#140](https://github.com/heaje/muteinous/issues/140).

#167 added region selection and per-region entry membership to the
[configuration interface](censorship-configuration.md); #95 loads this shipped
catalog for production matching.

The #95 matcher does not integrate a filtering pipeline or UI, and contextual
judge inference remains separate. The 2026-12-23 amendment resolves the listed
production matcher choices without changing qualification requirements.

## Differential-oracle proposal

As optional development evidence, a CI-only test could compare the production matcher with
the reference matcher over the exposed development corpus, loading the pinned
  v1 catalog only from `src/muteinous/core/filtering/data/word_catalog/`. Bind the oracle to the
catalog with one digest constant updated by the existing re-pin procedure. Compare
target sets, or require divergences to be recorded and reviewed. This is
development evidence only; it is not a v1 release gate. Any production or
release inclusion follows the applicable approvals and WC-D20 notices.


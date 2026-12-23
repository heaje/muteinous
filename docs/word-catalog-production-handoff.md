# Word-catalog production handoff

> **Non-normative handoff.** Under WC-D20, the project-owned catalog is
> version `1.1.0` (SHA-256
> `aa9e713794b6ae02ccb37a9a0e60603d7e21d7ee979652ce29e83c115b25757a`;
> Git blob `33870d015ab7f39fae34c129f89e10788ec45222`): v1, expected to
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

The [2026-12-23 #108 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-23-phrase-level-censoring-unit-108) decides that a longer phrase absorbs a target nested inside it, spaced, hyphenated and joined spellings are equivalent, six compounds go to the judge in every spelling, and each listed phrase targets either the whole phrase or only the swear word. Production #95 implements these rules without new evaluation or qualification. Marking remains untested and unqualified; judge input is #97's responsibility, and interaction with the #99 tail rule and margins remains open.

Phrase assignments decided by the maintainer on 2026-12-23: whole phrase—`i swear to god`, `swear to god`.

Phrase-assignment spot-check pending: whole phrase—`thank god`, `god help me`, `by god`, `fuck me`, `buggered off`, `root rat`; one word only—`piece of crap`, `pissed off`, `my/your ass`, `jou gat/se gat`.

## Packaging and downstream adoption

### Current state

The current catalog is version `1.1.0`, with 307 entries, 1,170 forms and
1,227 profiles.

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

The former reference matcher has been removed. An independent oracle could be
proposed as optional development evidence, but would require its own design and
approval; it is not a v1 release gate. Any production or release inclusion
follows the applicable approvals and WC-D20 notices.


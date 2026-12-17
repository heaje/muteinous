# Word-catalog production handoff

> **Non-normative handoff.** Under WC-D20, the project-owned catalog is
> version `1.0.0` (SHA-256
> `ab77bf5b9d68ff4b025371a153b2f4dd74d2261b486f951429106d0cd93af25c`;
> Git blob `277ed5c33f1008c06aa7361347f2379093b9eb6f`): v1, expected to
> improve, not qualified. V1 includes all five regions and every
> Hushpatch-derived entry.
> Catalog text may ship with the required credit line and upstream license
> copies. The v1 quality bar and attribution requirements are in WC-D20;
> earlier qualification and release gates are historical where superseded.
> Before shipping, the maintainer spot-checks representative preset assignments
> and regional terms, a separate agent reviews first, existing catalog
> regression and validity tests pass, and the existing benign sets have no
> false positives; no recall minimum applies.
> Production adoption into configuration and matching proceeds through #94,
> #95 and #167 under their own approvals. This document records reference
> behavior and questions; amendments and downstream decisions control.

## Semantics inventory

The reference matcher is evaluation tooling, not a production specification.
Statuses below distinguish amendment decisions from behavior visible only in
the research implementation.

| Rule family | Controlling amendment | Reference code and test evidence | Consumer | Status |
| --- | --- | --- | --- | --- |
| Target sets and spans | [2026-12-12, F2a](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92); [2026-12-11, D177](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) | `benchmarks/word_catalog/project_catalog.py`: `ResearchMatcher.find` computes evidence and target spans, coalesces identical target spans, prefers more specific same-entry/same-target evidence, and marks incompatible same-target classifications; `test_project_catalog.py`: `test_target_span_and_context`, `test_overlap_conflicts_and_equivalent_targets`, `test_unconditional_target_not_demoted_by_nested_contextual_target`, `test_overlapping_contextual_targets_conflict_and_both_survive`, `test_specific_unconditional_phrase_resolves_contextual_short_form`. `project_score.py:evaluate` keeps evidence coverage separate from target-set metrics; `project_holdout.py:_validate_phrase_targets` requires distinct target spans within the evidence span. | #95 matcher; #97 judge | Decided: keep evidence distinct from target; distinct valid targets coexist even with overlapping evidence; collapse duplicate same-target evidence; prefer more specific same-entry evidence; route incompatible target/classification conflicts for resolution. Reference behavior only: the concrete conflict/coalescing implementation and order of results. |
| Contextual routing | [2026-12-12, B1 and C1](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92); [2026-12-11, D173](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) | `project_catalog.py:ProjectMatch.contextual` and `ResearchMatcher.find`; `test_project_catalog.py:test_ambiguous_lexical_senses_are_contextual`, `test_overlapping_contextual_targets_conflict_and_both_survive`, `test_unconditional_target_not_demoted_by_nested_contextual_target`; `project_score.py:evaluate` computes G3a from unconditional candidates while retaining `original_all_candidate_G3` separately. | #95 matcher; #97 judge | Decided: profile classification determines contextual versus unconditional routing; unresolved contextual conflicts go to judgment; a contextual candidate alone is not a final censor decision. The cited stage metrics remain historical evaluation details, not v1 release gates. Reference behavior only: the implementation's particular conflict flag and candidate representation. |
| Presets and scope | [2026-12-12, F1b and F3a](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92); [2026-12-11, WC-D06](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) | `project_catalog.py:effective_regions` and `ResearchMatcher.__init__`; `test_project_catalog.py:test_region_replacement_and_presets`, `test_explicit_preferences_override_and_unknown_ids_inert`, `test_individual_only_configuration_and_content_precedence`, `test_five_region_research_and_explicit_control`; `project_holdout.py:_validate_scope_presets`. | #167 regional config; #95 matcher | Decided: selected regions contribute the union of their explicit memberships and core; an empty selection is core only; Strict membership is explicitly listed on each qualifying built-in profile, not inferred from severity; baseline may be individual-only; explicit enable activates all declared variants, preferring applicable profiles and using declared fallback profiles for otherwise inactive forms; explicit disable suppresses all forms; F1b leaves contextual judging and exclusions unchanged for explicitly enabled forms. Reference behavior only: in `ResearchMatcher.__init__`, explicit enable bypasses preset-membership filtering for every selected profile, including profiles selected by fallback; region filtering is bypassed only on the fallback path when a variant has no applicable profile; a selected profile's contextual flag and exclusions still apply. `docs/word-catalog-development.md` line 9 describes the fallback as a draft choice to check against #167/#95. |
| Identity | [2026-12-12, D180/D181](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92); [2026-12-11, D180/D181](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) | `project_catalog.py:load_project_catalog` enforces active/retired ID separation and computes SHA-256 over raw bytes; `test_project_catalog.py:test_duplicate_and_retired_id_refused`, `test_retired_variants_are_tombstoned_and_inactive`, `test_explicit_preferences_override_and_unknown_ids_inert`; `src/muteinous/core/filtering/catalog.py:Catalog` accepts catalog ID/version and explicit preset memberships; `src/muteinous/core/filtering/effective.py:resolve` applies preferences and fingerprints catalog ID/version plus effective IDs. | #100 catalog identity; #167 regional config; #95 matcher | Decided: stable opaque entry/variant IDs; retired IDs are not reused; unknown preferences are inert; a material entry-set or membership change requires a new version. The current v1 catalog contains 9 retired entry IDs and 42 retired variant IDs. Reference behavior only: its precise JSON schema, IDs, aliases and raw-byte hashing. Its SHA-256 is over the pinned LF JSON bytes and is not a production identity. |

### Evidence notes

- `project_catalog.py:ResearchMatcher.find` calls the reference matcher separately
  for each active profile, groups candidates by entry/variant/evidence span, and
  calculates target spans from `target_token`. Separate targets survive even
  when evidence overlaps. Overlapping targets are marked conflicting only
  when both are contextual.
- `project_score.py:evaluate` reports contextual and unconditional candidate
  workload separately. The G3a count excludes contextual candidates except
  substring traps; the legacy all-candidate metric remains a distinct report.
  These candidate metrics do not turn contextual candidates into final
  censor/keep decisions.
- The accepted #94 `Catalog` currently models ID, version, preset IDs and
  entries with explicit membership. `EffectiveConfiguration.policy_fingerprint`
  includes catalog ID/version, preset and enabled IDs. It does not carry the
  research profile or regional/contextual fields. Their production interface
  belongs to #94/#95/#167 and their own approval processes.

## Open questions

1. Should #167/#95 adopt the exact reference mechanics—preset filtering is
   bypassed for every profile of an explicitly enabled variant, while region
   filtering is bypassed only when no profile applies—or use a different rule
   for fallback profiles? F1b already leaves contextual judging and exclusions
   unchanged for explicitly enabled forms.
2. How should catalog categories map to judge categories, including crude,
   sexual/anatomical and regional categories, and absent or mixed category
   information?
3. Should nested coexisting targets (for example, a phrase and its constituent
   word) coexist for stage-1 conformance, and what precedence should apply when
   hyphen and space forms of one lexeme target differently?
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

### Target-selection variation (observed, not a contradiction)

An all-entry comparison of variants equal after hyphen-to-space normalization
found no differing `target_token` values. Other observed reference choices
vary: `jack off`, `jerk off` and `toss off` target the whole phrase
(`target_token=None`), while `piss off`, `fuck off` and `bugger off` target the
first token (`target_token=0`). The phrase probes target `hell` in `what the
hell` and `holy hell`, `god` in `oh my god`, and `shit` in `holy shit`.
`son of a bitch` returns both the whole-phrase target and `bitch`; neither has
a conflict flag. This variation does not establish an amendment violation.
Whether these target choices are intended is a production-matcher owner's
question, alongside the target consistency question in Open question 3.

## Packaging and downstream adoption

### Current state

The v1 catalog has 307 entries, 1,169 forms and 1,226 profiles. Downstream
code must identify and select the catalog by ID and version, not by these
counts.

- `MANIFEST.in` prunes `benchmarks/word_catalog/project_data` from source
  distributions; the wheel excludes `benchmarks/`.
- Root `.gitattributes` marks `benchmarks/word_catalog/project_data`
  `export-ignore`, excluding it from Git archives.
- `scripts/check_package.py:validate_catalog_excluded` reads wheel and sdist
  member names and rejects a name containing the path fragment
  `/benchmarks/word_catalog/project_data/`. This check is path-based: it does
  not inspect file contents or other locations.
- `scripts/check_package.py:main` builds exactly one wheel and one sdist,
  verifies their version metadata and Apache-2.0 license metadata/files,
  invokes the catalog-exclusion check, then installs the wheel in an isolated
  environment and smoke-tests its import and installed version. It copies the
  artifacts to `dist/`.
- `tests/unit/test_check_package.py` covers excluded project-data paths in
  wheel and sdist archives. Neither the checker nor that test inspects a frozen
  bundle or installer. The root `NOTICE` and `LICENSE` are checked; retained
  catalog notices are not wired into `NOTICE` or a licensing inventory by this
  checker.

### V1 publication and downstream work

WC-D20 permits catalog text in a release with one short credit line in
`NOTICES.md` naming the upstream projects Hushpatch borrowed from and copies
of the upstream licenses. G1 is not a publication blocker for this v1 scope.
The catalog is version `1.0.0`. The package-checker facts above describe
current implementation only, not a new release gate.

Production configuration and matching are not authorized by this handoff.
Proceed with catalog representation and configuration in #94/#167, matcher
behavior in #95, and contextual judgment in #97 under their respective
approvals. Resolve the interface questions above in those work units; they do
not block shipping catalog v1 as scoped by WC-D20.

## Differential-oracle proposal

As optional development evidence, a CI-only test could compare the production matcher with
the reference matcher over the exposed development corpus, loading the pinned
v1 catalog only from `benchmarks/word_catalog/project_data/`. Bind the oracle to the
catalog with one digest constant updated by the existing re-pin procedure. Compare
target sets, or require divergences to be recorded and reviewed. This is
development evidence only; it is not a v1 release gate. Any production or
release inclusion follows the applicable approvals and WC-D20 notices.

## Probes executed

1. `python -I -B -c "import sys; sys.path.insert(0, 'benchmarks/word_catalog'); from pathlib import Path; from project_catalog import load_project_catalog, ResearchMatcher, REGIONS; c=load_project_catalog(Path('benchmarks/word_catalog/project_data/catalog.json')); pairs=[(e.id,a.id,a.text,a.target_token,b.id,b.text,b.target_token) for e in c.entries for a in e.variants if '-' in a.text for b in e.variants if '-' not in b.text and ' '.join(a.text.replace('-', ' ').casefold().split()) == ' '.join(b.text.casefold().split()) and a.target_token != b.target_token]; print('mismatched_hyphen_space_pairs=', pairs); m=ResearchMatcher(c, REGIONS, 'strict'); text='son of a bitch'; print('nested_targets=', [(x.entry_id, x.variant_id, text[x.start:x.end], text[x.target_start:x.target_end], x.contextual, x.conflict) for x in m.find(text)])"` — result: `mismatched_hyphen_space_pairs= []`; `son of a bitch` returned the full phrase target and the constituent `bitch` target, with no conflicts. Thus no differing target-token pair was found in this catalog by the probe; the consistency question remains open for production policy.
2. `python -I -B -m unittest discover -s benchmarks/word_catalog` — 230 tests passed. Relevant target, contextual-routing and scope behaviors are also covered by the named tests in the inventory above.

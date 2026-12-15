# Limited-evidence decision option for the regional word catalog (#92)

> **Proposed – not approved, not in force.** This is a written option for maintainer decision. It records no decision, creates no amendment, changes no gate, threshold or status, and is not a qualification result. Prepared 2026-12-14 on branch `research/92-project-catalog-qualification` (PR #168), base commit `6e4c29b5eb0c06c80c21d26074c853c2f3354756`.

Related: [qualification protocol](word-catalog-qualification.md) · [independent qualification runbook](word-catalog-independent-review-runbook.md) · [2026-12-11 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) · [2026-12-12 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92)

Facts in section 1 were supplied by the coordinator as aggregate counts and status. They were not re-derived for this proposal, and the underlying records were not opened.

## 1. Context and why the formal gates are unmet

**Catalog under consideration.** Project-owned English catalog, version `0.8.0-draft`, SHA-256 `a602bf57923566380a6c7aa2568b9735e60c6b989d07e3294aa0efb3afb8b174`. The final exact digest must be re-confirmed at decision time. CI is green on the PR #168 head; the exact head must be recorded at approval time.

**Evidence that exists.**
- Development corpus regression and unit tests. This is exposed development evidence only.
- Independent catalog linguistic, implementation and rights reviews of earlier revisions, with their findings and closure recorded on PR #168.
- A same-target classification conflict fix (`91fe02b`) with independent scoped code review and green CI. The local full-suite and exposed-regression metrics for this fix were unavailable to the coordinator.

**Formal qualification was not completed.** Two AI-authored holdout attempts were made. Neither can serve as the formal TEST under the documented preflight and disjoint-role rules.

| | Attempt 1 | Attempt 2 |
| --- | --- | --- |
| Cases | 1,592 | 537 |
| Authorship and access | Authored by AI workers under the maintainer's global configuration. Isolation not verified. | Manifest declares catalog or development access as true. Contributors were exposed to compiled word lists in search output. |
| Independent label review | AI label review agreed with 55.2% of labels overall (T1 34.4%, T2 31.9%, T8 22.5%). Many internal contradictions. | None performed. |
| Count shortfalls (count / preflight minimum) | deity 40/73; profanity-mild 39/40; slur-other 36/40; ca distinctive 28/40; za distinctive 39/40 | Large shortfalls in nearly every cell; T8 0; T4 unconditional 0/40; all T1 positives underdetermined. |
| Usable as formal TEST | No | No |

Both attempts are treated here as exposed material. Under the [qualification protocol](word-catalog-qualification.md#formal-execution) and the [2026-12-12 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92), prior exposure is development-only, and any future holdout must refuse all historical rows.

**Role limitation.** Authoring, review and development roles all used the same two model families (Anthropic and OpenAI). Separation was by identity and access only, and the access restrictions were instruction-based, not technically enforced. The protocol requires distinct, verified catalog-author, holdout-author, label-reviewer and evaluator groups; these are not established.

**Other unresolved items.**
- G1 rights: E-C03 (upstream notice and lineage) is open. Reported terms concerns for Dictionary.com, Collins and Cambridge are open.
- E-R2-01: exact-form attestation is outstanding for entries `e0114/v004` and `e0114/v007`.
- 21 contextual-routing rationales carry explicit uncertainty caveats.
- Local full-suite and exposed-regression metrics for the matcher fix (`91fe02b`) are unavailable.

## 2. Gate status against the approved criteria

The approved gates are unchanged by this proposal. No gate is claimed as passed. "Not evaluated" means no valid formal TEST exists for that gate.

| Gate (approved) | Approved requirement, abbreviated | Status |
| --- | --- | --- |
| G1 rights | Verified permissive or owned material, upstream rights and notices. Unresolved provenance blocks admission; no blanket exception. | **Unmet.** E-C03 and the terms concerns are open. |
| G2 overall recall | Severe, slur, strong, moderate and objectionable deity/religious ≥95%; mild ≥90%; Wilson 95% lower bound for cells with n ≥ 40; smaller cells are insufficient evidence, not a pass. | **Not evaluated.** No valid formal TEST. Attempt shortfalls are count-only. |
| G2 regional recall | Each of the five regions ≥90% on distinctive positives (Wilson lower bound). | **Not evaluated.** Regional cells below minimum in both attempts. |
| G3a stage-1 false positives | ≤1% innocent-word cases with an unconditional candidate; ≤1 per 1,000 benign tokens; zero accidental substring candidates; separate synthetic and public-domain controls. | **Not evaluated.** Development regression only. |
| G3 (historical, all candidates) | Reported alongside G3a, never converted retrospectively. | **Not evaluated.** |
| G4 severity | ≥70% exact and ≥95% within one tier. | **Not evaluated.** |
| G5 variants | ≥95% of required variants matched (Wilson lower bound, n ≥ 40). | **Not evaluated.** |
| G6 context | Contextual recall ≥90% (Wilson lower bound) and precision ≥70%, n ≥ 40 each. | **Not evaluated.** |
| G7 structure and identity | Stable identities, content and version identity, migration, rights traceability, and manual target and identity review. | **Unmet.** E-R2-01 open; 21 caveated rationales; manual review incomplete. |
| Preflight minima (protocol) | ≥73 positives for 95%-recall cells; ≥40 for mild, each region and contextual recall. | **Unmet** in both attempts (section 1). |
| Stage 2 (#95/#97) | Contextual judge sensitivity and specificity, each Wilson lower bound ≥90%, ≥40 per class. | **Not evaluated.** Separate work. |
| Stage 3 | G2 and G3 limits applied to final exact targets. | **Not evaluated.** Separate work. |
| Independent implementation review | Required for completion. | **Partially evidenced.** Earlier revisions reviewed with closure; scoped review of `91fe02b` done. Local full-suite and exposed metrics unverified. |
| Independent rights review | Required for G1. | **Performed**, but it did not close G1. |
| Role independence | Distinct, verified roles. | **Not established.** |

The [2026-12-11 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-11-project-owned-regional-word-catalog-and-qualification-92) and the [2026-12-12 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92) state that all applicable gates must pass for a recommendation, that production adoption is a separate gate, and that green CI is not a waiver.

## 3. Proposed decision wording (not in force)

> **Proposed decision (for maintainer approval only).** The project-owned regional word catalog, version `0.8.0-draft`, digest `<re-confirmed at decision time>`, may be recorded as **adopted with documented limitations** for the bounded purposes in (a) to (d). This status is **not qualification**. It does not satisfy G1 or G7, and it does not establish that any other gate passed. The gates and thresholds in the 2026-12-11 and 2026-12-12 amendments and the qualification protocol are unchanged and are not waived, relaxed or retroactively applied. No formal result is claimed.
>
> (a) The catalog is the working reference draft for development, regression testing and the reference matcher in the repository and CI.
> (b) It is not enabled as a default or user-facing filtering configuration. Production configuration remains under #167 and #95.
> (c) Catalog text is not published or redistributed in a release until G1 closure is recorded for the exact published content.
> (d) No document, release note or interface states or implies that the catalog or the filter is qualified or validated.
>
> Stage 2 (#95/#97), stage 3, production integration, final acceptance, merge and closure of #92 remain separate gates. Issue #92 stays open and PR #168 stays draft until those gates are separately satisfied.

### 3.1 Conditions before this status takes effect

- **C1 Rights (mandatory; not waivable).** Either (i) an independent rights reviewer, not an author of the material, records G1 closure for E-C03 and for the reported terms concerns against the exact digest, or (ii) uncertain material is removed or replaced under the [2026-12-12 amendment's D1/E1 answer](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92), preserving stable IDs and tombstones. Any change creates a new digest, which requires renewed CI and a renewed rights check of the changed material. If C1 cannot be met, this option is unavailable.
- **C2 E-R2-01.** Exact-form attestation for `e0114/v004` and `e0114/v007` is recorded, or those entries are removed under the C1 mechanism.
- **C3 Contextual rationales.** The 21 caveated rationales remain contextual (routed to judgement, not unconditional). Their uncertainty caveats are recorded in the catalog review record. The approving maintainer explicitly accepts that they are unvalidated, or removes them.
- **C4 Matcher fix `91fe02b`.** Exact-head CI is green and recorded. Local full-suite and exposed-regression results are either run and recorded as aggregate development evidence, or the approval record states that they are unverified.
- **C5 Identity.** The digest is re-confirmed and the exact PR #168 head is recorded at approval time.
- **C6 Role limitation.** The approving record explicitly acknowledges that roles were not separated by verified isolation.
- **C7 Exposure.** Both holdout attempts and all material exposed to compiled lists are recorded as development-only and excluded from any future holdout.

### 3.2 Monitoring and follow-up

- **No remote telemetry is proposed.** Any collection of user data, including content or detection outcomes, would need a separate privacy and licensing decision.
- **Repository-level monitoring:** exposed regression and tests run in CI on every catalog change. The catalog version and digest are recorded in development build notes.
- **Reported misses and over-blocks** are tracked as GitHub Issues, supplied voluntarily by maintainers or testers. No user content is collected automatically.
- **Review trigger:** a register entry in the coordination snapshot with a review date set at approval. Any rights complaint, any catalog data change, or any new holdout result reopens it.
- **Future holdout:** a new independent holdout is authored only when genuinely separate people or accounts with verified isolation are available, under the [runbook](word-catalog-independent-review-runbook.md). Catalog authors, holdout authors, label reviewers and evaluators must be disjoint. No historical row may be reused.
- **Stage separation unchanged:** stage 2 and stage 3 remain required for production qualification under #95/#97.

## 4. Alternatives

**A. Adopt with documented limitations (section 3).** Available only after C1 is met and C2–C7 are satisfied or explicitly accepted. This is a bounded repository status, not a qualification.

**B. Wait for an independent holdout.** The catalog stays `0.8.0-draft`. No adoption status is recorded. PR #168 stays draft. Work proceeds on the remaining rights items and reviews. A formal TEST waits for genuinely independent roles.

**C. Adopt nothing.** No status change. The catalog remains draft research material. PR #168 is handled as the maintainer decides. This is the fallback if C1 cannot be met and no independent holdout is scheduled.

**Recommendation.** Choose **B** by default. Choose **A** only if C1 is closed first and the maintainer accepts the risks in section 5. Use **C** if C1 cannot be closed and no independent holdout is planned. Do not choose A on the basis that green CI or the existing reviews substitute for rights closure or qualification.

## 5. Risks and what the maintainer accepts

- **Unverified recall.** Recall for severe, slur, strong, moderate and deity cells is unmeasured on valid evidence. In a censorship tool, missed terms are user-visible failures.
- **Unverified regional coverage.** No valid measurement exists for any of the five regions.
- **Unverified precision.** False positives on benign text and substring traps have no valid measurement.
- **Contextual decisions.** Contextual judgement is unvalidated (stage 2 not run). The 21 caveated rationales carry explicit uncertainty.
- **Independence.** Authoring, review and development shared two model families. Separation was instruction-based, so any result is not evidence of independence.
- **Rights.** If C1 is not closed, rights exposure remains. Under the [qualification protocol](word-catalog-qualification.md), unresolved provenance blocks admission.
- **Local verification gap.** The matcher fix's full local suite and exposed-regression metrics are unverified unless C4 is met.
- **Label drift.** The word "adopted" can be read as qualification. Section 3's wording is intended to prevent that. Later downstream work could treat the status as settled.
- **Gate pressure.** A bounded status could reduce urgency for a future independent holdout. The review trigger and the future holdout condition are intended to counter this.

By choosing A, the maintainer accepts these risks. By choosing B or C, the maintainer accepts that no adopted status exists in the meantime.

## 6. Approval checklist and follow-up documentation

**Approval checklist (to complete only if the maintainer approves an option):**

- [ ] Maintainer selects A, B or C.
- [ ] C1 rights outcome recorded with independent reviewer identity and exact digest (required for A).
- [ ] C2, C3, C4, C6 and C7 satisfied or explicitly accepted as open in the approval record.
- [ ] Digest re-confirmed (C5); exact PR #168 head recorded; CI green on that head.
- [ ] Section 5 risks accepted in the approval record.
- [ ] Section 3 wording reviewed to confirm it does not describe the catalog as qualified.
- [ ] Decision recorded through a reviewed PR, not by editing this proposal.

**Follow-up documentation if option A is approved.** None of the following is changed by this proposal.

1. [`architecture/decisions-amendments-december.md`](architecture/decisions-amendments-december.md): a new dated amendment record for the bounded status, linking the approval record. No existing amendment text is altered.
2. [`architecture/decisions.md`](architecture/decisions.md): index entry for any affected word-catalog definition. Run `task decisions`.
3. [`architecture/decision-coverage-filtering.md`](architecture/decision-coverage-filtering.md): coverage row for the #92 catalog. Reconciled by the merger or coordinator from accepted evidence.
4. [`word-catalog-qualification.md`](word-catalog-qualification.md): status paragraph stating that formal qualification is not completed, with the bounded status and the unmet gate table linked.
5. [`word-catalog-development.md`](word-catalog-development.md): catalog version and digest identity, limitations, and aggregate attempt outcomes as development-only evidence.
6. [`word-catalog-requirements.md`](word-catalog-requirements.md): catalog version and digest identity, if recorded there.
7. [`word-catalog-results.md`](word-catalog-results.md) and [`verification-evidence.md`](verification-evidence.md): retained disposition of both attempts and of this decision. Aggregate counts only.
8. [`../.agents/current-state.md`](../.agents/current-state.md): outstanding verification register entries for G1, E-R2-01, the 21 rationales, the matcher-fix local verification, role independence and the future holdout.
9. [`licensing-inventory.md`](licensing-inventory.md): only if C1 closure changes attributions or removes material.
10. Outside the repository: PR #168 description and Issue #92 comment to record the decision, exact head and digest. Issue #92 remains open.

**Not changed by any option in this proposal:** the qualification thresholds and criteria, the [independent qualification runbook](word-catalog-independent-review-runbook.md), the blind-author brief, and the stage separation in the 2026-12-12 amendment. Any change to these requires a separate explicit maintainer amendment.

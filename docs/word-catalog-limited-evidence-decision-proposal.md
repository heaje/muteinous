# Limited-evidence decision option for the regional word catalog (#92)

> **Proposed – not approved, not in force.** This is a written option for maintainer decision. It records no decision, creates no amendment, changes no gate, threshold or status, and is not a qualification result. On 2026-12-14 the maintainer selected option A in principle; it takes effect only after the approval checklist in section 6 is completed, C1 (rights) is satisfied, and the amended wording below is reviewed. No condition is waived. Prepared 2026-12-14 on branch `research/92-project-catalog-qualification` (PR #168), base commit `6e4c29b5eb0c06c80c21d26074c853c2f3354756`.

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

### 2.1 Exploratory pilot measurement (not qualification)

An independent exploratory evaluator run was made on commit `6e4c29b` against catalog digest `a602bf5…b8174` (311 entries, 1,181 variants). It was not a freeze, not a formal TEST, and consumed no claims. Both datasets used have known independence and label-quality problems. The measures below are heuristic diagnostics, not gates. The figures were supplied by the coordinator as aggregates. They were not re-derived for this proposal, and the underlying records were not opened.

**These numbers do not qualify or disqualify the catalog, and no gate is claimed passed.** They are, however, the only recall evidence that exists. They indicate that recall may be materially below the approved targets in section 2, so the unverified-recall risk in [section 5](#5-risks-and-what-the-maintainer-accepts) is concrete, not hypothetical.

**Benign text (precision diagnostic).**
- Unconditional-candidate false positives: 0/477 (attempt 1 dataset) and 0/359 (attempt 2 dataset).
- Any-candidate false positives: 1/477 and 4/359.
- Attempt 2 region-scope false-positive rates (24–70%) are not valid precision measurements. Its negatives include regional labels of unknown status, not confirmed negatives.

**Single-term positives (recall diagnostic, attempt 1, T1).** The approved targets are ≥95% for severe, slur, strong, moderate and objectionable deity/religious cells, and ≥90% for mild. No view below reaches 90%. Cells below n = 40 are counts only and are insufficient evidence.

| View | Matched / positives | Recall |
| --- | --- | --- |
| All rows | 195 / 384 | 50.8% |
| Rows where the independent AI label reviewer agreed with the label | 72 / 107 | 67.3% |
| Reviewer-agreed rows, also excluding author-flagged underdetermined rows | 30 / 57 | 52.6% |

- Heuristic cause counts include 30 positive misses classed "form absent from catalog" (aggregate, folded across families). This may indicate a catalog coverage gap that has not been verified. The remaining misses include label-questionable cases that cannot be attributed to a cause.
- **Distinctive-region recall (attempt 1, all rows)** ranged from 10% to 39% by region. After the reviewer-agreement restriction, most regional cells fall below n = 40 and are counts only.
- **Cover-based figures for T8 and T4 (attempt 1)** (T8 recall 0/166; T4 contextual recall 0/50) reflect rows that lack span annotations under project cover semantics. They are structurally an artifact, not a recall result. Overlap-based sensitivity (T4 contextual 72%; T8 55% with any overlapping candidate) is not project cover semantics and does not establish any gate measure.

**Preset-label agreement.** 55–75% on all rows and 75–84% on reviewer-agreed rows. This is label agreement, not a gate or recall measure.

## 3. Proposed decision wording (not in force)

> **Proposed decision (for maintainer approval only).** The project-owned regional word catalog, version `0.8.0-draft`, digest `<re-confirmed at decision time>`, may be recorded as **adopted with documented limitations** for the bounded purposes in (a) to (e). This status is **not qualification**. It does not satisfy G1 or G7, and it does not establish that any other gate passed. The gates and thresholds in the 2026-12-11 and 2026-12-12 amendments and the qualification protocol are unchanged and are not waived, relaxed or retroactively applied. No formal result is claimed.
>
> (a) The catalog is the working reference draft for development, regression testing and the reference matcher in the repository and CI.
> (b) It is not enabled as a default or user-facing filtering configuration. Production configuration remains under #167 and #95.
> (c) Catalog text is not published or redistributed in a release until G1 closure is recorded for the exact published content.
> (d) No document, release note or interface states or implies that the catalog or the filter is qualified or validated.
> (e) The catalog's recall against the approved targets has not been established. An exploratory, non-qualifying pilot found single-term recall well below the approved targets (see [section 2.1](#21-exploratory-pilot-measurement-not-qualification)). The catalog must not be described as meeting any recall target.
>
> Stage 2 (#95/#97), stage 3, production integration, final acceptance, merge and closure of #92 remain separate gates. Issue #92 stays open and PR #168 stays draft until those gates are separately satisfied.

### 3.1 Conditions before this status takes effect

- **C1 Rights (mandatory; not waivable).** C1 may be satisfied by any one of the following routes.
  - **(i) Independent G1 closure.** An independent rights reviewer, not an author of the material, records G1 closure for E-C03 and for the reported terms concerns against the exact digest.
  - **(ii) Removal under D1/E1.** Uncertain material is removed or replaced under the [2026-12-12 amendment's D1/E1 answer](architecture/decisions-amendments-december.md#amendment-2026-12-12-catalog-policy-and-staged-qualification-92), preserving stable IDs and tombstones.
  - **(iii) Recorded maintainer risk acceptance.** The maintainer's recorded acceptance of E-C03 and the terms position, as set out in [section 3.3](#33-maintainer-decisions-recorded), together with a fresh independent rights re-review against the exact digest that finds no other unresolved rights item. Route (iii) is a maintainer risk acceptance. It does **not** make G1 pass. The status stays *adopted with documented limitations* and is never *qualified*.

  Any change creates a new digest, which requires renewed CI and a renewed rights check of the changed material. If C1 cannot be met, this option is unavailable.
- **C2 E-R2-01.** Exact-form attestation for `e0114/v004` and `e0114/v007` is recorded, or those entries are removed under the C1 mechanism.
- **C3 Contextual rationales.** The 21 caveated rationales remain contextual (routed to judgement, not unconditional). Their uncertainty caveats are recorded in the catalog review record. The approving maintainer explicitly accepts that they are unvalidated, or removes them. **Status: decided and recorded, not waived** (section 3.3): they stay routed contextual, with caveats recorded.
- **C4 Matcher fix `91fe02b`.** Exact-head CI is green and recorded. Local full-suite and exposed-regression results are either run and recorded as aggregate development evidence, or the approval record states that they are unverified. **Status: decided and recorded, not waived** (section 3.3): local full-suite and exposed-regression results for `91fe02b` are unverified, exact-head CI is relied on, and the gap is recorded.
- **C5 Identity.** The digest is re-confirmed and the exact PR #168 head is recorded at approval time.
- **C6 Role limitation.** The approving record explicitly acknowledges that roles were not separated by verified isolation. **Status: decided and recorded, not waived** (section 3.3): the maintainer has made this acknowledgement.
- **C7 Exposure.** Both holdout attempts and all material exposed to compiled lists are recorded as development-only and excluded from any future holdout.
- **C8 Wording review.** The final decision wording is independently reviewed to confirm it states the recall gap and does not imply qualification.

### 3.2 Monitoring and follow-up

- **No remote telemetry is proposed.** Any collection of user data, including content or detection outcomes, would need a separate privacy and licensing decision.
- **Repository-level monitoring:** exposed regression and tests run in CI on every catalog change. The catalog version and digest are recorded in development build notes.
- **Reported misses and over-blocks** are tracked as GitHub Issues, supplied voluntarily by maintainers or testers. No user content is collected automatically.
- **Review trigger:** a register entry in the coordination snapshot with a review date set at approval. Any rights complaint, any catalog data change, or any new holdout result reopens it.
- **Future holdout:** a new independent holdout is authored only when genuinely separate people or accounts with verified isolation are available, under the [runbook](word-catalog-independent-review-runbook.md). Catalog authors, holdout authors, label reviewers and evaluators must be disjoint. No historical row may be reused.
- **Stage separation unchanged:** stage 2 and stage 3 remain required for production qualification under #95/#97.

### 3.3 Maintainer decisions recorded

Recorded 2026-12-15 from maintainer decisions made on 2026-12-14 and 2026-12-15. The maintainer, who owns the repository, made these as **risk acceptances**. They are **not legal advice, not legal clearance and not a G1 pass**. No legal advice was obtained. **G1 is not passed** anywhere in this proposal. The status stays **adopted with documented limitations** under section 3, never *qualified*. Final approval of any option remains the maintainer's. Sections 1 and 2 describe the state on 2026-12-14 and are not updated by this section.

1. **E-C03, upstream notice and lineage: accepted for bounded use.** The maintainer accepts the currently retained notice, the monkeyplug BSD-3 notice in `benchmarks/word_catalog/project_data/NOTICES.md`, as sufficient for the draft's use under option A's bounded purposes (section 3, items (a) to (e)). This covers the Hushpatch-derived ordinary vocabulary, the 322 public-list overlap forms and the 86 predecessor-only rows. The open sub-questions remain open: the Areeb/montag/unlicensed 2015 cleanvid lineage; the AI-assisted commits and the GPL-3.0 label; non-US rights in the Chapman edition; and the game-derived rows. The maintainer will revisit this before any release or distribution beyond development. The sdist carries catalog data, per the round-2 independent rights reviewer, and the wheel excludes `benchmarks/` by configuration. Sdist and wheel builds from this branch are therefore development artifacts, not a release of the catalog, until G1 is separately closed.
2. **E-R2-02, scripted-read terms position: accepted.** The maintainer accepts the position recorded in the [development guide](word-catalog-development.md#scripted-reading-disclosure-recorded-2026-12-14). The disclosure stands. There will be no further scripted reads of Dictionary.com, Collins, Cambridge or American Heritage. Any future corroboration will be manual or licensed, and use stays development-only. The 246 variants that rest solely on those sites' records are retained with this risk accepted. The figure of 246 is the maintainer's count and is not re-derived in this document.
3. **C3, C4 and C6: decided and recorded, not waived.**
   - **C3:** the 21 caveated contextual rationales stay routed contextual, with their uncertainty caveats recorded.
   - **C4:** local full-suite and exposed-regression results for matcher fix `91fe02b` are unverified locally. Exact-head CI is relied on, and this gap is recorded.
   - **C6:** the maintainer acknowledges that authoring, review and development roles were not separated by verified isolation. The same two model families (Anthropic and OpenAI) were used, and the access restrictions were instruction-based.
4. **Fresh reviewers for C1 and C8.** The maintainer decided that the C1 rights re-review and the C8 wording review will each be run by a fresh subagent under a different identity. The same model-family limitation is recorded, as in section 5. Their results are recorded in section 3.4, pending maintainer acceptance.

**Not covered by these decisions.** C2 (E-R2-01), C5 (identity at approval time) and C7 (exposure) are not covered by the 2026-12-15 decisions and keep the status stated in section 1 and section 3.1. Nothing in this section changes the gate table in section 2.

### 3.4 Independent review results (2026-12-15)

These are AI reviews by fresh subagents in the same model families as the authors, not human independence. C1 route (iii) and C8 are satisfied under the maintainer's route-(iii) definition **only if the maintainer accepts these reviews**.

1. **C8 wording review — PASS.** Fresh subagent `wording-reviewer-2026-12-15` (OpenAI GPT-6 Luna; same model families as authors) reviewed at head `2720f00`. It checked recall-gap wording, absence of qualification claims, the gate table, pilot arithmetic, internal consistency and links; no findings. No tests were run.
2. **C1 route (iii) rights re-review — PASS** for “no other unresolved rights/provenance item beyond those recorded.” Fresh subagent `rights-reviewer-2026-12-15` (OpenAI GPT-6 Luna; same model-family limitation) reviewed at head `2720f00`, catalog SHA-256 `a602bf57923566380a6c7aa2568b9735e60c6b989d07e3294aa0efb3afb8b174`. It executed HEAD/digest verification, diff since `6b73e50`, one Wiktionary API heading request for the e0114 page (no text stored), and `git diff --check`; it inspected copied-text, decision wording and prior findings. It did **not** run loader count, integrity checks or tests. This review gives no legal clearance and no G1 pass.

C2 (E-R2-01 independent re-confirmation) is covered by this rights re-review only for the e0114 record; C5 (identity at approval time) and C7 (exposure record) remain to be completed in the approval record. The reviews do not change any gate status. The proposal remains **Proposed – not approved, not in force**; G1 has not passed and the catalog is not qualified.

## 4. Alternatives

**A. Adopt with documented limitations (section 3).** Available only after C1 and C8 are met and C2–C7 are satisfied or explicitly accepted. This is a bounded repository status, not a qualification.

**B. Wait for an independent holdout.** The catalog stays `0.8.0-draft`. No adoption status is recorded. PR #168 stays draft. Work proceeds on the remaining rights items and reviews. A formal TEST waits for genuinely independent roles.

**C. Adopt nothing.** No status change. The catalog remains draft research material. PR #168 is handled as the maintainer decides. This is the fallback if C1 cannot be met and no independent holdout is scheduled.

**Recommendation.** Choose **B** by default. The exploratory pilot in [section 2.1](#21-exploratory-pilot-measurement-not-qualification) strengthens that default: it indicates recall may be materially below the approved targets, so waiting for an independent holdout is better supported, not less. Choose **A** only if C1 is closed first and the maintainer accepts the risks in section 5. If A is chosen, the approval record must cite section 2.1, and any wording recorded as "adopted" must state the recall gap (the section 3 wording now does so, subject to C8). Use **C** if C1 cannot be closed and no independent holdout is planned. Do not choose A on the basis that green CI or the existing reviews substitute for rights closure or qualification.

## 5. Risks and what the maintainer accepts

- **Unverified recall.** Recall for severe, slur, strong, moderate and deity cells is unmeasured on valid evidence. The exploratory pilot in [section 2.1](#21-exploratory-pilot-measurement-not-qualification) indicates recall may be materially below the approved targets (no single-term view reaches 90%), so this risk is concrete. In a censorship tool, missed terms are user-visible failures.
- **Bounded status with recall unresolved.** If A is chosen, the bounded status would be adopted while this recall evidence remains unresolved. The approval record must cite section 2.1. Any "adopted" wording must state the recall gap, and the pilot figures should not be quoted as gate results.
- **Unverified regional coverage.** No valid measurement exists for any of the five regions. Distinctive-region recall in the pilot is also unverified (section 2.1).
- **Unverified precision.** False positives on benign text and substring traps have no valid measurement. The low benign counts in section 2.1 are heuristic only, and the attempt 2 region-scope false-positive figures are invalid.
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
- [ ] C1 rights outcome recorded with reviewer identity and exact digest (required for A). Review run 2026-12-15, pending maintainer acceptance.
- [ ] C2 and C7 satisfied or explicitly accepted in the approval record. C3, C4 and C6 are decided and recorded in section 3.3 (not waived) and must be cited in the approval record. The 2026-12-15 decisions do not cover C2 or C7.
- [ ] Digest re-confirmed (C5); exact PR #168 head recorded; CI green on that head.
- [ ] Section 5 risks accepted in the approval record.
- [ ] If A is chosen, the approval record cites section 2.1 and any recorded "adopted" wording states the recall gap.
- [ ] C8 complete: review run 2026-12-15, pending maintainer acceptance; final decision wording must state the recall gap and not imply qualification.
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

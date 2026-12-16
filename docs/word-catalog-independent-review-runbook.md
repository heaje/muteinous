# Independent qualification coordination runbook (#92)

**Coordinator/reviewer packet, not blind-author material.** This is an operational preparation record for the approved 2026-12-12 decisions and the [qualification protocol](word-catalog-qualification.md). It contains no fresh holdout cases and is not evidence of independent review or isolation. Do not provide this runbook, repository access, prior transcripts, development corpus/results, catalog or authoring notes to the blind author. Provide only the standalone [requirements-only author brief](word-catalog-blind-author-brief.md) and approved example-free label rules.

## 1. Maintainer: provision and verify separation

- Assign identifiable, actually disjoint catalog developer, holdout author, label reviewer and evaluator groups; assign implementation and rights reviewers who did not author the work they review. Record identities, access scope, dates, tool/environment and any exposure history in a protected coordination record. Do not assert independence merely from separate chats, different agent names or self-attestation.
- Create distinct access-controlled locations: development worktree; author/reviewer-only case preparation area; evaluator-only clean checkout and protected dataset/result/claims area. Disable shared project context, history, memory, automatic retrieval and catalog access for blind authors; check actual access and connector permissions. If isolation cannot be verified, do not create or consume formal cases. Prior exposed content is development only.
- Deliver only the standalone brief to the author; deliver the brief, proposed cases and independent lexical sources to label reviewers, not the candidate catalog or development diagnostics. The evaluator may receive the reviewed case dataset, exact catalog revision and historical exposure inventory, but must not supply holdout rows or old examples to the author or developer.
- Confirm sufficient diversity and all sample minima; resolve material label uncertainty before freeze or report unresolved as not qualified. Obtain independently signed implementation, linguistic/target, rights and label findings. Determine G1/G7 from actual evidence; no waiver by green CI. Record maintainer decisions and any disputed classifications without modifying criteria after results.

## 2. Catalog developer

Permitted: repository, approved decisions, exposed development data, individual lexical sources, aggregate findings from evaluator. Prohibited: any fresh holdout text, target spans, row IDs, labels, examples, source excerpts or hints identifying protected cases. Deliver a stable exact commit/catalog digest, provenance and ID migration inventory, reviewed changes and self-review evidence, regression/CI logs, source audit and remaining gaps. Follow review-fix-loop governance; do not perform formal scoring or claim independent clearance. After aggregate failure findings, fix general causes against development-only controls; do not ask evaluator to reveal cases.

## 3. Independent holdout author

Provide only the [author brief](word-catalog-blind-author-brief.md), isolated workspace and independent source access. Follow its schema and preflight minima. Independently sample lexical families, genuine regional contrasts, appropriate variants, benign text, context and complete exact targets; do not copy compiled lists or consult candidate output. Record source and rights evidence and exposure declaration; send draft cases to independent label reviewers through protected storage, not GitHub. Do not send cases to catalog developer. Final manifest identifies disjoint authors, catalog authors, reviewers and evaluators; keep draft and reviewed versions with changes and review dates under access control.

## 4. Independent linguistic and label reviewers

Two scopes must be kept separate: catalog linguistic/target review may inspect the catalog and exposed development evidence but must not see protected holdout cases; blind label review may inspect proposed holdout and source references but not candidate catalog or output. Do not assign a catalog-exposed reviewer to the blind label role. Independently check meaning, region, coarse versus ordinary-insult distinction, severity, category, explicit preset applicability, positive/benign contrast, inflection, evidence/target mapping, source quality and complete target-set annotation. Check counts by unique lexical form and diversity; record disagreements, their reason and resolution or uncertainty. Produce a protected label review report for evaluator and maintainer; only sanitized aggregate readiness/finding categories go to developers. The catalog linguistic reviewer can produce ID-specific findings against the development catalog without protected references.

## 5. Independent implementation reviewer

Use exact candidate commit and approved requirements, controlled fixtures and exposed development data only. Review schema validation, stable identities and retirement/alias migration, profile selection, regional and preset applicability, explicit enable/disable, normalization/boundaries, evidence versus target mapping and overlap conflicts, reproducibility, holdout preflight, freeze identity, one-use claims, confidentiality and all gate denominators. Run focused tests and required CI or reproduce locally; distinguish actual execution from inspection. Test failure paths with synthetic fixtures (not protected cases). Report exact files/lines, severity, reproduction, expected/actual behavior and reviewed commit. Independently re-review fixes. No production matcher integration or stage 2/3 signoff.

## 6. Independent rights reviewer

Use catalog version, per-source references, retained notices, predecessor origin/history, exact pinned-source audit and current ID-only snapshot. Verify actual source acquisition/use terms, permissions and attribution; distinguish lexical facts from protectable selection/arrangement, inherited rule concepts and expressions; investigate unresolved upstream rights, including inactive historical provenance. Review source/edition and public-domain rights for development/qualification text separately (the qualification source reviewer must keep protected content confined). Record exact evidence, jurisdiction where relevant, affected IDs, remaining risks, required corrections and clearance scope or refusal. Zero active predecessor tags and exact overlap audit are not legal clearance. If rights cannot be established, remove/replace uncertain material under approved D1 or escalate genuinely unresolved ownership/legal decisions to maintainer.

## 7. Independent evaluator: exact execution checklist

Before access, verify separation and review records, source/rights clearance, readiness, clean checkout and exact revision, catalog SHA-256 and approved criteria. Use the documented Python 3.14.10 environment; keep protected dataset, marker, result and durable claims database outside worktree. Use one access-controlled evaluator home/claims ledger across runs, with secure backups; do not reset, copy to a clean identity, bypass or delete consumed claims. Verify no overlap or near-duplicates against exposed corpora and previous runs; exact-fingerprint checks are not proof of actual isolation. Do not begin a TEST if preflight indicates missing cells or independent review is incomplete.

From clean checkout at exact approved commit, substitute absolute protected paths:
```sh
python -I -B -m unittest discover -s benchmarks/word_catalog -v
python -I -B benchmarks/word_catalog/project_evaluate.py freeze --dataset /protected/dataset --marker /protected/unique-freeze.json
python -I -B benchmarks/word_catalog/project_evaluate.py test --dataset /protected/dataset --marker /protected/unique-freeze.json --out /protected/unique-result.json
```
Inspect frozen identities and `coverage_shortfalls` privately before TEST; if nonempty, do not score. Check exact candidate commit/hash and source inventory in marker. The one-use claim occurs before evaluation; a failed/crashed claimed run consumes cases. Do not re-run consumed evidence. Record environment, commands, result hash, immutable freeze, aggregate G1/G2/G3a/G4/G5/G6/G7 and historical G3, source-specific counts and confidence intervals, scope coverage, conflicts, complete targets, review decisions and insufficiencies. The program cannot supply G1/G7 or prove real independence; human review is mandatory. The full result/freeze and claims ledger stay protected. Release only reviewed aggregate results and general failure classes without case identifiers, text or recoverable small-cell detail; no raw data in PR, issues, logs, repository or developer chat.

For predecessor audit, separately obtain exact authorized pinned TOML bytes into an ephemeral restricted location and run:
```sh
python -I -B benchmarks/word_catalog/project_predecessor_audit.py --predecessor /restricted/pinned-predecessor.toml --verify-snapshot
```
Record command, exact blob identities and ID-only result; never upload raw predecessor bytes. This is an engineering audit, not G1 clearance.

Upstream public-list audit: the six pinned public lists are public blobs. Verify each one by Git blob identity before use (the tool refuses mismatches), and supply the baseline catalog from commit `893960b3990901ff41a2c00e0df0a0e919e18a92` (blob `d2e02cdeeeea6a2f99f26d2fbc53109c6f3197f9`). Run the predecessor audit first, because its snapshot is an input:
```sh
python -I -B benchmarks/word_catalog/project_upstream_audit.py --list NAME=PATH --list NAME=PATH --list NAME=PATH --list NAME=PATH --list NAME=PATH --list NAME=PATH --baseline-catalog /path/baseline-catalog-893960b.json --verify-snapshot
```
Repeat `--list` once for each of the six pinned names. The report contains identifiers, list names and counts only; list bytes and variant text are not committed.

## 8. Failure and acceptance

On failure, evaluator quarantines consumed cases and returns only sanitized aggregate cause categories. Developer remediates general issues and independently re-reviews. Maintainer/evaluator assess invalidation of earlier evidence, arrange fresh blind authorship and reviewed data for affected requirements, refreeze and requalify without reusing consumed cases or changing thresholds. Formal G2/G3a/G4/G5/G6 and manual G1/G7 all must pass for recommendation. Stage 2 and 3 remain separate #95/#97 work and production adoption is separate. Maintainer receives exact revision, hashes, signed review/rights/isolation evidence, aggregate results, remaining risks and acceptance checklist. Issue #92 remains open after the merge of PR #168 until applicable approved gates and explicit acceptance are satisfied; merging PR #168 does not close #92.

**Current status:** procedure prepared only; no independent personnel, holdout data, review findings, formal freeze or formal TEST produced by this runbook. See current development and handoff records for exposed results; do not send those to the blind author.

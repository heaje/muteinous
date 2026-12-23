# Word catalog recall backlog (#92)

Status: backlog note only. This is **not** qualification, **not** a recall claim, and **no gate was changed**. Historical approval status as of PR #168 recorded catalog `0.8.0-draft`, SHA-256 `40f84f07fb358062f799bdb998de943645b81bc4e208c7a813c4acfc2db0aaf5`. The current catalog is v1 `1.1.0`, SHA-256 `aa9e713794b6ae02ccb37a9a0e60603d7e21d7ee979652ce29e83c115b25757a`. Recall batch 9 (identities e0317–e0332, catalog 0.9.0-draft, commit `e0e0739` (PR-branch commit; reverted by 4df21b0)) was reverted on the maintainer's decision of 2026-12-15. See also the [2026-12-15 bounded-status amendment](architecture/decisions-amendments-december.md#amendment-2026-12-15-bounded-status-for-the-regional-word-catalog-92).

## Purpose

An exploratory pilot showed low recall. Recall batch 9 was an attempt to improve it. No pilot or holdout cases were used to author or select these identities.

## Sources and rules

- Individual references only, each read on its own. No bulk lists.
- The four restricted dictionary sites (Dictionary.com, Collins, Cambridge, American Heritage) were not used.
- Wiktionary: per-lemma facts only.
- Merriam-Webster, Oxford Learner's and DSAE headword pages were read individually for label words only. No definitions, quotations or examples were copied into the repository.

## Outcomes by region

- **Canada:** 7 candidates. 2 English and 5 Quebec French forms were out of scope. None were authored.
- **United States:** 14 candidates. 5 US-scope identities (e0318-e0322) and 2 core identities (e0317, e0323) were authored in batch 9 and then reverted (see the table below).
- **South Africa:** 14 identities / 25 forms. 9 identities were authored in batch 9 and then reverted (see the table below).

## The 16 identities authored in batch 9 and reverted

Scope, tier and category are as recorded in the reverted catalog. "Source" is the source key recorded in the catalog. Reviewer concerns are the independent reviewers' main points. Where none is listed, the reviewers' records did not itemise a concern for that identity.

| ID | Identity | Region scope | Tier / category as reverted | Source | Main reviewer concern |
|---|---|---|---|---|---|
| e0317 | cocktease | core | moderate / sexual-anatomical | MW | None itemised |
| e0318 | Injun | us | strong / slur | MW | Light placement needs rationale; US scope lacks regional basis |
| e0319 | sheeny | us | strong / slur | MW | Light placement needs rationale; US scope lacks regional basis |
| e0320 | mammy | us | strong / slur | MW | Light placement needs rationale; US scope lacks regional basis |
| e0321 | pickaninny | us | strong / slur | MW | Light placement needs rationale; US scope lacks regional basis |
| e0322 | hunky | us | moderate / slur | MW | US scope lacks regional basis; headword omitted |
| e0323 | shithouse | core | moderate / crude | MW | Routing rationale not supported by its source |
| e0324 | moffie | za | strong / slur | DSAE | None itemised |
| e0325 | makwerekwere | za | strong / slur | DSAE | None itemised |
| e0326 | kaffirboetie | za | moderate / slur | DSAE | None itemised |
| e0327 | kaffermeid | za | strong / slur | DSAE | None itemised |
| e0328 | boesman | za | strong / slur | DSAE | Routing rationale not supported by its source |
| e0329 | white kaffir | za | strong / slur | DSAE | None itemised |
| e0330 | kitchen kaffir | za | moderate / slur | DSAE | None itemised |
| e0331 | kaffertjie | za | moderate / slur | DSAE | None itemised |
| e0332 | gat | za | moderate / sexual-anatomical | DSAE | Category mismatch with e0239 |

## Reasons for reverting

- **Rights review.** The independent rights review found the following:
  - The DSAE legal notice prohibits reproducing its contents, with no exception for facts or labels.
  - Merriam-Webster terms prohibit scraping and limit use to personal, non-commercial purposes.
  - Oxford Learner's terms grant no reuse.
- **Approvals.** The maintainer's 2026-12-15 acceptances did not cover these sources.
- **Public-list overlap.** Overlap would rise from 322 to 326 forms. One new form also matches the unlicensed 2015 cleanvid lineage.
- **Digest pin.** The WC-D19 digest pin would need re-pinning, with a fresh rights re-review.
- **Audits.** CI snapshot tests bind the catalog blob. Any catalog change therefore needs both audits regenerated. The predecessor audit needs the private pinned blob `3d459bc57b90a363f2e01b8a12c8e97e836cd7ed` from heaje/hushpatch. It was to be fetched through authorised `gh` access and deleted afterwards.

## Procedure and lessons

- The procedure that worked was: author a batch, regenerate snapshots, then run independent linguistic, rights and implementation reviews. Batch 9 went through this procedure and was still reverted, on the rights findings listed above.
- Test lesson: the full local catalog suite, run directly rather than through the heavy helper, passed 235 tests with exit code 0 at `e0e0739`, per the implementation reviewer. Heavy-helper runs stalled without a summary. Use direct runs.

## Recommended next steps

1. Make a maintainer terms decision for each source (Merriam-Webster, Oxford Learner's, DSAE). Alternatively, restrict sourcing to Wiktionary and public-domain material only.
2. Pair any future authoring with an independent holdout, authored and held by people separate from the authors.

## Limits

This note records a backlog only. It is not qualification, not a recall claim, and not a gate change. It does not waive any open item in the gate table.

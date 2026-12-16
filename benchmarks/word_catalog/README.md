# Word-catalog evaluation harness — Issue #92

**Historical harness:** PR #149's runner and freeze safeguards are retained for historical development evidence. New project-catalog qualification is governed by [the revised protocol](../../docs/word-catalog-qualification.md); the old corpus must never be used as independent TEST. The project-catalog freeze/TEST harness and isolation safeguards are implemented. No formal TEST has been run. See [development guidance](../../docs/word-catalog-development.md) and the [independent-review runbook](../../docs/word-catalog-independent-review-runbook.md) for the three `project_evaluate.py` commands (regression, freeze and test); formal qualification still requires independent authorship, review and maintainer authorization.

This is a research harness, not production code and not an adoption decision.
It is isolated from `src/`; application code must not import it. The protocol
and requirements are in [`docs/word-catalog-evaluation.md`](../../docs/word-catalog-evaluation.md)
and [`docs/word-catalog-requirements.md`](../../docs/word-catalog-requirements.md).

The commands retain the research method, not permission to acquire or access
candidate data, use Hushpatch or run new scoring experiments. The exposed v1
T1 TEST and later exploratory decoy run are not final qualification; the
replacement T1 draft/authoring is blocked and the current v2 corpus and harness
remain unfrozen. Do not freeze or score a final TEST set until the protocol's
independent authorship, review and other gates are met and the maintainer
authorizes the applicable work.

## Project catalog development

The project-owned draft catalog (0.8.0-draft, bounded development status only; not qualified) is in `project_data/catalog.json`, with a research-only adapter in `project_catalog.py`. See [development evidence](../../docs/word-catalog-development.md). `regression.py` exposes the historical corpus only as regression data and applies the WC-D15 correction without rewriting historical bytes; the old freeze and TEST runner refuse legacy content copies as well as original IDs. The numerical helpers in `qualification_metrics.py` preserve the retained Wilson gate methodology. They are not a formal qualification runner or an admission gate.

Run the focused contract checks: `uv run python -I -m unittest discover -s benchmarks/word_catalog -p "test_project*.py"`. Run the full word-catalog discovery, including the legacy tests: `uv run python -I -B -m unittest discover -s benchmarks/word_catalog`. Run the aggregate regression inventory: `uv run python benchmarks/word_catalog/regression.py`.

## Inputs and commands

Keep candidate files and outputs outside the checkout; never commit candidate
content. Supply the corpus, candidate root, Hushpatch file, and output paths
explicitly. Under `--candidates-root`, the runner expects:

- `dsojevic@c27924319aa9/en.json`
- `mod-tc@db99278fc4c2/profanity_en.csv`
- `LDNOOBW@5faf2ba42d7b/en`
- `words@6bab3fef2504/index.js`
- `mmguero@f35546846eed/swears.txt`

Hushpatch is supplied separately with `--hushpatch`.

Run methodology tests with:

```powershell
uv run python -I -m unittest discover -s benchmarks/word_catalog
```

Validate probes with:

```powershell
uv run python -I benchmarks/word_catalog/corpus.py --dir tests/fixtures/word_catalog_eval --stats-markdown
```

`--require-all` makes missing family files an error; without it missing families
are warned about. Stats output contains aggregate counts and hashes only; it
does not print probe text or IDs. The validator reports the approved T8 total
and DEV-share shortfalls separately from directional TEST targets. Never tune
or modify adapters against TEST.

## Retained results

Retain aggregate-only results and reproducibility metadata. Do not retain or
publish per-entry candidate content; do not commit candidate files, raw matches,
or term lists.

## Runner

The marker binds corpus rows and source files, every candidate file and entry
count, harness file hashes, directional T8 counts/findings, the current Git
commit, Python version, and Unicode database version. Before TEST scoring, the
runner verifies all bindings and checks that the marker commit is current HEAD.
It hashes corpus, candidates, and harness before scoring and verifies those
digests again afterwards. Parsing/loading occurs before the initial digest
snapshot, so a concurrent change during parsing can make the loaded data differ
from the bytes later hashed; the before/after checks do not close that TOCTOU
window. These checks are integrity safeguards, not cryptographic tamper
resistance. Results are aggregate-only. DEV result files are
overwritten; TEST result files are created exclusively. TEST refuses `--only`
so all catalogs are scored together.

PowerShell freeze and TEST commands (replace the example paths):

```powershell
uv run python -I -B benchmarks/word_catalog/freeze.py --candidates-root C:\research\candidates --hushpatch C:\research\hushpatch.toml --corpus-dir tests/fixtures/word_catalog_eval --out C:\research\freeze.json
uv run python -I -B benchmarks/word_catalog/run_candidates.py --candidates-root C:\research\candidates --hushpatch C:\research\hushpatch.toml --corpus-dir tests/fixtures/word_catalog_eval --out C:\research\results --split dev
$env:WORD_CATALOG_ALLOW_TEST = "1"
uv run python -I -B benchmarks/word_catalog/run_candidates.py --candidates-root C:\research\candidates --hushpatch C:\research\hushpatch.toml --corpus-dir tests/fixtures/word_catalog_eval --out C:\research\results --split test --freeze-marker C:\research\freeze.json
```

Freezing requires a clean Git working tree and a marker path that does not
already exist. TEST scoring claims an exclusive
`%USERPROFILE%\.cache\word-catalog-evaluation\claims\test-consumed-<test_rows_sha256>.json`
ledger after marker verification and before scoring. The ledger records both
the TEST-row and whole-corpus digests. Its fixed location is independent of
candidate, marker, and result paths, so changing those paths does not enable a
second run for the same TEST rows. Direct TEST scoring helpers also require the
verified claimed execution context. If scoring or rechecking fails after claiming,
the TEST rows remain consumed and require a manual maintainer reset. This is a
procedural safeguard, not cryptographic tamper resistance: a user who can write
to the workspace can intentionally remove the claim. Do not tune adapters
against TEST.

Gated recall uses the lower Wilson 95% bound when the protocol minimum cell
size is met: G5 recall and G6 contextual recall. G6 precision is a point
estimate (≥0.70), subject to its documented minimum cell size. Over-censoring
uses matched T1/T8 terms that the catalog assigns to a preset as its denominator;
matched decoys are included and count as over-censored because they are not
objectionable in the authored region set. These are the unchanged protocol
definitions, not additional gates. G7's version-presence value comes from the
revision identifier pinned in each adapter's source constants; it is not read
from candidate file metadata.

Freeze and TEST refuse T1 TEST rows whose IDs use the retained exposed-v1
`t1-test-` namespace, including any future rows reusing that prefix. Fresh T1
TEST probes should use unique versioned IDs such as `t1-v2-test-...` and require
independent authorship and review; a changed digest alone does not establish
independence. The guard is independent of DEV rows.

The existing 40-probe minimum for judging a cell is unchanged. For planning,
at least 73 severe positive TEST probes are needed for it to be possible to
reach the frozen 0.95 G2 severe threshold's Wilson 95% lower bound, requiring
73/73 hits. The same 73/73 planning calculation applies to the slur aggregate,
which has that same frozen threshold. These are sufficient-sample planning
notes, not changed gates or results; fresh probes still require independent
authorship and review.

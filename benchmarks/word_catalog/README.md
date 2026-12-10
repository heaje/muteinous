# Word-catalog evaluation harness — Issue #92

This is a research harness, not production code and not an adoption decision.
It is isolated from `src/`; application code must not import it. The protocol
and requirements are in [`docs/word-catalog-evaluation.md`](../../docs/word-catalog-evaluation.md)
and [`docs/word-catalog-requirements.md`](../../docs/word-catalog-requirements.md).

## Workspace and commands

Candidate files belong in a workspace **outside the checkout**, selected with
`--workspace PATH` or `WORD_CATALOG_WORKSPACE`; the default is
`~/.cache/word-catalog-evaluation`. Never commit candidate content. This harness
does not ingest candidate files: the model objects are supplied by controlled
research adapters. Outputs and frozen markers remain in the workspace.

Run methodology tests with:

```powershell
uv run python -I -m unittest discover -s benchmarks/word_catalog
```

Validate probes with:

```powershell
uv run python -I benchmarks/word_catalog/corpus.py
```

`--require-all` makes missing family files an error; without it missing families
are warned about and shortfalls still appear in validation output. `--stats-markdown`
prints count/hash tables. TEST scoring requires `WORD_CATALOG_ALLOW_TEST=1` and
a workspace `freeze.json` whose `corpus_sha256` matches the current corpus hash.
Never tune or modify adapters against TEST.

## Retained results

Retain aggregate-only results and reproducibility metadata. Do not retain or
publish per-entry candidate content; do not commit candidate files, raw matches,
or term lists.

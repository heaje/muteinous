# Word catalog v1 validation harness

This directory retains only the project catalog loader/validator, regional and
preset membership resolution, reference matcher, provenance/notice validation,
and regression tests required by WC-D20. It is research-only; application code
must not import this package. Production matching and region settings belong to
#95 and #167 respectively.

CI exception: `tests/unit/test_word_catalog_research_contract.py` keeps these
focused tests in the required `task test` run, because they check the shipped
word list while the app has no matcher yet (#95). The tests move into `tests/`
to exercise the real matcher when #95 builds it. Other `benchmarks/` tests are
not run by CI.

Run the focused catalog tests with:

```text
uv run python -I -m unittest discover -s benchmarks/word_catalog -p "test_project*.py"
```

The tests validate stable entry/variant IDs, all five regions, explicit preset
membership, variants, exclusions, F-ruling behavior, provenance/notices, and no
unconditional matches on the existing synthetic and public-domain benign
regression sets. Contextual matches remain referrals, not automatic censorship;
the reference matcher does not implement a judge. These exposed data sets are
regression controls, not independent qualification evidence. Recall is
diagnostic and has no minimum gate. The exact catalog file and contents remain
unchanged.

## Harness inventory

| Path | Decision | Reason |
| --- | --- | --- |
| `project_catalog.py`, `model.py` | KEEP | Catalog schema validation and explicit profile/region/preset membership used by downstream work. |
| `matcher.py` | KEEP | Reference matching and span mapping regression surface; not production matching. |
| `project_provenance.py`, `project_data/provenance.json` | KEEP | Source references and provenance validation used by retained catalog tests. |
| `regression.py` | SLIM | Loads only the retained synthetic and public-domain benign sets. |
| `test_project_catalog.py` | KEEP | Stable IDs, variants, exclusions, regions, presets and F-ruling regression coverage. |
| `test_project_quality.py` | KEEP | Benign no-match check across all presets and supported region configurations. |
| Candidate adapters, corpus/score runners, freeze/marker/claim machinery, holdout validators, audit tools, metrics and sample tooling | REMOVE | Exclusive to candidate comparison or dropped qualification gates; no kept contract depends on them. |
| Obsolete test modules | REMOVE | Test only removed adapters, runners, freeze/replay, holdout or formal metrics. |
| Package `data/word_catalog/catalog.json`, `NOTICES.md`, license copies | KEEP | Published catalog and required attribution; not wired into production. |
| `project_data/provenance.json`, `synthetic_dev.json`, `public_domain_dev.json` | KEEP | Development-only source inventory and benign controls; not shipped. |
| `project_data/predecessor_review.json`, `upstream_overlap_review.json` | REMOVE | Audit snapshots were consumed only by removed review tooling, not retained validation or notices. |
| `tests/fixtures/word_catalog_eval/` | REMOVE | Historical corpus served the retired candidate and formal holdout harness, not v1 regression tests. |

Historical quality thresholds, holdout protocols, reviewer runbooks and
candidate-measurement docs have been removed or reduced to pointers. Older
records remain in Git history and the retained results report.

# Word catalog v1 validation harness

This directory retains research data for catalog provenance and benign-set
regression controls required by WC-D20. Production loads and matches the
shipped v1 catalog under #95; region settings are under #167. Production unit
tests live in `tests/unit/core/filtering/`. Other `benchmarks/` tests are not
run by CI.

The former reference-matcher test harness was removed when production coverage
moved into `tests/`; this directory currently contains retained development
data, not executable catalog tests.

The retained data records stable catalog identities, region/preset membership,
provenance and synthetic/public-domain benign regression controls. These are
regression controls, not independent qualification evidence. Recall is
diagnostic and has no minimum gate.

## Harness inventory

| Path | Decision | Reason |
| --- | --- | --- |
| `project_data/` | KEEP | Development-only source inventory and benign controls; not shipped. |
| Shipped catalog, `NOTICES.md`, license copies under `src/muteinous/core/filtering/data/word_catalog/` | KEEP | Production catalog and required attribution. |
| Former reference matcher and catalog test modules | REMOVED | Their production behavior and coverage now live in `src/muteinous/core/filtering/` and `tests/unit/core/filtering/`. |

Historical quality thresholds, holdout protocols, reviewer runbooks and
candidate-measurement docs have been removed or reduced to pointers. Older
records remain in Git history and the retained results report.

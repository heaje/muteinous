# Word-catalog research data notices (#92)

- `monkeyplug-BSD-3-Clause.txt` is a byte-identical copy of the LICENSE of mmguero/monkeyplug at commit `f35546846eed74e9313f92dc08d425ed3a5c5a7a`. Its Git blob is `f1bd87dbc90489ddff7f70a62b05b23f3b4062c3`, the value recorded for that upstream LICENSE in the development guide.
- It is retained as a conservative attribution measure for possible predecessor-derived vocabulary selection.
- It covers monkeyplug only. It does not address the Areeb Beigh BSD notice (Git blob `36f0109db9817688ebfddb5bfd95b31a614fb6a1`) or the montag Apache-2.0 lineage (Git blob `261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64`). Those are open under E-C03; see the Batch 4 section of `docs/word-catalog-development.md`.
- No list content is imported under this notice. Per-record attestations are in `provenance.json`, and per-ID upstream overlap dispositions are in `upstream_overlap_review.json`.
- Packaging: the repository's root `MANIFEST.in` prunes this directory, including this notice file, from the sdist, and the wheel excludes `benchmarks/`. Official and development artifacts therefore carry no project data until G1 closes (WC-D19(c)). These are packaging facts (see `docs/licensing-inventory.md`), not a sufficiency finding. No distribution decision has been made (E-C03 OPEN).
- This is not legal advice or clearance.

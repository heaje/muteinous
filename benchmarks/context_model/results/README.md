# Retained experiment summaries

These compact artifacts are synthetic evaluation/performance summaries, not
raw per-item data runs. The source records were retained from the isolated
evaluation workspace; embedded absolute paths were rewritten to
`<workspace>/<original filename>` placeholders by a recursive JSON string-only
rewrite. Numeric values were not altered. Models, runs, venvs, and raw input
records are not included. Source commands below are shown relative to the
isolated harness workspace; angle-bracketed arguments identify run groups or
frozen inputs, not literal shell syntax. These are recorded provenance
commands, not all reproducible from this repository: table generators and
independent checkers are not retained here.

The five scoring reports were regenerated on 2026-12-05 after a confidence-definition
fix: confidence is now the probability assigned to the threshold-chosen answer.
The harness scorer command is shown for reproduction; only calibration metrics
changed. Table generators and independent checkers are not retained in this
repository.

| File | Recorded source command | Supports | SHA-256 |
| --- | --- | --- | --- |
| [`batch_report.json`](batch_report.json) | `python harness/batch_eval.py --report-only` | GPU batching/padding experiments and equivalence diagnostics | `a2a59067b9b39a8dc9e36e7349330a65b16c44acf1637b40086c7cc1b613e017` |
| [`determinism.json`](determinism.json) | `python harness/determinism.py --models <frozen CPU arms>` | CPU repeatability and logit-determinism summary | `eb7681c761c043527c7db2229ea4e97e4ccf4187d639d7fadb14841adff1f2cb` |
| [`gpu_vs_cpu.json`](gpu_vs_cpu.json) | `python docgen/gpu_vs_cpu.py` | Matched CPU/WebGPU accuracy comparison | `6781be2c81605a4f4663713e92bcc03799ae21734a81cadb5df63a3e607e5b37` |
| [`pair_tables.json`](pair_tables.json) | `python docgen/gen_pair_tables.py` | Complementary-pair accuracy and marker limitations | `973545708e98cf40be7a5c58d92cae67277df795b8b3cd75763e4ae9f6a1cb23` |
| [`perf-all.json`](perf-all.json) | `python harness/perf.py --combine` | Combined CPU latency and working-set measurements | `87629b0a32a42cc2899b0f1588cf1fca2f8bdb7684eed66915fbae06a8c4365a` |
| [`perf-gpu.json`](perf-gpu.json) | `python harness/perf.py --combine-gpu` | Combined WebGPU latency and memory measurements | `9f73cea99635be299656278ad65c654f926ba638307be43a9f15830da82e58e2` |
| [`perf.json`](perf.json) | `python harness/perf.py --combine` | Primary CPU performance comparison | `7b6fd933ae7654ffdeb39d1a39014f09bec3c136210155842386ea28ece2b61f` |
| [`phi_routes.json`](phi_routes.json) | `python docgen/gen_phi_routes.py` | Plain ORT versus GenAI route comparison | `b95c4f53bba19c4ced2bf835432255111469ef2c04dace89853b0a5a922f963f` |
| [`prefix_equivalence_v2.json`](prefix_equivalence_v2.json) | `python docgen/gen_prefix_equivalence_v2.py` | Corrected per-item prefix-path equivalence, deltas, flips, and determinism (speed is not included) | `ddbfd5b553d11af3912e32539c4bc0e5717ca8bb2b7960881aa6b6986b83c757` |
| [`prefix_report.json`](prefix_report.json) | `python benchmarks/context_model/prefix_eval.py --report-only` | Prefix performance and boundary summaries; earlier equivalence data explicitly superseded by `prefix_equivalence_v2.json` | `56ca14de972030af51ccb3cecb966b1862663daa303862d67b7c713c667b1803` |
| [`report-dev-wave2.json`](report-dev-wave2.json) | `python harness/score.py --split dev --results <nine DEV runs>` | Nine-arm DEV threshold selection and model scores | `938ef9c9a8b05712c6b63cc36f9950361cbb4a45de805b67f92c4c4e8c6511df` |
| [`report-dev.json`](report-dev.json) | `python harness/score.py --split dev --results <Wave 1 DEV runs>` | Initial DEV scoring and threshold selection | `1fa0e5629d71a58dbc689e2d39ddb09764f6597a6aa877238843d672628e71df` |
| [`report-test-all.json`](report-test-all.json) | `python harness/score.py --split test --threshold-file <frozen thresholds> --results <nine TEST runs>` | Nine-model frozen TEST comparison | `1a43ebd1d39363cc0b67513814bd43ad7b70861c5e00c2478a5b0cf77c6c74b0` |
| [`report-test-gpu.json`](report-test-gpu.json) | `python harness/score.py --split test --threshold-file <frozen GPU thresholds> --results <GPU TEST runs>` | WebGPU versus CPU score summary | `37cd1c34dca3b9d2b8fb7ec288c595055e0c6b6b9be0bfb4ec3c4c7920ed6181` |
| [`report-test.json`](report-test.json) | `python harness/score.py --split test --threshold-file <frozen thresholds> --results <Wave 1 TEST runs>` | Initial frozen TEST comparison | `0692956b2f2c2f9442e9d3cb581028382310d34360d5b675fa9227122e903ead` |
| [`robustness_report.json`](robustness_report.json) | `python docgen/gen_robustness_tables.py` | DEV-only prompt robustness experiment summary | `4affc79f3de49b9d0ddb82a88b80be6bb6c6e75a9cc5ddc3610fdf5167109768` |
| [`thresholds-all.json`](thresholds-all.json) | `python harness/score.py --split dev --choose-threshold --results <nine DEV runs>` | Frozen DEV-selected thresholds for all nine models | `db59993f1ca82155341bdeb94b6f0d3c92d2f0ab31ece4e30773861dab257e42` |
| [`thresholds-gpu.json`](thresholds-gpu.json) | `python harness/score.py --split dev --choose-threshold --results <GPU DEV runs>` | Frozen DEV-selected thresholds for GPU arms | `f426a1e53942a4b66e0331f70537e643c3cd19c67b229b5a3dba8d4c104605a1` |
| [`thresholds-phi-ort.json`](thresholds-phi-ort.json) | `python harness/score.py --split dev --choose-threshold --results <Phi plain-ORT DEV run>` | Plain-ORT Phi threshold | `f157cc92615292c52bde0b40c42d47abae2b1ec07f301ab67e840127dc33499b` |

The corrected v2 equivalence source command was run in the isolated evaluation workspace using saved prefix-v2 outputs; its generator is not retained in this repository. The CPU and GPU measurements are an equivalence check, not a new evaluation; `CONTEXT_EVAL_ALLOW_TEST=1` was set only in-process, and no threshold or report was produced. The legacy equivalence section in `prefix_report.json` is marked superseded. Regeneration date: 2026-12-05.

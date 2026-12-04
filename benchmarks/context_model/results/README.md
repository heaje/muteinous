# Retained experiment summaries

These compact artifacts are synthetic evaluation/performance summaries, not
raw per-item data runs. The source records were retained from the isolated
evaluation workspace; embedded absolute paths were rewritten to
`<workspace>/<original filename>` placeholders by a recursive JSON string-only
rewrite. Numeric values were not altered. Models, runs, venvs, and raw input
records are not included. Source commands below are shown relative to the
isolated harness workspace; angle-bracketed arguments identify run groups or
frozen inputs, not literal shell syntax.

| File | Source command | Supports | SHA-256 |
| --- | --- | --- | --- |
| [`batch_report.json`](batch_report.json) | `python harness/batch_eval.py --report-only` | GPU batching/padding experiments and equivalence diagnostics | `a2a59067b9b39a8dc9e36e7349330a65b16c44acf1637b40086c7cc1b613e017` |
| [`determinism.json`](determinism.json) | `python harness/determinism.py --models <frozen CPU arms>` | CPU repeatability and logit-determinism summary | `eb7681c761c043527c7db2229ea4e97e4ccf4187d639d7fadb14841adff1f2cb` |
| [`gpu_vs_cpu.json`](gpu_vs_cpu.json) | `python docgen/gpu_vs_cpu.py` | Matched CPU/WebGPU accuracy comparison | `6781be2c81605a4f4663713e92bcc03799ae21734a81cadb5df63a3e607e5b37` |
| [`pair_tables.json`](pair_tables.json) | `python docgen/gen_pair_tables.py` | Complementary-pair accuracy and marker limitations | `973545708e98cf40be7a5c58d92cae67277df795b8b3cd75763e4ae9f6a1cb23` |
| [`perf-all.json`](perf-all.json) | `python harness/perf.py --combine` | Combined CPU latency and working-set measurements | `87629b0a32a42cc2899b0f1588cf1fca2f8bdb7684eed66915fbae06a8c4365a` |
| [`perf-gpu.json`](perf-gpu.json) | `python harness/perf.py --combine-gpu` | Combined WebGPU latency and memory measurements | `9f73cea99635be299656278ad65c654f926ba638307be43a9f15830da82e58e2` |
| [`perf.json`](perf.json) | `python harness/perf.py --combine` | Primary CPU performance comparison | `7b6fd933ae7654ffdeb39d1a39014f09bec3c136210155842386ea28ece2b61f` |
| [`phi_routes.json`](phi_routes.json) | `python docgen/gen_phi_routes.py` | Plain ORT versus GenAI route comparison | `b95c4f53bba19c4ced2bf835432255111469ef2c04dace89853b0a5a922f963f` |
| [`prefix_report.json`](prefix_report.json) | `python harness/prefix_eval.py --report-only` | Prefix reuse equivalence and performance summaries | `f9fb705edb4dedac7d7d6f1fb9f693d74537039aad7db82fc6d85c691c08f695` |
| [`report-dev-wave2.json`](report-dev-wave2.json) | `python harness/score.py --split dev --results <nine DEV runs>` | Nine-arm DEV threshold selection and model scores | `f79cf9318e698d0edb9b8dc54764a93c053743243b9d9d206660ea16e9882b06` |
| [`report-dev.json`](report-dev.json) | `python harness/score.py --split dev --results <Wave 1 DEV runs>` | Initial DEV scoring and threshold selection | `22ca154390f9cf689ad6b04634a11c260b5f7774ed679aa68a4f5acf9853d05f` |
| [`report-test-all.json`](report-test-all.json) | `python harness/score.py --split test --threshold-file <frozen thresholds> --results <nine TEST runs>` | Nine-model frozen TEST comparison | `20eae2606f5b718f634bb42ae4244cfdbd82593100231f0e5b45a34693d64181` |
| [`report-test-gpu.json`](report-test-gpu.json) | `python harness/score.py --split test --threshold-file <frozen GPU thresholds> --results <GPU TEST runs>` | WebGPU versus CPU score summary | `10cb921158c4aa8e7e896fa2dcbe399dcea65dd03c762b6974106068125bf80a` |
| [`report-test.json`](report-test.json) | `python harness/score.py --split test --threshold-file <frozen thresholds> --results <Wave 1 TEST runs>` | Initial frozen TEST comparison | `9734f06276fad8bfcbbb196ffea0e459ce8dd3d7e0c846275cca1698aa23653d` |
| [`robustness_report.json`](robustness_report.json) | `python docgen/gen_robustness_tables.py` | DEV-only prompt robustness experiment summary | `4affc79f3de49b9d0ddb82a88b80be6bb6c6e75a9cc5ddc3610fdf5167109768` |
| [`thresholds-all.json`](thresholds-all.json) | `python harness/score.py --split dev --choose-threshold --results <nine DEV runs>` | Frozen DEV-selected thresholds for all nine models | `db59993f1ca82155341bdeb94b6f0d3c92d2f0ab31ece4e30773861dab257e42` |
| [`thresholds-gpu.json`](thresholds-gpu.json) | `python harness/score.py --split dev --choose-threshold --results <GPU DEV runs>` | Frozen DEV-selected thresholds for GPU arms | `f426a1e53942a4b66e0331f70537e643c3cd19c67b229b5a3dba8d4c104605a1` |
| [`thresholds-phi-ort.json`](thresholds-phi-ort.json) | `python harness/score.py --split dev --choose-threshold --results <Phi plain-ORT DEV run>` | Plain-ORT Phi threshold | `f157cc92615292c52bde0b40c42d47abae2b1ec07f301ab67e840127dc33499b` |

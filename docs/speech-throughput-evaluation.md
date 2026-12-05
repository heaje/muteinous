# Speech-throughput evaluation and proposal — Issue #82

**Status: evidence and proposal only. Nothing in this report implements or adopts a throughput optimization, resampler, resource policy, or new default.** This document responds to [Issue #82](https://github.com/heaje/muteinous/issues/82) and contains approved aggregates only. Do not add installation names, audio paths, identifiers, transcripts, or per-clip output.

## Executive summary

The current speech-analysis coordinator processes clips sequentially. Issue #82's retained experiment measured a 600-clip real sample (1,613.184 audio seconds) and a 200-clip synthetic sample, plus four full-installation aggregate runs (14,380 clips; 38,105.991 audio seconds). On the real sample, production preparation with one sequential pipeline took 293.139 s at T=4 (RTF 0.1817). Production shared-pipeline execution reached 2.327× versus that sequential T=4 baseline at N=8,T=4, peaking at 2.62 GiB. Separate production pipelines reached 2.686× at N=6,T=2, but peaked at 9.19 GiB. More workers did not provide sustained scaling.

With the benchmark-only candidate preparation, shared execution reached RTF 0.01594 at N=12,T=4 on the sample and had reached a similar RTF near 0.016 in the 14,380-clip full run. The full candidate shared run took 623.352 s (10.4 min), 11.902× faster than the production sequential baseline, with a 3.09 GiB peak working set and identical assessments, words, and byte-identical timings for all 14,380 compared clips. This is not current production behavior. The candidate changes preparation output for some sampled synthetic inputs and therefore requires a separate identity/invalidation decision.

The measured evidence makes shared model instances a serious design option, not something to rule out by assumption. Conditional recommendation: investigate one shared CPU recognizer and aligner with bounded per-clip workers first, but only after review of wrapper/provider thread-safety and controlled contract tests. If that review finds mutable shared state or fails to establish safety, use separate pipelines with a much lower worker cap and accept the measured memory cost. The resampler candidate is independent of either concurrency design.

## Scope, methods, and privacy

The experiment is an isolated research harness. It follows the production scan path, verifies inputs, uses the production analysis signature, and excludes warm-up from measured wall time. Real and synthetic sweeps are separate seeded populations. The four full-installation runs are separate from both samples. Read the [harness method and limitations](../benchmarks/speech_throughput/README.md#method-and-limitations) and [retained-results policy](../benchmarks/speech_throughput/results/README.md) before interpreting the tables.

The experiments were run on one Windows machine with 24 logical CPUs and about 31.6 GiB RAM. Page-cache state was warm/uncontrolled; there was no cold-cache or concurrent-application-load run. All values below are rounded to the precision retained in the current result files. Sweep speedup is relative to the production-preparation sequential T=4 row unless otherwise stated. CPU utilisation is the reported fraction of the 24-logical-CPU machine, not a reserved share or a per-worker core count.

For the candidate efficiency column only, **efficiency = throughput (audio seconds / second) ÷ (machine CPU utilisation × 24 logical CPUs)**. It expresses measured audio-seconds advanced per busy logical-CPU-second. It is a comparison aid, not a platform-independent efficiency rating.

No game or installation name, source path, clip identifier, transcript, or per-clip record is disclosed. Raw experiment outputs and deny lists remain local.

## Measurements

### Stage profile, preparation cost, and coordinator cross-check

The real profile covered 600 clips and 1,613.184 audio seconds:

| Stage | Aggregate seconds | Share of harness stage sum |
| --- | ---: | ---: |
| Source read and verification | 0.753 | about 0.25% |
| Preparation (decode, convert, mono mix, resample) | 208.470 | about 68.0% |
| Recognition | 58.959 | about 19.2% |
| Alignment | 38.228 | about 12.5% |
| Other measured work | 0.041 | less than 0.1% |

Warm-cache source read/verification was about 1 ms per clip and 0.25% of measured harness time. Cold source-I/O cost is unknown. Preparation is the dominant measured stage. Across the populated real duration buckets, the reported preparation slope was 0.12748–0.13317 seconds per audio second (approximately 0.13 s/audio-second) for clips under 1 s, 1–3 s, and 3–10 s. The bucketed profile does not establish a universal absence of fixed costs: its `fixed_overhead_seconds` fields are 0.131, 0.304, and 0.359 respectively. Thus the near-constant per-audio-second slope is supported; a categorical “no fixed per-clip component” claim is not verifiable from these retained aggregates.

The one 600-clip coordinator cross-check showed job wall time about 9% slower than the harness loop after pipeline construction was accounted for. A later, dedicated 300-clip overhead-attribution run showed no per-clip overhead: normal job wall time was within timing noise of the measured harness stage sum (indeed, the stage sum was slightly longer). The cause of the first cross-check gap is unexplained. The current evidence therefore identifies no separate, repeatable per-clip overhead target apart from preparation and the ordinary measured stages.

The synthetic 320-clip profile (a different job-cross-check population) reported preparation 125.55 s (64.30%), recognition 38.85 s (19.90%), alignment 30.43 s (15.59%), and read/verify 0.41 s (0.21%). Do not compare its totals directly with the real profile or with the 200-clip synthetic sweep.

### Production preparation: sequential threads-per-pipeline sweep

These rows use production preparation and one pipeline. Speedup is relative to sequential T=4. The synthetic column is a compact same-configuration comparison; it is a separate 200-clip SAPI workload.

| T | Real wall s | Real RTF | Real speedup | Real CPU | Real peak GiB | Synthetic wall s | Synthetic RTF | Synthetic speedup | Synthetic CPU | Synthetic peak GiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 352.380 | 0.2184 | 0.832× | 0.053 | 1.57 | 155.194 | 0.2281 | 0.827× | 0.052 | 1.96 |
| 2 | 331.085 | 0.2052 | 0.885× | 0.078 | 1.58 | 144.243 | 0.2120 | 0.890× | 0.075 | 1.96 |
| 4 | 293.139 | 0.1817 | 1.000× | 0.121 | 1.58 | 128.375 | 0.1887 | 1.000× | 0.113 | 1.97 |
| 8 | 276.774 | 0.1716 | 1.059× | 0.200 | 1.58 | 119.073 | 0.1750 | 1.078× | 0.173 | 1.93 |
| 16 | 299.081 | 0.1854 | 0.980× | 0.346 | 1.59 | 123.476 | 0.1815 | 1.040× | 0.292 | 1.98 |

T=8 modestly improved the sequential real and synthetic runs; T=16 regressed in wall time despite higher CPU utilisation. More threads per single pipeline alone do not explain the largest measured gain.

### Production-preparation concurrency on the real 600-clip sample

Each row is one retained mode/worker/thread configuration. “Threads” and “processes” use separate pipelines; “shared” uses one shared inference pipeline with concurrent clip workers. The speedup denominator is the production sequential T=4 result (293.139 s). This table intentionally shows all N=1,2,4,6,8 and T=1,2,4 combinations for the retained modes; the full rows are in [`real-sweeps.json`](../benchmarks/speech_throughput/results/real-sweeps.json).

| Mode | N | T | Wall s | RTF | Speedup | CPU | Peak GiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| threads | 1 | 1 | 350.502 | 0.2173 | 0.836× | 0.054 | 1.58 |
| threads | 1 | 2 | 330.511 | 0.2049 | 0.887× | 0.079 | 1.58 |
| threads | 1 | 4 | 291.614 | 0.1808 | 1.005× | 0.123 | 1.58 |
| threads | 2 | 1 | 261.396 | 0.1620 | 1.121× | 0.098 | 2.99 |
| threads | 2 | 2 | 214.255 | 0.1328 | 1.368× | 0.140 | 2.99 |
| threads | 2 | 4 | 197.838 | 0.1226 | 1.482× | 0.207 | 2.99 |
| threads | 4 | 1 | 162.056 | 0.1005 | 1.809× | 0.180 | 5.78 |
| threads | 4 | 2 | 142.179 | 0.08814 | 2.062× | 0.248 | 5.81 |
| threads | 4 | 4 | 135.697 | 0.08412 | 2.160× | 0.347 | 5.81 |
| threads | 6 | 1 | 132.919 | 0.08240 | 2.205× | 0.254 | 8.55 |
| threads | 6 | 2 | 126.596 | 0.07848 | 2.316× | 0.339 | 8.58 |
| threads | 6 | 4 | 123.512 | 0.07656 | 2.373× | 0.444 | 8.57 |
| threads | 8 | 1 | 132.591 | 0.08219 | 2.211× | 0.322 | 11.29 |
| threads | 8 | 2 | 124.064 | 0.07691 | 2.363× | 0.422 | 11.31 |
| threads | 8 | 4 | 123.311 | 0.07644 | 2.377× | 0.531 | 11.32 |
| processes | 1 | 1 | 371.099 | 0.2300 | 0.790× | 0.054 | 1.62 |
| processes | 1 | 2 | 356.338 | 0.2209 | 0.823× | 0.079 | 1.63 |
| processes | 1 | 4 | 312.356 | 0.1936 | 0.938× | 0.118 | 1.63 |
| processes | 2 | 1 | 267.194 | 0.1656 | 1.097× | 0.097 | 3.14 |
| processes | 2 | 2 | 218.692 | 0.1356 | 1.340× | 0.136 | 3.14 |
| processes | 2 | 4 | 203.218 | 0.1260 | 1.442× | 0.206 | 3.15 |
| processes | 4 | 1 | 147.649 | 0.09153 | 1.985× | 0.190 | 6.17 |
| processes | 4 | 2 | 130.864 | 0.08112 | 2.240× | 0.263 | 6.17 |
| processes | 4 | 4 | 123.745 | 0.07671 | 2.369× | 0.379 | 6.18 |
| processes | 6 | 1 | 113.226 | 0.07019 | 2.589× | 0.283 | 9.18 |
| processes | 6 | 2 | 109.150 | 0.06766 | 2.686× | 0.383 | 9.19 |
| processes | 6 | 4 | 115.081 | 0.07134 | 2.547× | 0.523 | 9.20 |
| processes | 8 | 1 | 123.464 | 0.07653 | 2.374× | 0.370 | 12.15 |
| processes | 8 | 2 | 116.702 | 0.07234 | 2.512× | 0.489 | 12.18 |
| processes | 8 | 4 | 119.938 | 0.07435 | 2.444× | 0.635 | 12.19 |
| shared | 2 | 1 | 257.828 | 0.1598 | 1.137× | 0.096 | 1.75 |
| shared | 2 | 2 | 220.064 | 0.1364 | 1.332× | 0.132 | 1.75 |
| shared | 2 | 4 | 210.390 | 0.1304 | 1.393× | 0.189 | 1.76 |
| shared | 4 | 1 | 167.182 | 0.1036 | 1.753× | 0.183 | 2.09 |
| shared | 4 | 2 | 151.328 | 0.09381 | 1.937× | 0.229 | 2.06 |
| shared | 4 | 4 | 143.680 | 0.08907 | 2.040× | 0.308 | 2.10 |
| shared | 8 | 1 | 132.829 | 0.08234 | 2.207× | 0.334 | 2.54 |
| shared | 8 | 2 | 128.105 | 0.07941 | 2.288× | 0.382 | 2.58 |
| shared | 8 | 4 | 125.956 | 0.07808 | 2.327× | 0.469 | 2.62 |

Production-preparation throughput plateaus around 2.5–2.7× on this workload: processes peak at 2.686× with six workers, then regress at eight; shared reaches 2.327× at eight while using far less memory. Separate pipelines cost about 1.5–1.6 GiB each in the small-worker rows and rise to 9.19–12.19 GiB at six to eight workers. Shared execution is about 1.75–2.62 GiB total in the shown range. In this table the peak-memory gap at eight workers is roughly 4.6× (12.18 versus 2.62 GiB); the full candidate comparison below shows a gap around 6×. “6–8×” is not a universal ratio across every row.

The retained JSON aggregates for the 600-clip sweeps expose run status, assessment-kind counts, and counts, but do not retain per-clip transcript/timing identity counters. They show no failures and the same 513 recognized / 87 no-speech assessment split in each real configuration; they cannot independently prove word/timing identity for every row. The separate 14,380-clip full-run identity comparison below does retain such counters.

### Candidate preparation: sequential thread sweep and shared-wide sweep

The resampling implementation used here is benchmark-only. Sequential candidate-preparation rows:

| T | Wall s | RTF | Speedup vs production sequential T=4 | CPU | Peak GiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 174.740 | 0.1083 | 1.678× | 0.048 | 1.49 |
| 2 | 166.159 | 0.1030 | 1.764× | 0.101 | 1.49 |
| 4 | 114.156 | 0.07076 | 2.568× | 0.228 | 1.50 |
| 8 | 96.794 | 0.06000 | 3.028× | 0.466 | 1.49 |

The shared-wide candidate sweep is shown below. Values are for the 600-clip real sample; full rows and other modes are in [`real-sweeps.json`](../benchmarks/speech_throughput/results/real-sweeps.json). The currently retained wide grid includes T=1–4 for N=8,10,12,16, and T=1–2 for N=24; it does **not** contain N=24,T=3 or 4. The primary link is the machine-readable result file; the result directory also retains a [compact Markdown full grid](../benchmarks/speech_throughput/results/real-sweeps.md).

| N | T | Wall s | RTF | Speedup vs production sequential T=4 | CPU | Peak GiB | Efficiency |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 1 | 39.731 | 0.02463 | 7.378× | 0.334 | 1.93 | 5.07 |
| 8 | 2 | 34.506 | 0.02139 | 8.495× | 0.470 | 1.84 | 4.14 |
| 8 | 3 | 31.163 | 0.01932 | 9.407× | 0.571 | 1.87 | 3.78 |
| 8 | 4 | 28.646 | 0.01776 | 10.233× | 0.693 | 1.91 | 3.39 |
| 10 | 1 | 34.596 | 0.02145 | 8.473× | 0.413 | 2.02 | 4.71 |
| 10 | 2 | 30.783 | 0.01908 | 9.523× | 0.538 | 1.94 | 4.06 |
| 10 | 3 | 27.867 | 0.01727 | 10.519× | 0.662 | 1.98 | 3.64 |
| 10 | 4 | 26.511 | 0.01643 | 11.057× | 0.788 | 1.96 | 3.22 |
| 12 | 1 | 31.338 | 0.01943 | 9.354× | 0.498 | 1.98 | 4.31 |
| 12 | 2 | 28.248 | 0.01751 | 10.377× | 0.646 | 1.97 | 3.68 |
| 12 | 3 | 26.278 | 0.01629 | 11.155× | 0.744 | 2.06 | 3.44 |
| 12 | 4 | 25.710 | 0.01594 | 11.402× | 0.864 | 2.05 | 3.03 |
| 16 | 1 | 26.581 | 0.01648 | 11.028× | 0.648 | 2.19 | 3.90 |
| 16 | 2 | 25.524 | 0.01582 | 11.485× | 0.788 | 2.21 | 3.34 |
| 16 | 3 | 25.346 | 0.01571 | 11.565× | 0.893 | 2.20 | 2.97 |
| 16 | 4 | 25.457 | 0.01578 | 11.515× | 0.951 | 2.17 | 2.78 |
| 24 | 1 | 26.448 | 0.01639 | 11.084× | 0.920 | 2.47 | 2.76 |
| 24 | 2 | 26.266 | 0.01628 | 11.160× | 0.966 | 2.47 | 2.65 |

The candidate shared sweep approaches saturation around RTF 0.016 at N≥12: moving from N=12,T=4 (RTF 0.01594, CPU 0.864) to N=16,T=3 (0.01571, CPU 0.893) or N=24,T=2 (0.01628, CPU 0.966) buys little or no wall-time gain. At the illustrative lower-cost point N=8,T=2, about 47% machine CPU utilisation yielded RTF 0.02139; N=12,T=4 used about 86% for RTF 0.01594. Efficiency falls from 4.14 to 3.03 audio-seconds per busy logical-CPU-second, so the additional busy CPUs produce diminishing throughput returns.

The whole-pipeline candidate advantage is visible before and during concurrency. Sequential T=8 improved from production 276.774 s / RTF 0.1716 to candidate 96.794 s / RTF 0.0600 (about 2.86× faster). At N=8,T=2, candidate processes took 28.509 s versus production processes at 116.702 s (about 4.09×); candidate shared took 34.506 s versus production shared at 128.105 s (about 3.71×). These comparisons combine different preparation and execution modes, so they quantify the observed candidate effect in those configurations, not an independently controlled universal multiplier. Candidate shared N=8,T=2 peaked at 1.84 GiB, compared with about 11.50 GiB for candidate processes N=8,T=2.

### Synthetic summary rows

Synthetic results are 200 SAPI clips (680.294 audio seconds), not natural speech and not a hardware-independent proxy. Production sequential thread rows are in the previous comparison table. The following representative production shared and candidate shared rows show the same diminishing returns, with the candidate reducing preparation time:

| Preparation | Mode | N | T | Wall s | RTF | Speedup vs production sequential T=4 | CPU | Peak GiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| production | shared | 2 | 2 | 93.799 | 0.1379 | 1.369× | 0.125 | 1.97 |
| production | shared | 4 | 4 | 60.833 | 0.08942 | 2.110× | 0.293 | 2.17 |
| production | shared | 6 | 4 | 54.264 | 0.07977 | 2.366× | 0.433 | 2.58 |
| candidate | sequential | 1 | 1 | 73.792 | 0.1085 | 1.740× | 0.048 | 1.96 |
| candidate | sequential | 1 | 2 | 70.493 | 0.1036 | 1.821× | 0.096 | 1.96 |
| candidate | sequential | 1 | 4 | 46.674 | 0.06861 | 2.750× | 0.206 | 1.97 |
| candidate | sequential | 1 | 8 | 37.161 | 0.05462 | 3.455× | 0.423 | 1.97 |
| candidate | shared | 4 | 4 | 17.925 | 0.02635 | 7.162× | 0.432 | 2.00 |
| candidate | shared | 6 | 4 | 14.807 | 0.02177 | 8.670× | 0.531 | 2.01 |
| candidate | shared | 8 | 4 | 13.099 | 0.01926 | 9.800× | 0.612 | 2.08 |

The synthetic sequential candidate T=8 row is faster than T=4, but it does not substitute for throughput/quality validation on real speech. The complete synthetic matrix is in [`synthetic-sweeps.json`](../benchmarks/speech_throughput/results/synthetic-sweeps.json).

### Full-installation runs and identity evidence

Four full-run aggregate rows cover 14,380 clips and 38,105.991 audio seconds. The two candidate rows use candidate preparation. They compare against the production sequential baseline:

| Preparation / mode | N × T | Wall s | RTF | Speedup | CPU | Peak GiB | Identity vs baseline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| production sequential | 1 × 4 | 7,418.984 | 0.1947 | 1.000× | 0.119 | 2.23 | baseline |
| production processes | 6 × 2 | 2,791.814 | 0.07326 | 2.657× | 0.383 | 11.73 | 14,380/14,380 assessments, words, and byte-identical timings |
| candidate shared | 12 × 4 | 623.352 | 0.01636 | 11.902× | 0.881 | 3.09 | 14,380/14,380 assessments, words, and byte-identical timings |
| candidate shared | 8 × 2 | 838.336 | 0.02200 | 8.850× | 0.485 | 2.73 | 14,380/14,380 assessments, words, and byte-identical timings |

These are tested-run identity comparisons, not accuracy assessments or proof about all inputs. Production processes were 2.657× faster than the production sequential baseline but required 11.73 GiB. Candidate shared mode at 12×4 was 11.902× faster with 3.09 GiB; the 8×2 case used 2.73 GiB at 8.850×. The measured shared candidate retained full-run output identity, despite the candidate's separate preparation-identity issue discussed below.

The full-run production sequential time is 7,418.984 s, about 2 h 4 min, versus the separate Issue #79 report of about 1 h 45 min for the installation validation. These are different runs, and identical page-cache/measurement conditions are not established. The difference is real in the recorded reports; its cause is not established.

### Preparation-only scaling

Separate preparation-only scaling records bit-identical prepared arrays in all tested sample configurations. On the 600-clip real sample, production sequential preparation took 186.9 s; the best measured thread-pool case took 102.9 s (8 workers), and the best process-pool case 99.6 s (8 workers). The 40-clip synthetic scaling sample's 8-process case was about 2.05× its sequential preparation time. Process timings include startup, I/O, and output transfer. These runs do not qualify whole-job source-I/O capacity, cancellation, or safe production concurrency. See [`prepare-scaling-real.json`](../benchmarks/speech_throughput/results/prepare-scaling-real.json) and [`prepare-scaling-synthetic.json`](../benchmarks/speech_throughput/results/prepare-scaling-synthetic.json).

### Candidate resampler: numerical identity and invalidation

The phase-table candidate measured roughly 13–15× less resampling time per audio second on most sufficiently long, non-16-kHz sample-rate cases. The retained real sample measurements were bit-identical for all 600 clips: 48000 Hz (595 clips across buckets), 44100 Hz (one), and 24000 Hz (four). This result is sampled evidence, not proof for every PCM input.

The synthetic-noise matrix contains 30 rate/duration pairs (six durations at each of 16000, 22050, 24000, 44100, and 48000 Hz). 23/30 pairs were bit-identical; 7/30 were not:

| Source rate | Non-identical noise durations | Count | Maximum observed absolute float32 difference |
| ---: | --- | ---: | ---: |
| 22050 Hz | 3 s, 10 s, 25 s | 3/6 | 1.49011612e-8 |
| 44100 Hz | 1 s, 3 s, 10 s, 25 s | 4/6 | 1.49011612e-8 |
| 16000, 24000, 48000 Hz | none | 0/18 | 0 |

All seven differences are numerically small, but nonzero and therefore not bit-identical. For this candidate, the full 14,380-clip downstream run still matched the production baseline's assessments, words, and byte-identical timings for every clip. That demonstrates downstream identity on that tested population, not numerical identity of prepared samples or universal equivalence. The synthetic resampler run used 40 inputs, of which 30 form the described rate/duration noise matrix and ten are sample-corpus cases. Result details are in [`resample-candidate-real.json`](../benchmarks/speech_throughput/results/resample-candidate-real.json) and [`resample-candidate-synthetic.json`](../benchmarks/speech_throughput/results/resample-candidate-synthetic.json).

Adopting this candidate is a separate maintainer decision about [`PREPARATION_IDENTITY`](../src/muteinous/core/audio/resample.py) and the [bounded analysis and validity contract](speech-recognition.md#bounded-analysis-and-validity), not a prerequisite for choosing concurrency option A or B. A different preparation method/version must change preparation identity and the canonical analysis signature. Under [Issue #55](https://github.com/heaje/muteinous/issues/55) and its [persisted-result reuse contract](scanning.md#explicit-persistence-and-restart-55), plus [D46](architecture/decisions.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity) and [D50](architecture/decisions.md#d50--reuse-speech-analysis-across-equivalent-cpugpu-execution), a signature change invalidates reuse of stored speech-analysis results and requires reanalysis where eligible. Sampling cannot prove an “equivalent-by-construction” alternative for all inputs; a candidate that is not actually equivalent must not be passed off as a transparent optimization.

### Batching and alignment exploration

Batching remains a negative result, not a recommended design. In the 64-clip real exploratory recognition sample, batch size one preserved transcript and token identity for 64/64 clips; larger batch sizes reduced token identity substantially and changed token timestamps. Synthetic exploratory batching also did not uniformly retain token identity. Padded alignment changed output for many clips. These are exploratory harness paths, not production semantics; cancellation and failure behavior are not established by those runs. See [`batching-real.json`](../benchmarks/speech_throughput/results/batching-real.json) and [`batching-synthetic.json`](../benchmarks/speech_throughput/results/batching-synthetic.json).

## Design options and shared-state review

### Option A — separate pipeline per worker

Each worker owns its own recognizer and aligner/session. This is the simplest isolation model and minimizes dependence on cross-call provider thread safety. The measured single-pipeline working set is about 1.5–1.6 GiB in the real candidate and production-process sweeps; six to eight separate pipelines approach 9–12 GiB. On the production-preparation real sample, separate pipeline modes reached 2.686× at best, with 9.19 GiB peak at six processes; the eight-worker variants were around 2.4–2.5× and 11.3–12.2 GiB. Option A trades straightforward isolation for duplicated model/runtime memory and a low practical concurrency ceiling.

### Option B — one shared recognizer and aligner, with bounded worker threads

Shared-pipeline runs offer similar or better throughput at a small fraction of separate-pipeline memory in the candidate sweeps. Candidate shared N=8,T=2 used 1.81–1.84 GiB and reached RTF 0.02139–0.02165, while separate processes at N=8,T=2 used about 11.5 GiB. Candidate shared N=12,T=4 used about 2.05 GiB at RTF 0.01594; production-preparation shared N=8,T=4 used 2.62 GiB. Full candidate shared runs peaked at 2.73–3.09 GiB versus 11.73 GiB for six separate production pipelines. These observed memory differences range by comparison; avoid claiming a fixed multiplier.

The provider evidence is encouraging but not a substitute for code/runtime qualification. The [sherpa-onnx maintainer response in Discussion #980](https://github.com/k2-fsa/sherpa-onnx/discussions/980#discussioncomment-9686143) says an online recognizer may be used concurrently with distinct streams, while each `OnlineStream` is not thread-safe, and reports CPU ONNX Runtime sessions as thread-safe with concurrent calls running independently. Separately, the upstream [offline parallel example](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/csrc/sherpa-onnx-offline-parallel.cc) constructs one `OfflineRecognizer` and launches `nj` threads that each call `CreateStream()` and `DecodeStreams()` on that recognizer with their own streams. A source comment in the [Qwen3-ASR offline implementation](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/csrc/offline-recognizer-qwen3-asr-impl.h) says “DecodeStreams() may be called concurrently from multiple threads on the same recognizer instance (see sherpa-onnx-offline-parallel.cc)”; that comment concerns that implementation's guard for a shared RNG. Together these are evidence that concurrent `DecodeStreams()` calls on one offline recognizer are an intended usage pattern, not a guarantee for the Parakeet/NeMo-transducer implementation. This upstream example and discussion evidence is not a formal API guarantee for pinned sherpa-onnx 2.0.3 or this application; the controlled contract test must still exercise the deployed combination.

Concrete wrapper state in the current code:

| Wrapper | Shared instance state | Per-call state and mutation | Review finding |
| --- | --- | --- | --- |
| [`ParakeetRecognizer`](../src/muteinous/infrastructure/inference/parakeet.py) | `self.recognizer` and immutable-by-convention `self.identity` | `recognize()` creates a new stream per call; converted waveform and transcript are local. It calls shared `recognizer.decode_stream(stream)` on that distinct stream. No Python-side scratch buffer or config mutation is present. | No visible mutable Python scratch state. Upstream's offline parallel example and Qwen3-ASR source comment support concurrent `DecodeStreams()` on one offline recognizer as an intended usage pattern, but the comment concerns Qwen3-ASR's shared-RNG guard and is not a guarantee for Parakeet/NeMo-transducer; the pinned-version controlled contract test remains required. |
| [`Wav2Vec2Aligner`](../src/muteinous/infrastructure/inference/wav2vec2.py) | `self.session`, vocabulary/token maps, blank ID, input name, and identity | `_emissions`, `align`, and `forced_align` allocate local arrays/lists (`values`, normalized audio, logits/pieces, score/backpointer/candidate arrays, token sequences, timings). No shared scratch arrays, cache writes, or per-call session/config mutation are visible. | The session is the only material shared native object. The current provider is CPU ONNX Runtime; upstream reports CPU sessions thread-safe, but exact deployed-version behavior still requires a controlled concurrent-call contract test. |

No mutable per-call configuration, shared output buffer, or wrapper-owned scratch array was found in these two files. The inference methods do not mutate the stored identity/configuration fields. This source review does not prove native library safety, simultaneous session-run behavior under load, or cancellation safety while a native call is in progress. D90 requires hard provider/session/model-instance safety limits regardless of user-configured performance limits.

**Recommendation: option B conditionally**, after maintainers approve a design, the relevant sherpa offline recognizer and CPU ONNX Runtime session behavior is verified for the pinned versions, and controlled fakes exercise concurrent calls/results/errors/cancellation. Keep distinct per-call streams and local audio/results; do not concurrently use a single stream. If that review finds shared mutable state or cannot establish safety, option A is the fallback and should be the effective default until fixed, with explicit memory admission because 6–8 independent pipelines used approximately 9–12 GiB in these measurements.

### Option C — candidate preparation/resampler (independent axis)

Option C can multiply with either A or B: faster preparation reduces the serial work left in each clip, while concurrency can overlap remaining per-clip work. The candidate's sample and full-run speedups are large, but numerical identity is not universal in the sampled synthetic matrix. Treat this as a separate preparation-quality and persistence-invalidation decision, not as an automatic complement to shared inference. No production combination of option C with A or B is adopted.

## Proposed worker, thread, and memory policy under D90

This section is a starting proposal for maintainer review, not a decision. [D90](architecture/decisions.md#d90--use-one-time-hardware-informed-concurrency-defaults-with-independent-provider-safety-constraints) calls for conservative one-time hardware-informed defaults and independently enforced provider safety. Do not continuously monitor utilization, dynamically tune, or claim these sample measurements constitute a hardware detector.

### CPU-budget starting point

Recommend initially targeting an effective busy-CPU fraction near **f = 0.5** of detected logical capacity **C**, subject to a hard shared resource limit and the chosen memory cap. Set intra-op threads **T=2** as a starting shape, and estimate the initial shared-worker limit near **N ≈ C/3**, then clamp it by `floor(f × C / T)`, provider safety, available memory, and the globally shared CPU/speech capacities. On the 24-logical-CPU sample, shared candidate N=8,T=2 used 45.4% CPU and RTF 0.02165; N=12,T=2 used 64.6% and RTF 0.01751. Thus N≈C/3 is supported as a useful first candidate for that specific machine, while a strict f=0.5 cap would instead limit N to 6 at T=2; the maintainer must choose which tradeoff governs.

| Detected logical capacity C | Proposed T | Initial N≈C/3 | Strict f=0.5 cap at T=2 | Measured analogue |
| ---: | ---: | ---: | ---: | --- |
| 8 | 2 | 2 | 2 | extrapolation only; not measured on C=8 |
| 16 | 2 | 5 | 4 | extrapolation only; not measured on C=16 |
| 24 | 2 | 8 | 6 | sample N=8 used 45.4% CPU; N=6 used 36.4% |

N counts simultaneous clips/worker calls, not necessarily native threads. T is intra-op thread count per inference object. Runtime oversubscription, other queued jobs, SMT, and simultaneous application load may alter effective use. Count speech work against shared CPU and speech resources; if the scheduler cannot reserve all needed resources safely, it should wait or run fewer workers rather than exceed capacity. The model must not infer or change thread allocation on every job.

### Memory admission

For option B, propose a conservative initial estimate of **one shared model/runtime footprint of about 1.5–2.0 GiB plus 0.04–0.10 GiB per additional active worker**, then admit no more workers than both the CPU policy and available application memory budget allow. This variable-work allowance is derived from the candidate shared measurements: from N=1 at 1.49 GiB to N=24 at 2.47 GiB is about 0.043 GiB/worker on average; the observed per-worker increment is not guaranteed linear or a hard maximum. Option B's measured shared peaks span about 1.5–2.6 GiB in the real sweeps and 2.73–3.09 GiB in the full candidate runs.

For option A, budget approximately **N × 1.5–2.0 GiB** for separate pipelines as a conservative planning estimate, plus headroom for prepared audio, application memory, and native allocations. The sweep showed about 1.5–1.6 GiB for one real pipeline and about 9–12 GiB for six to eight pipelines. Both formulas are proposal estimates to validate; measured working set varies with preparation, model runtime, thread mode, sample, and native allocation. Available-memory policy, configuration ownership, and behavior when the budget cannot admit the next pipeline require maintainer decisions.

## Decision list for maintainer review

Each item gives a recommended answer and the measured consequence. None is already adopted.

1. **A vs B (separate pipelines or shared instances)?** Recommend B only after the concrete wrapper/native thread-safety review and controlled contract test. On the sample, shared execution kept memory near 1.7–2.6 GiB and candidate shared had roughly 1.8–2.2 GiB at N=8–16; separate pipelines grew toward 9–12 GiB at six to eight workers. If safety cannot be established, choose A with a stricter memory-limited worker cap; its measured throughput plateaus around 2.5–2.7× in production mode.
2. **Adopt the candidate resampler and change `PREPARATION_IDENTITY`?** Recommend defer pending numerical/quality approval and explicit D46/D50/#55 invalidation handling. It measured about 13–15× faster resampling on many relevant rates and full-run identity for the tested 14,380 clips, but 7/30 synthetic noise rate/duration cases were not bit-identical (up to 1.49011612e-8). A preparation-signature change invalidates reuse of stored results; sampling cannot prove equivalence for all inputs.
3. **What initial CPU-budget fraction and worker/thread policy?** Recommend consider f≈0.5, T=2, and N≈C/3 as an initial shared-mode candidate, with the strict `floor(f×C/T)` bound and maintainer-selected tradeoff. At C=24, N=8,T=2 used 45.4% CPU at RTF 0.02165; N=12,T=4 used 86.4% at RTF 0.01594. More busy CPU approached saturation, with diminishing efficiency. C=8 and C=16 table values are extrapolations, not measured defaults.
4. **What memory budget/admission rule?** Recommend one shared footprint plus a conservative per-worker allowance for B, or N times pipeline footprint for A, each with headroom; refuse to exceed a confirmed budget. The observed shared wide sweep rose only from 1.49 GiB at N=1 to 2.47 GiB at N=24; separate production pipelines reached 9.19 GiB at six and 12.18 GiB at eight. Validate peak memory across representative concurrent jobs before choosing a product budget.
5. **Should speech reserve `source-io`?** Recommend decide explicitly rather than assume read cost is negligible. Warm read/verify was about 0.25% of the profile and around 1 ms/clip; cold cache, contention, spinning/slow storage, and concurrent source reads were not measured. The current speech plan does not reserve `source-io` (see [current coordinator contract](speech-recognition.md#scheduled-speech-analysis-job)).
6. **Is cold-cache measurement required before defaults?** Recommend yes before setting broadly applicable source-I/O or end-to-end defaults, particularly if speech does not reserve `source-io`. Current warm/uncontrolled measurements cannot bound cold storage behavior; repeatable cold-cache measurements are not available in retained results.
7. **Accept shared-pipeline thread safety as an engineering assumption?** Recommend no implicit blanket assumption. Accept B only after reviewing pinned sherpa-onnx offline recognizer and CPU ONNX Runtime behavior, adding controlled fake-based concurrency/cancellation/result tests, and establishing the physical-call safety/cancellation rule. The offline parallel example and Qwen3-ASR comment show concurrent `DecodeStreams()` is an intended pattern, but do not formally guarantee safety for this Parakeet/NeMo-transducer wrapper on pinned sherpa-onnx 2.0.3.

## Limitations and unverified claims

- **Single machine:** one Windows host, 24 logical CPUs, 12 physical cores, and 31.6 GiB RAM. No measurements on Linux or macOS and no evidence for all supported CPUs.
- **Warm/uncontrolled cache:** page-cache conditions were not controlled. There is no cold-cache measurement.
- **Population differences:** real 600-clip sample, synthetic 200-clip SAPI sweep, 40-input resampler synthetic run, and 14,380-clip full run are different populations and should not be cross-compared as repetitions.
- **Identity is not accuracy:** byte-identical outputs show agreement with the chosen baseline, not correct recognition or human-verified timings. No natural-speech accuracy conclusion follows from synthetic or aggregate identity.
- **600-sample identity counters unavailable:** retained sweep aggregates give assessment-kind counts and no failures but do not retain per-clip transcript/timing identity counters; do not infer full output identity from these fields alone. The full-run result does include explicit counts for all three output identities.
- **Baseline gap:** this baseline is about 2 h 4 min; the separate #79 observation is about 1 h 45 min. Same setup/cache is not established and the cause is unknown.
- **Memory-bandwidth explanation:** contention or memory bandwidth may explain diminishing scaling, but this is a **hypothesis**, not established by a bandwidth measurement.
- **SMT not isolated:** the machine had 12 physical and 24 logical CPUs; experiments did not isolate physical-core scheduling from simultaneous multithreading.
- **No concurrent application load:** utilization and throughput were measured without a controlled competing application workload.
- **Thread-safety evidence level:** wrapper source review found no mutable per-call Python state in Parakeet or wav2vec2; the offline parallel example and Qwen3-ASR comment establish an intended concurrent `DecodeStreams()` pattern, not a formal guarantee for Parakeet/NeMo-transducer on pinned sherpa-onnx 2.0.3, so the controlled contract test remains necessary.
- **No production concurrency implementation:** coordinator cancellation, queue resource acquisition, ordered publication, per-clip failure isolation, memory admission, and source-I/O limits have not been validated under parallel execution.
- **Candidate numerical generality:** bit-identical results on the 600-clip real sample and 14,380-clip downstream full run do not prove equivalence for every supported PCM format/rate/duration.
- **Resampler accuracy:** no human quality review of candidate-specific numerical differences is in the retained aggregates.
- **Synthetic timings:** SAPI-generated speech is not natural game audio and its audio/reference boundaries do not establish general recognition quality.

## Evidence provenance

| Headline number or claim | Retained source |
| --- | --- |
| Real and synthetic production/candidate thread and worker sweeps; wall, RTF, speedup, CPU, peak GiB | [`real-sweeps.json`](../benchmarks/speech_throughput/results/real-sweeps.json), [`synthetic-sweeps.json`](../benchmarks/speech_throughput/results/synthetic-sweeps.json) |
| Full-installation 14,380-clip runs and assessment/word/timing identity counts | [`real-full-runs.json`](../benchmarks/speech_throughput/results/real-full-runs.json) |
| Real/synthetic stage profile, duration buckets, 600-clip cross-check, 300-clip attribution | [`profile-real.json`](../benchmarks/speech_throughput/results/profile-real.json), [`profile-synthetic.json`](../benchmarks/speech_throughput/results/profile-synthetic.json) |
| Preparation-only scaling | [`prepare-scaling-real.json`](../benchmarks/speech_throughput/results/prepare-scaling-real.json), [`prepare-scaling-synthetic.json`](../benchmarks/speech_throughput/results/prepare-scaling-synthetic.json) |
| Candidate resampling speed, bit identity, float32 difference, downstream full run | [`resample-candidate-real.json`](../benchmarks/speech_throughput/results/resample-candidate-real.json), [`resample-candidate-synthetic.json`](../benchmarks/speech_throughput/results/resample-candidate-synthetic.json) |
| Exploratory recognition batching/alignment comparisons | [`batching-real.json`](../benchmarks/speech_throughput/results/batching-real.json), [`batching-synthetic.json`](../benchmarks/speech_throughput/results/batching-synthetic.json) |
| Machine/package context and OS family | [`environment.json`](../benchmarks/speech_throughput/results/environment.json) |
| Separate earlier ~1 h 45 min real validation | [WAV scanning evidence for #79](wav-scanning.md#real-installation-validation-2026-11-30-local-only) |

## Current contract and verification boundary

The current coordinator contract remains in [Scheduled speech-analysis job](speech-recognition.md#scheduled-speech-analysis-job). The representative real WAV result and prior sequential-throughput observation remain in [WAV scanning](wav-scanning.md#real-installation-validation-2026-11-30-local-only). The existing D87–D90 queue/resource principles and [approved Issue #54 design](architecture/decisions.md#approved-issue-54-implementation-decisions-2026-11-29) remain unchanged. This report does not amend architecture decisions or authorize implementation.

No implementation is included here. Before production use of bounded clip concurrency, the maintainers must choose between A/B, approve D90 defaults/memory policy, define shared resource interaction and cancellation semantics, test failure isolation/order/no-partial-publication, and qualify representative memory and provider safety. Any adoption of option C separately changes preparation identity and stored-result reuse validity.

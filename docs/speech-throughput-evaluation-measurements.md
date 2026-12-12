# Speech-throughput evaluation and proposal — Issue #82 — measurements

[Parent record and current limitations](speech-throughput-evaluation.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

These are historical benchmark-harness aggregates, not measurements of the PR #119 implementation. See [methods and privacy](speech-throughput-evaluation-methods-provenance.md#scope-methods-and-privacy) and the [parent report](speech-throughput-evaluation.md) for current limits. Do not add installation names, audio paths, identifiers, transcripts or per-clip output. The current worker/thread defaults and audio-in-flight cap are governed by the [2026-12-08 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default).

## Measurements

### Cold-cache measurement

The valid cold windows purged the standby list after the scan and clip selection,
then began measuring after pipeline setup and worker warm-up. Both runs required
the `--purge-after-scan` construction and recorded successful purge evidence;
purging after scan and before the measured window aborts on failure. The recorded
start-of-window standby sizes (1.01 GiB for the 600-clip run and 1.00 GiB for
the full run) are consistent with models/libraries only: the pinned model files
total about 0.97 GiB ([model artifact sizes](speech-recognition.md#pinned-model-artifacts-and-provenance)).
The threshold `standby_at_start < 0.5 * selected_audio + 2 GiB` is only a
plausibility bound, not evidence that audio was cold. For the 600-clip selection
(0.18 GiB audio), its approximately 2.09 GiB threshold cannot distinguish warm
from cold audio. For the full run, the approximately 4.11 GiB threshold is
informative only roughly against 4.22 GiB selected audio. The production
sequential 600-clip run used the same preparation and sample as its warm
reference. The full candidate run used the candidate preparation and was
compared both with the warm candidate run and with the warm production baseline.
Identity uses the streamed comparison of assessment, words, and exact word
timings; it is output identity for these measured clips, not an accuracy claim.

| Run | Cache state | Wall s | RTF | Peak working set GiB | vs warm reference | Identity |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Production sequential, 600 clips, T=4 | Valid cold window | 288.735 | 0.1790 | 1.58 | 0.985× (warm 293.139 s) | 600/600 assessments, words, and byte-identical timings |
| Candidate shared, 14,380 clips, N=12,T=4 | Valid cold window | 611.399 | 0.01604 | 3.13 | 0.981× (warm candidate 623.352 s) | 14,380/14,380 assessments, words, and byte-identical timings; same result against warm production baseline |

The observed cold wall times were lower, but with only one run each and no
cold spread estimate, these results do not establish that cold-cache runs are
faster or meaningfully different from warm runs. The full candidate run's
`read_verify` stage busy time was 98.257 s versus 87.412 s warm (the raw stage
busy total is published in `cold-cache.json`; the warm `read_verify` stage is
87.412 s). The cold read probes
each covered 100 files and about 30 MB: first reads were about 30% slower than
the immediately repeated reads (first/second duration ratios 1.31 and 1.29),
with measured single-thread first-read rates of about 870 and 855 MB/s. At
those probe rates, reading the selected full-run audio volume (about 4.53 GB,
4.22 GiB) would take about 5 s. This is an extrapolation from small probes, not a
measurement of a separate full-installation read pass.

The first pair of runs labelled “cold” purged before the sweep, so the
production scan re-warmed the audio; they measured cold models but warm audio.
They are superseded by the valid runs above. The harness ordering was fixed
with `--purge-after-scan`, and `cold_window_valid` distinguishes those earlier
runs. The superseded results and purge/read probe aggregates remain separately
identified in [`cold-cache.json`](../benchmarks/speech_throughput/results/cold-cache.json).

Cold-cache limitations are material: storage type was not recorded; observed
first-read rates were about 855–870 MB/s. There was one run per configuration
with no repetition or spread estimate, and workers all pre-warmed the same first
three selected clips, at most three distinct clips total, before the measured
barrier. These data do not cover a slow HDD or network share. The full cold run still used all CPUs
(about 88% machine CPU utilisation), so it was not a source-read-only timing.

### Stage profile, preparation cost, and coordinator cross-check

The real profile covered 600 clips and 1,613.184 audio seconds:

| Stage | Aggregate seconds | Share of harness stage sum |
| --- | ---: | ---: |
| Source read and verification | 0.753 | about 0.25% |
| Preparation (decode, convert, mono mix, resample) | 208.470 | about 68.0% |
| Recognition | 58.959 | about 19.2% |
| Alignment | 38.228 | about 12.5% |
| Other measured work | 0.041 | less than 0.1% |

Warm-cache source read/verification was about 1 ms per clip and 0.25% of measured harness time. The cold probes suggest an approximately 5 s read for the selected full-run audio at the probed single-thread rate on this disk, but do not establish behavior on slower storage. Preparation is the dominant measured stage. Across the populated real duration buckets, the reported preparation slope was 0.12748–0.13317 seconds per audio second (approximately 0.13 s/audio-second) for clips under 1 s, 1–3 s, and 3–10 s. The bucketed profile does not establish a universal absence of fixed costs: its `fixed_overhead_seconds` fields are 0.131, 0.304, and 0.359 respectively. Thus the near-constant per-audio-second slope is supported; a categorical “no fixed per-clip component” claim is not verifiable from these retained aggregates.

The one 600-clip coordinator cross-check showed job wall time about 9% slower than the harness loop after pipeline construction was accounted for. A later, dedicated 300-clip overhead-attribution run showed no separate per-clip overhead distinguishable in that comparison: normal job wall time was close to the measured harness stage sum (indeed, the stage sum was slightly longer). The cause of the first cross-check gap is unexplained. The current evidence therefore identifies no separate, repeatable per-clip overhead target apart from preparation and the ordinary measured stages; small differences should be interpreted against the repeated-run spread described in Limitations.

The synthetic 320-clip profile (a different job-cross-check population) reported preparation 125.55 s (64.30%), recognition 38.85 s (19.90%), alignment 30.43 s (15.59%), and read/verify 0.41 s (0.21%). Do not compare its totals directly with the real profile or with the 200-clip synthetic sweep.

### Production preparation: sequential threads-per-pipeline sweep

These rows use production preparation and one pipeline. Speedup is relative to sequential T=4. The synthetic column is a compact same-configuration comparison; it is a separate 200-clip SAPI workload. All 200-clip synthetic sweep rows share the same full-precision harness run digest (`9c62491304f7`).

| T | Real wall s | Real RTF | Real speedup | Real CPU | Real peak GiB | Synthetic wall s | Synthetic RTF | Synthetic speedup | Synthetic CPU | Synthetic peak GiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 352.380 | 0.2184 | 0.832× | 0.053 | 1.57 | 155.194 | 0.2281 | 0.827× | 0.052 | 1.96 |
| 2 | 331.085 | 0.2052 | 0.885× | 0.078 | 1.58 | 144.243 | 0.2120 | 0.890× | 0.075 | 1.96 |
| 4 | 293.139 | 0.1817 | 1.000× | 0.121 | 1.58 | 128.375 | 0.1887 | 1.000× | 0.113 | 1.97 |
| 8 | 276.774 | 0.1716 | 1.059× | 0.200 | 1.58 | 119.073 | 0.1750 | 1.078× | 0.173 | 1.93 |
| 16 | 299.081 | 0.1854 | 0.980× | 0.346 | 1.59 | 123.476 | 0.1815 | 1.040× | 0.292 | 1.98 |

T=8 modestly improved the sequential real and synthetic runs; T=16 regressed in wall time despite higher CPU utilisation. More threads per single pipeline alone do not explain the largest measured gain.

### Production-preparation concurrency on the real 600-clip sample

Each row is one retained mode/worker/thread configuration. “Threads” and “processes” use separate pipelines; “shared” uses one shared inference pipeline with concurrent clip workers. The speedup denominator is the production sequential T=4 result (293.139 s). This table covers N=1,2,4,6,8 for threads and processes, and N=2,4,8 for shared, each at T=1,2,4; N=3 rows also exist in the JSON. The full rows are in [`real-sweeps.json`](../benchmarks/speech_throughput/results/real-sweeps.json). All completed real sweep rows share the same full-precision harness run digest (`05634cb8d925`) across modes, thread/worker counts, and preparation configurations. This is identity evidence from the harness's own digest, not an accuracy statement.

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

Production-preparation throughput plateaus around 2.5–2.7× on this workload: processes peak at 2.686× with six workers, then regress at eight; shared reaches 2.327× at eight while using far less memory. Separate pipelines cost about 1.5–1.6 GiB each in the small-worker rows and rise to 9.19–12.19 GiB at six to eight workers. Shared execution is about 1.75–2.62 GiB total in the shown range. In this table the peak-memory gap at eight workers is roughly 4.6× (12.18 versus 2.62 GiB); the full-run comparison below shows a gap of about 3.8× (11.73 versus 3.09 GiB). The roughly 6× gap is the N=8,T=2 candidate comparison (11.50 versus 1.84 GiB). “6–8×” is not a universal ratio across every row.

All completed configurations show no failures and the same 513 recognized / 87 no-speech assessment split. The harness labels these values GB: for threads/processes, workers × 2.6 GB + 1 GB; for shared mode, 2.6 GB + 1 GB + workers × intra-op threads × 0.1 GB. Four candidate-process configurations in each population (N=10 and N=12 at T=1 and T=2; eight rows total) were genuinely refused by the process projection against the 24 GB limit: 27.0 GB for N=10 and 32.2 GB for N=12. They have zero clips and were not run. These process-row cause strings are not retained in the results; the projections follow from the stated formula. Earlier harness versions projected shared mode incorrectly as N separate pipelines, using the same arithmetic as for separate pipelines; this harness bug was fixed before the shared-wide sweep. In the first candidate sweep, that earlier projection refused real shared N=10 and N=12 at T=1 and T=2; all four cells were subsequently re-run and completed in the shared-wide sweep, so the superseded refusals are not published. The same four shared candidate cells (N=10,12 × T=1,2) were refused in the synthetic population by that superseded projection and were not re-run. Their published cause strings reflect the superseded 27.0 GB (N=10) and 32.2 GB (N=12) projections. Under the corrected shared formula, their projections are 4.6, 5.6, 4.8, and 6.0 GB respectively (N=10,T=1; N=10,T=2; N=12,T=1; N=12,T=2), all below the 24 GB limit: these cells are unmeasured, not infeasible. All completed rows across production and candidate preparation and all modes share the harness run digest `05634cb8d925`. This is identity evidence from the harness's hash over full-precision per-clip results across completed configurations; per-clip counters are not retained for these sweeps, and the digest is the harness's own rather than an independent identity check. The separate 14,380-clip full-run identity comparison below retains explicit counts.

### Candidate preparation: sequential thread sweep and shared-wide sweep

The resampling implementation used here is benchmark-only. Sequential candidate-preparation rows:

| T | Wall s | RTF | Speedup vs production sequential T=4 | CPU | Peak GiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 174.740 | 0.1083 | 1.678× | 0.048 | 1.49 |
| 2 | 166.159 | 0.1030 | 1.764× | 0.101 | 1.49 |
| 4 | 114.156 | 0.07076 | 2.568× | 0.228 | 1.50 |
| 8 | 96.794 | 0.06000 | 3.028× | 0.466 | 1.49 |

The shared-wide candidate sweep is shown below. Values are for the 600-clip real sample; full rows and other modes are in [`real-sweeps.json`](../benchmarks/speech_throughput/results/real-sweeps.json). Candidate shared N=8,T=1/2/4 was run twice, once in the candidate concurrency preset and once in the shared-wide preset; both runs are retained. Tables throughout this report show the later shared-wide run. The retained wide grid includes T=1–4 for N=8,10,12,16, and T=1–2 for N=24; N=24,T=3/4 are absent because the preset requires workers × threads ≤64, not because those runs failed. The primary link is the machine-readable result file; the result directory also retains a [compact Markdown full grid](../benchmarks/speech_throughput/results/real-sweeps.md).

| N | T | Wall s | RTF | Speedup vs production sequential T=4 | CPU | Peak GiB | Efficiency |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 1 | 39.731 | 0.02463 | 7.378× | 0.334 | 1.93 | 5.06 |
| 8 | 2 | 34.506 | 0.02139 | 8.495× | 0.470 | 1.84 | 4.14 |
| 8 | 3 | 31.163 | 0.01932 | 9.407× | 0.571 | 1.87 | 3.78 |
| 8 | 4 | 28.646 | 0.01776 | 10.233× | 0.693 | 1.91 | 3.39 |
| 10 | 1 | 34.596 | 0.02145 | 8.473× | 0.413 | 2.02 | 4.70 |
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

Synthetic results are 200 SAPI clips (680.294 audio seconds), not natural speech and not a hardware-independent proxy. All completed synthetic sweep rows share harness run digest `9c62491304f7`, the harness's hash over full-precision per-clip results across completed configurations; it is the harness's own identity evidence. Production sequential thread rows are in the previous comparison table. The following representative production shared and candidate shared rows show the same diminishing returns, with the candidate reducing preparation time:

| Preparation | Mode | N | T | Wall s | RTF | Speedup vs production sequential T=4 | CPU | Peak GiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| production | shared | 2 | 2 | 93.799 | 0.1379 | 1.369× | 0.125 | 1.97 |
| production | shared | 4 | 4 | 60.833 | 0.08942 | 2.110× | 0.293 | 2.17 |
| production | shared | 8 | 4 | 54.264 | 0.07977 | 2.366× | 0.433 | 2.58 |
| candidate | sequential | 1 | 1 | 73.792 | 0.1085 | 1.740× | 0.048 | 1.96 |
| candidate | sequential | 1 | 2 | 70.493 | 0.1036 | 1.821× | 0.096 | 1.96 |
| candidate | sequential | 1 | 4 | 46.674 | 0.06861 | 2.750× | 0.206 | 1.97 |
| candidate | sequential | 1 | 8 | 37.161 | 0.05462 | 3.455× | 0.423 | 1.97 |
| candidate | shared | 4 | 4 | 17.925 | 0.02635 | 7.162× | 0.432 | 2.00 |
| candidate | shared | 6 | 4 | 14.807 | 0.02177 | 8.670× | 0.531 | 2.01 |
| candidate | shared | 8 | 4 | 13.099 | 0.01926 | 9.800× | 0.612 | 2.08 |

The synthetic sequential candidate T=8 row is faster than T=4, but it does not substitute for throughput/quality validation on real speech. The complete synthetic matrix is in [`synthetic-sweeps.json`](../benchmarks/speech_throughput/results/synthetic-sweeps.json).

### Full-installation runs and identity evidence

Four full-run aggregate rows cover 14,380 clips and 38,105.991 audio seconds. The two candidate rows use candidate preparation. Identity comparisons use the harness sequential baseline (production preparation, four threads), not the production job:

| Preparation / mode | N × T | Wall s | RTF | Speedup | CPU | Peak GiB | Identity vs harness sequential baseline |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| production sequential | 1 × 4 | 7,418.984 | 0.1947 | 1.000× | 0.119 | 2.23 | baseline |
| production processes | 6 × 2 | 2,791.814 | 0.07326 | 2.657× | 0.383 | 11.73 | 14,380/14,380 assessments, words, and byte-identical timings |
| candidate shared | 12 × 4 | 623.352 | 0.01636 | 11.902× | 0.881 | 3.09 | 14,380/14,380 assessments, words, and byte-identical timings |
| candidate shared | 8 × 2 | 838.336 | 0.02200 | 8.850× | 0.485 | 2.73 | 14,380/14,380 assessments, words, and byte-identical timings |

These are tested-run identity comparisons, not accuracy assessments or proof about all inputs. The identity baseline is the harness sequential run (production preparation, four threads), not the production job. Production processes were 2.657× faster than the harness sequential baseline but required 11.73 GiB. Candidate shared mode at 12×4 was 11.902× faster with 3.09 GiB; the 8×2 case used 2.73 GiB at 8.850×. The measured shared candidate retained full-run output identity, despite the candidate's separate preparation-identity issue discussed below.

The full-run production sequential time is 7,418.984 s, about 2 h 4 min, versus the separate Issue #79 report of about 1 h 45 min for the installation validation. These are different runs, and identical page-cache/measurement conditions are not established. The difference is real in the recorded reports; its cause is unexplained. The maintainer chose not to investigate it; it does not change the conclusions here, whose speedups are relative to this harness's own baseline.

### Preparation-only scaling

Separate preparation-only scaling records bit-identical prepared arrays in all tested sample configurations. On the 600-clip real sample (1,613.184 audio seconds), production sequential preparation took 209.506 s; the best measured thread-pool case took 98.950 s (4 workers; 2.117×), and the best process-pool case took 92.962 s (4 workers; 2.254×). The 40-clip synthetic scaling sample (136.264 audio seconds) took 17.327 s sequentially; its best thread-pool case was 8.585 s (8 workers; 2.018×), and its best process-pool case was 8.627 s (8 workers; 2.008×). Process timings include startup, I/O, and output transfer. These runs do not qualify whole-job source-I/O capacity, cancellation, or safe production concurrency. See [`prepare-scaling-real.json`](../benchmarks/speech_throughput/results/prepare-scaling-real.json) and [`prepare-scaling-synthetic.json`](../benchmarks/speech_throughput/results/prepare-scaling-synthetic.json).

### Candidate resampler: numerical identity and invalidation

The phase-table candidate measured roughly 13–15× less resampling time per audio second on most sufficiently long, non-16-kHz sample-rate cases. The retained real sample measurements were bit-identical on the tested inputs for all 600 clips: 48000 Hz (595 clips across buckets), 44100 Hz (one), and 24000 Hz (four). This result is sampled evidence, not proof for every PCM input.

The synthetic resampler run contains 40 SAPI corpus clips plus a synthetic-noise matrix of 30 rate/duration pairs (six durations at each of 16000, 22050, 24000, 44100, and 48000 Hz). In the 40 corpus clips, 38 were bit-identical and two 22050 Hz clips were not: one in bucket `1_to_3s` with maximum absolute float32 difference 1.4551915228366852e-11, and one in `3_to_10s` with 4.656612873077393e-10. Separately, 23/30 noise-matrix pairs were bit-identical and 7/30 were not:

| Source rate | Non-identical noise durations | Count | Maximum observed absolute float32 difference |
| ---: | --- | ---: | ---: |
| 22050 Hz | 3 s, 10 s, 25 s | 3/6 | 1.49011612e-8 |
| 44100 Hz | 1 s, 3 s, 10 s, 25 s | 4/6 | 1.49011612e-8 |
| 16000, 24000, 48000 Hz | none | 0/18 | 0 |

All seven noise-matrix differences and both non-identical corpus cases are numerically small, but nonzero and therefore not bit-identical. For this candidate, the full 14,380-clip downstream run still matched the harness sequential baseline's assessments, words, and byte-identical timings for every clip. That demonstrates downstream identity on that tested population, not numerical identity of prepared samples or universal equivalence. The two resample-candidate result files have empty `downstream_identity`; the 14,380-clip comparison is retained in [`real-full-runs.json`](../benchmarks/speech_throughput/results/real-full-runs.json), and no 40-clip downstream comparison is retained. Result details are in [`resample-candidate-real.json`](../benchmarks/speech_throughput/results/resample-candidate-real.json) and [`resample-candidate-synthetic.json`](../benchmarks/speech_throughput/results/resample-candidate-synthetic.json).

The maintainer selected the candidate resampler at every rate with a new [`PREPARATION_IDENTITY`](../src/muteinous/core/audio/resample.py) version; see the [recorded decision](speech-throughput-evaluation.md#maintainer-decisions-recorded-2026-12-05) and [current implementation contract](speech-recognition.md#scheduled-speech-analysis-job). The preparation identity is part of the speech-analysis input signature under D46, so the change invalidates affected stored speech-analysis results; under [Issue #55's persisted-result reuse contract](scanning.md#explicit-persistence-and-restart-55), eligible speech analysis reruns once while the file scan remains valid. D50 permits reuse across minor numerical differences when the actual model and materially analysis-affecting inputs remain equivalent; it says materially different precision/configuration or analysis behavior must be considered for invalidation. The observed non-bit-identical preparation outputs support treating this as a materially different numerical result and bumping the D46 identity; D50 does not itself prescribe the version. The implementation-time version-bump text and D46/D50 reasoning remain follow-up work.

#### Why the candidate differs at 44.1 and 22.05 kHz

Production computes each tap distance as `positions - source`, with `positions = indices * down / up` in float64. Rounding error can therefore grow with the absolute output index. The candidate calculates weights per phase from small numbers, so its error does not grow with the output index. For tested rates with reduced `up` a power of two (48,000 → 1, 24,000 → 2, and 16,000 → 1), positions are exactly representable and the implementations are bit-identical. At 44,100 (`up=160`) and 22,050 Hz (`up=320`), they are not; these are the only rates with non-identical retained cases. In the tests below the candidate is closer to exact arithmetic, not asserted to be absolutely correct.

Distance-error measurements versus exact rational arithmetic (maximum absolute error across output indices 101, 5,001, 100,001, and 400,001):

| Source rate | Reduced up | Production max error | Candidate max error | Production/candidate max difference |
| ---: | ---: | ---: | ---: | ---: |
| 48,000 Hz | 1 | 0 | 0 | 0 |
| 24,000 Hz | 2 | 0 | 0 | 0 |
| 16,000 Hz | 1 | 0 | 0 | 0 |
| 44,100 Hz | 160 | 9.313225746154786e-11 | 2.2737367544323207e-14 | 9.313261273291573e-11 |
| 22,050 Hz | 320 | 4.656612873077393e-11 | 1.1368683772161604e-14 | 4.6566306366457866e-11 |

Seeded-noise comparisons, as the fraction of float32 output samples differing from production:

| Source rate | 0.2 s | 4.5 s | 25 s |
| ---: | ---: | ---: | ---: |
| 48,000 Hz | 0 | 0 | 0 |
| 24,000 Hz | 0 | 0 | 0 |
| 16,000 Hz | 0 | 0 | 0 |
| 44,100 Hz | 0 | 0.00019444444444444443 | 0.000955 |
| 22,050 Hz | 0 | 0.00020833333333333335 | 0.000955 |

Hybrid dispatch—candidate only for the tested bit-identical power-of-two-rate cases and production otherwise—was bit-identical to production in all 15/15 tested rate/duration cases by construction: it calls production code at 44.1 and 22.05 kHz. This confirms dispatch correctness at the power-of-two rates; it is not an independent equivalence result. That hybrid was considered and not chosen; the selected design uses the faster resampler at every rate with the new identity version.

### Batching and alignment exploration

Batching remains a negative result, not a recommended design. In the 64-clip real exploratory recognition sample, batch size one preserved transcript and token identity for 64/64 clips; larger batch sizes reduced token identity substantially and changed token timestamps. Synthetic exploratory batching also did not uniformly retain token identity. Padded alignment changed output for many clips. These are exploratory harness paths, not production semantics; cancellation and failure behavior are not established by those runs. See [`batching-real.json`](../benchmarks/speech_throughput/results/batching-real.json) and [`batching-synthetic.json`](../benchmarks/speech_throughput/results/batching-synthetic.json).


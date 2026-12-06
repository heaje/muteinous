# Speech-throughput evaluation and proposal — Issue #82

> **Later architecture amendment:** [Serial application job execution](architecture/decisions.md#amendment-2026-12-05-serial-application-job-execution) supersedes cross-job scheduling, weighted reservations and shared cross-job source-I/O slots described below. The cross-job descriptions in this report are historical research/design evidence, not the revised contract. The serial queue migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118); the in-job throughput changes and preparation activation remain pending.

**Status: evidence and decision record; nothing here implements the decisions in product code.** This document responds to [Issue #82](https://github.com/heaje/muteinous/issues/82) and contains aggregates only (wall time, RTF, CPU, peak memory, counts, and digests), published under the maintainer's authorization to publish aggregates from local real-installation measurements. No per-clip or identifying data is included. Do not add installation names, audio paths, identifiers, transcripts, or per-clip output.

## Executive summary

The current speech-analysis coordinator processes clips sequentially. Issue #82's retained experiment measured a 600-clip real sample (1,613.184 audio seconds) and a 200-clip synthetic sample, plus four full-installation aggregate runs (14,380 clips; 38,105.991 audio seconds). On the real sample, production preparation with one sequential pipeline took 293.139 s at T=4 (RTF 0.1817). Production shared-pipeline execution reached 2.327× versus that sequential T=4 baseline at N=8,T=4, peaking at 2.62 GiB. Separate production pipelines reached 2.686× at N=6,T=2, but peaked at 9.19 GiB. More workers did not provide sustained scaling.

With the benchmark-only candidate preparation, shared execution reached RTF 0.01594 at N=12,T=4 on the sample and had reached a similar RTF near 0.016 in the 14,380-clip full run. The full candidate shared run took 623.352 s (10.4 min), 11.902× faster than the harness sequential baseline (production preparation, four threads), with a 3.09 GiB peak working set and identical assessments, words, and byte-identical timings for all 14,380 compared clips. Under the decided one-`cpu`-slot-per-intra-op-thread unit, 12×4 requires 48 slots, so on this machine's 24-slot capacity the worker count would be reduced at submission to fit (N = min(cap, floor(cpu capacity / T))) and the reduction is shown on the job; it is an upper reference; the reachable default 8×2 (16 slots) measured 838.336 s, 8.850× versus the sequential baseline, and 2.73 GiB peak on the full installation. The cold-cache run was 12×4; 8×2 was not measured cold. A post-scan purge then produced a valid cold-window run at 611.399 s; this single run was not slower than the warm reference beyond what can be distinguished without repeat measurements. This is not current production behavior. The maintainer selected the candidate with a new preparation identity version; implementation and the resulting one-time speech-analysis invalidation remain pending.

The measured evidence makes shared model instances a serious design option, not something to rule out by assumption. Option B—one shared CPU recognizer and aligner with bounded per-clip workers—is supported: the wrapper review is complete with verdict “safe with conditions,” and the controlled concurrent-call test passed on this machine. The gate is met as evidence, not proof or a formal guarantee; approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result. Fall back to A if D90 serialized-call requirements or later evidence demand it. The maintainer also decided that one speech job uses N in-job workers while the `speech` capacity remains 1, and that each speech job reserves weighted `cpu` capacity plus one shared `source-io` slot. These coordinator decisions are future implementation work, not implemented behavior; the resampler decision is independent of concurrency.

## Maintainer decisions recorded (2026-12-05)

These are the maintainer's answers recorded in this document; the decision-log amendment (2026-12-05 entry) records the approved decisions. Nothing described here is implemented.

| Question | Decision | Consequence / follow-up |
| --- | --- | --- |
| Concurrency design | Option B: one shared recognizer/aligner with bounded worker threads, supported by the completed wrapper review (“safe with conditions”) and passed controlled concurrent-call test on this machine; the gate is met as evidence, not proof or a formal guarantee. Approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result. | Preserve the wrapper-review conditions below; fall back to A if D90 serialized-call requirements or later evidence demand it. The aligner error-handling fix is merged in [PR #114](https://github.com/heaje/muteinous/pull/114). |
| Resampler | Adopt the faster resampler with a new `PREPARATION_IDENTITY` version, using the fast path at every sample rate. | Stored speech results are invalidated and speech analysis (not the file scan) reruns once. The new preparation differs from version 1 only in float32 rounding at 44.1 and 22.05 kHz; it was bit-identical on tested inputs at 48, 24, and 16 kHz (the retained real sample contains no 16 kHz clips; that rate's evidence is synthetic noise). The hybrid alternative (fast table only where bit-identical by construction, old code elsewhere, no version bump) was considered and not chosen. Implementation requires its own approved version-bump text and the D46/D50 reasoning written down at implementation time. |
| Default CPU budget | About half the logical CPUs: 2 intra-op threads per worker and workers approximately logical CPUs ÷ 3. | User-configurable through D90's persisted, user-overridable defaults. Hard provider-safety constraints are not overridable. The settings UI remains open in D90 and outside #82. The “about half” budget states measured utilization (N=8,T=2 used 47% of the 24-logical-CPU machine); at that default, 16 of 24 `cpu` slots are reserved. |
| Memory policy | A configured worker-count cap derived once from detected RAM under D90, not a per-job RAM estimate. | Requires a D89 clarification at implementation time. See the [2026-12-06 amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation), approved and not implemented. |
| `source-io` | **Decided 2026-12-05:** one shared game-folder read limiter for every job that reads the game folder: scan, source verification, and speech analysis. Each speech job reserves one job-level `source-io` slot; default capacity 2 is unchanged. | One limiter and one user-facing setting are easier to maintain and understand. While a speech job holds a slot, only one scan/verification job can run alongside it; speech waits in queue if scans hold both slots. A job-level reservation does not bound reads among that speech job's workers. The direct mean `read_verify` busy/wall ratio (98.257 / 611.399) is about 0.16; peak concurrency was not measured, and `read_verify` includes CPU hashing, so this is an upper-ish bound on disk occupancy. The stronger argument is about 5 s of disk time at the probed single-thread rate, an extrapolation from small probes. Slow HDD/network-share behavior is untested. If later evidence shows a problem, an in-job reader bound could use the same setting, without another user-facing limiter. |
| Cold-cache measurement | Measured 2026-12-05. | The valid post-scan-purge runs were not slower than their warm references beyond what can be distinguished from a single run; this does not establish a run-to-run spread or generalize to slower storage. |
| Aligner frame-stride error handling | Fixed in [PR #114](https://github.com/heaje/muteinous/pull/114): the aligner raises `ClipAnalysisError`, so the per-clip failed result is recorded. | Fix is merged; the harness failure counts could not detect the original production gap, and the condition was not reached in any retained run. |
| Resource-slot declaration for N workers | **Decided 2026-12-05: weighted reservation, one `cpu` slot per intra-op thread.** An N-worker speech job with T threads per worker reserves `cpu` × (N × T), plus `speech` × 1 and `source-io` × 1. Worker count is resolved at submission from the configured cap and limited to CPU capacity, consistent with D91; no dispatch-time resizing. | `JobPlan.resources` currently accepts a tuple of unique names, one slot per resource, so it cannot represent weighted CPU slots. The queue plan format must change. A `cpu` slot means one busy thread, matching the scan's unit of one hashing thread per slot. At the default N=8,T=2, 16 of 24 slots are reserved while measured utilization was 47% (about 11.3 busy logical CPUs, derived from 0.47 × 24); thus reservation is about two thirds of capacity for measured use of 47%. At N=12,T=4, measured utilization was 86.4% (about 20.7 busy logical CPUs, or about 1.7 per worker, derived from 0.864 × 24 and division by 12). The submission-time cap limits N × T to CPU capacity, so 12×4 would be reduced at submission to fit a 24-slot machine (N = min(cap, floor(cpu capacity / T))), with the reduction shown on the job; the default 8×2 is unaffected. One slot per worker would undercount measured demand by about 1.4–1.7× per worker; scaling worker slots by a measured factor of about 1.5 would be a hardware-specific magic number. Because D89 defines named resource categories, weighted reservation requires a D89 amendment/clarification alongside the D87/D88 queue-format change. Count representation remains an implementation detail. No queue change is implemented here. |
| In-job versus scheduler concurrency | **Decided 2026-12-05: in-job concurrency.** One speech job uses the shared recognizer and aligner with N workers (Option B, supported by the completed review and passed test as evidence, approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result). | `speech` capacity remains 1, so speech jobs do not run concurrently with each other. No queue or speech implementation change is included here. |
| Persistence and override policy | **Decided 2026-12-05: worker-count cap and threads per worker are two additional D90 performance limits.** | Recommended defaults persist separately from the in-process queue. User overrides persist and are never silently overwritten by hardware reassessment. Hard provider-safety limits are not overridable. The settings UI remains open under D90 and outside #82. See the [2026-12-06 amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation), approved and not implemented. |

## Maintainer decisions recorded (2026-12-06)

These answers are recorded in the [decision-log amendment](architecture/decisions.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity). Nothing described here is implemented.

- A reduction of the worker count from the configured cap is shown on the job: the job status line states the reduced worker count and the reason.
- If T alone exceeds the `cpu` capacity (N would be 0), the job goes to Needs attention with a visible reason; it is not run with silently reduced threads and does not wait indefinitely. (The `cpu`-capacity test is superseded by the [serial job amendment](architecture/decisions.md#amendment-2026-12-05-serial-application-job-execution); unusable configurations are reported under its submission-time rules.)
- The default worker count is min(logical CPUs / 3, RAM-derived cap).
- D88 starvation of a waiting weighted speech job is decided at implementation. (Superseded by the [serial job amendment](architecture/decisions.md#amendment-2026-12-05-serial-application-job-execution); no longer applies.)
- D89 is amended for CPU thread counts only; the prohibition on per-job RAM, GPU-memory and hardware-capacity estimates stands.
- "About half" the logical CPUs describes measured utilization (47% at 8×2); the default reserves 16 of 24 `cpu` slots.

## Scope, methods, and privacy

The experiment is an isolated research harness. It follows the production scan path, verifies inputs, uses the production analysis signature, and excludes warm-up from measured wall time. The harness path reimplements the per-stage split of `analyze_clip`; it is not a direct invocation of production `analyze_clip`. Real and synthetic sweeps are separate seeded populations. The four full-installation runs are separate from both samples. Read the [harness method and limitations](../benchmarks/speech_throughput/README.md#method-and-limitations) and [retained-results policy](../benchmarks/speech_throughput/results/README.md) before interpreting the tables.

Separate retained reference-verification runs compared every clip's harness result with production `analyze_clip` on the same prepared samples: 320 × 3 synthetic checks, 600 × 3 real-sample checks, and 14,380 × 1 full-run checks, all with zero mismatches. These are scoped equivalence checks, not timing runs or accuracy assessments; they do not establish production job-queue or persistence behavior. Results are in [`reference-verification.json`](../benchmarks/speech_throughput/results/reference-verification.json).

The experiments were run on one Windows machine with 24 logical CPUs and about 31.6 GiB RAM. The original sweep comparisons used uncontrolled cache state; the separately measured cold-cache runs are described below. There was no concurrent-application-load run. All values below are rounded to the precision retained in the current result files. Sweep speedup is relative to the production-preparation sequential T=4 row unless otherwise stated. CPU utilisation is the reported fraction of the 24-logical-CPU machine, not a reserved share or a per-worker core count.

For the candidate efficiency column only, **efficiency = throughput (audio seconds / second) ÷ (machine CPU utilisation × 24 logical CPUs)**. It expresses measured audio-seconds advanced per busy logical-CPU-second. It is a comparison aid, not a platform-independent efficiency rating. In this report, **peak working set** means the sum of per-process lifetime peak working sets in process mode; in other modes it is the maximum sampled sum across the process tree, using each process's peak working set when available and resident set size otherwise.

No game or installation name, source path, clip identifier, transcript, or per-clip record is disclosed. Raw experiment outputs and deny lists remain local.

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

The maintainer selected the candidate resampler at every rate with a new [`PREPARATION_IDENTITY`](../src/muteinous/core/audio/resample.py) version; see the decision recorded above. The preparation identity is part of the speech-analysis input signature under D46, so the change invalidates affected stored speech-analysis results; under [Issue #55's persisted-result reuse contract](scanning.md#explicit-persistence-and-restart-55), eligible speech analysis reruns once while the file scan remains valid. D50 permits reuse across minor numerical differences when the actual model and materially analysis-affecting inputs remain equivalent; it says materially different precision/configuration or analysis behavior must be considered for invalidation. The observed non-bit-identical preparation outputs support treating this as a materially different numerical result and bumping the D46 identity; D50 does not itself prescribe the version. The implementation-time version-bump text and D46/D50 reasoning remain follow-up work.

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

## Design options and shared-state review

### Option A — separate pipeline per worker

Each worker owns its own recognizer and aligner/session. This is the simplest isolation model and minimizes dependence on cross-call provider thread safety. The measured single-pipeline working set is about 1.5–1.6 GiB in the real candidate and production-process sweeps; six to eight separate pipelines approach 9–12 GiB. On the production-preparation real sample, separate pipeline modes reached 2.686× at best, with 9.19 GiB peak at six processes. At eight workers, threads measured 2.211–2.377× and 11.29–11.32 GiB; processes measured 2.374–2.512× and 12.15–12.19 GiB. Option A trades straightforward isolation for duplicated model/runtime memory and a low practical concurrency ceiling.

### Option B — one shared recognizer and aligner, with bounded worker threads

Shared-pipeline runs offer similar or better throughput at a small fraction of separate-pipeline memory in the candidate sweeps. Candidate shared N=8,T=2 used 1.81–1.84 GiB; the later shared-wide run shown in the table used 47.0% CPU at RTF 0.02139, while the earlier retained run used 45.4% CPU at RTF 0.02165. Separate processes at N=8,T=2 used about 11.5 GiB. Candidate shared N=12,T=4 used about 2.05 GiB at RTF 0.01594; production-preparation shared N=8,T=4 used 2.62 GiB. Full candidate shared runs peaked at 2.73–3.09 GiB versus 11.73 GiB for six separate production pipelines. These observed memory differences range by comparison; avoid claiming a fixed multiplier.

The provider evidence is encouraging but not a substitute for code/runtime qualification. The [sherpa-onnx maintainer response in Discussion #980](https://github.com/k2-fsa/sherpa-onnx/discussions/980#discussioncomment-9686143) says an online recognizer may be used concurrently with distinct streams, while each `OnlineStream` is not thread-safe, and reports CPU ONNX Runtime sessions as thread-safe with concurrent calls running independently. Separately, the upstream [offline parallel example](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/csrc/sherpa-onnx-offline-parallel.cc) constructs one `OfflineRecognizer` and launches `nj` threads that each call `CreateStream()` and `DecodeStreams()` on that recognizer with their own streams. A source comment in the [Qwen3-ASR offline implementation](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/csrc/offline-recognizer-qwen3-asr-impl.h) says “DecodeStreams() may be called concurrently from multiple threads on the same recognizer instance (see sherpa-onnx-offline-parallel.cc)”; that comment concerns that implementation's guard for a shared RNG. Together these are evidence of upstream example usage of concurrent `DecodeStreams` on one offline recognizer, not a guarantee for the Parakeet/NeMo-transducer implementation. This upstream example and discussion evidence is not a formal API guarantee for pinned sherpa-onnx 2.0.3 or this application; the controlled contract test must still exercise the deployed combination.

Concrete wrapper state in the current code:

| Wrapper | Shared instance state | Per-call state and mutation | Review finding |
| --- | --- | --- | --- |
| [`ParakeetRecognizer`](../src/muteinous/infrastructure/inference/parakeet.py) | `self.recognizer` and immutable-by-convention `self.identity` | `recognize()` creates a new stream per call; converted waveform and transcript are local. The wrapper calls the single-stream `recognizer.decode_stream(stream)` API on a distinct stream. No Python-side scratch buffer or config mutation is present. | No visible mutable Python scratch state. Upstream example usage of concurrent `DecodeStreams` on one offline recognizer and the Qwen3-ASR source comment offer limited evidence, but are not a guarantee for Parakeet/NeMo-transducer; the pinned-version controlled contract test remains required. |
| [`Wav2Vec2Aligner`](../src/muteinous/infrastructure/inference/wav2vec2.py) | `self.session`, vocabulary/token maps, blank ID, input name, and identity | `_emissions`, `align`, and `forced_align` allocate local arrays/lists (`values`, normalized audio, logits/pieces, score/backpointer/candidate arrays, token sequences, timings). No shared scratch arrays, cache writes, or per-call session/config mutation are visible. | The session is the only material shared native object. The current provider is CPU ONNX Runtime; upstream reports CPU sessions thread-safe, but exact deployed-version behavior still requires a controlled concurrent-call contract test. |

No mutable per-call configuration, shared output buffer, or wrapper-owned scratch array was found in these two files. The inference methods do not mutate the stored identity/configuration fields. This source review does not prove native library safety, simultaneous session-run behavior under load, or cancellation safety while a native call is in progress. D90 requires hard provider/session/model-instance safety limits regardless of user-configured performance limits, “including serialized calls to a shared instance where required”; no user override may bypass these restrictions.

### Concurrent-call gate result

The wrapper code review is complete with verdict “safe with conditions,” and the controlled concurrent-call test passed on this machine. The gate is met as evidence—not proof or a formal guarantee—so option B is supported, approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result.

The run used a seeded sample of 300 clips, five repetitions and 75 subprocess-isolated scenarios (total wall time 4,895.3 s, about 81.6 minutes). The scenario matrix was all-different clips at 2, 4, 8, 12, 16 and 24 workers (T=2); same clip on all workers at 8 and 24 workers (15 scenarios each: three clips × five repetitions); mixed durations at 8 workers; and intra-op T=1 versus T=2 at 8 workers. All 75/75 scenarios passed: zero mismatches against the single-threaded reference (transcripts and word timings), zero exceptions, all child exits zero, and no hangs/timeouts. The result contains aggregates only: [`concurrent-call-test.json`](../benchmarks/speech_throughput/results/concurrent-call-test.json) and [compact Markdown](../benchmarks/speech_throughput/results/concurrent-call-test.md). The [harness README procedure](../benchmarks/speech_throughput/README.md#controlled-concurrent-calls) documents reproduction and publication. Environment: 24 logical/12 physical cores, Python 3.14.10, onnxruntime 1.32.0, sherpa-onnx 2.0.3 and numpy 2.5.5. The production factory constructs recognizer and aligner together, so the test could not localize sharing by stage.

Conditions for any implementation:

1. Use one distinct stream per call and keep audio and result state local; never share a stream.
2. The aligner's ONNX Runtime `Session.run` can reset the session on an execution-provider-failure fallback (`C.EPFail`). This is very unlikely on CPU, but disable that fallback or serialize/lock aligner `session.run`.
3. Join all workers before the job returns.
4. The recognizer has no documented official Python thread-safety guarantee for sharing.

If later evidence contradicts this result, option A remains the fallback. The test compares output equality with a sequential reference, so races that never change output are not detectable. It did not cover forced-failure injection, cancellation, a wrapper state snapshot, slow storage (HDD/network), other hardware/driver/library versions, or GPU engines.

**Decision recorded: option B supported by the completed review and passed concurrent-call test as evidence, not proof or a formal guarantee**, approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result. D90 requires hard provider/inference-session/model-instance safety restrictions “including serialized calls to a shared instance where required”; no user override may bypass these restrictions. Fall back to option A if D90 or later evidence requires serialization. Its measured resource implications remain important: 6–8 independent pipelines used approximately 9–12 GiB in these measurements.

### Option C — candidate preparation/resampler (independent axis)

Option C can multiply with either A or B: faster preparation reduces the serial work left in each clip, while concurrency can overlap remaining per-clip work. The candidate's sample and full-run speedups are large, but numerical identity is not universal in the sampled synthetic corpus and noise matrix. Treat this as a separate preparation-quality and persistence-invalidation decision, not as an automatic complement to shared inference. No production combination of option C with A or B is adopted.

## Worker, thread, and memory policy under D90 (decided 2026-12-05/06; not implemented)

This section records decided defaults and their implementation follow-ups, not implementation. [D90](architecture/decisions.md#d90--use-one-time-hardware-informed-concurrency-defaults-with-independent-provider-safety-constraints) calls for conservative one-time hardware-informed defaults and independently enforced provider safety. N and T are intended to be resolved at job submission from persisted D90 defaults and persistent user overrides, then pinned in the submitted execution plan. There is no dispatch-time resizing or silent replanning: if required resources are busy, the job stays queued under D88's resource-aware FIFO; a stale plan requires explicit resubmission under D91.

### CPU concurrency and memory cap

The decided starting defaults are about half the logical CPUs for the CPU budget, with **T=2** intra-op threads per worker and **N ≈ logical CPUs ÷ 3**, persisted independently of the in-process queue with persistent user overrides under D90. These worker-count and threads-per-worker limits are additional D90 performance limits: hardware reassessment never silently overwrites user overrides. The settings UI remains open in D90 and outside #82. The 24-logical-CPU measurements are evidence, not a general hardware detector. “About half” describes measured utilization: N=8,T=2 used 47% of the machine and reserves 16 of 24 `cpu` slots (about two thirds). The decided slot unit is one `cpu` slot per intra-op thread: N workers at T threads reserve N × T slots, because a slot represents one busy thread, as in scan hashing. At the default, 0.47 × 24 = about 11.3 busy logical CPUs, derived, or about 1.4 per worker; at N=12,T=4, 0.864 × 24 = about 20.7, derived, or about 1.7 per worker. Reservation therefore exceeds measured use. The submission-time cap limits N × T to CPU capacity; for example, 12×4 requires 48 slots, so at 24-slot capacity N would be reduced at submission to fit (N = min(cap, floor(cpu capacity / T))) and the reduction shown on the job, while 8×2 is unaffected. N counts simultaneous clips/worker calls, not necessarily native threads; T is intra-op thread count per inference object. These settings do not change the analysis signature: [bounded analysis and validity](speech-recognition.md#bounded-analysis-and-validity) says execution thread count is not represented by stage identities. Hard provider/inference-session/model-instance safety restrictions, including serialized calls to a shared instance where required, cannot be bypassed by user overrides. D139's proportional assessment is unaffected by this throughput proposal.

Memory is to be limited by a configured/hardware-informed **cap on worker count**, derived once under D90 from detected RAM rather than a per-job RAM estimate. This and threads per worker are D90 performance limits: recommended defaults persist separately from the in-process queue, user overrides persist and are not silently overwritten by hardware reassessment, and hard provider-safety limits cannot be overridden. A D89 clarification for the memory cap is required at implementation time. One illustrative derivation from the candidate shared sweep is the measured worker-count/peak-working-set relationship, which is not a guaranteed linear bound; separate pipelines showed about 1.5–1.6 GiB per pipeline at low worker counts and 9–12 GiB at six to eight workers.

The maintainer decided that an N-worker speech job with T intra-op threads per worker reserves `cpu` × (N × T), `speech` × 1, and `source-io` × 1. A `cpu` slot represents one busy thread, matching scan hashing's one-thread/one-slot unit. Resolve the worker count at submission from the configured cap, limited so N × T does not exceed CPU capacity; D91 does not permit dispatch-time resizing. Thus the measured N=12,T=4 configuration requires 48 slots, so at the measured machine's 24-slot capacity the worker count would be reduced at submission to fit (N = min(cap, floor(cpu capacity / T))) and the reduction is shown on the job; the default N=8,T=2 remains valid. At that default, 16 slots are reserved versus measured use of 47% (about 11.3 busy logical CPUs, derived), while N=12,T=4 measured 86.4% (about 20.7, derived). One slot per worker would undercount by about 1.4–1.7× per worker; multiplying worker count by about 1.5 instead would be a hardware-specific magic number. The queue's current `JobPlan.resources` is a tuple of unique resource names and therefore supports only one slot per name; it cannot express weighted CPU reservation. Implementing this decision requires changing the queue plan format, with a D89 named-resource clarification alongside the D87/D88 queue-format change, and adding tests. D89 defines named resource categories. Count representation remains an implementation detail. The decision is that concurrency is in-job: one speech job runs the shared recognizer and aligner with N workers, supported by the completed review and passed concurrent-call test as evidence, approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result. `speech` capacity remains 1, so speech jobs do not run concurrently with each other. The current queue and speech plan remain unchanged here.

`source-io` is the shared game-folder read limiter for scan, source verification, and speech analysis. Each speech job will reserve one job-level slot; the default capacity remains 2. While a speech job holds a slot, only one scan/verification job can run alongside it, and speech waits in queue if scans hold both slots. The reservation does not bound reads among a speech job's own workers. The direct mean `read_verify` busy/wall ratio was 98.257 / 611.399, about 0.16; peak concurrency was not measured. `read_verify` includes CPU hashing, so this ratio is an upper-ish bound on disk occupancy. The stronger argument is about 5 s of disk time at the probed single-thread rate, an extrapolation from small probes. Slow HDD/network-share storage is untested. If later evidence shows a problem, an in-job bound could use the same setting, without adding another user-facing limiter.

## Decision record (2026-12-05 and 2026-12-06)

Each item records its status and the measured consequence or follow-up.

1. **Decided 2026-12-05: B supported by review and test evidence;** one shared recognizer/aligner and bounded workers. The completed wrapper review verdict is “safe with conditions,” and the controlled concurrent-call test passed on this machine; the gate is met as evidence, not proof or a formal guarantee. Approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result; fall back to A if D90 serialized-call requirements or later evidence demand it. Shared execution kept memory near 1.7–2.6 GiB and candidate shared had roughly 1.8–2.2 GiB at N=8–16; separate pipelines grew toward 9–12 GiB at six to eight workers. The aligner frame-stride error handling fix is merged in PR #114.
2. **Decided 2026-12-05: adopt the faster resampler at every rate with a new `PREPARATION_IDENTITY` version.** Stored speech results are invalidated; speech analysis, not the file scan, reruns once. Bit identity at 48, 24, and 16 kHz was observed on tested inputs (the real sample has no 16 kHz clips; 16 kHz evidence is synthetic noise). The preparation identity is part of D46's input signature; the bump rests on D50's clause about materially different numerical results. Implementation still requires approved version-bump text. The hybrid alternative was considered and not chosen.
3. **Decided 2026-12-05: default CPU budget about half the logical CPUs** (2 intra-op threads per worker; workers approximately logical CPUs ÷ 3), user-configurable through D90 persisted defaults and persistent user overrides. Hardware reassessment does not silently overwrite overrides; hard provider-safety constraints are not overridable; settings UI remains open under D90 and outside #82. “About half” states measured utilization: on the 24-logical-CPU machine, candidate shared N=8,T=2 used 47% CPU at RTF 0.02139; N=12,T=4 used 86.4% at RTF 0.01594. The decided unit is one `cpu` slot per intra-op thread: N=8,T=2 reserves 16 of 24 slots (about two thirds) for about 11.3 busy logical CPUs (derived), while N=12,T=4 used about 20.7 (derived), or about 1.4–1.7 busy logical CPUs per worker. N × T is capped at CPU capacity at submission, so 12×4 would be reduced at submission to fit a 24-slot capacity (N = min(cap, floor(cpu capacity / T))), with the reduction shown on the job; 8×2 is unaffected. More busy CPU approached saturation with diminishing efficiency; no measured defaults exist for 8- or 16-logical-CPU machines.
4. **Decided 2026-12-05: memory cap is a configured worker-count cap derived once from detected RAM under D90, not a per-job RAM estimate.** Requires a D89 clarification at implementation time. The separate weighted-reservation decision is that an N-worker speech job with T threads per worker reserves `cpu` × (N × T), `speech` × 1, and `source-io` × 1, with worker count resolved at submission and limited to CPU capacity; D91 rules out dispatch-time resizing. `JobPlan.resources` currently accepts unique names only, so the queue plan format must change, with D89 named-resource clarification alongside the D87/D88 queue-format change and tests. D89 defines named resource categories. Count representation remains an implementation detail. One slot per worker would undercount by about 1.4–1.7× per worker; scaling worker count by a measured factor of about 1.5 would be a hardware-specific magic number. The candidate shared N=1,T=1 row used 1.49 GiB; the shared-wide N=24 rows reached 2.47 GiB; separate pipelines reached 9.19 GiB at six and 12.18 GiB at eight. Recorded as approved, not implemented, in the [2026-12-06 decision-log amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation).
5. **Decided 2026-12-05:** speech jobs reserve one `source-io` slot from a single shared game-folder read limiter used by scan, source verification, and speech analysis; default capacity 2 is unchanged. One limiter and one user-facing setting are easier to maintain and understand. While a speech job holds a slot, only one scan/verification job can run alongside it; speech waits in queue if scans hold both. A job-level slot does not bound reads between that job's workers. The direct mean `read_verify` busy/wall ratio was 98.257 / 611.399, about 0.16; peak concurrency was not measured, and `read_verify` includes CPU hashing, making this an upper-ish bound on disk occupancy. The stronger argument is about 5 s of disk time at the probed single-thread rate, an extrapolation from small probes. Slow HDD/network-share storage is untested. If later evidence shows a problem, an in-job bound can use the same setting without a second user-facing limiter. The current coordinator does not yet implement speech's reservation. See the [current coordinator contract](speech-recognition.md#scheduled-speech-analysis-job).
6. **Measured 2026-12-05:** cold-cache measurement. The valid post-scan-purge runs were not slower than their warm references beyond what can be distinguished from these single runs; no cold spread estimate is available.
7. **Gate before implementation: met as evidence.** The wrapper review is complete with verdict “safe with conditions,” and the controlled concurrent-call test passed on this machine (see [gate result](#concurrent-call-gate-result)). This supports option B but is not proof or a formal guarantee; approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result. Fall back to A if D90 requires serialized calls or later evidence contradicts this result. D90 requires hard provider/inference-session/model-instance safety restrictions, including serialized calls where required; no user override may bypass them. Upstream concurrent `DecodeStreams` usage is not a formal guarantee for the Parakeet/NeMo-transducer wrapper on pinned sherpa-onnx 2.0.3.
8. **Decided 2026-12-05: in-job concurrency.** One speech job runs the shared recognizer and aligner with N workers, consistent with supported option B, approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the [gate result](#concurrent-call-gate-result). `speech` capacity remains 1, so speech jobs do not run concurrently with each other. The current implementation is unchanged.
9. **Decided 2026-12-05: weighted resource reservation, one `cpu` slot per intra-op thread.** An N-worker speech job with T threads per worker reserves `cpu` × (N × T), `speech` × 1, and `source-io` × 1. Worker count is resolved at submission from the configured cap and N × T is limited to CPU capacity (D91; no dispatch-time resizing). On the measured 24-slot machine, 8×2 reserves 16 slots (about two thirds) for measured 47% utilization (about 11.3 busy logical CPUs, derived); 12×4 measured 86.4% (about 20.7, derived), and N would be reduced at submission to fit this capacity (N = min(cap, floor(cpu capacity / T))), with the reduction shown on the job. One slot per worker undercounts by about 1.4–1.7× per worker; a measured factor of about 1.5 is a hardware-specific magic number. The current `JobPlan.resources` tuple permits unique names only, so this requires a queue plan-format change, with D89 named-resource clarification alongside the D87/D88 queue-format change, and tests. D89 defines named resource categories; count representation remains an implementation detail. No implementation is included here. Recorded as approved, not implemented, in the [2026-12-06 decision-log amendment](architecture/decisions.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation).

## Limitations and unverified claims

- **Single machine:** one Windows host, 24 logical CPUs, 12 physical cores, and 31.6 GiB RAM. No measurements on Linux or macOS and no evidence for all supported CPUs.
- **Cold-cache scope:** one valid run per configuration; storage type was not recorded, and observed first-read rates were about 855–870 MB/s. There was no repetition or cold spread estimate. Workers analyzed the same first three selected clips before the measured barrier, so at most three distinct clips were pre-warmed in total; results do not cover a slow HDD or network share. The cold candidate full run used about 88% of machine CPU, so it still used all CPUs.
- **Population differences:** real 600-clip sample, synthetic 200-clip SAPI sweep, 40-input resampler synthetic run, and 14,380-clip full run are different populations and should not be cross-compared as repetitions.
- **Identity is not accuracy:** the comparison baseline is the harness sequential run (production preparation, four threads), not the production job. Byte-identical outputs show agreement with that baseline, not correct recognition or human-verified timings. No natural-speech accuracy conclusion follows from synthetic or aggregate identity.
- **Sweep identity evidence is limited:** completed rows in each 600-clip real sweep share the harness digest described above, but per-clip transcript/timing counters are not retained and the digest is the harness's own evidence, not an independent identity check. The full-run result includes explicit counts for all three output identities.
- **Repeated-run spread:** candidate shared N=8,T=1/2/4 appears twice, with both runs retained. The retained `repeat_summary` reports relative wall-time spreads of 2.583% at T=1, 1.206% at T=2, and 0.066% at T=4. Cold runs were not repeated and have no spread estimate. Comparisons at the 1–5% level are within or near the warm observed spreads and should not be treated as conclusive without repeated measurements.
- **Preparation timing variability:** the real 600-clip sequential preparation measured about 187 s in a first pass and 209.506 s in the re-measured pass (about 12% apart on the same sample). The first-pass file was superseded and is not retained. Sweep repeats also differ by 0.07–2.6%; differences of a few percent should not be treated as significant.
- **Baseline gap:** this baseline is about 2 h 4 min; the separate #79 observation is about 1 h 45 min. Same setup/cache is not established. The cause remains unexplained; the maintainer chose not to investigate, and this gap does not change the conclusions here because speedups are relative to this harness's own baseline.
- **Memory-bandwidth explanation:** contention or memory bandwidth may explain diminishing scaling, but this is a **hypothesis**, not established by a bandwidth measurement.
- **SMT not isolated:** the machine had 12 physical and 24 logical CPUs; experiments did not isolate physical-core scheduling from simultaneous multithreading.
- **No concurrent application load:** utilization and throughput were measured without a controlled competing application workload.
- **Thread-safety evidence level:** wrapper review is complete with verdict “safe with conditions”; the controlled concurrent-call test passed on this machine, so its gate is met as evidence, not proof or a formal guarantee. Option B is supported, but it is approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the [gate result](#concurrent-call-gate-result). The recognizer has no documented official Python thread-safety guarantee for sharing; the aligner has an execution-provider-failure reset risk, and the test did not cover forced-failure injection, cancellation, a wrapper state snapshot, slow storage (HDD/network), other hardware/driver/library versions, or GPU engines. Since output equality against a sequential reference is checked, races that never alter output are not detectable. Option A remains the fallback if later evidence contradicts the test.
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
| Candidate resampling speed, bit identity, float32 difference; downstream full-run identity | [`resample-candidate-real.json`](../benchmarks/speech_throughput/results/resample-candidate-real.json), [`resample-candidate-synthetic.json`](../benchmarks/speech_throughput/results/resample-candidate-synthetic.json), [`real-full-runs.json`](../benchmarks/speech_throughput/results/real-full-runs.json) |
| Resampler distance rounding versus exact rational arithmetic, seeded-noise differing-sample fractions, and hybrid dispatch identity | [`resample-diagnosis.json`](../benchmarks/speech_throughput/results/resample-diagnosis.json) |
| Cold-cache procedure, valid and superseded runs, purge evidence, probe aggregates, and identity comparisons | [Cold-cache procedure](../benchmarks/speech_throughput/README.md#cold-cache-procedure); [`cold-cache.json`](../benchmarks/speech_throughput/results/cold-cache.json) |
| Exploratory recognition batching/alignment comparisons | [`batching-real.json`](../benchmarks/speech_throughput/results/batching-real.json), [`batching-synthetic.json`](../benchmarks/speech_throughput/results/batching-synthetic.json) |
| Concurrent-call test scenario results and aggregate mismatches, exceptions, exits and wall times | [`concurrent-call-test.json`](../benchmarks/speech_throughput/results/concurrent-call-test.json), [compact Markdown](../benchmarks/speech_throughput/results/concurrent-call-test.md) |
| Machine/package context and OS family | [`environment.json`](../benchmarks/speech_throughput/results/environment.json) |
| Separate earlier ~1 h 45 min real validation | [WAV scanning evidence for #79](wav-scanning.md#real-installation-validation-2026-11-30-local-only) |

## Current contract and verification boundary

The current coordinator contract remains in [Scheduled speech-analysis job](speech-recognition.md#scheduled-speech-analysis-job). The representative real WAV result and prior sequential-throughput observation remain in [WAV scanning](wav-scanning.md#real-installation-validation-2026-11-30-local-only). The existing D87–D90 queue/resource principles and [approved Issue #54 design](architecture/decisions.md#approved-issue-54-implementation-decisions-2026-11-29) remain unchanged. This report does not itself amend architecture decisions or authorize implementation; the decision-log amendment records the approved decisions and changes no current behavior.

**Gap found during review (fixed by PR #114).** `Wav2Vec2Aligner.align` now raises `ClipAnalysisError` when the wav2vec2 frame stride is inconsistent. `analyze_clip` handles that aligner error and returns the per-clip `failed` result described in [Scheduled speech-analysis job](speech-recognition.md#scheduled-speech-analysis-job), preserving the documented per-clip isolation. The harness catches all exceptions in the occurrence body (read/verify, prepare and analysis; see `benchmarks/speech_throughput/common.py`) and records a `failed` assessment, so its failure counts could not detect this production gap. The condition was not reached in any retained run.

No implementation is included here. The wrapper review and controlled concurrent-call test gate is met as evidence: option B is supported, not proven or formally guaranteed, and it is approved through the decision-log amendment (PR #115); implementation pending and subject to the conditions in the gate result; the implementation conditions are recorded in the [gate result](#concurrent-call-gate-result). The aligner frame-stride error-handling fix is merged in PR #114. The weighted `cpu` × (N × T), `speech` and `source-io` reservation, the queue plan-format change and the capacity-of-2/1 requirements are superseded by the [serial job amendment](architecture/decisions.md#amendment-2026-12-05-serial-application-job-execution) (one physical job at a time, no named or weighted cross-job reservations) and are no longer implementation requirements; no queue plan-format or capacity change is required. The remaining pending speech work is in-job worker concurrency within one speech job, bounded by operation-level CPU and memory limits and including the D91 submission-time worker count; the RAM-derived worker-cap formula (82-D02) still needs maintainer clarification. Persistence is decided: recommended defaults persist separately from the in-process queue, user overrides persist without silent hardware reassessment, and hard provider-safety limits cannot be overridden; the settings UI remains open in D90 and outside #82. Slow-storage behavior remains untested. The 2 h 4 min versus about 1 h 45 min #79 baseline gap remains unexplained; the maintainer chose not to investigate it, and speedups here are relative to this harness's own baseline. Qualify cancellation, failure isolation, ordering, no-partial-publication, representative memory, and provider safety. Implement the selected resampler only with its separate approved identity-version text and documented D46/D50 reasoning; stored speech-analysis results then invalidate once while file-scan results remain valid.

# Speech-throughput evaluation and proposal — Issue #82

> **2026-12-08:** The default worker/thread formula here (T=2, N about logical CPUs / 3) was superseded by the [audio limit and per-core worker default amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default); measurements here are historical.

> **Implementation pointer:** Bounded in-job speech workers, performance settings and preparation identity version 2 are implemented in [PR #119](https://github.com/heaje/muteinous/pull/119); the serial application queue migration is in [PR #118](https://github.com/heaje/muteinous/pull/118). This is a historical research/decision record: its descriptions of current or pending implementation reflect the report's original date and are not current status. Cross-job descriptions are superseded. Measurements below were taken with the benchmark harness, not this implementation. A single real-installation run of the implementation, with its limits, is recorded in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a). See the current [speech-analysis contract](speech-recognition.md#scheduled-speech-analysis-job).

**Status: historical evidence and decision record.** This document responds to [Issue #82](https://github.com/heaje/muteinous/issues/82) and contains benchmark-harness aggregates only (wall time, RTF, CPU, peak memory, counts, and digests), published under the maintainer's authorization to publish aggregates from local real-installation measurements. These are not measurements of the PR #119 implementation. No per-clip or identifying data is included. Do not add installation names, audio paths, identifiers, transcripts, or per-clip output.

> **Navigation:** Current status, recommendations and unresolved gates remain here. Detailed methods, measurements, provenance and historical records are preserved in linked pages. Original headings are retained for compatibility; the linked sections contain the full evidence, not new approvals.

## Executive summary

The harness measured a 600-clip real sample (1,613.184 audio seconds) and a 200-clip synthetic sample, plus four full-installation aggregate runs (14,380 clips; 38,105.991 audio seconds). On the real sample, production preparation with one sequential pipeline took 293.139 s at T=4 (RTF 0.1817). Production shared-pipeline execution reached 2.327× versus that harness sequential T=4 baseline at N=8,T=4, peaking at 2.62 GiB. Separate production pipelines reached 2.686× at N=6,T=2, but peaked at 9.19 GiB. More workers did not provide sustained scaling in these harness measurements.

With the benchmark-only candidate preparation, shared execution reached RTF 0.01594 at N=12,T=4 on the sample and had reached a similar RTF near 0.016 in the 14,380-clip full run. The full candidate shared run took 623.352 s (10.4 min), 11.902× faster than the harness sequential baseline (production preparation, four threads), with a 3.09 GiB peak working set and identical assessments, words, and byte-identical timings for all 14,380 compared clips. The candidate is now used with preparation identity version 2; those benchmark results are not measurements of the implementation. The cold-cache run was 12×4; 8×2 was not measured cold. A post-scan purge then produced a valid cold-window run at 611.399 s; this single run was not slower than the warm reference beyond what can be distinguished without repeat measurements. The subsequent real-installation implementation run is summarized in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a).

The measured evidence made shared model instances a serious design option, not something to rule out by assumption. Option B—one shared CPU recognizer and aligner with bounded per-clip workers—was supported by a wrapper review ("safe with conditions") and a controlled concurrent-call test on this machine. This was evidence, not proof or a formal guarantee. The in-job worker implementation is now in PR #119, subject to the safety conditions in the decision log. Cross-job resource reservation decisions described in this report were superseded by the serial queue amendment.

## Maintainer decisions recorded (2026-12-05)

These are the maintainer's answers recorded in this document; the decision log records the approved decisions. The table preserves the contemporaneous decision record, not current implementation status.

| Question | Decision | Consequence / follow-up |
| --- | --- | --- |
| Concurrency design | Option B: one shared recognizer/aligner with bounded worker threads, supported by the completed wrapper review (“safe with conditions”) and passed controlled concurrent-call test on this machine; the gate is met as evidence, not proof or a formal guarantee. Approved through the decision-log amendment (PR #115); implemented in PR #119 subject to the conditions in the gate result. | Preserve the wrapper-review conditions below; fall back to A if D90 serialized-call requirements or later evidence demand it. The aligner error-handling fix is merged in [PR #114](https://github.com/heaje/muteinous/pull/114). |
| Resampler | Adopt the faster resampler with a new `PREPARATION_IDENTITY` version, using the fast path at every sample rate. | Stored speech results are invalidated and speech analysis (not the file scan) reruns once. The new preparation differs from version 1 only in float32 rounding at 44.1 and 22.05 kHz; it was bit-identical on tested inputs at 48, 24, and 16 kHz (the retained real sample contains no 16 kHz clips; that rate's evidence is synthetic noise). The hybrid alternative (fast table only where bit-identical by construction, old code elsewhere, no version bump) was considered and not chosen. Implementation requires its own approved version-bump text and the D46/D50 reasoning written down at implementation time. |
| Default CPU budget | About half the logical CPUs: 2 intra-op threads per worker and workers approximately logical CPUs ÷ 3. | User-configurable through D90's persisted, user-overridable defaults. Hard provider-safety constraints are not overridable. The settings UI remains open in D90 and outside #82. The “about half” budget states measured utilization (N=8,T=2 used 47% of the 24-logical-CPU machine); at that default, 16 of 24 `cpu` slots are reserved. |
| Memory policy | A configured worker-count cap derived once from detected RAM under D90, not a per-job RAM estimate. | The [2026-12-06 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) records the approved policy; implementation is in PR #119. |
| `source-io` | **Decided 2026-12-05:** one shared game-folder read limiter for every job that reads the game folder: scan, source verification, and speech analysis. Each speech job reserves one job-level `source-io` slot; default capacity 2 is unchanged. | One limiter and one user-facing setting are easier to maintain and understand. While a speech job holds a slot, only one scan/verification job can run alongside it; speech waits in queue if scans hold both slots. A job-level reservation does not bound reads among that speech job's workers. The direct mean `read_verify` busy/wall ratio (98.257 / 611.399) is about 0.16; peak concurrency was not measured, and `read_verify` includes CPU hashing, so this is an upper-ish bound on disk occupancy. The stronger argument is about 5 s of disk time at the probed single-thread rate, an extrapolation from small probes. Slow HDD/network-share behavior is untested. If later evidence shows a problem, an in-job reader bound could use the same setting, without another user-facing limiter. |
| Cold-cache measurement | Measured 2026-12-05. | The valid post-scan-purge runs were not slower than their warm references beyond what can be distinguished from a single run; this does not establish a run-to-run spread or generalize to slower storage. |
| Aligner frame-stride error handling | Fixed in [PR #114](https://github.com/heaje/muteinous/pull/114): the aligner raises `ClipAnalysisError`, so the per-clip failed result is recorded. | Fix is merged; the harness failure counts could not detect the original production gap, and the condition was not reached in any retained run. |
| Resource-slot declaration for N workers | **Decided 2026-12-05: weighted reservation, one `cpu` slot per intra-op thread.** An N-worker speech job with T threads per worker reserves `cpu` × (N × T), plus `speech` × 1 and `source-io` × 1. Worker count is resolved at submission from the configured cap and limited to CPU capacity, consistent with D91; no dispatch-time resizing. | `JobPlan.resources` currently accepts a tuple of unique names, one slot per resource, so it cannot represent weighted CPU slots. The queue plan format must change. A `cpu` slot means one busy thread, matching the scan's unit of one hashing thread per slot. At the default N=8,T=2, 16 of 24 slots are reserved while measured utilization was 47% (about 11.3 busy logical CPUs, derived from 0.47 × 24); thus reservation is about two thirds of capacity for measured use of 47%. At N=12,T=4, measured utilization was 86.4% (about 20.7 busy logical CPUs, or about 1.7 per worker, derived from 0.864 × 24 and division by 12). The submission-time cap limits N × T to CPU capacity, so 12×4 would be reduced at submission to fit a 24-slot machine (N = min(cap, floor(cpu capacity / T))), with the reduction shown on the job; the default 8×2 is unaffected. One slot per worker would undercount measured demand by about 1.4–1.7× per worker; scaling worker slots by a measured factor of about 1.5 would be a hardware-specific magic number. Because D89 defines named resource categories, weighted reservation requires a D89 amendment/clarification alongside the D87/D88 queue-format change. Count representation remains an implementation detail. No queue change is implemented here. |
| In-job versus scheduler concurrency | **Decided 2026-12-05: in-job concurrency.** One speech job uses the shared recognizer and aligner with N workers (Option B, supported by the completed review and passed test as evidence, approved through the decision-log amendment (PR #115); implemented in PR #119 subject to the conditions in the gate result). | `speech` capacity remains 1, so speech jobs do not run concurrently with each other. No queue or speech implementation change is included here. |
| Persistence and override policy | **Decided 2026-12-05: worker-count cap and threads per worker are two additional D90 performance limits.** | Recommended defaults persist separately from the in-process queue. User overrides persist and are never silently overwritten by hardware reassessment. Hard provider-safety limits are not overridable. The settings UI remains open under D90 and outside #82. See the [2026-12-06 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation); settings implementation is in PR #119. |

## Maintainer decisions recorded (2026-12-06)

These answers are recorded in the [decision-log amendment](architecture/decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity). This is the contemporaneous record, not current implementation status; see the implementation pointer above.

- A reduction of the worker count from the configured cap is shown on the job: the job status line states the reduced worker count and the reason.
- If T alone exceeds the `cpu` capacity (N would be 0), the job goes to Needs attention with a visible reason; it is not run with silently reduced threads and does not wait indefinitely. (The `cpu`-capacity test is superseded by the [serial job amendment](architecture/decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution); unusable configurations are reported under its submission-time rules.)
- The default worker count is min(logical CPUs / 3, RAM-derived cap).
- D88 starvation of a waiting weighted speech job is decided at implementation. (Superseded by the [serial job amendment](architecture/decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution); no longer applies.)
- D89 is amended for CPU thread counts only; the prohibition on per-job RAM, GPU-memory and hardware-capacity estimates stands.
- "About half" the logical CPUs describes measured utilization (47% at 8×2); the default reserves 16 of 24 `cpu` slots.

## Scope, methods, and privacy

[Read the full retained section](speech-throughput-evaluation-methods-provenance.md#scope-methods-and-privacy).

## Measurements

[Read the full retained section](speech-throughput-evaluation-measurements.md#measurements).

### Cold-cache measurement

[Read the full retained section](speech-throughput-evaluation-measurements.md#cold-cache-measurement).

### Stage profile, preparation cost, and coordinator cross-check

[Read the full retained section](speech-throughput-evaluation-measurements.md#stage-profile-preparation-cost-and-coordinator-cross-check).

### Production preparation: sequential threads-per-pipeline sweep

[Read the full retained section](speech-throughput-evaluation-measurements.md#production-preparation-sequential-threads-per-pipeline-sweep).

### Production-preparation concurrency on the real 600-clip sample

[Read the full retained section](speech-throughput-evaluation-measurements.md#production-preparation-concurrency-on-the-real-600-clip-sample).

### Candidate preparation: sequential thread sweep and shared-wide sweep

[Read the full retained section](speech-throughput-evaluation-measurements.md#candidate-preparation-sequential-thread-sweep-and-shared-wide-sweep).

### Synthetic summary rows

[Read the full retained section](speech-throughput-evaluation-measurements.md#synthetic-summary-rows).

### Full-installation runs and identity evidence

[Read the full retained section](speech-throughput-evaluation-measurements.md#full-installation-runs-and-identity-evidence).

### Preparation-only scaling

[Read the full retained section](speech-throughput-evaluation-measurements.md#preparation-only-scaling).

### Candidate resampler: numerical identity and invalidation

[Read the full retained section](speech-throughput-evaluation-measurements.md#candidate-resampler-numerical-identity-and-invalidation).

#### Why the candidate differs at 44.1 and 22.05 kHz

[Read the full retained section](speech-throughput-evaluation-measurements.md#why-the-candidate-differs-at-441-and-2205-khz).

### Batching and alignment exploration

[Read the full retained section](speech-throughput-evaluation-measurements.md#batching-and-alignment-exploration).

## Design options and shared-state review

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#design-options-and-shared-state-review).

### Option A — separate pipeline per worker

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#option-a--separate-pipeline-per-worker).

### Option B — one shared recognizer and aligner, with bounded worker threads

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#option-b--one-shared-recognizer-and-aligner-with-bounded-worker-threads).

### Concurrent-call gate result

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#concurrent-call-gate-result).

### Option C — candidate preparation/resampler (independent axis)

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#option-c--candidate-preparationresampler-independent-axis).

## Historical worker, thread, and memory decisions (recorded 2026-12-05/06)

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#historical-worker-thread-and-memory-decisions-recorded-2026-12-0506).

### CPU concurrency and memory cap

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#cpu-concurrency-and-memory-cap).

## Decision record (2026-12-05 and 2026-12-06)

[Read the full retained section](speech-throughput-evaluation-design-and-historical-decisions.md#decision-record-2026-12-05-and-2026-12-06).

## Limitations and unverified claims

- **Single machine:** one Windows host, 24 logical CPUs, 12 physical cores, and 31.6 GiB RAM. No measurements on Linux or macOS and no evidence for all supported CPUs.
- **Cold-cache scope:** one valid run per configuration; storage type was not recorded, and observed first-read rates were about 855–870 MB/s. There was no repetition or cold spread estimate. Workers analyzed the same first three selected clips before the measured barrier, so at most three distinct clips were pre-warmed in total; results do not cover a slow HDD or network share. The cold candidate full run used about 88% of machine CPU, so it still used all CPUs.
- **Population differences:** real 600-clip sample, synthetic 200-clip SAPI sweep, 40-input resampler synthetic run, and 14,380-clip full run are different populations and should not be cross-compared as repetitions.
- **Identity is not accuracy:** the comparison baseline is the harness sequential run (production preparation, four threads), not the production job. Byte-identical outputs show agreement with that baseline, not correct recognition or human-verified timings. No natural-speech accuracy conclusion follows from synthetic or aggregate identity.
- **Sweep identity evidence is limited:** completed rows in each 600-clip real sweep share the [harness digest described in the sweep evidence](speech-throughput-evaluation-measurements.md#production-preparation-concurrency-on-the-real-600-clip-sample), but per-clip transcript/timing counters are not retained and the digest is the harness's own evidence, not an independent identity check. The full-run result includes explicit counts for all three output identities.
- **Repeated-run spread:** candidate shared N=8,T=1/2/4 appears twice, with both runs retained. The retained `repeat_summary` reports relative wall-time spreads of 2.583% at T=1, 1.206% at T=2, and 0.066% at T=4. Cold runs were not repeated and have no spread estimate. Comparisons at the 1–5% level are within or near the warm observed spreads and should not be treated as conclusive without repeated measurements.
- **Preparation timing variability:** the real 600-clip sequential preparation measured about 187 s in a first pass and 209.506 s in the re-measured pass (about 12% apart on the same sample). The first-pass file was superseded and is not retained. Sweep repeats also differ by 0.07–2.6%; differences of a few percent should not be treated as significant.
- **Baseline gap:** this baseline is about 2 h 4 min; the separate #79 observation is about 1 h 45 min. Same setup/cache is not established. The cause remains unexplained; the maintainer chose not to investigate, and this gap does not change the conclusions here because speedups are relative to this harness's own baseline.
- **Memory-bandwidth explanation:** contention or memory bandwidth may explain diminishing scaling, but this is a **hypothesis**, not established by a bandwidth measurement.
- **SMT not isolated:** the machine had 12 physical and 24 logical CPUs; experiments did not isolate physical-core scheduling from simultaneous multithreading.
- **No concurrent application load:** utilization and throughput were measured without a controlled competing application workload.
- **Thread-safety evidence level:** wrapper review is complete with verdict “safe with conditions”; the controlled concurrent-call test passed on this machine, so its gate is met as evidence, not proof or a formal guarantee. Option B is supported and approved through the decision-log amendment (PR #115); implemented in PR #119 subject to the conditions in the [gate result](speech-throughput-evaluation-design-and-historical-decisions.md#concurrent-call-gate-result). The recognizer has no documented official Python thread-safety guarantee for sharing; the aligner has an execution-provider-failure reset risk, and the test did not cover forced-failure injection, cancellation, a wrapper state snapshot, slow storage (HDD/network), other hardware/driver/library versions, or GPU engines (historical research limitation, not a current gate). Since output equality against a sequential reference is checked, races that never alter output are not detectable. Option A remains the fallback if later evidence contradicts the test.
- **Limited implementation evidence:** the one real-installation run is recorded in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a). It does not qualify coordinator cancellation, per-clip failure isolation, or source-read behavior; repeated runs, CPU utilization, other CPU hardware and word-timing comparison remain unverified ([#123](https://github.com/heaje/muteinous/issues/123), [#104](https://github.com/heaje/muteinous/issues/104)). GPU measurements/qualification are historical under the [2026-12-08 CPU-only amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); no active GPU gate remains.
- **Candidate numerical generality:** bit-identical results on the 600-clip real sample and 14,380-clip downstream full run do not prove equivalence for every supported PCM format/rate/duration.
- **Resampler accuracy:** no human quality review of candidate-specific numerical differences is in the retained aggregates.
- **Synthetic timings:** SAPI-generated speech is not natural game audio and its audio/reference boundaries do not establish general recognition quality.

## Evidence provenance

[Read the full retained section](speech-throughput-evaluation-methods-provenance.md#evidence-provenance).

## Current contract and verification boundary

The current coordinator contract is in [Scheduled speech-analysis job](speech-recognition.md#scheduled-speech-analysis-job), and the implementation is in [PR #119](https://github.com/heaje/muteinous/pull/119). The representative real WAV result and prior sequential-throughput observation remain in [WAV scanning](wav-scanning.md#real-installation-validation-2026-11-30-local-only). The implementation measurement and its limits are summarized in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a). This report records historical benchmark results and decisions; it does not amend architecture decisions.

**Gap found during review (fixed by PR #114).** `Wav2Vec2Aligner.align` now raises `ClipAnalysisError` when the wav2vec2 frame stride is inconsistent. `analyze_clip` handles that aligner error and returns the per-clip `failed` result described in [Scheduled speech-analysis job](speech-recognition.md#scheduled-speech-analysis-job), preserving the documented per-clip isolation. The harness catches all exceptions in the occurrence body (read/verify, prepare and analysis; see `benchmarks/speech_throughput/common.py`) and records a `failed` assessment, so its failure counts could not detect this production gap. The condition was not reached in any retained run.

The wrapper review and controlled concurrent-call test supported option B as evidence, not proof or a formal guarantee; its implementation conditions remain recorded in the [gate result](speech-throughput-evaluation-design-and-historical-decisions.md#concurrent-call-gate-result) and the [decision log](architecture/decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity). The aligner frame-stride error-handling fix is merged in PR #114. Weighted cross-job reservations and queue plan-format changes are superseded by the [serial job amendment](architecture/decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution). Bounded in-job workers, settings, and preparation identity version 2 are implemented in PR #119; the ledger tracks verification. PR #131 implements the subsequent one-thread-per-worker and one-worker-per-physical-core recommendations (subject to RAM/clip limits) and audio-in-flight cap; see the current speech contract for the exact rules. Settings UI (#121) and application composition-root wiring (#122) remain absent. Slow-storage behavior, other CPU hardware performance, CPU utilization, and word-timing comparison remain unverified (#123/#104); GPU qualification was superseded by the 2026-12-08 CPU-only decision; the single implementation run is summarized in the [speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a). The 2 h 4 min versus about 1 h 45 min #79 baseline gap remains unexplained; the maintainer chose not to investigate it, and speedups here are relative to this harness's own baseline.

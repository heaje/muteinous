# Speech-throughput evaluation and proposal — Issue #82 — methods provenance

[Parent record and current limitations](speech-throughput-evaluation.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

## Scope, methods, and privacy

The experiment is an isolated research harness. It follows the production scan path, verifies inputs, uses the production analysis signature, and excludes warm-up from measured wall time. The harness path reimplements the per-stage split of `analyze_clip`; it is not a direct invocation of production `analyze_clip`. Real and synthetic sweeps are separate seeded populations. The four full-installation runs are separate from both samples. Read the [harness method and limitations](../benchmarks/speech_throughput/README.md#method-and-limitations) and [retained-results policy](../benchmarks/speech_throughput/results/README.md) before interpreting the tables.

Separate retained reference-verification runs compared every clip's harness result with production `analyze_clip` on the same prepared samples: 320 × 3 synthetic checks, 600 × 3 real-sample checks, and 14,380 × 1 full-run checks, all with zero mismatches. These are scoped equivalence checks, not timing runs or accuracy assessments; they do not establish production job-queue or persistence behavior. Results are in [`reference-verification.json`](../benchmarks/speech_throughput/results/reference-verification.json).

The experiments were run on one Windows machine with 24 logical CPUs and about 31.6 GiB RAM. The original sweep comparisons used uncontrolled cache state; the separately measured cold-cache runs are described in [Cold-cache measurement](speech-throughput-evaluation-measurements.md#cold-cache-measurement). There was no concurrent-application-load run. All values in the [measurements](speech-throughput-evaluation-measurements.md) are rounded to the precision retained in the current result files. Sweep speedup is relative to the production-preparation sequential T=4 row unless otherwise stated. CPU utilisation is the reported fraction of the 24-logical-CPU machine, not a reserved share or a per-worker core count.

For the candidate efficiency column only, **efficiency = throughput (audio seconds / second) ÷ (machine CPU utilisation × 24 logical CPUs)**. It expresses measured audio-seconds advanced per busy logical-CPU-second. It is a comparison aid, not a platform-independent efficiency rating. In this report, **peak working set** means the sum of per-process lifetime peak working sets in process mode; in other modes it is the maximum sampled sum across the process tree, using each process's peak working set when available and resident set size otherwise.

No game or installation name, source path, clip identifier, transcript, or per-clip record is disclosed. Raw experiment outputs and deny lists remain local.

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


# Retained results

Only allow-listed aggregate metrics are retained here. Raw runs, per-clip
records, source paths, names, identifiers and transcripts remain local.

## Production procedure

The publisher reads raw inputs from local paths, builds new output objects by
copying only approved numeric and enum fields, checks every output string
against path-separator and deny-list rules, and writes JSON plus compact
Markdown tables. The command below is the exact publisher invocation shape;
replace every placeholder with its corresponding local input path. Nothing from
the raw-input location should be copied into this directory.

| Output | Publisher inputs |
| --- | --- |
| `real-sweeps.json` / `.md` | `--raw-real-production <real-production-sweeps.jsonl>` and `--raw-real-candidate <real-candidate-sweeps.jsonl> <real-shared-wide-candidate-sweeps.jsonl>` |
| `synthetic-sweeps.json` / `.md` | `--raw-synthetic <synthetic-sweeps.jsonl>` |
| `real-full-runs.json` / `.md` | `--raw-real-full <real-full-runs.jsonl>` and `--full-run-records <real-sequential-t4.json> <real-processes-6x2.json> <real-shared-12x4-candidate.json> <real-shared-8x2-candidate.json>` |
| `profile-real.json` | `--profile-real <real-profile-summary.json>` and `--overhead-real <real-job-overhead.json>` |
| `profile-synthetic.json` | `--profile-synthetic <synthetic-profile-summary.json>` and `--overhead-synthetic <synthetic-job-overhead.json>` |
| `prepare-scaling-real.json` / `resample-candidate-real.json` / `batching-real.json` | `--scaling-real <real-prepare-scaling.json>`, `--resample-real <real-resample-candidate.json>`, and `--batching-real <real-batching.json>` |
| `prepare-scaling-synthetic.json` / `resample-candidate-synthetic.json` / `batching-synthetic.json` | `--scaling-synthetic <synthetic-prepare-scaling.json>`, `--resample-synthetic <synthetic-resample-candidate.json>`, and `--batching-synthetic <synthetic-batching.json>` |
| `reference-verification.json` / `.md` | `--reference-verification-synthetic <synthetic-reference-verification.jsonl>`, `--reference-verification-real-sample <real-reference-verification.jsonl>`, and `--reference-verification-real-full <real-full-reference-verification.jsonl>` |
| `environment.json` | Environment from the first `--full-run-records` input, plus OS metadata |
| All outputs | `--out <results-directory>` and `--deny-list <local-deny-list>` |

```powershell
.venv\Scripts\python.exe benchmarks\speech_throughput\publish.py --raw-real-production <real-production-sweeps.jsonl> --raw-real-candidate <real-candidate-sweeps.jsonl> <real-shared-wide-candidate-sweeps.jsonl> --raw-synthetic <synthetic-sweeps.jsonl> --raw-real-full <real-full-runs.jsonl> --full-run-records <real-sequential-t4.json> <real-processes-6x2.json> <real-shared-12x4-candidate.json> <real-shared-8x2-candidate.json> --profile-real <real-profile-summary.json> --profile-synthetic <synthetic-profile-summary.json> --overhead-real <real-job-overhead.json> --overhead-synthetic <synthetic-job-overhead.json> --scaling-real <real-prepare-scaling.json> --scaling-synthetic <synthetic-prepare-scaling.json> --resample-real <real-resample-candidate.json> --resample-synthetic <synthetic-resample-candidate.json> --batching-real <real-batching.json> --batching-synthetic <synthetic-batching.json> --reference-verification-synthetic <synthetic-reference-verification.jsonl> --reference-verification-real-sample <real-reference-verification.jsonl> --reference-verification-real-full <real-full-reference-verification.jsonl> --out <results-directory> --deny-list <local-deny-list>
```

The real sweeps use a seeded 600-clip sample. Production runs, candidate runs
and the later shared-wide candidate sweep are supplied together, with
superseded shared-memory refusals omitted. Synthetic sweeps use a seeded
200-clip sample from SAPI-generated audio. The four full-installation results
cover 14,380 clips; identity counts are computed by streaming comparisons
against the sequential baseline. Profile, prepare-scaling, resampler and
batching output reflects the same local samples as their raw experiments.
`environment.json` is derived from the captured run environment plus the OS
family and version, with only the documented machine/package/commit fields.

The retained production/candidate sweep files predate adoption: `production`
used the former per-output version-1 resampler, while `candidate` used the
phase-table algorithm. Candidate identity counts compare against the sequential
baseline using production preparation, so these retained comparisons did
compare the old and new resamplers. Rerunning the harness now uses phase-table
preparation identity version 2 for `production`; `candidate` uses a comparison
copy of that algorithm, so new production/candidate comparisons use the same
algorithm.

## Files

- `real-sweeps.json` / `.md` and `synthetic-sweeps.json` / `.md`: one aggregate
  row per preparation/mode/worker/thread configuration, with repeat indices,
  counts and a summary for repeated configurations.
- `real-full-runs.json` / `.md`: four full-installation aggregate rows and
  assessment, words and timing identity counts.
- `profile-real.json` / `profile-synthetic.json`: stage profiles, duration
  buckets, linear fits, preparation breakdowns, job cross-check and overhead
  attribution.
- `prepare-scaling-real.json` / `prepare-scaling-synthetic.json`,
  `resample-candidate-real.json` / `resample-candidate-synthetic.json`, and
  `batching-real.json` / `batching-synthetic.json`: numeric and enum experiment
summaries without clip-level detail.
- `environment.json`: CPU model, core counts, RAM size, OS family/version,
  Python and package versions, and repository commit.
- `reference-verification.json` / `.md`: per-run coverage and mismatch counts
  for synthetic, real-sample and real-full equivalence checks. These runs compare
  every clip's harness result with production `analyze_clip` on the same
  prepared samples. They are equivalence checks, not timing runs: their recorded
  wall times include the reference pass and must not be used. Verification runs
  are published separately and are not included in either sweeps table.

Raw outputs and the deny list remain local. Published data are
single-machine research results, not an adoption decision.

## Cold-cache results

Cold-cache aggregates are generated separately so publishing them does not
regenerate or change the existing results. The publisher compares each clip
stream with its warm reference using the same assessment, words, and byte-exact
timing comparison as the full-run publisher; the 600-clip reference-verification
stream is used only for identity, never timing.

```powershell
.venv\Scripts\python.exe benchmarks\speech_throughput\publish_cold.py --valid-runs <valid-cold-runs.jsonl> --superseded-runs <superseded-cold-runs.jsonl> --warm-sample-runs <warm-sample-reference-runs.jsonl> --warm-full-records <warm-full-runs.jsonl> --warm-sweeps <real-sweeps.json> --warm-full-results <real-full-runs.json> --probe-1 <cold-read-probe-1.json> --probe-2 <cold-read-probe-2.json> --purge-1 <cold-read-purge-1.json> --purge-2 <cold-read-purge-2.json> --out benchmarks\speech_throughput\results --deny-list <local-deny-list>
```

- `cold-cache.json` and `.md`: valid and superseded cold-window run aggregates,
  streaming identity counts, warm timing comparisons, purge evidence, stage
  busy times, and aggregate cold-read probes. Raw clip output and local paths
  are not retained.

The privacy checker is a narrow backstop for its explicit patterns and deny
list, not a comprehensive privacy scanner. Windows `typeperf` counter names
are locale-dependent; the cold-cache reader expects English names and fails
closed on non-English Windows.

## Controlled concurrent-call test

Run and publish an authorized local sample using only placeholders in this
document. Raw output stays local; the publisher copies allow-listed aggregates
only.

```powershell
.venv\Scripts\python.exe benchmarks\speech_throughput\concurrency_test.py --root <authorized WAV root> --models-root <models root> --out <scratch>\concurrency-raw.json --seed 1 --repeats 5
.venv\Scripts\python.exe benchmarks\speech_throughput\publish_concurrency.py --raw <scratch>\concurrency-raw.json --out benchmarks\speech_throughput\results --deny-list <local deny list>
```

[`concurrent-call-test.json`](concurrent-call-test.json) and
[`concurrent-call-test.md`](concurrent-call-test.md) contain scenario parameters,
aggregate mismatch/exception counts, exit codes and wall times. The publisher
does not retain clip identifiers or transcripts. Passing is evidence, not proof
of thread safety; one failure is conclusive. Recognizer-only and aligner-only
sharing are not localized because the production factory exposes only a
combined pipeline construction. The retained controlled run covers 300 clips,
five repetitions and 75 scenarios; all 75 passed with zero mismatches and
exceptions, all child exits zero, and no hangs/timeouts. See the
[evaluation's gate result](../../../docs/speech-throughput-evaluation.md#concurrent-call-gate-result)
for its scenario matrix, environment, conditions and limitations.

## Resampler rounding diagnosis

`resample-diagnosis.json` retains deterministic aggregate rounding errors
against exact rational tap distances, seeded-noise float32 difference rates,
and the verified hybrid-dispatch identity counts. Regenerate it with
`.venv\Scripts\python.exe benchmarks\speech_throughput\resample_diagnosis.py`.
The evidence shows that output-index float64 rounding grows for non-power-of-two
upsampling factors, while phase-local calculations remain bounded; the
power-of-two factors tested remain bit-identical. Hybrid dispatch was checked
at 0.2, 4.5, and 25 seconds for each tested source rate.

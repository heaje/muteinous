# Speech-throughput measurement harness — Issue #82

This is a local research harness, not product code or an adoption decision.
It is isolated from `src/`; application code must not import it. It measures
scan-backed per-clip analysis, thread configurations, concurrent scheduling,
result identity, and exploratory batching.

## Requirements and privacy

Use the repository's locked `.venv` (Python 3.14 with numpy, onnxruntime and
sherpa-onnx) and an existing offline model root. `psutil` is not a runtime
dependency; the locked environment provides it only through the dev dependency
group's `pytest-xdist[psutil]` extra. Corpus synthesis requires Windows SAPI. Do
not install dependencies or download models for this experiment. The commands
retain the #82 research methodology, not authorization for new runs. Obtain
applicable maintainer approval for real-model execution and real-installation
access; pass `--root` only to a separately authorized read-only input root and
never modify an installation. All raw output must live outside both the
repository and input installation. Raw files may contain paths and transcripts
and must remain local. Only `aggregate.py` output may be published, subject to
privacy checks and maintainer approval for real-installation aggregates. Never commit
paths, names, clip IDs, transcripts, or per-clip results.

## Commands

From repository root in PowerShell:

```powershell
.venv\Scripts\python.exe benchmarks\speech_throughput\corpus.py --out <scratch>\synthetic\corpus
.venv\Scripts\python.exe benchmarks\speech_throughput\profile.py --root <real WAV root> --models-root <models root> --out <scratch>\profile-real --sample 600 --seed 1 --threads 4
.venv\Scripts\python.exe benchmarks\speech_throughput\profile.py --root <synthetic WAV root> --models-root <models root> --out <scratch>\profile-synthetic --seed 1 --threads 4
.venv\Scripts\python.exe benchmarks\speech_throughput\profile.py --root <real WAV root> --models-root <models root> --out <scratch>\profile-real-verified --sample 600 --seed 1 --threads 4 --verify-reference-all
.venv\Scripts\python.exe benchmarks\speech_throughput\prepare_scaling.py --root <real WAV root> --out <scratch>\prepare-scaling-real.json --sample 600 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\prepare_scaling.py --root <synthetic WAV root> --out <scratch>\prepare-scaling-synthetic.json --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\resample_candidate.py --root <real WAV root> --models-root <models root> --out <scratch>\resample-candidate-real.json --sample 600 --seed 1 --threads 4
.venv\Scripts\python.exe benchmarks\speech_throughput\resample_candidate.py --root <synthetic WAV root> --models-root <models root> --out <scratch>\resample-candidate-synthetic.json --sample 40 --seed 1 --threads 4
.venv\Scripts\python.exe benchmarks\speech_throughput\resample_diagnosis.py
.venv\Scripts\python.exe benchmarks\speech_throughput\job_overhead.py --root <real WAV root> --models-root <models root> --out <scratch>\job-overhead-real.json --sample 300 --seed 1 --threads 4
.venv\Scripts\python.exe benchmarks\speech_throughput\job_overhead.py --root <synthetic WAV root> --models-root <models root> --out <scratch>\job-overhead-synthetic.json --sample 120 --seed 1 --threads 4
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <real WAV root> --models-root <models root> --raw <scratch>\real-runs.jsonl --out <scratch>\children --preset threads-sweep --sample 600 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <real WAV root> --models-root <models root> --raw <scratch>\real-runs.jsonl --out <scratch>\children --preset concurrency-sweep --sample 600 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <real WAV root> --models-root <models root> --raw <scratch>\real-runs.jsonl --out <scratch>\children --preset shared-sweep --sample 600 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <real WAV root> --models-root <models root> --raw <scratch>\real-candidate-runs.jsonl --out <scratch>\children --preset candidate-threads-sweep --prepare candidate --sample 600 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <real WAV root> --models-root <models root> --raw <scratch>\real-candidate-runs.jsonl --out <scratch>\children --preset candidate-concurrency-sweep --prepare candidate --sample 600 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <real WAV root> --models-root <models root> --raw <scratch>\shared-wide-candidate.jsonl --out <scratch>\children --preset shared-wide --prepare candidate --sample 600 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <synthetic WAV root> --models-root <models root> --raw <scratch>\synthetic-runs.jsonl --out <scratch>\children --preset threads-sweep --sample 200 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <synthetic WAV root> --models-root <models root> --raw <scratch>\synthetic-runs.jsonl --out <scratch>\children --preset concurrency-sweep --sample 200 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <synthetic WAV root> --models-root <models root> --raw <scratch>\synthetic-runs.jsonl --out <scratch>\children --preset shared-sweep --sample 200 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <synthetic WAV root> --models-root <models root> --raw <scratch>\synthetic-candidate-runs.jsonl --out <scratch>\children --preset candidate-threads-sweep --prepare candidate --sample 200 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <synthetic WAV root> --models-root <models root> --raw <scratch>\synthetic-candidate-runs.jsonl --out <scratch>\children --preset candidate-concurrency-sweep --prepare candidate --sample 200 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <real WAV root> --models-root <models root> --raw <scratch>\full-runs.jsonl --out <scratch>\children --config <full-run-config.json>
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <synthetic WAV root> --models-root <models root> --raw <scratch>\one-run.jsonl --out <scratch>\children --config <config.json> --clips-out <scratch>\one-run.clips.jsonl --sample 320
.venv\Scripts\python.exe benchmarks\speech_throughput\cold_cache.py status
.venv\Scripts\python.exe benchmarks\speech_throughput\batching.py --root <WAV root> --models-root <models root> --out <scratch>\batching.json --sample 64 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\aggregate.py aggregate --raw <scratch>\runs.jsonl --out <publishable>\aggregate.json --check-no-identifiers --deny-list <local deny list>
.venv\Scripts\python.exe benchmarks\speech_throughput\aggregate.py compare --baseline <baseline run JSON> --other <other run JSON>
.venv\Scripts\python.exe benchmarks\speech_throughput\aggregate.py compare --baseline <runs.jsonl> --baseline-index <index> --other <runs.jsonl> --other-index <index>
.venv\Scripts\python.exe benchmarks\speech_throughput\publish.py --raw-real-production <runs.jsonl> --raw-real-candidate <runs.jsonl> --raw-synthetic <runs.jsonl> --raw-real-full <runs.jsonl> --full-run-records <baseline.json> <processes.json> <shared-a.json> <shared-b.json> --profile-real <summary.json> --profile-synthetic <summary.json> --overhead-real <overhead.json> --overhead-synthetic <overhead.json> --scaling-real <scaling.json> --scaling-synthetic <scaling.json> --resample-real <resample.json> --resample-synthetic <resample.json> --batching-real <batching.json> --batching-synthetic <batching.json> --out benchmarks/speech_throughput/results --deny-list <local deny list>
.venv\Scripts\python.exe benchmarks\speech_throughput\concurrency_test.py --root <authorized WAV root> --models-root <models root> --out <scratch>\concurrency-raw.json --seed 1 --repeats 5
.venv\Scripts\python.exe benchmarks\speech_throughput\publish_concurrency.py --raw <scratch>\concurrency-raw.json --out benchmarks\speech_throughput\results --deny-list <local deny list>
.venv\Scripts\python.exe benchmarks\speech_throughput\concurrency_test.py --self-check
.venv\Scripts\python.exe -m unittest discover -s benchmarks/speech_throughput
.venv\Scripts\python.exe -m ruff check benchmarks/speech_throughput
.venv\Scripts\python.exe -m ruff format --check benchmarks/speech_throughput
```

The retained real sweeps use 600 clips with seed 1; retained synthetic sweeps
use a 200-clip sample from the 320-clip generated corpus. The retained profiles
use 600 real clips and all 320 synthetic clips (no `--sample` for synthetic).
Preparation scaling uses 600 real clips and the `prepare_scaling.py` default of
40 synthetic clips. Resample-candidate uses 600 real clips and a 40-clip
synthetic sample. Retained job-overhead runs use 300 real clips and 120
synthetic clips. Full-installation runs omit `--sample` and process all 14,380
clips. `--verify-reference-all` is optional and defaults off; on
`profile.py` or `sweep.py`, it compares every clip with production
`analyze_clip`. The comparison runs after the harness result is captured: it is
excluded from stage timings, but included in the overall wall time, so verified
runs are for equivalence checking, not timing.

For one custom configuration, write its JSON to a local file and pass that file
to `sweep.py --config <config.json>` (inline JSON is also accepted). The
`processes` mode uses spawn-based worker processes; each loads and warms a model
pipeline before a shared measured-start barrier. `threads` uses one pipeline
per thread, while `shared` shares one pipeline among threads. Timeout and
memory refusals are retained as status-bearing JSONL rows. Configuration memory
projection is `workers × 2.6 GB + 1 GB` for `threads` and `processes`; `shared`
projects `2.6 GB + 1 GB + workers × intra-op threads × 0.1 GB`, against
`--max-memory-gb` (default 24). The `shared-wide` preset covers workers 8, 10, 12, 16, and 24,
with intra-thread counts 1–4 subject to at most 64 total worker threads.
Run metadata is appended to the raw JSONL. Per-clip results stream to separate
completion-order JSONL files and are recorded by `clips_file`; `--clips-out`
selects the file for a one-config run. Without `--sample`, all discovered clips
are measured with bounded parent memory, and progress is written to stderr each
500 completed clips. The digest is computed in scan order from a temporary
disk-backed index. `aggregate.py compare` compares streamed clip files without
loading the full runs into memory. Pass two single-record JSON files with
`--baseline` and `--other`, or pass a `runs.jsonl` to each and select records
using `--baseline-index` and `--other-index`. For full streamed runs, pass the
single-run record JSON files; their `clips_file` references are resolved
relative to each record file. The aggregate contains only config-level timing,
resource, preparation-axis and identity metrics.

## Retained publication

`publish.py` accepts local inputs as explicit paths and emits only allow-listed
aggregate metrics. Supply production and candidate real sweep files together
under their corresponding options; real shared-wide candidate runs belong in
the candidate list. The real sample is a seeded 600-clip sample, and the
synthetic sample is a seeded 200-clip sample. Full-installation results cover
14,380 clips. The synthetic corpus is SAPI-generated. Only shared-mode memory
refusals superseded by a completed run of the same configuration in another
input are excluded; unsuperseded refusals remain in the aggregate. Raw outputs
and deny-list data remain local; never publish raw runs, clip files, transcripts
or source paths.

`real-sweeps.json` and `synthetic-sweeps.json` contain per-configuration
timing, throughput, resource, assessment-count and digest aggregates; matching
`.md` files are compact tables. `real-full-runs.json` and `.md` contain the
four full-installation runs and per-clip identity counts against the sequential
baseline. `profile-real.json` and `profile-synthetic.json` contain stage totals
and shares, duration buckets, linear fits, preparation breakdown, job
cross-checks and job-overhead attribution. `prepare-scaling-{real,synthetic}.json`,
`resample-candidate-{real,synthetic}.json` and
`batching-{real,synthetic}.json` contain allow-listed experiment summaries.
`environment.json` records the CPU, cores, RAM, OS family/version, package
versions and repository commit. These are one-machine research observations,
not an adoption recommendation.

Presets accept `--prepare production` (default) or `--prepare candidate`.
An explicit `prepare` in a config file controls that run. Full-run config
examples (without `--sample`, so all discovered clips are used):

```json
{"mode":"shared","workers":8,"intra_threads":4,"prepare":"candidate"}
{"mode":"sequential","workers":1,"intra_threads":4}
```

Pass either file with `--config <config.json> --clips-out <path>`.
Sweep configs accept `prepare: production` (default) or `prepare: candidate`.
`production` uses the product preparation path, including the phase-table
resampler with preparation identity version 2. `candidate` runs a comparison
copy of that same phase-table algorithm; decoding, mono mixing and the rest of
preparation remain the production behavior. Candidate presets vary only
preparation-compatible configurations.

## Method and limitations

The harness discovers and analyzes WAV files through the production installation
scan path and verifies each source fingerprint before using it. Its signature
is the production analysis signature. SAPI synthesis writes 48 kHz mono PCM,
with resampled 22.05 kHz and 24-bit examples. Warm-up is excluded from measured
wall time. Page-cache state is uncontrolled; warm-up does not control it.
Results are one-machine observations, not a policy recommendation. Each worker
warms the same first three selected clips before the measured-start barrier; at
most three distinct clips are therefore pre-warmed in total, not three per
worker.

## Cold-cache procedure

On Windows, an administrator PowerShell session is required to purge the
standby list. From the repository root, use the same synthetic or otherwise
authorized corpus. The purge/probe pair remains useful for independent
evidence; the sweep also purges itself after its scan:

```powershell
.venv\Scripts\python.exe benchmarks\speech_throughput\cold_cache.py purge
.venv\Scripts\python.exe benchmarks\speech_throughput\cold_cache.py probe --root <WAV root> --sample 20 --seed 1
.venv\Scripts\python.exe benchmarks\speech_throughput\sweep.py --root <WAV root> --models-root <models root> --raw <scratch>\cold-runs.jsonl --out <scratch>\children --config <config.json> --sample 20 --seed 1 --cache-state-label cold --purge-after-scan
```

The purge first flushes modified pages and then purges the standby list. It also
drops cached data used by other applications. A subsequent model load and
warm-up can be slower, but these occur before the measured window. The
before/after standby counters and the probe's first-versus-second read ratio
provide evidence of cache state and effectiveness. The production scan reads
and fingerprints every file before selection; purging only before launching
the sweep lets that scan warm the audio again. `--purge-after-scan` purges
after scan and selection, before pipeline construction and worker warm-up.
The run is published as a valid cold window only when its cold label,
`--purge-after-scan`, recorded successful purge evidence, and start-of-window
standby counter are present, and the plausibility bound
`standby_cache_bytes_at_start < 0.5 * selected_audio_bytes + 2 GiB` passes. This
bound is only a plausibility check, not evidence that the selected audio was
cold. For the 600-clip run, 1.01 GiB standby at start is consistent with models
and libraries only (the pinned recognizer and aligner model files total about
0.97 GiB; see [model artifacts](../../docs/speech-recognition.md#pinned-model-artifacts-and-provenance));
construction (purge after scan and before the measured window, aborting on purge
failure) and recorded purge evidence support validity. For the full run, the
bound is informative only roughly: its threshold is about 4.11 GiB versus 4.22
GiB selected audio. Workers all analyze the same first three selected clips
before the measured window, so at most three distinct clips are pre-warmed in
total. Unprivileged runs cannot purge; they may still use `status` and `probe`.
Raw probe output contains only aggregate counts and timings.

`sweep.py` records `standby_cache_bytes_at_start` after its measured-start
barrier; counter failures are retained as null. `--cache-state-label` is an
optional `warm` or `cold` label on the run record.

`batching.py` is exploratory. Recognition compares sherpa's public stream batch
decoding with per-stream decoding; alignment compares padded ONNX batches with
the production per-clip aligner, retaining per-utterance normalization before
padding. Both bypass wrapper cancellation/error handling and are not
product-compatible measurements. `profile.py --job-crosscheck` additionally
submits the selected clips through the production scan and speech-job path and
reports the pipeline-factory and validation timings, remaining job-path time,
and comparisons with both harness stage sum and full harness wall time.

For clips of at most one piece, `analyze_prepared_occurrence` reimplements
`analyze_clip`'s control flow stage by stage so the harness can report separate
timings. Longer clips go through production `analyze_clip` with lightweight
recognizer and aligner wrappers that accumulate stage time across piece calls;
remaining elapsed time is reported as `other`. `analyze_occurrence` reimplements
source reading, verification, and preparation, then uses the applicable prepared
analysis path. Controlled fake-pipeline tests compare both paths with
`analyze_clip`, including a multi-piece case. `--verify-reference-all` compares
the full `analyze_occurrence` path with production `analyze_clip` for every
processed clip.

The `analyze_occurrence` harness wraps the full occurrence body—source read and
verification, preparation, and analysis—in a try block; its `except Exception`
records a `failed` assessment. The production speech job catches `ValueError`
and `UnsupportedFormat`, `MalformedFormat`, `UnstableSourceError`, or `OSError`
around source reading and preparation. `ClipAnalysisError` is handled inside
`analyze_clip`. The wav2vec2 frame-stride error was fixed in PR #114: the aligner
now raises `ClipAnalysisError`, allowing the per-clip failed result to be
recorded. The harness's `failed` counts could not detect the original production
gap, and that condition was not reached in any retained run.

## Controlled concurrent calls

`concurrency_test.py` first computes a sequential reference for every selected
clip, then starts each adversarial scenario in a fresh subprocess with all
workers released by a barrier. A timeout or native child crash is retained as a
failed scenario. Scenarios repeat with seeded work orders and compare canonical
per-clip outputs; only counts and approved environment fields are published.
`--self-check` exercises both a perturbed result and an intentionally unsafe
fake shared buffer. The production pipeline factory constructs recognizer and
aligner together, so this harness cannot isolate sharing of one stage without
changing the production factory. A passing result is evidence, not proof of
thread safety; a single failure is conclusive.

The retained authorized run is available as aggregate-only
[`concurrent-call-test.json`](results/concurrent-call-test.json) and
[compact Markdown](results/concurrent-call-test.md); its procedure and
interpretation are documented in the [results README](results/README.md#controlled-concurrent-call-test)
and [evaluation gate result](../../docs/speech-throughput-evaluation.md#concurrent-call-gate-result).

For a local authorized sample, retain raw data outside the repository:

```powershell
.venv\Scripts\python.exe benchmarks\speech_throughput\concurrency_test.py --root <authorized WAV root> --models-root <models root> --out <scratch>\concurrency-raw.json --seed 1 --repeats 5
.venv\Scripts\python.exe benchmarks\speech_throughput\publish_concurrency.py --raw <scratch>\concurrency-raw.json --out benchmarks\speech_throughput\results --deny-list <local deny list>
```

`prepare_scaling.py` compares sequential preparation, thread pools, and spawned
process pools. Threads reuse preloaded source blocks; process workers read their
own selected clips, so process wall time includes startup, I/O, and output
transfer. CPU time combines the parent delta with each worker's measured CPU
delta once. Outputs are compared bit-for-bit against sequential preparation.

`resample_candidate.py` compares its local `phase_table_resample` implementation,
a copy of the product's phase-table algorithm, with `per_output_resample`, the
retained former version-1 implementation. Harness runs use that comparison copy
through `prepare_candidate`; product preparation uses its own phase-table
implementation at version 2. The script reports synthetic rate/duration and
sampled-corpus timing/identity summaries, then compares downstream assessment,
words, and timings using the per-output baseline versus the phase-table copy
with the same recognition/alignment stage calls. Retained
result files predate adoption of the phase-table algorithm; their
`production`/`candidate` labels describe those historical runs.

`job_overhead.py` runs a normal and cProfile-instrumented production speech job
against a harness pass. It reports per-clip stage, progress, source-operation,
analysis and GC timing indicators. Inclusive profiler categories and queue-drain
wait are diagnostic (not additive); unexplained remainder stays explicitly
unattributed rather than being assigned speculatively.

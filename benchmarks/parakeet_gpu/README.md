# Parakeet GPU research benchmarks

This directory contains two local-only research tools; neither is part of
production inference:

- `probe.py` synthesizes speech and compares the pinned sherpa-onnx baseline
  with onnx-asr Parakeet TDT on WebGPU, CPU, or with a CPU decoder. It records
  timing, transcript agreement/WER, ONNX Runtime profiles and placement
  metadata.
- `run_job.py` runs the existing read-only installation scan and speech job
  through the existing backend factory seam. `speech_job.py` measures speech
  jobs, and `research_aligner.py` provides the opt-in, local NeMo CTC research
  aligner. `microbatch.py` batches recognition; `stage_metrics.py` collects
  per-stage timing. The runner stores sanitized logs and generated artifacts
  in the requested external output directory.

Keep models, audio, transcripts, profiles, logs and results outside this
repository. These tools are research-only, require local dependencies and
model files, and should only be run against a maintainer-approved installation.

## Synthetic probe

Pass local model directories and the baseline Python explicitly. For example:

```powershell
<candidate-python> benchmarks\parakeet_gpu\probe.py --models <local-model-dir> --baseline-models <copied-model-store> --baseline-python <baseline-python> --out <outside-repository-results>
```

The candidate directory must contain the pinned Hugging Face artifacts
(`encoder-model.onnx`, its data file and INT8 variant, decoder/joint ONNX and
INT8 variant, `nemo128.onnx`, `vocab.txt`, and `config.json`). Timed
recognition excludes synthesis, model loading and alignment; first-use costs
are reported separately. Placement profiling is a separate short run.

## Real-installation speech job

Example candidate invocation:

```powershell
<candidate-python> benchmarks\parakeet_gpu\run_job.py --root <approved-installation-root> --models-root <offline-model-store> --candidate-models <candidate-model-dir> --out <outside-repository-results> --role candidate --workers 10 --aligner-threads 1 --decoder-threads 2 --batch-size 8 --max-wait-ms 5 --subset-size 3000 --seed 125
```

For repeatable padded input shapes, add `--batch-length-buckets-seconds 2,4,8,16,30`.
The final bucket extends in 30-second steps; requests are grouped by bucket,
each clip is padded to its bucket width, and its original sample count is passed
to the recognizer. `--batch-length-bucket-ms` remains available for fixed-width
buckets. `--batch-max-padded-seconds` optionally limits a batch's total padded
audio duration (batch count multiplied by bucket width). A clip whose own
padded duration exceeds the cap is still recognized alone. When omitted, the
existing batch-size-only limit applies.

For a baseline, use `--role baseline` and omit `--candidate-models`. The
runner supports `--research-aligner nemo-int8` as an explicit opt-in experiment;
it is not an application backend. The runner uses separate child processes for
baseline/candidate, samples system CPU, and can sample GPU counters with
`--sample-gpu`. Batch size may not exceed worker count. The batch queue has a
single inference thread and is joined before return. The default timeout is
1800 seconds.

Pass `--word-timings` to additionally write one local `word-timings.jsonl`
record per analyzed word, containing its segment identifier and word interval.
Keep this artifact outside the repository; it contains transcript text.

`RESULTS.md` records the aggregate findings from the completed December 8,
2026 experiments and their limitations.

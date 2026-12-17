# How to reproduce or revisit the GPU speech research

Research evidence only; GPU speech recognition was not adopted ([CPU-only amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)). Harness code is on [branch `archive/gpu-speech-research-125`](https://github.com/heaje/muteinous/tree/archive/gpu-speech-research-125/benchmarks/parakeet_gpu), not in main.


## What was run

The research compared the existing sherpa-onnx Parakeet TDT 0.6B v2 int8 CPU path with the full-precision Parakeet TDT 0.6B v2 model using ONNX Runtime WebGPU for the encoder and CPU decoding. The harness also included a synthetic recognition probe, a read-only installation speech job, and an opt-in local NeMo CTC aligner experiment. It is research tooling, not production inference.

The harness is preserved on the archive branch. Check it out separately (from the repository root):

```powershell
git worktree add ../gpu-archive archive/gpu-speech-research-125
```

Keep models, audio, transcripts, profiles, logs and results outside the repository; use only an installation approved for the research.

## Reproduce

Use local model directories and explicitly selected Python environments. The synthetic probe command is:

```powershell
<candidate-python> benchmarks\parakeet_gpu\probe.py --models <local-model-dir> --baseline-models <copied-model-store> --baseline-python <baseline-python> --out <outside-repository-results>
```

The candidate directory contains the pinned Hugging Face artifacts (`encoder-model.onnx`, its data file and INT8 variant, decoder/joint ONNX and INT8 variant, `nemo128.onnx`, `vocab.txt`, and `config.json`). Recognition timing excludes synthesis, model loading and alignment; first-use costs are reported separately. Placement profiling is a separate short run.

For an approved real installation, run:

```powershell
<candidate-python> benchmarks\parakeet_gpu\run_job.py --root <approved-installation-root> --models-root <offline-model-store> --candidate-models <candidate-model-dir> --out <outside-repository-results> --role candidate --workers 10 --aligner-threads 1 --decoder-threads 2 --batch-size 8 --max-wait-ms 5 --subset-size 3000 --seed 125
```

For repeatable padded shapes, add `--batch-length-buckets-seconds 2,4,8,16,30`. The last bucket extends in 30-second steps. Requests are grouped by bucket and each clip is padded to that bucket width while its original sample count is passed to the recognizer. `--batch-max-padded-seconds` limits total padded audio per batch (batch count times bucket width); an individual clip above the cap is recognized alone. Without it, the existing batch-size-only limit applies.

For a baseline use `--role baseline` and omit `--candidate-models`. `--research-aligner nemo-int8` opts in to the local research aligner; it is not an application backend. The runner uses separate child processes for baseline and candidate, samples system CPU, optionally samples GPU counters with `--sample-gpu`, and requires batch size no greater than worker count. The batch queue has one inference thread and is joined before return; default timeout is 1800 seconds. `--word-timings` writes local transcript-bearing word timing records; keep them outside the repository.

## Pinned versions and findings

Inputs were `istupakov/parakeet-tdt-0.6b-v2-onnx` at `0bbb45a3365852604aef28b538a8f066f4ccaa85` (full precision GPU, int8 CPU check), `onnx-asr` 0.12.0, `onnxruntime-ep-webgpu` 0.6.0, `onnxruntime` 1.32.0, `sherpa-onnx` 2.0.3 and NumPy 2.5.5. See the [complete results and limitations](gpu-speech-results.md).

Key findings for anyone revisiting the work:

- Variable padding made repeated transcripts differ; fixed-length buckets (4, 8, 16 and 30 seconds, with 30-second steps above) produced identical transcripts in the recorded full runs. The bucket scheme changes results and therefore would be part of recognizer identity.
- Long clips without a padded-audio cap nearly filled a 20 GB GPU. The recommended cap was 240 padded seconds per batch; a clip that individually exceeds the cap still runs alone.
- The encoder ran on WebGPU and decoder on CPU in the recommended setup.
- Results were from one machine and GPU vendor, with limited repetitions; there was no Linux/macOS, other-vendor, game-running or no-usable-GPU qualification.
- GPU performance gains were modest in the full run, and CPU-only configuration changes also reduced CPU time. GPU recognition was not adopted.

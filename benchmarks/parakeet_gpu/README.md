# Parakeet WebGPU research probe

Local-only research harness for comparing the locked sherpa-onnx CPU recognizer
with onnx-asr's Parakeet TDT model on WebGPU. It supports sequential decoding,
duration-bucketed batches, CPU-only inference, and a CPU TDT decoder. It records
per-clip wall/CPU times, WER, ONNX Runtime profile events by session and
provider, selected EP-device metadata, and Windows GPU counter samples when
invoked by the parent process.

Keep all models, synthesized audio, profiles, and results outside the
repository. Run the parent with the candidate Python and pass the baseline
Python explicitly. The parent synthesizes speech through Windows SAPI, runs
the GPU and GPU-encoder/CPU-decoder timed runs, a single sherpa baseline, and
separate 12-clip placement-profile runs in sequential child processes. Timed
runs have profiling disabled and do not sample GPU counters. Placement runs
sample process-specific GPU counters once. Child stdout/stderr are drained
concurrently into sanitized logs under `--out/logs`, avoiding pipe-buffer
deadlocks. Results and profiles remain under `--out`. No real audio, game
installation, or production model manifest is used.

The harness takes every local path as a command-line argument. `--mode all`
runs both candidate placements and the baseline once over the same synthesized
clips. Example:

```powershell
<candidate-python> benchmarks\parakeet_gpu\probe.py --models <local-model-dir> --baseline-models <copied-model-store> --baseline-python <baseline-python> --out <outside-repository-results>
```

The candidate model directory must contain the pinned Hugging Face files:
`encoder-model.onnx`, `encoder-model.onnx.data`, `encoder-model.int8.onnx`,
`decoder_joint-model.onnx`, `decoder_joint-model.int8.onnx`, `nemo128.onnx`,
`vocab.txt`, and `config.json`. This harness is exploratory: its recognition
timings exclude synthesis, model loading, and alignment; cold model/session and
first inference are reported separately from warm per-clip recognition. The
timed output includes first-use cost by input shape, transcript agreement and
WER against the sherpa baseline, plus per-batch transcript differences and WER
against sequential recognition. Placement profiles include provider node
counts; the one-shot GPU counter sample reports dedicated memory and engine
utilization for this single-adapter RX 7900 XT system.

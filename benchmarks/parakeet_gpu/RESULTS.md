# Parakeet GPU research results (#125)

Measured 2026-12-08 on one Windows 11 machine: Ryzen 9 9900X (24 logical CPUs), about 32 GB RAM, Radeon RX 7900 XT. Research measurements, not production qualification. Installations are labelled A, B and C; per-clip outputs stay local.

Pinned inputs: `istupakov/parakeet-tdt-0.6b-v2-onnx` at `0bbb45a3365852604aef28b538a8f066f4ccaa85` (full precision for the GPU, int8 for the CPU check), `onnx-asr` 0.12.0, `onnxruntime-ep-webgpu` 0.6.0, `onnxruntime` 1.32.0, `sherpa-onnx` 2.0.3 (today's path), NumPy 2.5.5.

"Today" is the production CPU path: sherpa-onnx Parakeet int8, 8 workers × 2 threads, current aligner. "GPU" is the encoder on WebGPU and the decoder on the CPU. The selected GPU configuration is 10 workers, batches of up to 8, 5 ms maximum wait, 2 decoder threads, 1 aligner thread.

## Result against the maintainer's limits (installation A, 14,380 clips)

| Limit | Today | Selected GPU | Result |
|---|---|---|---|
| Speech job no slower | 634.5 s, 634.8 s | 547.4 s, 547.7 s | Pass (about 14% faster) |
| Job CPU time at most half | 6,775 s, 6,776 s | 3,275 s, 3,285 s | Pass (48%) |
| Listed words recognized not fewer | 304 of 328 | 305 of 328 | Pass |
| Full run without crash or GPU loss | | no failed assessments, no display reset events | Pass |

The two runs of each were alternated in one session.

## All full runs on installation A

| Configuration | Speech wall (s) | Process CPU (s) | Failed assessments |
|---|---:|---:|---:|
| Today 8×2, first | 646.6 | 6,901 | 0 |
| Today 8×2, repeat | 640.7 | 6,780 | 0 |
| Today 8×2, alternating run 1 | 634.5 | 6,775 | 0 |
| Today 8×2, alternating run 2 | 634.8 | 6,776 | 0 |
| CPU-only control 8×1 | 658.3 | 5,192 | 0 |
| CPU-only control 11×1 | 586.0 | 6,315 | 0 |
| GPU, 8 workers, first | 608.9 | 3,087 | 0 |
| GPU, 8 workers, repeat | 653.1 | 3,249 | 0 |
| Selected GPU, run 1 | 547.4 | 3,275 | 0 |
| Selected GPU, run 2 | 547.7 | 3,285 | 0 |
| Today with NeMo aligner | 436.4 | 4,544 | 19 |
| Selected GPU with NeMo aligner | 397.5 | 1,107 | 37 |

- Part of the CPU saving does not need a GPU: today's recognizer at 1 thread used about 25% less CPU at about today's speed. Against that control the selected GPU used about 37% less CPU.
- The NeMo aligner is research-only. All its failures were "recognized word exceeds decoded duration". Its word timing was not measured here.

## Recognition probe (243 synthetic clips, mean 3.3 s, no alignment)

| Configuration | ms per clip |
|---|---:|
| Today's recognizer, one at a time, 4 threads | 80.5 |
| GPU encoder and decoder, one at a time | 80.2 |
| GPU encoder and decoder, batch 16 | 40.5 |
| GPU encoder, CPU decoder, one at a time | 55.2 |
| GPU encoder, CPU decoder, batch 16 | 14.6 |

## Parallelization (fixed 3,000-clip subset of A)

| Workers | Batch | Aligner threads | Wait (ms) | Wall (s) | CPU (s) |
|---:|---:|---:|---:|---:|---:|
| today 8×2 | | 2 | | 130.6 | 1,392 |
| 8 | 8 | 1 | 5 | 127.3 | 638 |
| 10 | 8 | 1 | 5 | 114.9 | 677 |
| 10 | 10 | 1 | 5 | 114.5 | 674 |
| 10 | 8 | 1 | 25 | 120.4 | 659 |
| 10 | 8 | 2 | 5 | 112.0 | 728 |

In the selected full runs the single inference thread was about 88% busy (about 281 s encoder, 160 s decoder, 34 s features). Not tried: length-bucketed pooling, feature preparation in the callers, fixed-length padding, several GPU sessions or processes, and a pipelined decoder (it would need onnx-asr's decode loop replaced).

## Accuracy (the 300-clip subtitled sample from the M2.0 investigation, 328 listed words)

| Engine | WER vs subtitle (S/D/I) | Listed words |
|---|---|---:|
| Today (int8, sherpa-onnx) | 9.96% (138/38/102) | 304 |
| GPU full precision, one at a time | 10.07% (136/37/108) | 305 |
| GPU full precision, batched | 10.07% (136/37/108) | 305 |
| int8 on plain ONNX Runtime, CPU | 10.14% (141/32/110) | 305 |

The GPU path recognized 6 listed words today's path missed and missed 5 it recognized. The earlier investigation recorded 300 for today's recognizer; the difference was not isolated.

## Agreement with today's path (not accuracy)

Normalized word difference ignores case and punctuation and is relative to today's word count.

| Audio | Clips | Word difference |
|---|---:|---:|
| A, English voice | 6,804 | 3.2% |
| A, Japanese voice | 6,795 | 87.2% |
| A, sound effects | 781 | 110.4% |
| B, English voice | 1,036 | 14.1% |
| B, Japanese voice | 1,036 | 80.8% |
| B, sound effects | 656 | 103.5% |
| C, sound effects only | 827 | 69.9% |

The recognizer is English-only, so differences on other audio say nothing about quality. On English lines of four or more words, 4,060 of 4,122 (A) and 261 of 281 (B) differ by at most a quarter of their words.

## Other installations

| Installation | Clips | Today wall / CPU (s) | Selected GPU wall / CPU (s) | Failed assessments |
|---|---:|---:|---:|---:|
| B | 2,728 | 77.8 / 843 | 72.0 / 323 | 0 |
| C | 827 | 16.9 / 185 | 17.7 / 47 | 0 |

On the small installation C the GPU path was slightly slower.

## Repeatability

Today's path gave identical transcripts in two runs of A. The GPU path did not: between its two selected runs, 9 of 6,763 English voice clips with text and 73 of 6,297 Japanese ones differed after normalization. Batch composition depends on timing and is the likely cause; this was not isolated. Adoption would have to address this.

## Video memory

Adapter-wide dedicated memory during a 3,000-clip run: 5.4 GB before, 9.4 GB peak, 5.4 GB after (about 4.0 GB more).

## Limitations

- One machine and one GPU vendor.
- Accuracy comes from one game, 300 clips, with subtitles as the reference.
- Most configurations ran once or twice.
- Word timing was not compared.
- The GPU configuration uses different worker and thread counts from today's.
- Per-process GPU counters returned no samples; placement rests on ONNX Runtime profiles showing WebGPU nodes and on this machine having one GPU. Some encoder nodes run on the CPU by ONNX Runtime's choice.
- Process CPU time excludes work the driver may do in other processes.
- The accuracy scoring scripts are adapted copies kept outside the repository.
- The harness replaces functions in the validation script and a private model attribute; it is not production code.

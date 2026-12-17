# Parakeet GPU research results (#125)

Research evidence only; GPU speech recognition was not adopted ([CPU-only amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)). Harness code is on [branch `archive/gpu-speech-research-125`](https://github.com/heaje/muteinous/tree/archive/gpu-speech-research-125/benchmarks/parakeet_gpu), not in main.

Measured 2026-12-08 on one Windows 11 machine: Ryzen 9 9900X (24 logical CPUs), about 32 GB RAM, Radeon RX 7900 XT (20 GB). Research measurements, not production qualification. Installations are labelled A, B and C; per-clip outputs stay local.

Pinned inputs: `istupakov/parakeet-tdt-0.6b-v2-onnx` at `0bbb45a3365852604aef28b538a8f066f4ccaa85` (full precision for the GPU, int8 for the CPU check), `onnx-asr` 0.12.0, `onnxruntime-ep-webgpu` 0.6.0, `onnxruntime` 1.32.0, `sherpa-onnx` 2.0.3 (today's path), NumPy 2.5.5.

## Terms

- **Today:** the production CPU path, sherpa-onnx Parakeet int8, 8 workers × 2 threads, current aligner.
- **GPU:** the encoder on ONNX Runtime WebGPU and the decoder on the CPU, behind a batching queue, with 10 workers, batches of up to 8, 5 ms maximum wait, 2 decoder threads and 1 aligner thread.
- **Variable padding:** the first GPU setup; each clip is padded to the longest clip in its batch.
- **Recommended:** the GPU setup with clips padded to 4, 8, 16 or 30 s (30 s steps above) whatever their neighbours, and a cap of 240 padded seconds per batch.

## Result against the maintainer's limits (installation A, 14,380 clips)

Recommended setup against today, run in the same conditions:

| Limit | Today | Recommended | Result |
|---|---|---|---|
| Speech job no slower | 646.1 s | 608.3 s | Pass (6% faster) |
| Job CPU time at most half | 6,920 s | 3,345 s | Pass (48%) |
| Listed words recognized not fewer | 304 of 328 | 305 of 328 | Pass |
| Full run without crash or GPU loss | | no failed assessments, no display reset events | Pass |

The margins are small: across the fixed-length runs below, about 4–8% on time and 0.3–2.5 points under the CPU limit.

## All full runs on installation A

| Configuration | Speech wall (s) | Process CPU (s) | Failed assessments |
|---|---:|---:|---:|
| Today 8×2, first | 646.6 | 6,901 | 0 |
| Today 8×2, repeat | 640.7 | 6,780 | 0 |
| Today 8×2, alternating run 1 | 634.5 | 6,775 | 0 |
| Today 8×2, alternating run 2 | 634.8 | 6,776 | 0 |
| Today 8×2, later session | 646.1 | 6,920 | 0 |
| CPU-only control 8×1 | 658.3 | 5,192 | 0 |
| CPU-only control 11×1 | 586.0 | 6,315 | 0 |
| GPU variable padding, 8 workers, first | 608.9 | 3,087 | 0 |
| GPU variable padding, 8 workers, repeat | 653.1 | 3,249 | 0 |
| GPU variable padding, run 1 | 547.4 | 3,275 | 0 |
| GPU variable padding, run 2 | 547.7 | 3,285 | 0 |
| GPU fixed lengths, no cap, run 1 | 582.8 | 3,218 | 0 |
| GPU fixed lengths, no cap, run 2 | 581.5 | 3,219 | 0 |
| GPU fixed lengths, cap 120, run 1 | 607.2 | 3,369 | 0 |
| GPU fixed lengths, cap 120, run 2 | 610.4 | 3,350 | 0 |
| GPU fixed lengths, no cap, later session | 606.7 | 3,362 | 0 |
| Recommended (cap 240), later session | 608.3 | 3,345 | 0 |
| Today with NeMo aligner | 436.4 | 4,544 | 19 |
| GPU variable padding with NeMo aligner | 397.5 | 1,107 | 37 |

- The machine ran somewhat slower in the later session for both paths; compare runs within a session.
- With clips no longer than 30 s, the 240 s cap never takes effect.
- Part of the CPU saving does not need a GPU: today's recognizer at 1 thread used about 23% less CPU at about today's speed. Against that control the GPU used about 37% less CPU.
- The NeMo aligner is research-only. All its failures were "recognized word exceeds decoded duration".

Timing windows: model loading is outside the timed speech job for both paths; first-use GPU warm-up is inside it. In the probe below, load and first use are outside the per-clip times.

## Repeatability

Today's path gave identical transcripts in repeated runs. With variable padding the GPU path did not: between two runs, 9 of 6,763 English voice clips with text and 73 of 6,297 Japanese ones differed. A clip's result depends on its padded length, and which clips share a batch depends on timing; with fixed batch order the GPU computation repeated exactly. With fixed lengths, two full runs (and a later capped run) gave identical transcripts for all 14,380 clips. The bucket scheme changes results, so it would be part of the recognizer's identity.

## Recognition probe (243 synthetic clips, mean 3.3 s, no alignment, variable padding)

| Configuration | ms per clip |
|---|---:|
| Today's recognizer, one at a time, 4 threads | 80.5 |
| GPU encoder and decoder, one at a time | 80.2 |
| GPU encoder and decoder, batch 16 | 40.5 |
| GPU encoder, CPU decoder, one at a time | 55.2 |
| GPU encoder, CPU decoder, batch 16 | 14.6 |

## Parallelization (fixed 3,000-clip subset of A)

| Setup | Wall (s) | CPU (s) |
|---|---:|---:|
| Today 8×2 (first session) | 130.6 | 1,392 |
| Variable padding, 8 workers, batch 8 | 127.3 | 638 |
| Variable padding, 10 workers, batch 8 | 114.9 | 677 |
| Variable padding, 10 workers, batch 10 | 114.5 | 674 |
| Variable padding, 10 workers, 25 ms wait | 120.4 | 659 |
| Variable padding, 10 workers, 2 aligner threads | 112.0 | 728 |
| Today 8×2 (repeatability session) | 129.7 | 1,383 |
| Fixed 4/8/16/30 s, run 1 | 121.0 | 664 |
| Fixed 4/8/16/30 s, run 2 | 121.0 | 662 |
| Fixed 2/4/8/16/30 s | 126.0 | 660 |

With variable padding the single inference thread was about 88% busy (about 281 s encoder, 160 s decoder, 34 s features in a full run). Not tried: several GPU sessions or processes, feature preparation in the callers, and a pipelined decoder (it would need onnx-asr's decode loop replaced).

## Accuracy (the 300-clip subtitled sample from the M2.0 investigation, 328 listed words)

| Engine | WER vs subtitle (S/D/I) | Listed words |
|---|---|---:|
| Today (int8, sherpa-onnx) | 9.96% (138/38/102) | 304 |
| GPU, one at a time | 10.07% (136/37/108) | 305 |
| GPU, variable padding batches | 10.07% (136/37/108) | 305 |
| GPU, fixed lengths | 10.03% (135/37/108) | 305 |
| int8 on plain ONNX Runtime, CPU | 10.14% (141/32/110) | 305 |

With variable padding, the GPU recognized 6 listed words today's path missed and missed 5 it recognized. The batched accuracy run did not record its realized batch sizes. The earlier investigation recorded 300 for today's recognizer; the difference was not isolated.

## Noisy speech (380 synthetic clips rebuilt from the M2.0 corpus v3 generator)

| Path | WER vs reference (S/D/I) | Target words | Words on 40 non-speech clips | Failed |
|---|---|---:|---|---:|
| Today | 6.13% (128/35/9) | 59 of 66 | 0 | 0 |
| Recommended | 5.81% (127/28/8) | 58 of 66 | 10 words on 1 clip | 0 |

Per condition the paths were close; each condition has only 3–5 clips. Babble at 0 dB was hard for both (55.9% and 50.0%). The audio filters were reimplemented without SciPy, so the corpus is not bit-identical to the earlier one (which recorded 6.16% for today's recognizer). Corpus v2 was not rebuilt for lexical scoring.

## Word timing (variable padding setup)

Both paths use the same aligner.

| Measure | Today | GPU |
|---|---:|---:|
| Start error, median / p95 (15 exact-boundary clips, 36 words) | 16 / 82 ms | 16 / 82 ms |
| End error, median / p95 | 109 / 160 ms | 109 / 160 ms |
| Mean signed end error | −114 ms | −114 ms |
| Word errors on those clips (47 words) | 11 | 13 |

Word ends are early on both paths.

Agreement between paths on English voice:

| Measure | A | B |
|---|---:|---:|
| Matched words | 41,282 | 2,752 |
| Words only in today's / only in GPU | 1,072 / 1,155 | 289 / 358 |
| 99th percentile start / end difference | 0 / 0 ms | 80 / 160 ms |
| Over 100 ms, start / end | 0.15% / 0.13% | 0.91% / 1.42% |
| Identical-transcript clips with identical timings | 5,814 of 5,815 | 754 of 754 |
| Listed words, today / GPU / in both | 72 / 72 / 68 | 16 / 17 / 11 |

Listed words are the 54 word-list entries and their forms, matched as single words (not the full word-list matcher used for the accuracy sample). Listed words found by both paths had identical timings. Without reference transcripts it is unknown which path is right where they differ.

## Long clips (synthetic, up to 113 s)

"Long" is 24 clips of 113 s; "mixed" is 116 clips from 3 to 113 s.

| Setup | Set | Speech wall (s) | CPU (s) | Highest sampled video memory (GB) | Host peak working set (GB) |
|---|---|---:|---:|---:|---:|
| Today | long | 78.2 | 642 | | 23.9 |
| Today | mixed | 32.8 | 315 | | 11.3 |
| GPU fixed lengths, no cap | long | 57.0 | 270 | 20.3 | 9.0 |
| GPU fixed lengths, no cap | mixed | 23.4 | 140 | 13.3, 15.1 | 6.6 |
| Cap 240 | long | 38.1 | | 9.5 | |
| Cap 240 | mixed | 20.3 | | 10.4 | |
| Cap 120 | long | 36.6 | | 8.5 | |
| Cap 120 | mixed | 19.3 | | 9.0 | |

- Without a cap, a batch of seven long clips nearly filled the card. A cap is required.
- No run failed. Capped and uncapped mixed transcripts were identical.
- Today's path needed about 24 GB of host memory for 24 long clips. The cause was not investigated.
- WER on these repetitive synthetic texts: today 1.76% (long) and 1.05% (mixed), GPU without a cap 0.00% and 0.03%.

## Other installations (variable padding)

| Installation | Clips | Today wall / CPU (s) | GPU wall / CPU (s) | Failed assessments |
|---|---:|---:|---:|---:|
| B | 2,728 | 77.8 / 843 | 72.0 / 323 | 0 |
| C | 827 | 16.9 / 185 | 17.7 / 47 | 0 |

On the small installation C the GPU path was slightly slower.

Agreement with today's path (not accuracy). Normalized word difference ignores case and punctuation and is relative to today's word count.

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

## Video memory on installation A

Adapter-wide dedicated memory, sampled every few seconds, so true peaks may be higher. Variable padding, 3,000 clips: 5.4 GB before, 9.4 GB highest sampled, 5.4 GB after. Cap 120, full run: 6.7 GB highest sampled, 2.8 GB after. The idle level depends on what else is open.

## Limitations and not tested

- One machine and one GPU vendor; no Linux or macOS.
- Not tested while a game or other GPU load is running, with no usable GPU, or with too little video memory.
- Accuracy against real speech comes from one game, 300 clips, with subtitles as the reference.
- Most configurations ran once or twice.
- The GPU setup uses different worker and thread counts from today's.
- Per-process GPU counters returned no samples; placement rests on ONNX Runtime profiles showing WebGPU nodes and on this machine having one GPU. Some encoder nodes run on the CPU by ONNX Runtime's choice.
- Process CPU time excludes work the driver may do in other processes.
- Several scoring and corpus scripts are adapted copies kept outside the repository.
- The harness replaces functions in the validation script and a private model attribute; it is not production code.

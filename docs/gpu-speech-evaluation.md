# GPU speech recognition: evaluated and not adopted

On 2026-12-08 the maintainer decided not to run speech recognition or context judgment on a GPU, because the gain did not justify the extra complexity and models. The decision is [Amendment 2026-12-08](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu). This page records the evidence ([#125](https://github.com/heaje/muteinous/issues/125)). The test code was not merged to main.

## What was tested

Parakeet TDT 0.6B v2 in full precision, with the encoder on ONNX Runtime WebGPU and the decoder on the CPU, batched, against the existing CPU path. One machine: Windows 11, Ryzen 9 9900X (24 logical CPUs), Radeon RX 7900 XT. Full figures and limitations: [results at 199e914](https://github.com/heaje/muteinous/blob/199e914f322e9ab4cc167cbbb707a8df96799f5c/benchmarks/parakeet_gpu/RESULTS.md). Earlier runtime research: [at 964edc4](https://github.com/heaje/muteinous/blob/964edc464dbb6c9d8e9b990db47c805598535e4c/docs/runtime-consolidation-research.md).

## Whole game on the test machine (14,380 clips)

| Step | CPU | GPU |
| --- | ---: | ---: |
| Find and scan files | 23 s | 23 s |
| Load models | 2 s | 3 s |
| Recognize and time words | 646 s | 608 s |
| Total | about 11.2 min | about 10.6 min |

The GPU run used 48% of the CPU time and recognized 305 of 328 listed words on a 300-clip subtitled sample, against 304. Censoring decisions and writing filtered files are not implemented and were not timed as part of the application.

## Simulated smaller CPU (limited to 4 cores, 3,000 clips, one run each)

| Setup | Speech job | CPU time |
| --- | ---: | ---: |
| CPU, application default (2 workers × 2 threads; default when measured) | 345 s | 1,358 s |
| CPU, 8 workers × 1 thread | 201 s | 1,585 s |
| GPU | 161 s | 829 s |
| CPU, research NeMo aligner, 8 × 1 | 135 s | 1,052 s |
| GPU, research NeMo aligner | 104 s | 246 s |

The NeMo runs had 4 (CPU) and 7 (GPU) failed clips and its word timing was not measured. The cores of the simulated machine are faster than those of the low-end processors in question, and the graphics card was unchanged, so this says nothing about integrated graphics or a Steam Deck.

## What adoption would have cost

- A full-precision model of about 2.5 GB beside the 661 MB int8 model, and two new dependencies (`onnx-asr`, the ONNX Runtime WebGPU plugin).
- Padding clips to fixed lengths: with ordinary batching, transcripts varied between identical runs.
- A cap on audio per batch: long clips nearly filled a 20 GB card.
- Qualification on other GPU vendors and platforms, with no usable GPU, and while a game is running. None of that was done.

The earlier Whisper/whisper.cpp GPU path, now removed, reloaded its model for every clip and had no official Vulkan build.

## Observations for CPU work (not decided here)

- On the 4-core simulation, 8 workers × 1 thread was much faster than the 2 workers × 2 threads default in effect when measured (shown in the table above) and gave identical transcripts. Memory use with long clips has to be checked first.
- The existing CPU path needed about 24 GB of host memory for 24 clips of 113 s. The cause was not investigated.

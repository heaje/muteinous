# Speech-analysis memory at 8 GB sizing

**This is measurement evidence and a recommendation. The maintainer approved the arena-off option on 2026-12-29 ("if speed holds"), and it is now applied ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-turn-off-the-word-aligners-cpu-memory-arena-289)); sizing is unchanged. All measurements predate the change, so "current" here means the code before it; the "arena off" rows used a replacement aligner session with the same options the application now uses.**

## Method and scope

At main commit `e09002f` (speech, inference and scanning code unchanged at `c0eb840`), production scan and speech jobs ran on Windows 11, 24 logical CPUs and 31.6 GiB RAM, CPU only, with pinned default speech models, sherpa-onnx 2.0.4 and onnxruntime 1.32.0. The 8 GB sizing was simulated by passing 2 workers, 1 thread each and 120 seconds in flight. This was not a physical 8 GB PC. Memory pressure was never observed. Each run used one Python process; no web app/server/UI or context judge (#110) was included, and child decoder processes are excluded.

Peak working set is process resident memory; peak private is committed memory. Run-job peaks were sampled every 0.2 seconds and also included the process peak counters where available. CPU load from concurrent builds/tests and overlapping benchmark runs makes timings unclean; the two repeated rows agreed within 0.01 GiB, while all other rows are single runs. The [benchmark README](../benchmarks/speech_memory/README.md) describes the reusable script and its privacy-sensitive output.

The script's `micro` stage tests synthetic, low-amplitude random noise, not game audio. It passes generated 16 kHz float32 samples directly to recognizer/aligner calls (the aligner also receives generated repeated common words). Its figures are memory growth above already-loaded models, which occupied about 1.10 GiB working set. `compare` compares assessment kinds, transcript and normalized word differences, timing movement for identical transcripts, and catalog-match changes; a difference is not a quality judgment.

| Corpus | Clips | Audio seconds | Median | >60 s | >120 s | Longest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Game A | 14,444 | 45,998 | 2.2 s | 62 | 30 | 268 s |
| Game B | 9,015 | 194,512 | 16 s | 530 | 107 | 330 s |
| Game A subset | 1,563 | 11,813 | — | — | — | — |
| Game B subset | 407 | 25,046 | — | — | — | — |

Game A subset includes every clip of at least 30 s (63) and 1,500 randomly selected shorter clips; game B includes all 107 clips over 120 s and 300 randomly selected shorter clips (seed 1).

## Job measurements

GiB values are peak working set / peak private. Seconds are job wall time.

| Corpus/configuration | Working set / private | Seconds | Compared output |
| --- | ---: | ---: | --- |
| Game A full, pre-split code (`cb7d36c`, before long clips were analyzed in pieces), 120 s in flight | 4.27 / 6.73 | 1616 | 30 clips over 120 s not assessed |
| Game A full, current, 120 s | 3.24 / 4.61 | 1808 | — |
| Game A full, current, aligner arena off | 3.14 / 4.33 | 1874 | identical (14,444 clips; 42,658 words; 80 catalog matches) |
| Game A subset, current as today | 3.06 / 4.33 (repeat 3.05 / 4.33) | 779 (repeat 702) | baseline |
| Game A subset, arena off | 2.89 / 4.10 (repeat 2.90 / 4.10) | 789 (repeat 730) | identical |
| Game A subset, 1 worker | 2.95 / 4.15 | 940 | identical |
| Game A subset, 60 s in flight | 3.09 / 4.33 | 739 | identical |
| Game A subset, recognizer serialized | 3.00 / 4.20 | 752 | identical |
| Game A subset, 30 s pieces | 2.77 / 3.52 | 430 | 5/1,563 assessments changed (4 no-speech→speech, 1 reverse); 5 transcripts, 22 words; matches 5→7 (2 gained, 0 lost) |
| Game A subset, 30 s pieces + arena off | 2.41 / 3.20 | 429 | same changes as 30 s pieces |
| Game B subset, current as today | 3.67 / 5.08 | 2067 | baseline |
| Game B subset, arena off | 3.31 / 4.46 | 2035 | identical (407/407) |
| Game B subset, 30 s pieces + arena off | 3.04 / 4.48 | 1170 | 19/407 assessments changed (18 no-speech→speech, 1 reverse); 84 transcripts; 660 words differ; matches 8→8 (1 lost, 1 gained) |
| Game A subset, old code, 120 s in flight | 4.12 / 6.46 | — | context only |
| Game A subset, old code, 474 s in flight (the limit this 31.6 GiB PC would choose for itself) | 5.58 / 7.52 | — | context only |

No one judged whether changed results were better or worse. Game A subset 30 s pieces used 843 CPU seconds versus 929 and 842 for the two baseline runs: CPU time was about the same while wall time fell (430 versus 779 and 702 seconds). Shared machine load makes timing comparisons unreliable.

## Isolated inference-stage measurements

Growth over loaded models, working set / private in GiB. Memory retained means process memory remained elevated after the call.

| Stage/configuration | Peak growth | Retained |
| --- | ---: | --- |
| Recognizer, 30 s × 1 / × 2 concurrent | 0.63 / 1.05; 1.03 / 2.09 | retained |
| Recognizer, 60 s × 1 / × 2 concurrent | 1.25 / 2.10; 2.13 / 3.14 | retained |
| Recognizer, 120 s × 1 / × 2 concurrent | 2.50 / 4.19; 4.94 / 7.32 | retained |
| Aligner, current, 20 s × 1 | 0.51 / 0.52 | retained |
| Aligner, current, 60 s × 1 / × 2 concurrent | 0.84 / 1.10; 1.33 / 2.20 | retained |
| Aligner, arena off, 20 s × 1 | 0.25 / 0.25 | about none |
| Aligner, arena off, 60 s × 1 / × 2 concurrent | 0.27 / 0.28; 0.54 / 0.55 | about none |
| Aligner, per-run arena shrink, 60 s × 1 | 0.53 working set | 0.13 working set |

Arena off had no clear time cost in these tests: the full game A run took 66 seconds longer and 1% more CPU time on a loaded machine. The recognizer arena was not tested: sherpa-onnx 2.0.4's `OfflineRecognizer.from_transducer` exposes no arena option.

## What the evidence suggests

Current code at simulated 8 GB sizing peaked at 3.2–3.7 GiB working set, not the 6.9 GiB reported in the issue. That issue figure was not reproduced: pre-split code reached 4.27 GiB at 120 seconds, and the higher 474-second limit reached 5.58 GiB on the subset. Whether the issue's run used that limit or the same game is unknown.

**Inference:** loaded models account for about 1.1 GiB working set; most additional peak is inference memory arenas that grow to accommodate larger calls and remain allocated. Isolated tests support this explanation. Current calls are bounded by 60-second pieces. The aligner windows inputs longer than 20 seconds.

**Inference about the issue's hypothesis:** before clips were split into pieces, one clip near 120 seconds was a plausible peak driver: an isolated 120-second recognizer call grew memory by 2.50 GiB working set / 4.19 GiB private, versus 1.25 / 2.10 GiB for 60 seconds. Current code analyzes long clips in pieces of at most 60 seconds.

For clips within `max_speech_clip_seconds` (30 minutes by default; longer clips are not analyzed and count as zero), in-flight accounting is `min(duration, piece) + max(0, duration-piece)/30`. A clip over 60 seconds and within that limit therefore counts at least 60 seconds; with a 120-second budget, two such clips already cannot be admitted together. Both corpora's longest clips (268 and 330 seconds) are within the default limit. This helps explain why one worker or 60 seconds in flight barely helped. **Inference:** 30-second pieces allowed more long clips to fit together and likely explain their faster subset runs; that is not isolated-stage evidence.

`LIMITS_IDENTITY` includes `piece_seconds`, and the analysis signature includes that limits identity. Changing piece length changes the analysis signature, so existing speech results with the previous signature would not be reused.

## Recommendation

The recommendation to disable the aligner's CPU memory arena (`enable_cpu_mem_arena = False` in its ONNX Runtime `SessionOptions`) is approved and applied; the recorded sizing, in-flight limit and 60-second pieces are kept. The compared runs had identical outputs and showed savings of 0.10–0.36 GiB working set and 0.23–0.62 GiB private, with no clear time cost here. This affects every PC; evidence is only at this simulated sizing. The saving is modest, and current main working set was below half of 8 GB in these runs.

Do not recommend 30-second pieces for memory alone: they changed results and `piece_seconds` is part of analysis identity. On game B, they lowered working set further than arena off alone (3.04 versus 3.31 GiB), but saved no more private memory (4.48 versus 4.46 GiB). Their speed gain merits separate study.

Not measured: larger sizings (for example 11 workers), more than one thread per worker, GPU, other games, or a physical 8 GB PC. Memory is one-process job evidence, not a system-wide guarantee.

Maintainer choice (2026-12-29): arena off, approved and applied. 30-second pieces are not part of this approval; their speed is tracked in [#381](https://github.com/heaje/muteinous/issues/381).

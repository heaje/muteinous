# Context-judge and speech memory evidence (#110)

**Measurement evidence for #110. On 2026-12-29 the maintainer decided speech models and the judge must not be held loaded together on any PC ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-do-not-hold-speech-and-judge-models-together-110)). The workflow service composes the diagnostic command's speech-then-judge sequence (#102); the measurements below predate that and did not run the command.**

## Short answer

- All three models loaded and used in one process: peak 7.58–7.63 GiB working set and 8.94–8.95 GiB private (committed) memory. This is essentially all, or more than, the memory of an 8 GB PC before Windows and the application.
- Two processes, both kept alive: 7.63–7.64 GiB working set and 9.69–9.70 GiB private memory summed. No saving.
- One after the other in one process (speech analysis, release speech models, then judge): peak 3.88 GiB working set; highest private memory 5.57 GiB, reached during the speech stage (judge stage: 4.14 GiB).

## Method and scope

The harness is [`benchmarks/speech_memory/combined.py`](../benchmarks/speech_memory/combined.py), measured at main `4ac5ae9` with the harness from this change (main later moved to `5ac993c`; speech and inference code were unchanged). It ran on Windows 11 (10.0.26300), AMD Ryzen 9 9900X, 12 cores / 24 logical processors, 31.6 GiB RAM, CPU only, CPython 3.14.11.

The 8 GB sizing follows the earlier [speech-only measurement](speech-memory-8gb.md): 2 speech workers, 1 thread each, at most 120 seconds of audio in flight. The smallest supported machine class is not defined by a decision; 8 GB is the size used here.

Speech input was generated with the Windows built-in voice from five invented sentences repeated to length. Each speech pass had 46 clips of 1–60 seconds, 1,075 seconds of audio, including three rounds of two overlapping 60-second clips. Every clip was recognized and aligned (2,679 words). The harness calls `analyze_clip` directly, not the speech job; it does not include the scanner, decoder or job queue.

The judge used the application's Phi-4-mini adapter on plain ONNX Runtime CPU with prefix reuse and the maintainer's chosen low-confidence limit 0.5 (2026-12-29, wired into the diagnostic command but not qualified). It called `judge.judge` directly: 100 typical requests from the synthetic corpus (no speaker or neighbouring dialogue) and 20 constructed maximum-length requests (400-character context plus 200-character preceding and following dialogue).

Modes were: `single` (one process); `separate` (speech and judge processes both alive, parent sums them); and `sequential` (one process does speech work, releases speech models, then loads the judge). The small-CPU variant used affinity to 8 logical processors and 4 judge threads; the default judge thread count is ONNX Runtime's own choice.

In the harness, releasing speech means dropping references to the speech pipeline and audio, then running garbage collection. Release was measured once per sequential run, in one order: speech first, then judge. The diagnostic command now has this step (#102); its memory use was not measured here.

Memory was sampled from outside the measured process every 0.05 seconds; process lifetime peaks agreed within about 0.02 GiB. Model loads used a warm file cache (integrity hashing reads the files first). Python socket connections were blocked in model processes; this does not block native code. Runs: single 4, separate 4, sequential 3, small-CPU single 2, small-CPU separate 1. Tables show min–max across runs. Models were already on disk; nothing was downloaded and no GPU was used.

Peak is the highest sample. Steady is after the stage's work. Values are working set / private memory, in GiB.

| State | Steady | Peak |
| --- | ---: | ---: |
| Speech models loaded, no inference yet | 1.09 / 1.78 | 1.09–1.10 / 1.79 |
| Speech analysis, judge not loaded | 3.24 / 5.02–5.03 | 3.77–3.79 / 5.57–5.58 |
| Judge alone in its own process, loaded | 3.74 / 4.11–4.12 | — |
| Judge alone after judging | 3.85 / 4.12 | 3.85–3.86 / 4.12 |
| One process, judge loaded after speech work | 6.90–6.91 / 8.36–8.38 | 6.86–6.90 / 8.37–8.38 |
| One process, judging, speech idle | 7.01–7.02 / 8.37–8.38 | 7.01–7.02 / 8.37–8.38 |
| One process, judging during speech analysis | 7.01–7.06 / 8.37–8.39 | 7.55–7.63 / 8.91–8.94 |
| One process, speech analysis with judge idle | 7.03–7.09 / 8.38–8.40 | 7.58–7.63 / 8.94–8.95 |
| Two processes, judging during speech (sum) | 7.09–7.10 / 9.14–9.15 | 7.63–7.64 / 9.69–9.70 |
| One process, speech models released, judge kept (single mode) | 3.88–3.89 / 4.13–4.14 | — |
| Sequential: speech released, judge not yet loaded | 0.10 / 0.79 | — |
| Sequential: judge loaded and judging | 3.88 / 4.14 | 3.88 / 4.14 |

Single-process ranges include the small-CPU runs. The judge-alone rows are the judge process in the separate runs. Private working set (USS) with everything loaded in one process was 6.41–6.59 GiB. Summing two processes' working sets counts shared pages twice. Releasing speech models in one process returned the memory, so a separate process was not needed to get it back.

## Latency and speech effect

Judge latency per occurrence, seconds (p50 / p95):

| Condition | Full CPU | Small CPU |
| --- | ---: | ---: |
| Typical, speech idle or absent | 0.19–0.26 / 0.22–0.30 | 0.41–0.45 / 0.46–0.52 |
| Maximum-length, speech idle or absent | 0.74–1.07 / 0.77–1.25 | 1.59–1.83 / 1.75–1.99 |
| Typical, during speech analysis (single and separate only) | 0.23–0.27 / 0.25–0.36 | 0.55–0.59 / 0.65–0.68 |

The higher ends of the full-CPU ranges came from runs where other processes used about 40% of the CPU. Loading times: speech models 2.0–2.7 seconds; judge integrity check 2.8–3.2 seconds; judge load and prefix run 4.4–5.8 seconds (full CPU), 6.1–6.9 seconds (small CPU). Warm file cache; cold loads were not measured.

In full-CPU single and separate runs, an idle loaded judge made no visible difference. Judging at the same time as speech analysis (judge using ONNX Runtime's default threads) lowered speech throughput from 14.9–15.5 to 9.2–10.9 audio seconds per second, and raised the median 60-second clip time from 8.2–8.4 to 11.5–13.6 seconds. In small-CPU runs, throughput was 12.3–15.3 with an idle judge versus 10.2–11.5 concurrent. These measurements show slower speech analysis; end-to-end total time was not compared.

Compared with the earlier [speech-only measurement](speech-memory-8gb.md), this harness's speech peak (3.77–3.79 / 5.57–5.58 GiB) is higher than the real-game figures there (3.2–3.7 GiB working set before the aligner arena change, lower after). The code measured here already includes the aligner arena change, and the peak is still higher. This harness always overlaps two 60-second clips; the difference was not investigated.

## Versions and hashes

Versions: onnxruntime 1.32.0, sherpa-onnx and sherpa-onnx-core 2.0.4, tokenizers 0.23.3, numpy 2.5.5, psutil 7.2.2. Two ONNX Runtime builds are loaded when both stages share a process: the `onnxruntime` package's and the one bundled with sherpa-onnx. ONNX Runtime GenAI was not installed or used; the GenAI-versus-plain-ORT binary question from #105 is only noted, not revisited.

SHA-256 values below are copied from the harness's `single-4` summary; the same set was recorded by all 14 runs. Native paths are package-relative.

| Native package | File | SHA-256 |
| --- | --- | --- |
| onnxruntime | `capi/onnxruntime.dll` | `f529520505e46ba357e8042bb690f30135b2df01f5ff674b8d069f8201e091e9` |
| onnxruntime | `capi/onnxruntime_providers_shared.dll` | `a3c19ef4c526f9d5f9275a6598ecac810189863c8503964ffaf2692c3be207c1` |
| onnxruntime | `capi/onnxruntime_pybind11_state.pyd` | `5a645357c5d8ea5a853b01a7dd7158d3b6b86bd9833f786868e63fe559f9f4ba` |
| sherpa_onnx | `lib/_sherpa_onnx.cp314-win_amd64.pyd` | `2fc9e3939354e87ca7ba58e6a50238ce65e60ceabfb50170b723d86f08220171` |
| sherpa_onnx | `lib/onnxruntime.dll` | `7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25` |
| sherpa_onnx | `lib/sherpa-onnx-c-api.dll` | `ed3560d8abd22766f97c873c00e51701fa92be2a2b9a20646e21a8cde681fb6a` |
| sherpa_onnx | `lib/sherpa-onnx-cxx-api.dll` | `37e70596b71bcd733b4ae40013042c475ad21d96af6112e59961b628504206c9` |

| Model ID | Revision | File | SHA-256 |
| --- | --- | --- | --- |
| `parakeet-tdt-0.6b-v2-int8` | `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` | `encoder.int8.onnx` | `92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b` |
| `parakeet-tdt-0.6b-v2-int8` | `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` | `decoder.int8.onnx` | `4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41` |
| `parakeet-tdt-0.6b-v2-int8` | `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` | `joiner.int8.onnx` | `77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428` |
| `parakeet-tdt-0.6b-v2-int8` | `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` | `tokens.txt` | `ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d` |
| `wav2vec2-base-960h-onnx` | `729c1a6730fb549c20a1c73a3d3f96f11020225e` | `model.onnx` | `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1` |
| `wav2vec2-base-960h-onnx` | `729c1a6730fb549c20a1c73a3d3f96f11020225e` | `vocab.json` | `4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5` |
| `phi-4-mini-instruct-onnx-int4-cpu` | `fc04c8f93df696602fd9f300a30d1bf2e3081347` | `model.onnx` | `701aa5d185b6a782bc27104a990dd5b634fa507840b7c42f7ee6f1fb812d0b83` |
| `phi-4-mini-instruct-onnx-int4-cpu` | `fc04c8f93df696602fd9f300a30d1bf2e3081347` | `model.onnx.data` | `cb0267fa60befa1a4ade8c98b6d32a3d67f51abbd307c7f793f132e8d9092131` |
| `phi-4-mini-instruct-onnx-int4-cpu` | `fc04c8f93df696602fd9f300a30d1bf2e3081347` | `tokenizer.json` | `382cc235b56c725945e149cc25f191da667c836655efd0857b004320e90e91ea` |

## Limits

This was not a physical 8 GB PC: paging, trimming and eviction of file-backed pages were not measured, so speed or stability when committed memory exceeds RAM is unknown. The main CPU was a fast desktop; the small-CPU variant limits processors and judge threads, not clock speed, memory or disk. The file cache was warm. This was one Windows PC, with no Linux or macOS measurement. No web app, UI, scanner, decoder child processes or running game were included. The harness did not run a speech job or `classify_occurrences`. Speech and judge text were synthetic. Only the 2-worker sizing was measured.

Other sessions used the PC during the runs: other CPU load per stage ranged from 0 to 46%, and system available memory fell to 0.5–1.1 GiB in one stage of three runs. Memory figures still agreed within 0.1 GiB between runs; timings did not agree as closely.

## Maintainer decision and measurement implications

1. The decision applies on every PC, with one code path: do not hold the speech models and judge loaded together. Release speech models before loading the judge, and do not load the judge while speech analysis holds its models. In the simulation, sequential stages peaked at about 3.9 GiB working set instead of about 7.6 GiB when both were held. One process is enough; separate processes that are both kept alive do not help. Measured with warm cache, loading the judge took about 7–9 seconds and loading speech models took about 2 seconds (cold-disk loads were not measured). A proposed, not decided, approach is to release the judge just before speech analysis starts rather than when judging ends, so repeated judging does not reload it. The judge loads at first inference and `release()` is available (see the [context-judge contract](context-judge.md)); job ordering must still keep judging out of speech analysis. The current diagnostic flow runs the judge through the workflow service (#102); re-judging or preview requested during speech analysis remains open for implementation.
2. Do not judge during speech analysis: speech throughput was 27–39% lower in full-CPU runs (judge at default threads) and 17–26% lower in small-CPU runs (4 judge threads, 8 logical processors). End-to-end total time was not compared.
3. The lighter Aion alternative is not needed for memory when stages do not overlap: the judge stage (3.9 GiB) is about the size of the speech stage (3.8 GiB), so a smaller judge would not lower the whole-run peak much. This is an inference; Aion was not run.

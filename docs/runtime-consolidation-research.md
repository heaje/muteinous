# Inference runtime consolidation research (Issue #125, Phase 1)

Research evidence only; GPU speech recognition was not adopted ([CPU-only amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)). Harness code is on [branch `archive/gpu-speech-research-125`](https://github.com/heaje/muteinous/tree/archive/gpu-speech-research-125/benchmarks/parakeet_gpu), not in main.

Status: research and recommendation only. Nothing is adopted, and no architecture decision changes. Written 2026-12-07 against the then-current main branch.

Tracking: [#125](https://github.com/heaje/muteinous/issues/125). Governing decisions: D46–D51, D144–D145, D168–D171, the [2026-11-27 engine-selection and replaceability amendments](architecture/decisions.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device), the [Issue #54 decisions](architecture/decisions.md#approved-issue-54-implementation-decisions-2026-11-29) and [120-D09, D14 and D16](architecture/decisions.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120).

## Method and evidence labels

Only repository inspection and public upstream pages and registry metadata were used. No model or executable was downloaded, nothing was installed, built or executed, and no inquiry or message was sent upstream. Upstream state is a dated snapshot.

| Label | Meaning |
| --- | --- |
| **repo** | Read in the code or lock file at the revision above |
| **measured** | An existing Muteinous measurement, with its original limits |
| **documented** | Upstream documentation, source or registry metadata |
| **reported** | An upstream issue or third-party report, not reproduced here |
| **hypothesis** | Inference or estimate, untested |

The main earlier evidence is the M2.0 investigation report (one Windows machine, Ryzen 9 9900X and Radeon RX 7900 XT, synthetic English speech and one game's voice clips).

## Summary

- Keep the current production architecture for now.
- The most credible first consolidation is running Parakeet on the already locked plain ONNX Runtime (ORT). It would remove `sherpa-onnx`, `sherpa-onnx-core` and the second ORT build.
- The only credible route that also removes the external executable is Whisper on ORT with the WebGPU plugin. It is untested for speech recognition and needs a gated feasibility spike.
- Upstream whisper.cpp still publishes no Vulkan executable for any operating system.
- The current GPU path starts one process per clip. On short game clips it is likely much slower than the current CPU path (hypothesis; measure under [#78](https://github.com/heaje/muteinous/issues/78)).

## 1. Current runtime inventory

| Stage | Model and pin | Runtime | Integration | Device | Status |
| --- | --- | --- | --- | --- | --- |
| CPU recognizer | Parakeet TDT 0.6B v2 int8, `csukuangfj/…-v2-int8@84b478d5` (661 MB), English | `sherpa-onnx` 2.0.3 with `sherpa-onnx-core` 2.0.3 (its own ORT 1.28.2) | In-process Python binding | CPU only | Implemented, one real-installation run |
| GPU recognizer | Whisper Large-v3 Turbo q5_0, `ggerganov/whisper.cpp@5359861c` (574 MB), used with language `en` | whisper.cpp, user-supplied executable | One CLI process per clip, WAV in, JSON out, placement parsed from logs | Vulkan | Implemented, never qualified (#78) |
| Aligner | wav2vec2-base-960h ONNX (378 MB; FP32, although the manifest label says `int8`, #105 U4) | `onnxruntime` 1.32.0 | In-process session, shared across workers | CPU only | Production default; NeMo replacement not adopted; #120 closed not planned 2026-12-19; NeMo INT8 not adopted ([record](speech-boundary-research-2026-12.md)) |
| Aligner research adapters | NeMo CTC; MFA | `onnxruntime`; `sherpa-onnx` | In `src/`, not registered by default | CPU | Research only |
| Context judge | None admitted; #93 recommends Phi-4-mini | Plain ORT (research) | Not integrated | CPU default | Research only |

Sources (**repo**): `manifest` (then-current source), `pipeline` (then-current source), `Parakeet adapter` (then-current source), `whisper.cpp wrapper` (then-current source), `MFA adapter` (then-current source), [speech guide](speech-recognition.md).

Native components on Windows x64 (**repo** and [#105 static evidence](speech-runtime-provenance-evidence.md)): the `onnxruntime` wheel (ORT 1.32.0 DLL plus a Python module that appears to embed its own ORT code), the `sherpa-onnx` module, `sherpa-onnx-core` (two sherpa DLLs and a third-party ORT 1.28.2 rebuild without notices, installed twice), NumPy's bundled libraries, and a whisper.cpp build the user must obtain. That is three inference engines, two ORT versions and three integration mechanisms.

Observations from the code that matter to later work (**repo**):

- `probe_whisper_tool` has no production caller, and no application composition root wires a GPU tool.
- The wrapper accepts only Vulkan log lines, so whisper.cpp's Metal backend on macOS cannot pass it. From the code, the implemented GPU path could pass only on Windows or Linux.
- `whisper_identity` records the version string `1.9.6` as a constant. The executable's SHA-256 is also recorded, so identities stay distinct.
- GPU speech plans stay at one worker, and the wrapper loads the model again for every clip.

## 2. Upstream whisper.cpp Vulkan availability

Checked 2026-12-07 through the GitHub API (**documented**):

- The latest release is [`v1.9.6`](https://github.com/ggml-org/whisper.cpp/releases/tag/v1.9.6) (2026-11-23, commit `96ec4d98`). It has **no assets**.
- Its notes link the prerelease [`b5907`](https://github.com/ggml-org/whisper.cpp/releases/tag/b5907) (commit `5eaee0cc`, not the tagged commit). Its 12 assets cover Windows CPU, BLAS, CUDA and OpenCL-Adreno, Linux CPU, and an Apple XCFramework. **None is a Vulkan build**, and there is no macOS command-line build.
- The [release workflow](https://github.com/ggml-org/whisper.cpp/blob/v1.9.6/.github/workflows/release.yml) has no Vulkan job. The request [#3673](https://github.com/ggml-org/whisper.cpp/issues/3673) was closed as not planned by the stale bot on 2026-09-08.
- A `linux/amd64` Vulkan container image is documented. It is not a usable desktop dependency.

The #78 finding therefore still holds. Official Vulkan acquisition is not available.

A reliability item for #78 (**reported**, unverified here): [#4018](https://github.com/ggml-org/whisper.cpp/issues/4018) describes official Windows builds aborting on some non-ASCII model paths. The reporter withdrew an earlier claim that existing non-ASCII paths work.

## 3. Short-clip cost of the current GPU path

This is a **hypothesis** built from two separate measurements, not a benchmark.

- **measured:** whisper.cpp Turbo on Vulkan took a median 0.68 s per 2–6 s clip including process start and model load (about 0.38 s of it) (M2.0 investigation report).
- **measured:** installation A has 14,380 clips averaging 2.65 s, and the whole CPU speech job took 655 s ([speech guide](speech-recognition.md#real-installation-throughput-2026-12-07-installation-a)).

| Path on the same 14,380 clips | Estimated or measured time |
| --- | ---: |
| Earlier sequential CPU job, 1 worker × 4 threads, recognition and alignment (measured) | 6,327 s |
| Current CPU job, 8 workers × 2 threads, recognition and alignment (measured) | 655 s |
| Current GPU wrapper, recognition only, one process per clip (hypothesis) | about 9,800 s (2.7 h) |
| whisper.cpp with the model kept loaded, recognition only (hypothesis) | about 4,300 s |
| ORT Whisper Turbo q4 on DirectML, model loaded, at 0.325 s per clip (hypothesis) | about 4,700 s |

The rows are not like for like. The GPU estimates are single-worker recognition only (GPU plans run one worker) and multiply a median from synthetic clips by the clip count. Leaving out alignment favours the GPU. The estimate for the current wrapper exceeds even the earlier sequential CPU job; with the model kept loaded it would fall below that job but stay well above the current one.

Whisper processes a fixed 30 s window, so short clips stay expensive even with the model loaded. Automatic mode prefers a validated GPU (D48), so this could make Automatic far slower than explicit CPU on game audio. The GPU path's value would then be recognition quality, freed CPU cores and a multilingual model for later language scope (the wrapper runs it as English only today), not speed.

`whisper-cli` accepts several input files in one invocation and upstream also ships a server example (**documented**). Both would avoid reloading; neither is evaluated.

## 4. Candidates

### 4.1 Overview

| Candidate | Replaces | Windows / Linux / macOS | AMD / Intel / NVIDIA GPU | Maturity for Muteinous | Verdict |
| --- | --- | --- | --- | --- | --- |
| C0 Parakeet on sherpa-onnx | current CPU path | wheels for all three | CPU only | measured | Baseline |
| C1 Whisper on whisper.cpp Vulkan | current GPU path | build from source / build from source / wrapper rejects Metal | Vulkan; AMD measured, others untested | measured on AMD | Baseline |
| C2 Parakeet on plain ORT | C0 | same wheels already required | CPU only | untested | **Shortlist** |
| C3 Whisper ONNX on ORT WebGPU | C1 | plugin wheels for all three | cross-vendor by design; untested for ASR | untested | **Shortlist, gated** |
| C4 Parakeet on whisper.cpp (ggml) | C0, optionally C1 | CPU builds official for Windows and Linux; Vulkan build from source | Vulkan; untested | untested | Watch |
| C5 Parakeet on ORT WebGPU | C0 | as C3 | as C3 | untested | Not with int8 |
| C6 ORT DirectML or Windows ML | C1 | Windows only | DirectX 12 | DirectML measured on AMD | Rejected |

### 4.2 C2: Parakeet on plain ORT

- **Artifacts (documented):** [`istupakov/parakeet-tdt-0.6b-v2-onnx@0bbb45a3`](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx/tree/0bbb45a3365852604aef28b538a8f066f4ccaa85) (int8 about 661 MB, declared CC-BY-4.0), decoded by [`onnx-asr`](https://github.com/istupakov/onnx-asr) 0.12.0 (MIT, pure Python, requires only NumPy plus an ORT package). Alternative: a project-owned feature extractor and TDT greedy decoder over the already pinned sherpa export files.
- **Quality:** the same base model, but a different export, feature front end and decoder, so equivalence is unknown (**hypothesis**: close). v3 adds 25 European languages; it is not part of this candidate.
- **Performance and memory:** unmeasured. The baseline to match is 655 s and 2.77 GiB peak for installation A at 8 workers × 2 threads.
- **Packaging:** removes two native wheels and the second ORT build. No new native binary. macOS coverage is that of `onnxruntime` 1.32.0, which is already a hard dependency (its CPython 3.14 macOS wheel is arm64 only, while sherpa-onnx also publishes x86_64). The locked environment therefore loses no platform it supports today.
- **Licensing:** third-party conversion with a declared licence, which is not clearance. `onnx-asr` carries small preprocessor ONNX files whose notices need review (#105).
- **Maintenance:** `onnx-asr` is a single-maintainer project. A project-owned decoder trades that for code to maintain. Upstream recommends 20–30 s segments; Muteinous allows 120 s, so long clips need checking.
- **Side effects:** the MFA research adapter and parts of the benchmarks import `sherpa_onnx` and would need removal or isolation. The recognizer identity changes, which invalidates stored speech results once (D46).

### 4.3 C3: Whisper ONNX on ORT with the WebGPU plugin

- **Artifacts (documented):** `onnxruntime` 1.32.0 (already locked) plus [`onnxruntime-ep-webgpu` 0.6.0](https://pypi.org/project/onnxruntime-ep-webgpu/0.6.0/) (MIT, wheels for Windows x64/ARM64, Linux x64/ARM64 and macOS 14+). Model: [`onnx-community/whisper-large-v3-turbo@360ebcde`](https://huggingface.co/onnx-community/whisper-large-v3-turbo/tree/360ebcde2559d60bb474678be3c1de9ef347d01a), q4 files, about 1.09 GB. **The repository declares no licence**; the base `openai/whisper-large-v3-turbo` declares MIT.
- **GPU backends (documented):** Direct3D 12 or Vulkan on Windows, Vulkan on Linux, Metal on macOS ([provider documentation](https://onnxruntime.ai/docs/execution-providers/WebGPU-ExecutionProvider.html)).
- **Operators (documented):** the plugin registers `MatMulNBits`, which the q4 files use. Whether every other operator in this export runs on the GPU is unknown.
- **Existing ASR evidence is DirectML, not WebGPU.** The context-judge WebGPU results do not show speech-recognition compatibility.
- **Quality (measured, DirectML and CPU, same export):**

| Corpus (M2.0 investigation report section) | ORT Whisper Turbo q4 | whisper.cpp Turbo q5_0 Vulkan | Parakeet int8 CPU |
| --- | ---: | ---: | ---: |
| Synthetic v2 WER (§5) | 4.80% (37 deletions) | 2.24% | 1.57% |
| Synthetic v3 WER (§5.3) | 6.31% | 6.38% | 6.16% |
| Game voice lines, WER against subtitles (§5.5) | 8.78% | 10.39% | 10.10% |
| Listed words recognized, of 328 (§5.5) | 313 | 308 | 300 |

  The ORT runner used fixed non-overlapping 30 s windows and greedy decoding. The differences were not tested for significance. v2 deletions are the clearest risk: on v2 this export is 2.56 points worse than whisper.cpp, so the same result under WebGPU would fail the E2 quality gate proposed below. The cause was not established. These M2.0 corpora differ from the corpora used for the aligner research.
- **Performance and memory (measured, DirectML):** 0.33 s per short clip with the model loaded; about 1.6 GB process RAM. WebGPU is unmeasured.
- **Placement:** a project guard must prove placement from profiles. Strict "no CPU fallback" mode was unusable with the tested Whisper ONNX graphs under DirectML (**measured**, M2.0 §6), and every measured context-model WebGPU arm had some CPU nodes (**measured**, [results](context-model-evaluation-results.md)).
- **Stability:** concurrent `Run` on two WebGPU sessions segfaulted on Linux and was reported fixed in ORT 1.31.1 with plugin 0.5.0 ([#32561](https://github.com/microsoft/onnxruntime/issues/32561), **reported**). By default one process owns one device. The [0.6.0 package documentation](https://pypi.org/project/onnxruntime-ep-webgpu/0.6.0/) says to use `adapterIndex` with a separate process per adapter, or to supply a custom `webgpuInstance` and `webgpuDevice` pair for several devices in one process (**documented**). [#33803](https://github.com/microsoft/onnxruntime/issues/33803), still open, reported on plugin 0.5.0 that sessions given different devices all ran on the first session's GPU (**reported**). One batched context-model run lost the device (**measured**).
- **Consequence for D49:** honouring an explicitly selected GPU would most simply use adapter selection per process, which points to a long-lived GPU worker process. This needs verification.
- **Maintenance:** no external executable and no log parsing, but the project owns (or depends on `onnx-asr` for) the Whisper decode loop, long-audio windowing and runaway-output limits.

### 4.4 C4: Parakeet on whisper.cpp

- whisper.cpp added Parakeet in June 2026, with `parakeet-cli` and a C API (**documented**). The release build compiles the example, so official CPU archives probably contain it (**hypothesis**; archives not inspected).
- [`ggml-org/parakeet-GGUF@35156454`](https://huggingface.co/ggml-org/parakeet-GGUF/tree/35156454d1a39de06863303dd209fd2bed6ee079) publishes **v3 only** (q8_0 669 MB, f16 1.26 GB). A v2 request was closed as not planned ([#3118](https://github.com/ggml-org/whisper.cpp/issues/3118)).
- Its card says **MIT**, while the NVIDIA base model declares **CC-BY-4.0**. This needs resolution before any use beyond reading (#105).
- The command-line tool has no JSON output. Placement is again log text.
- It would replace an in-process wheel with an external executable on **every** CPU machine, with no official macOS command-line build. That raises acquisition burden unless a binding is adopted.
- Its real attraction is Vulkan Parakeet with one ggml build for both recognizers, possibly fast on short clips (**hypothesis**).

Watch it. Revisit if upstream publishes Vulkan and macOS builds with structured output and the licence statement is corrected, or if C3 fails and short-clip GPU speed matters.

### 4.5 C5, C6 and others

- **C5:** the pinned int8 Parakeet export was produced with ORT dynamic quantization. Plugin 0.6.0 registers `LSTM` but no `ConvInteger`, `MatMulInteger` or `DynamicQuantizeLinear` kernels, so much of an int8 graph would likely run on CPU (**hypothesis**; graph not inspected). A float export is about 2.4 GB. Not worth pursuing before C3.
- **C6:** DirectML is [in sustained engineering](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html) and Windows only; its PyPI package is at 1.24.4. Concurrent sessions in one process crashed (**measured**, M2.0 §6.1). Windows ML is Windows only. Neither meets the cross-platform goal.
- **sherpa-onnx GPU:** its 2.0.3 provider list includes CUDA and DirectML but no WebGPU or Vulkan (**documented**), and the PyPI wheel falls back to CPU (**measured**, M2.0 §6).
- **faster-whisper:** no AMD GPU path on Windows (**measured**, M2.0 §4).
- **llama.cpp for the judge:** would move the judge off the runtime #93 measured, require requalification and leave the aligner on ORT. No consolidation gain.

### 4.6 Shared infrastructure, process isolation and duplicate ORT

- **Shared across recognition, alignment and judge:** model store and manifests (already shared), one ORT environment and session-option policy, one placement guard, and one GPU worker-process contract (bounded output, cancellation, timeout, as [D170](architecture/decisions.md#approved-external-tool-architecture-2026-11-28) already requires for tools). Do not build any of this before a second real consumer exists (D03).
- **Process isolation is justified** for GPU engines: adapter selection, containment of device loss or driver crashes, and releasing GPU memory. It is not justified for the CPU stages on current evidence. Prefer a long-lived worker over one process per clip.
- **Duplicate ORT:** removing sherpa-onnx (C2) is the clean fix. Building sherpa-onnx against ORT 1.32.0 would add a project-owned native build. Isolating sherpa in its own process avoids sharing a process but removes no binary.

## 5. Consolidation strategies

| What is maintained | S0 retain | S1 drop sherpa-onnx (C2) | S2 one ORT stack (C2 + C3) | S3 ggml recognizers (C4) |
| --- | --- | --- | --- | --- |
| Inference engines | sherpa-onnx, ORT, whisper.cpp | ORT, whisper.cpp | ORT | ORT, whisper.cpp |
| ORT versions | 2 | 1 | 1 | 1 |
| External executables to acquire | 1 (GPU only) | 1 (GPU only) | 0 | 1 (all users) |
| Native inference wheels | onnxruntime, sherpa-onnx, sherpa-onnx-core | onnxruntime | onnxruntime, ep-webgpu | onnxruntime |
| Integration mechanisms | 3 | 2 | 1, plus a GPU worker process | 2 |
| Recognition quality risk | none | low to moderate | moderate | moderate (model change to v3) |
| New evidence needed | #78 GPU qualification | CPU equivalence | WebGPU ASR, three vendors | almost everything |

**Shortlist:** S0, S1 and S2. S3 is on watch.

Governance consequences: The 2026-11-27 engine selection names Parakeet v2 through sherpa-onnx and Whisper through whisper.cpp, so S1, S2 and S3 each need an amendment to it (S1 and S2 also to ASR-D04). All three change a recognizer identity and invalidate affected stored results (D46). S1 leaves #105 items that do not come from sherpa-onnx open, including U6, U9 (`flatbuffers`), U10, U12 and U14.

## 6. Recommendation

1. **Keep the current architecture in production.** No evidence yet justifies changing it.
2. **Run S1 first.** It has the clearest benefit (one ORT, two fewer native wheels, and it would remove the subject of #105 U5 and U7 and the sherpa side of U8), needs no GPU and no new native binary, and is easy to abandon.
3. **Run S2's WebGPU spike second, as a gated go or no-go.** It is the only route that removes the external executable and with it the #78 acquisition problem.
4. **Measure the current GPU path's short-clip cost (#78) before spending on whisper.cpp acquisition.** Keep the user-supplied tool meanwhile. Do not host or adopt a community build.
5. **Do not pursue S3, DirectML or a custom sherpa build now.**

Consolidating to a single runtime is not a goal in itself. If S2 misses a quality, placement or stability gate, the right end state is S1: ORT for CPU recognition, alignment and judging, and whisper.cpp isolated for GPU recognition.

## 7. Staged experimental qualification plan

Every stage needs its own authorization. Research runs in isolated environments outside the repository, never changes dependencies or manifests, verifies each file against the pinned size and hash before use, and keeps private audio local. Reuse already verified copies instead of downloading again. Thresholds below are proposals to be frozen before measurement.

### E0: current GPU baseline (owned by #78)

- **Acquisitions:** none, if a hash-verified local whisper.cpp Vulkan build and the pinned model exist (120-D09/D10). A new executable or build needs separate approval.
- **Tests:** wrapper probe and flags against the real build; one process per clip against one multi-file invocation on the same clips; non-ASCII model path; silence and vocal efforts; explicit-GPU refusal.
- **Metrics:** per-clip and total time by clip length, transcript equality between invocation shapes, process RAM and VRAM.
- **Use:** baseline for E2 and the input to decision 125-D05.

### E1: Parakeet on plain ORT

Acquisitions:

| Artifact | Bytes | Hash |
| --- | ---: | --- |
| `onnx_asr-0.12.0-py3-none-any.whl` (PyPI) | 3,980,006 | sha256 `5e7ceca454609819ea7833f61e2302e0c8f6ece4f8a78b66c5daba53cb51de4a` |
| `encoder-model.int8.onnx` (`istupakov/…-v2-onnx@0bbb45a3365852604aef28b538a8f066f4ccaa85`) | 652,184,014 | sha256 `3e0581fda6ab843888b51e56d7ee78b6d5bc3237ec113af1f732d1d5286aa155` |
| `decoder_joint-model.int8.onnx` | 8,998,286 | sha256 `a449f49acd68979d418651dd2dcb737cc0f1bf0225e009e29ee326354edbf7d3` |
| `nemo128.onnx` | 139,764 | sha256 `a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f` |
| `vocab.txt` | 9,384 | git blob `f0742785f6073e80b911964c455b05f3609bf23b` |
| `config.json` | 97 | git blob `02a773005666393de591dfd55230b778da1653d8` |

The export is a new third-party model outside the three model sets approved for development (ASR-D05), so it needs this approval and a provenance review. The other packages are the versions and hashes already in `uv.lock`. Baseline and candidate run in separate processes. The baseline is the existing pipeline, which already loads both sherpa-onnx and ONNX Runtime, under #105's development-use-only restriction; E1 inspects no loader behaviour and records no module or DLL paths for sherpa-onnx or ONNX Runtime.

| Metric | Proposed acceptance |
| --- | --- |
| WER on regenerated synthetic v2 and v3 | no more than 0.5 points above the sherpa baseline |
| Listed-word recall, synthetic and local game audio | not lower than baseline; every lost word reviewed |
| Transcript agreement with baseline | reported, with disagreements sampled by ear |
| Determinism | identical across repeats and 1×4 and 8×2 workers × threads |
| Shared concurrent use, under the 2026-12-06 conditions (state per call, provider fallback disabled, workers joined) | identical to sequential on at least 2,000 clips |
| Speech-job wall time, same CPU budget | at most 1.10 × baseline |
| Peak working set | at most 1.10 × baseline, within the approved worker memory allowance |
| Long clips up to 120 s | no new failures or truncation |
| Offline | loads and runs with networking disabled |

E1 does not run the #105 U8 loader test. If E1 passes, an adoption decision also needs #104 human-reference evidence, licence review and a decision amendment. If it fails, keep sherpa-onnx.

### E2: Whisper on ORT WebGPU (AMD Windows first)

Acquisitions (the M2.0 investigation used the same model revision under its own approval; downloading again or reusing those copies needs approval, as this model is outside the ASR-D05 sets):

| Artifact | Bytes | Hash |
| --- | ---: | --- |
| `onnxruntime_ep_webgpu-0.6.0-py3-none-win_amd64.whl` | 18,122,790 | sha256 `00853e242f74f4b9072e1620bce9222547c2f988265eb674b5749680c8d62fb9` |
| `onnx/encoder_model_q4.onnx` (`onnx-community/whisper-large-v3-turbo@360ebcde2559d60bb474678be3c1de9ef347d01a`) | 424,942,775 | sha256 `7e64b20dd7b556cb7a2c1c65d9fbf31af985323c006f993d2a9dd10083547d78` |
| `onnx/decoder_model_merged_q4.onnx` | 334,147,222 | sha256 `8b933ac24074a24a1635084d06a4ed37e387ef22d980f184a5fc27418e9ceeb8` |
| `onnx/decoder_with_past_model_q4.onnx` | 325,709,338 | sha256 `c50b734e19853249a69bcb9d1c4c7462d7dee637be0418948716c69865e8af70` |
| Tokenizer and configuration JSON and text files at the same revision | under 5 MB | recorded per file before use |

The repository declares no licence, so this is research use only if the maintainer accepts that.

| Gate | Proposed acceptance |
| --- | --- |
| Placement | only shape, index, cast, comparison, elementwise and reduction nodes on the CPU, each listed; no MatMul, MatMulNBits, convolution, attention or normalization node on the CPU |
| Explicit device | an unavailable or invalid device raises; no silent CPU run |
| CPU against GPU | transcripts reported; no more than 0.5 points WER apart |
| Quality against E0 whisper.cpp | on each of synthetic v2, synthetic v3 and the local game voice set: WER at most 0.5 points higher and listed-word recall not lower; deletions reported separately |
| Speed | per-clip latency at most 1.2 × whisper.cpp with the model loaded |
| Soak | at least 5,000 clips in one worker with no device loss, crash or steady memory growth |
| Concurrency | the intended session and thread shape is exercised; same output as sequential |
| Resources | process RAM and VRAM, alone and with the judge loaded (shared with #110) |

Any failed placement, quality or stability gate means no-go: keep whisper.cpp.

### E3: other vendors and platforms (after E2 passes, with #78)

NVIDIA and Intel Windows hardware, then Linux, repeating the E2 gates. One AMD GPU is not vendor qualification. macOS stays unclaimed until hardware exists. No hardware gate is waived.

## 8. Maintainer decisions needed

```mermaid
flowchart TD
    D01{125-D01 direction} -->|retain and investigate| E1[E1: Parakeet on ORT]
    D01 --> E0["E0: current GPU baseline (#78)"]
    E1 -->|pass| S1[Adoption proposal: drop sherpa-onnx]
    E1 -->|fail| K1[Keep sherpa-onnx]
    E0 --> E2[E2: WebGPU Whisper]
    E2 -->|pass| E3[E3: other vendors] -->|pass| S2[Adoption proposal: one ORT stack]
    E2 -->|fail| K2[Keep whisper.cpp]
    E0 --> D05{125-D05 GPU preference}
```

### 125-D01: direction

- **Context:** consolidation has real maintenance and provenance benefits, but no candidate is qualified.
- **Options:** (A) retain now and investigate S1 then S2 in stages; (B) retain and stop investigating; (C) commit to one ORT stack now.
- **Trade-offs:** B keeps three engines and an ORT build that ships without notices; C skips quality and vendor evidence.
- **Recommendation:** A.

### 125-D02: authorize E1, and by which route

- **Options:** (A) `onnx-asr` with the istupakov export, as listed in E1; (B) a project research decoder over the already pinned sherpa files, with no new model; (C) not yet.
- **Trade-offs:** A is quicker and tests a maintained decoder, but changes export and runtime together. B isolates the runtime change and keeps current provenance, but means writing feature extraction and decoding.
- **Recommendation:** A, falling back to B if A misses quality gates for reasons traceable to the export.

### 125-D03: authorize E2

- **Options:** (A) authorize after E0; (B) authorize now in parallel with E0, with speed gates judged when E0 lands; (C) not yet.
- **Trade-offs:** B finds placement and operator blockers sooner. It uses a model repository with no declared licence in either case. The existing DirectML result for this export already misses the quality gate on synthetic v2 (section 4.3), so E2 may well end in a no-go.
- **Recommendation:** B.

### 125-D04: whisper.cpp executable acquisition (input to #78)

- **Options:** (A) keep the user-supplied tool until E2 reports; (B) a project-built pinned executable with a new hosting channel; (C) a community build.
- **Trade-offs:** B adds build and hosting duties that the current direction avoids. C has no upstream provenance.
- **Recommendation:** A.

### 125-D05: GPU preference if section 3 is confirmed

- **Options, after E0:** (A) keep Automatic preferring Whisper on GPU and reduce the overhead (multi-file or long-lived process); (B) have Automatic use the CPU engine for English content, which amends the 2026-11-27 device-to-engine selection; (C) look for faster GPU recognition (C4 or C5).
- **Trade-offs:** A keeps the approved design but likely stays slower than CPU. B is faster for English, but by default gives up Whisper's listed-word recall and the multilingual model that a later language scope would need. C is open-ended.
- **Recommendation:** decide after E0. Do not change the engine selection on an estimate.

### 125-D06: ggml Parakeet

- **Options:** (A) watch, with the re-entry conditions in 4.4; (B) authorize a spike now.
- **Recommendation:** A.

## 9. Coordination

| Track | Implication |
| --- | --- |
| [#78](https://github.com/heaje/muteinous/issues/78) | No official Vulkan asset. Add E0: per-clip overhead, non-ASCII paths, the constant version string. Owns E3 vendor evidence. Acquisition design could become unnecessary if E2 and E3 pass. |
| [#97](https://github.com/heaje/muteinous/issues/97) | Plain ORT for the judge fits S1 and S2. #93's plain-ORT route is a conditional starting point that depends on prefix reuse and has not passed its protocol gates. No GenAI or llama.cpp runtime is needed. A shared GPU process is possible in S2 but not assumed. |
| [#104](https://github.com/heaje/muteinous/issues/104) | Not duplicated here. Request: make the human-reference set usable for recognizer comparisons (transcripts and listed words), not only alignment timing. |
| [#105](https://github.com/heaje/muteinous/issues/105) | S1 would make U5, U7 and the sherpa side of U8 moot for the shipped set; it does not close them, and the ONNX Runtime wheel's embedded copy remains. New questions: licence of the `onnx-community` Whisper conversion; notices for `onnx-asr`'s bundled ONNX files, the WebGPU plugin and its Dawn code; the MIT against CC-BY-4.0 statement on `ggml-org/parakeet-GGUF`. `github.com/microsoft/onnxruntime` answered again on 2026-12-07, so U6 can be rechecked. U8 remains unauthorized. |
| [#110](https://github.com/heaje/muteinous/issues/110) | Owns combined memory. Include the lifecycle shapes: recognizer and judge in one GPU worker, in separate processes, or run one after the other. |
| [#120](https://github.com/heaje/muteinous/issues/120) | NeMo on the locked ORT fits every strategy. Neither E1 nor E2 is a prerequisite. If both a recognizer runtime change and the aligner switch are adopted, consider activating them together so stored results are invalidated once (D46). #120 was closed not planned 2026-12-19; NeMo INT8 was not adopted ([record](speech-boundary-research-2026-12.md)). |

## 10. Remaining uncertainties

- Whether plain-ORT Parakeet matches sherpa-onnx output, speed and memory.
- Whether the Whisper q4 export runs correctly and mostly on the GPU under WebGPU on any vendor.
- The real short-clip cost of the current GPU path, and what batching recovers.
- All Intel and NVIDIA GPU behaviour, and Linux and macOS runtime behaviour.
- Recognition quality on human-verified natural speech and on any non-English language.
- Licensing of every converted artifact named here. Declared licences are not legal clearance.

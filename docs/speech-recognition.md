# Local speech recognition — Issue #54

This guide records the implemented boundary for Issue #54. The approved architecture and its qualifications remain in the [decision log](architecture/decisions-amendments-m1-m2.md#approved-issue-54-implementation-decisions-2026-11-29); this guide describes current code, not production admission or broad platform qualification.

When either figure is nonzero, speech progress reports the largest known
per-item temporary minimum when nonzero and the worker-based estimate, with the
estimate floored at that minimum. The minimum covers decoder PCM copies and
loose-file copies known from format metadata; copies inside containers are not known up front, though
decoder-backed PCM sizes from those sounds are included. Over-long
supported-language clips are excluded because they are not read; unsupported
and reused clips remain included. When reported free space is below the
estimate, progress adds a warning with the free-space figure. This is advisory:
it never refuses the job, reserves no space, and concurrent workers can both
pass before one still runs out of space. A known per-item shortfall fails only
its item; write-time exhaustion fails the job without a result. See
[temporary-space policy](storage-foundation.md#temporary-space-for-scan-and-speech-282).
Both speech figures come from the saved scan and assume the originals are
unchanged and readable and the decoder is available. An item found otherwise
when the job reaches it is not decoded, so the run can then need less than the
reported minimum. Proving each container current up front would mean reading it
in full.

See the [8 GB speech-memory measurement and recommendation](speech-memory-8gb.md) for process-level evidence. Following that measurement, the aligner runs with its ONNX Runtime CPU memory arena off ([amendment](architecture/decisions-amendments-december.md#amendment-2026-12-29-turn-off-the-word-aligners-cpu-memory-arena-289)); sizing is unchanged.

## Engines and gate

The recognizer is Parakeet TDT 0.6B v2 int8 through `sherpa-onnx`, configured for CPU execution and English. It is followed by a separate wav2vec2-base-960h ONNX word aligner through CPU ONNX Runtime. Recognition does not select or replace the aligner. There is no GPU recognizer or device selection ([decision](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu), [evidence](gpu-speech-evaluation.md)).

The speech gate defaults to a no-op that allows each clip to proceed. Silero is not implemented or approved for acquisition; no detector silently skips audio.

## Pinned model artifacts and provenance

The code-pinned manifests are in [`manifest.py`](../src/muteinous/infrastructure/inference/manifest.py). Bytes are exact manifest sizes and SHA-256 values.

| Model ID / role | Upstream repository @ revision | Files (bytes; SHA-256) | Total bytes | License |
| --- | --- | --- | ---: | --- |
| `parakeet-tdt-0.6b-v2-int8` — CPU recognizer | [`csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8`](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/tree/84b478d541cdbf0c296a7ab5f1e20a6f8f998114) @ `84b478d541cdbf0c296a7ab5f1e20a6f8f998114` | `encoder.int8.onnx` 652,282,309 — `92a10bd9c23936ea0566c29f963bc57c2a5df4261b6a8921c39abea66557ca8b`; `decoder.int8.onnx` 7,257,753 — `4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41`; `joiner.int8.onnx` 1,739,080 — `77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428`; `tokens.txt` 9,384 — `ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d` | 661,288,526 | CC-BY-4.0; attribution required: “NVIDIA parakeet-tdt-0.6b-v2; int8 ONNX conversion by sherpa-onnx/k2-fsa” |
| `wav2vec2-base-960h-onnx` — CPU aligner | [`onnx-community/wav2vec2-base-960h-ONNX`](https://huggingface.co/onnx-community/wav2vec2-base-960h-ONNX/tree/729c1a6730fb549c20a1c73a3d3f96f11020225e) @ `729c1a6730fb549c20a1c73a3d3f96f11020225e` | `onnx/model.onnx` 377,911,891 — `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1`; `vocab.json` 358 — `4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5` | 377,912,249 | Apache-2.0 reported for the upstream `facebook/wav2vec2-base-960h` model; converted artifact declares no license. The converter revision and its dependency licenses are unverified and LibriSpeech attribution is unassessed. The maintainer accepted these unknowns for on-demand download and use of the pinned files, not bundled ([2026-12-23 decision](architecture/decisions-amendments-december.md#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209); not legal clearance). The pinned file is FP32 and the manifest label is `precision="fp32"`; see the [identity and runtime record](speech-runtime-provenance-evidence-artifact-details.md#wav2vec2-aligner-identity-and-runtime-record-2026-12-23-209). Aligner replacement research [#116](https://github.com/heaje/muteinous/issues/116) is complete; replacement qualification/adoption: [#120](https://github.com/heaje/muteinous/issues/120) closed not planned 2026-12-19; NeMo INT8 not adopted ([record](speech-boundary-research-2026-12.md)). |

Digests were independently verified on 2026-11-30 against the Hugging Face tree API at each pinned revision: LFS SHA-256 for large files; git-blob SHA-1 verification for `tokens.txt` and `vocab.json`, followed by SHA-256 computation. This replaces the investigation's trust-on-first-use small-file digests.

## Model storage

`ModelStore` uses the caller-provided application-owned root and downloads only from `huggingface.co` over HTTPS. A download request describes the pinned revision, purpose, file set, total bytes, host, license and artifact key. `DownloadApproval` is bound to that exact artifact set. Files are fetched into a separate staging directory and size/digest checked before publication; failed or cancelled staging is removed, and an existing valid revision is preserved. If a staging folder cannot be removed, the original failure is kept, one warning is logged, and the folder is left in place. Download approval does not activate a model: `ActivationApproval` separately names the model and revision. There are no automatic downloads or updates and no mirrors.

Active models resolve offline. Inventory and sizes are checked each time; content hashing is performed once per model/revision per `ModelStore` instance and successful hash verification is cached. Call `invalidate_verification` after a possible same-size local mutation to force rehashing. Missing, inactive, corrupt or otherwise unverifiable models produce the typed `SetupBlocker` at required-model resolution rather than an implicit model switch.

## ONNX Runtime telemetry

Muteinous sets `ORT_DISABLE_TELEMETRY=1` for upstream 1DS builds and `ORT_RUNNING_UNIT_TESTS=1`, an internal upstream test setting chosen by the maintainer to prevent the ONNX Runtime 1.32.0 Windows provider from registering. A later version could silently ignore it, so the application also calls `disable_telemetry_events()` after every ONNX Runtime load. On Windows it calls sherpa's own C API with a NULL environment before any environment exists. The accepted Windows copies use legacy TraceLogging ETW, not 1DS.

Static inspection and local ETW traces on 2026-12-23 (using `logman`/`tracerpt` as a Performance Log Users member, with zero audio input and cached pinned models) observed:

| Runtime copy | Default | `ORT_DISABLE_TELEMETRY=1` | Disable call only | `ORT_RUNNING_UNIT_TESTS=1` |
| --- | ---: | ---: | ---: | ---: |
| `onnxruntime` 1.32.0 | 15 | 15 | 4 | 0 |
| ONNX Runtime 1.28.2 in `sherpa-onnx-core` 2.0.4 | 61 | 61 | 0 before any environment; 4 after | 61 (no effect) |

The four events that would return if 1.32.0 stopped honoring the internal setting are ProcessInfo, DriverInfo, RegisterEpLibraryStart and RegisterEpLibraryEnd. Their observed fields included runtime version, CPU model, processor count, total memory, debugger-attached flag, execution-provider name, and GPU driver names and versions; no file paths, model data or audio-derived data appeared. With the current application settings, plan + build + one recognize and one align on one second of silence emitted zero events, including none from sherpa.

A later trace session can re-enable telemetry only in the sherpa copy, until its next loader call; the earlier observation that it re-enabled both copies used the disable call alone. Loader calls occur during identity and recognizer/aligner session creation, not per inference. These are ETW events; Windows upload behavior depends on diagnostic-data settings (upstream statement, not verified), and no network observation was made. Non-Windows behavior is based on upstream documentation only. The 1.32.0 wheel's [Privacy.md](https://github.com/microsoft/onnxruntime/blob/v1.32.0/docs/Privacy.md) says official releases use the 1DS SDK, but the installed Windows binary contains no 1DS code; see also [v1.28.2 Privacy.md](https://github.com/microsoft/onnxruntime/blob/v1.28.2/docs/Privacy.md).

Re-check at each ONNX Runtime or sherpa-onnx upgrade, including any lock change. For the locked ONNX Runtime 1.32.0 and sherpa-onnx-core 2.0.4, tracing was verified only on Windows. As a Performance Log Users member or administrator, run `logman start <name> -p "{3a26b1ff-7484-7484-7484-15261f42614d}" 0xffffffffffffffff 0xff -o <file>.etl -ets`, run speech analysis once on a short clip, then `logman stop <name> -ets` and `tracerpt <file>.etl -o <file>.xml -of XML`. Expect no events from this provider. Also run a control process importing `onnxruntime` without importing Muteinous and confirm it does show events, so an empty trace is not mistaken for a broken trace; re-check whether the backend is ETW or 1DS.

## Adding another recognizer engine

A separately approved CPU recognizer engine provides two things:

1. A class satisfying the `Recognizer` protocol in [`stages.py`](../src/muteinous/core/speech/stages.py): `identity`, `max_clip_seconds` and `recognize(samples, cancelled)`.
2. A `RecognizerBackend` in [`pipeline.py`](../src/muteinous/infrastructure/inference/pipeline.py) naming the engine, its pinned model manifest, its identity function and its constructor. Pass it to `plan_speech_analysis` and `build_speech_pipeline`; job execution and cache validity then work unchanged.

Beyond that, the following are not provided:

- **Choosing between engines.** There is no device or engine selection.
- **Execution policy.** The speech job applies the CPU worker and thread settings to every plan. Batching can live inside the recognizer; a different number of concurrent clips means changing job submission.
- **Engines without a local model.** A backend requires a pinned model manifest.

Adopting another engine needs a new decision under the [decision log](architecture/decisions.md).

## Bounded analysis and validity

The shared output bound allows at most `max(8, ceil(duration_seconds × 8))` words and truncates after an eight-fold repeated pattern of one through four words. `SpeechAssessment.bounded_output` records whether output was bounded. Stage `max_clip_seconds` values retain their meaning as the maximum accepted by one stage call; production stages still declare their existing limits. Speech analysis accepts decoded clips up to a maximum that defaults to 1,800 seconds (30 minutes) and can be raised to 7,200 seconds (120 minutes) with `AudioLimits.max_speech_clip_seconds` passed as `limits=`. The [developer diagnostic command](diagnostic-command.md) loads `limit-settings.json` and passes limits to scan and speech jobs; there is no settings screen. It analyzes audio in pieces of at most 60 seconds (or the pipeline's lower stage-call limit), cutting at the lowest-energy 0.2-second window found from the midpoint through the final eligible window, sampled every 10 ms. Speech gate and silence checks apply to the whole clip. Longer clips are `not-assessed`, unless they are [skipped for language](#assessment-and-coverage-meaning). Raising the limit analyzes newly allowed clips; lowering it reports longer clips as `not-assessed`. Saved results are reused only when the caller supplies previous results, as `start_speech` does by default. Raising the limit again analyzes clips previously excluded by the lower limit. The fixed decoder 2 GiB decoded-output limit and the single-sound/bank size limits still apply: 2 GiB is reached at about 3 hours of 48 kHz stereo 16-bit audio or 90 minutes of 32-bit audio.

Analysis audio is decoded from supported interleaved PCM, converted to float and mixed to mono block by block, and resampled to 16 kHz with the deterministic NumPy Kaiser polyphase procedure as the blocks arrive. Only the 16 kHz result grows with clip length. The preparation identity is `numpy-kaiser-polyphase`, version 2. This identity change invalidates stored speech results once; otherwise-valid scan evidence remains valid. On tested inputs, preparation was bit-identical to version 1 at 48, 24 and 16 kHz (16 kHz evidence is synthetic noise only); float32 rounding differed by at most 1.49e-8 at 44.1 and 22.05 kHz. Invalid non-finite float PCM is refused. #394 added `source_decode` 2 to the preparation identity because Ogg Opus is now decoded with libopus; stored speech results rerun once, and scan evidence stays valid ([comparison](ogg-wavc-scanning.md#opus-decoder-comparison-394)).

Conversion memory was measured on 2026-12-27 on one Windows 11 PC (Ryzen 9 9900X, 32 GB, CPython 3.14.11, NumPy 2.5.5), one run each in a fresh process: `prepare_analysis_audio` was given 48 kHz 16-bit stereo blocks produced on the fly from one repeated block of seeded noise, and the whole process's peak working set and peak commit were read from Windows. A 120-minute clip peaked at 0.51 GiB working set (1.22 GiB commit), of which the 16 kHz result is 0.43 GiB, and took 83 s. A 30-minute clip peaked at 0.19 GiB (0.90 GiB commit), against 1.81 GiB (2.52 GiB) with the previous whole-clip conversion. The figures include the interpreter and imports (0.03 GiB working set and 0.74 GiB commit before conversion) and exclude the speech models, format readers and decoders, and source files. The 120-minute figure is for conversion alone; memory for a 120-minute clip in the whole speech job with real models has not been measured. Other sample formats, channel counts and rates, other hardware and Linux/macOS were not measured.

The canonical analysis signature includes recognizer, aligner and gate identities, output-limit identity, audio-preparation identity, and the recognizer's effective language. It is sorted compact JSON plus its SHA-256. It does not include source fingerprints/audio contents, segment IDs, job IDs, model-cache paths, or resource allocations. Engine identities include their relevant pinned model/runtime/tool identity and settings; execution thread count is not represented by the stage identities. #307 removed the maximum from the output-limit identity (version 3), so stored speech results no longer match and speech analysis reruns once in full; scan results stay valid. Later changes to the maximum do not change the signature.

## Assessment and coverage meaning

- `speech-recognized`: recognition supplied words and analysis produced the ordered word result. This is inferred likely speech, not a confirmed speech role or verified transcript.
- `no-speech-recognized`: recognition succeeded with an empty transcript. This does not prove absence of speech.
- `silent`: every prepared sample is exactly zero; this establishes known non-speech for the prepared clip.
- `gate-skipped`: an enabled gate reported no speech. It is not verified absence; the current default no-op gate does not produce this outcome.
- `not-assessed`: analysis was proportionally skipped, currently because decoded duration exceeds the clip limit. This does not evidence speech absence.
- `stale-source`: source identity/fingerprint or PCM metadata no longer matches the completed scan. This is not an analysis.
- `failed`: clip analysis failed. This does not evidence speech absence.
- `skipped-unsupported-language`: the source was verified but not analyzed because its language is [known unsupported](language-assessment.md#persisted-evidence-and-speech-job-eligibility-179), possibly on unqualified path heuristics alone. This says nothing about speech and is not a failure.
- `language-unverified`: coverage summary counts occurrences attempted as unknown language; it overlaps the outcomes above.
- `unsupported/uninspected`: coverage summary counts scan failures and enumeration failures; no inference is made about their speech content.

The speech result separately retains successful analyses, per-occurrence assessments, and verified source fingerprints. A successful empty recognition has an empty `SpeechAnalysisResult`; failures and skips do not fabricate one.

D139's proportional order is to prefer inexpensive structural/source evidence and lightweight signal checks before heavier decoding/inference; investigate ambiguous candidates with generic analysis or targeted recognition only where useful and proportionate. It does not require full ASR of every sound, music file or unsupported asset. Evidence and coverage remain distinct: detection or a negative result does not prove speech role/absence, transcript correctness, source-backed text, or complete game coverage. The present code provides the independent scheduled speech-analysis job after a completed scan, rather than an automatic candidate classifier or filtering workflow.

## Scheduled speech-analysis job

`submit_speech_analysis` consumes a completed `ScanResult` and serializes a pinned `SpeechPlan`, source/content context, root and occurrence inputs (segment and asset IDs, scanned fingerprint, format and PCM metadata) into a shared in-process job. It resolves the worker count N and intra-op threads T at submission and pins both in the plan; worker and thread counts do not change the analysis signature. The defaults are T=1 and N=min(detected physical CPU cores, RAM worker cap), further limited by clip count and known logical CPU count. If physical cores are unavailable, the default estimates half the logical CPU count (at least one), or one worker if neither count is available. The RAM cap is max(1, floor(0.7 × detected physical RAM / 2 GiB)); if RAM detection is unavailable, the cap is one. Explicit worker and thread overrides take precedence over recommendations, including a worker override above the RAM cap. A worker override above the detected logical CPU count makes the job unusable and sends it to Needs attention with a visible reason, assessed using the configured override even if fewer clips would reduce the resolved count; if CPU detection is unavailable, this check does not apply. A worker reduction or above-cap override is shown in job progress. If T exceeds detected logical CPUs, the job goes to Needs attention with a reason rather than silently reducing T.

The worker/thread default is the stored recommendation, written at first detection or explicit reassessment; existing stores keep their old recommendations until reassessment. Speech analysis also limits the total decoded audio duration admitted at once using the fixed RAM-derived rule in the [2026-12-08 #130 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default). The limit is not persisted; it is fixed at submission and enforced while the job runs, independently of worker overrides and without changing the analysis signature.

Recommended values and overrides are stored separately in schema-versioned `performance-settings.json`, under a caller-supplied application-owned root. The file is atomically replaced; invalid or unknown-schema settings are refused rather than repaired, and explicit hardware reassessment preserves overrides. There is no settings UI; the [developer diagnostic command](diagnostic-command.md) loads this store and passes performance settings into speech submission. Standard-library hardware detection is implemented for Windows, Linux and macOS; this is not a claim of native runtime qualification on each platform.

The selected engine, model revisions, signature and resolved CPU limits stay pinned while queued. Dispatch validates the original context and calls the queue owner's model-availability callback. The worker repeats plan/context and callback checks before creating the pipeline and before returning results. The submit/composition callback defaults to a no-op: the caller must supply appropriate availability validation or establish the prerequisites independently. Production planning checks active manifests and pipeline construction resolves active artifacts; these are separate from dispatch validation.

For each occurrence the worker opens a stable source and compares reader-header PCM metadata with the scanned evidence before reading any audio blocks; a mismatch yields `STALE_SOURCE` without reading blocks. It then reads the blocks from that same stable source and checks the byte count. The worker compares the recomputed fingerprint with the scanned fingerprint; a mismatch yields `STALE_SOURCE`. Audio is converted to 16 kHz while the source is read, but it is used for inference only after these checks pass; a conversion error is also reported only after them. A [language skip](language-assessment.md#persisted-evidence-and-speech-job-eligibility-179) is recorded after the same checks without converting any audio. CPU analysis uses bounded in-job clip workers sharing one recognizer and aligner; each invocation has its own stream and local audio/result state. The aligner disables ONNX Runtime's execution-provider fallback before concurrent use. All in-flight workers are joined before the job returns. Per-clip provider runtime errors, invalid provider output, and decode/analysis failures are recorded as `failed`; other clips continue. The whole job fails on setup/model or plan errors and unexpected internal errors. A worker failure stops further submissions and joins in-flight workers before surfacing the failure. Cancellation cancels the job rather than producing a successful partial result and joins in-flight workers; cancellation is cooperative, so blocked native or OS work may delay physical release. A successful job result can still contain per-clip failures. Speech analysis shares the serial queue with scanning and source verification; no other queued job starts until its physical work stops. There is no durable persistence or restart recovery for queued/in-flight jobs.

The bounded D77–D86 retry contract is not applicable yet: no matching/filtering stage determines that an unaligned word requires censorship, and there is no matching or filtering behavior here.

## Throughput evaluation and approved decisions

Current behavior: CPU speech jobs use bounded in-job clip workers over one shared recognizer and aligner. The shared application queue runs one physically executing job across all consumers and does not allocate named resource slots. The [2026-12-05 throughput amendment](architecture/decisions-amendments-december.md#amendment-2026-12-05-speech-analysis-throughput-resource-declaration-and-preparation-identity), as superseded for cross-job scheduling by the [serial job amendment](architecture/decisions-amendments-december.md#amendment-2026-12-05-serial-application-job-execution), and the [2026-12-06 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation) are implemented in [PR #119](https://github.com/heaje/muteinous/pull/119), with implementation tests and review; the ledger records verification status separately. One real-installation run of the earlier implementation is recorded below. [PR #131](https://github.com/heaje/muteinous/pull/131) implements the [2026-12-08 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default): new recommendations use one thread per worker and one worker per detected physical core (half logical CPUs when physical count is unavailable and logical count known), subject to the RAM-derived cap and clip count. Existing stored recommendations change only on explicit reassessment. The coordinator also bounds total audio in flight to `max(120, floor(15 × detected RAM GiB))` seconds (120 when RAM is unknown); an eligible clip can run alone only when a caller passes a lower limit, and clips over the configured maximum (30 minutes by default) count as zero. An eligible clip counts `min(duration, piece length)` toward the in-flight budget; the former 1/30 share is removed under the [#381 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381). The 120-second floor remains unchanged. The held 16 kHz audio is not counted; at 8 GB sizing, this raised the measured peak on long-clip-heavy audio to about 4.55 GiB working set ([measurements](speech-memory-8gb.md#2026-12-30-one-piece-accounting-measurements)). This applies to worker overrides and does not alter the analysis signature. PR #131 reports one Windows machine: 24 long clips at the default limit used 14.1 GB peak vs 24 GB without the limit; a simulated 16 GiB limit used 8.0 GB. On 1,000 short clips, old/new defaults produced identical transcripts and word counts. Core-restricted runs are not other hardware qualification. Actual timing comparison, broader CPU/resource qualification and Linux/macOS physical-core detection remain open in [#123](https://github.com/heaje/muteinous/issues/123) and [#104](https://github.com/heaje/muteinous/issues/104). See the [GPU speech evaluation](gpu-speech-evaluation.md) for historical GPU evidence. No settings UI exists; the [developer diagnostic command](diagnostic-command.md) loads and supplies performance settings.

### Real-installation throughput (2026-12-07; installation A)

One run of `scripts/validate_installation.py` on a 24-logical-CPU machine analyzed 14,380 clips (about 10.6 h of audio; 38,106 s total decoded audio duration). The earlier sequential run (#79, 4 threads and 1 worker) took 6,327 s (RTF 0.166; peak working set 2.25 GiB). At the time of this run, the default in effect was 8 workers × 2 threads on this machine. The run predates the audio limit, and the defaults changed on 2026-12-08 under the [audio limit and per-core worker default amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-audio-limit-and-per-core-worker-default). Speech took 655 s (RTF 0.017; peak working set 2.77 GiB), about 9.7× faster. RTF is speech-job wall time divided by total decoded audio duration.

For all 14,380 clips, assessment kind, transcript, word count and unaligned-word count matched the earlier sequential run (#79). Totals were unchanged: 12,599 speech, 1,779 no speech, 2 silent; 67,329 words (12 unaligned); no failures. Word timings were not compared. This is one run per configuration on one machine; CPU utilization was not recorded, and other hardware was not measured.

See [#55 persistence and restart](scanning.md#explicit-persistence-and-restart-55) for the subsequent separate speech-bundle and verified-reuse integration. This work does not add edits or Apply, manual confirmations (D162), multilingual recognition, or a Silero gate. English is the implemented language. Inferred speech transcripts remain distinct from text present in source content. No speech result authorizes native edits or writes.

## Qualification procedure

On Windows, prepare a temporary model root and work directory, then run from the repository root:

```powershell
.venv\Scripts\python.exe scripts\qualify_speech.py --models-root <temp models root> --work <temp work dir>
```

The script synthesizes its corpus with Windows SAPI. If pinned Parakeet or wav2vec2 assets are absent, it prints the requested artifacts and stops; add `--approve-download` only to explicitly authorize their download. For ordinary installation and selection, use the [download command](download-command.md). The qualification script exercises the CPU pipeline and synthetic AST scan/job, reports word error and timing-reference comparisons, speed, memory, providers and thread determinism, and writes `evidence.json` in the work directory. Its reported metrics are observations, not pass/fail quality gates.

## Real-audio evaluation procedure

With the CPU models installed, run `scripts/evaluate_speech_folder.py` against a local folder of PCM WAV files, for example: `.venv\Scripts\python.exe scripts\evaluate_speech_folder.py --models-root <models root> --input <WAV folder> --out <output folder>`. This is a read-only evaluation and resolves installed models offline; it never downloads models. `--out` must be outside the repository. The output folder receives `clips.jsonl`, `summary.json` and `listen.md` for human spot-checks. Real game audio, transcripts and paths must stay local and must never be committed.

Human-reference qualification for #104 is specified in the [qualification protocol](speech-qualification-protocol.md); the sampler, runner, scorer, and listening-cut preparation/summary tools are in [`benchmarks/speech_reference/`](../benchmarks/speech_reference/README.md). The annotation and judging interface for [#162](https://github.com/heaje/muteinous/issues/162) (design: [human-reference interface](speech-reference-interface.md)) merged in [PR #166](https://github.com/heaje/muteinous/pull/166); the maintainer accepted head `74402c33`, and #162 closed 2026-12-18 after CI remediation in [PR #181](https://github.com/heaje/muteinous/pull/181) and acceptance of the independent-review coverage limit ([closure](https://github.com/heaje/muteinous/issues/162#issuecomment-7831163369)). This acceptance is not speech qualification. A private pilot has been run; its aggregates are unpublished and provisional. The comparative criteria were frozen on 2026-12-17 in the [qualification protocol](speech-qualification-protocol.md). An earlier 0 ms held-out listening was recorded and did not meet the frozen NeMo criteria ([record](speech-boundary-research-2026-12.md)); NeMo INT8 is not adopted (#120 closed not planned 2026-12-19). The 2026-12-19 descriptive single-arm study protocol takes effect on merge of [PR #195](https://github.com/heaje/muteinous/pull/195); until that merge, and until every section 7 precondition is met, no held-out selection or inference is authorized. The study has one annotator, so its results are not consensus. #104 remains open.

## Issue 54 CPU qualification evidence (2026-11-30)

**Environment:** Windows 11 Pro, AMD Ryzen 9 9900X (24 logical CPUs), 32 GB RAM, Radeon RX 7900 XT (not used: GPU deferred), CPython 3.14.10 locked env, numpy 2.5.5, onnxruntime 1.32.0, sherpa-onnx 2.0.3, 4 threads.

**Revision:** production code at `cac260a`; script as committed in `eea6c6b`. Command: `.venv\Scripts\python.exe scripts\qualify_speech.py --models-root <temp models root> --work <temp work dir>` (download run with `--approve-download` earlier).

**Model sets:** Parakeet (661,288,526 B) and wav2vec2 (377,912,249 B) downloaded through `ModelStore` from huggingface.co at the pinned revisions, verified and activated. A fresh-store offline resolve with full hashing took 0.39 s and 0.22 s (warm OS cache). Whisper Turbo was not downloaded.

**Engine and providers:** Automatic → CPU engine (parakeet); the scan and speech jobs completed. Aligner session providers `CPUExecutionProvider` (available: Azure, CPU); sherpa-onnx provider cpu; both ran in one process. Loaded modules: onnxruntime package `onnxruntime_pybind11_state.pyd` / `onnxruntime_providers_shared.dll`, and `sherpa_onnx\lib\onnxruntime.dll`.

**Corpus:** 12 synthetic Windows SAPI English clips synthesized at 16 kHz and written as synthetic AST at alternating 22,050/44,100 Hz via linear interpolation. Coverage: speech-recognized 9, no-speech-recognized 1 (white noise, empty transcript), silent 1, not-assessed 1 (330 s > 120 s limit), unsupported/uninspected 0.

**WER:** 0.0 on 7 of 9 speech clips; 0.111 (short-03, "1,250"/"42" number formatting vs reference tokens) and 0.10 (short-04).

**Word start error** vs SAPI reference (reference trusted only where every reference start falls in active audio by a 20 ms RMS gate; short-02 was rejected as untrusted and excluded):
- medians 40–70 ms; p90 ≤ 88 ms; max ≤ 100 ms except one word in medium-2 (730 ms);
- the 91.1 s long-window clip (exercises > 20 s emission windowing): 40/70/85 ms, all 216 words aligned, WER 0.

**Speed:** recognition RTF ≈ 0.021–0.029, alignment RTF ≈ 0.016–0.024 (≈ 40–60× real time).

**Memory:** peak process working set ≈ 3.9–4.1 GB.

**Threads:** 1 vs 4 gave identical words and timings on long-window and medium-1.

**Defects found and fixed during qualification:**
- The Parakeet wrapper called a nonexistent sherpa API; fixed in `cac260a` with a regression test.
- An earlier SAPI reference at 22,050 Hz misreported word positions by ≈ 22050/16000. This was a script reference issue, not production; resolved by 16 kHz synthesis plus the gate.

## Real-audio evaluation (2026-11-30, local only)

CPU engine at `2ef1a5c`, evaluated with `scripts/evaluate_speech_folder.py` on 500 voice and effect WAV clips from one locally installed commercial game. The clips were 48 kHz mono 16/24-bit, median 2.2 s, max 28 s. No game audio, transcripts or paths are recorded in the repository.

- **300 English voice lines:** 293 had speech recognized and 7 no speech recognized. No failures, no output-limit hits and no unaligned words. RTF median 0.048. Peak memory 2.0 GB.
- **Human spot-check of 20 English lines:**
  - 16 were correct.
  - 2 had a character name replaced by similar common words ("at all"), with the rest of the line correct and the timing placed on the name.
  - 1 had repeated laughter shortened.
  - 1 overlapping crowd scene possibly missed words (uncertain).
  - Word timing was not human-verified.
- **100 Japanese voice lines (unsupported-language control):** 79 produced romanized pseudo-English text. The engine can't tell unsupported-language speech apart, and #54 has no language-evidence input. D51/D52 handling remains for filtering work.
- **100 sound effects (false-positive control):** 31 produced short filler words ("yeah", "okay", "mm-hmm"). With the default no-op gate, these count as inferred speech.
- **Not established:** word-timing accuracy on natural speech beyond a spot-check, other titles, multiple speakers, and recognition biasing for proper nouns from source text (later work).

## Limitations and outstanding verification

Synthetic TTS is not natural speech, and the SAPI reference marks word boundaries rather than acoustic ground truth. Clips under 25 ms are left unaligned because they are shorter than the wav2vec2 feature extractor's receptive field. Qualification observed Parakeet emitting short filler words ("Mm.", "Yeah") on 10–25 ms noise bursts. The real-audio spot-check found proper names misheard as common words, unsupported-language speech transcribed as pseudo-English, filler words from non-speech effects, and possible misses with overlapping voices. Evidence is from one machine; there is no Linux/macOS runtime inference. Quality metrics are reported, not gated. As of 2026-12-17, natural-speech timing evidence, Silero qualification/acquisition, converted wav2vec2 license facts, and native-binary/notice review (including the duplicate onnxruntime DLL) remain open; the [#105 evidence record](speech-runtime-provenance-evidence.md) records what was verified before that issue closed. [#120](https://github.com/heaje/muteinous/issues/120) owned replacement-specific admission and, until 2026-12-19, U1–U4 (closed not planned; NeMo INT8 not adopted, see [docs/speech-boundary-research-2026-12.md](speech-boundary-research-2026-12.md)); [#140](https://github.com/heaje/muteinous/issues/140), [#209](https://github.com/heaje/muteinous/issues/209) and [#210](https://github.com/heaje/muteinous/issues/210) now track retained CPU runtime/recognizer provenance and exact frozen-bundle, notices and packaging checks ([2026-12-23 ownership split](architecture/decisions-amendments-december.md#amendment-2026-12-23-split-of-160-ownership-140-209-210)); [#161](https://github.com/heaje/muteinous/issues/161) owns deferred native Linux/macOS CPU and applicable platform-artifact review. Under the [2026-12-17 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision), the maintainer decides admission/distribution per exact artifact and records license facts, notices and accepted residual risk; this does not waive technical/provenance obligations or establish clearance. The bounded Windows real-speech restart/reuse run was accepted under [#159](https://github.com/heaje/muteinous/issues/159), closed 2026-12-19; see [evidence and limits](verification-evidence.md#issue-159). Peak memory was approximately 4 GB in CPU qualification. See the [outstanding verification register](../.agents/current-state.md#deferred-verification) and [licensing inventory](licensing-inventory.md).

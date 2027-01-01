# December amendments

[Decision index](decisions.md) · [Coverage index](decision-coverage.md)

Original approvals, status and text retained in source order. Consult all later controlling amendments.

## Amendment 2026-12-05: speech-analysis throughput resource declaration and preparation identity

> **Current interpretation (2026-12-08):** The [CPU-only amendment](#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the GPU portions; the [#130 amendment](#amendment-2026-12-08-audio-limit-and-per-core-worker-default) supersedes the default thread and worker formula below. Original text and its historical measurements are retained.

*The cross-job scheduling/resource provisions below are superseded by the [serial application job execution amendment](#amendment-2026-12-05-serial-application-job-execution); other approved provisions remain in effect as clarified there.*

**Status: Decisions recorded by the maintainer on 2026-12-05 and 2026-12-06 ([#82](https://github.com/heaje/muteinous/issues/82)); the retained in-job worker, settings and preparation provisions were implemented in [PR #119](https://github.com/heaje/muteinous/pull/119), with tests and review.** Amends D89 as stated below; refines D46, D50, D87, D90 and D91. Evidence: the research in merged [PR #111](https://github.com/heaje/muteinous/pull/111) and its [speech-throughput evaluation](../speech-throughput-evaluation.md), which records the maintainer's 2026-12-05 and 2026-12-06 answers. One real-installation run of the implementation was recorded 2026-12-07 in the [speech guide](../speech-recognition.md#real-installation-throughput-2026-12-07-installation-a); this is single-machine, single-run evidence and does not establish performance on other hardware or compare word timings. The cross-job provisions were superseded by the serial job amendment; implementation and verification evidence for retained provisions is tracked in the coverage ledger. The D88 starvation question below was superseded by the serial job amendment.

- **Gate.** Option B passed its gate as evidence, not as proof or a formal guarantee: the wrapper review verdict was "safe with conditions" and the controlled concurrent-call test passed 75 of 75 scenarios on 300 real clips (aggregates in the [concurrent-call gate result](../speech-throughput-evaluation.md#concurrent-call-gate-result)). Approval of option B and of the defaults did not remove the implementation conditions. The retained in-job worker, defaults, cap and preparation provisions are implemented in [PR #119](https://github.com/heaje/muteinous/pull/119); weighted cross-job reservation was superseded by the serial queue amendment. Implementation conditions: one stream per call; disable the aligner session's execution-provider fallback; join all workers before the job returns. The gate result also records, as a residual risk, that the recognizer has no documented official Python thread-safety guarantee for sharing; per-worker pipelines remain the fallback if later evidence contradicts the result, and the defaults and cap for that fallback are not decided here. The aligner failure-handling gap in [#112](https://github.com/heaje/muteinous/issues/112) (the `Wav2Vec2Aligner.align` frame-stride check) has been fixed and merged in [PR #114](https://github.com/heaje/muteinous/pull/114).
- **Concurrency design.** One speech job runs one shared CPU recognizer and one shared CPU aligner with N bounded in-job worker threads, each call using its own stream and local audio/results. If D90's serialized-call requirements or the review require it, fall back to a separate recognizer/aligner pipeline per worker. `speech` capacity stays 1, so speech jobs do not run concurrently with each other. The concurrency design and the weighted `cpu` declaration are decided for CPU speech analysis.
- **Resource declaration (amends D89; refines D87, D91).** D89 says not to require per-job CPU-core, RAM, GPU-memory or detailed hardware-capacity estimates. This amendment amends that clause for CPU threads only: the queue plan accepts a count per named resource (today `JobPlan.resources` is a tuple of unique names with one slot each), and an N-worker speech job with T intra-op threads per worker declares `cpu` × (N × T), `speech` × 1 and `source-io` × 1. A `cpu` slot is one busy thread, as in scan hashing, and the count is a fixed plan requirement, acquired together with the other resources without partial reservation. The prohibition on per-job RAM, GPU-memory and detailed hardware-capacity estimates stands. The exact count representation is an implementation detail. D88's resource-aware FIFO is otherwise unchanged.
- **Submission-time resolution (D91).** N is resolved at submission from the configured worker-count cap, limited so that N × T does not exceed the `cpu` capacity (equivalently N = min(cap, floor(`cpu` capacity ÷ T))). There is no dispatch-time resizing; a stale plan still needs explicit replanning (D91). A reduction from the cap is shown to the user on the job: the job status line states the reduced worker count and the reason (for example, not enough `cpu` slots); presentation details are an implementation matter. If T alone exceeds the `cpu` capacity (N would be 0), the job is sent to Needs attention with a visible reason, consistent with how unusable plans are handled (D91, D100); it is not run with silently reduced threads and does not wait indefinitely. Queue admission for weighted plans must require that used plus required does not exceed capacity for each resource (an implementation requirement; today's dispatch check only tests whether used has reached capacity for each name).
- **Shared game-folder read limiter (D89).** `source-io` becomes one shared limiter for scan, source verification and speech analysis, with one user-facing setting for that limiter; default capacity 2 is unchanged. A speech job reserves one job-level slot; the reservation does not bound reads between that job's own workers. While a speech job holds a slot, only one scan or verification job can run alongside it; speech waits in the queue if scans hold both slots. Whether an in-job reader bound is needed is left to later evidence; if added it would use the same setting. Peak read concurrency was not measured and slow storage (HDD, network share) is untested.
- **Defaults (D90).** Default CPU budget: about half the logical CPUs: 2 intra-op threads per worker, workers approximately logical CPUs ÷ 3 (8 at 24). "About half" describes measured utilization (47% at N=8,T=2 on the 600-clip real sample; 48.5% in the full run), not the reservation: the default reserves 16 of 24 `cpu` slots (about two thirds). N=12,T=4 measured 88.1% in the full run (86.4% on the real sample). All figures come from one 24-logical-CPU machine; no defaults were measured for 8- or 16-logical-CPU machines. The effective default worker count is min(logical CPUs ÷ 3, RAM-derived cap).
- **Persistence (D90).** The worker-count cap and threads per worker are two further D90 performance limits, separate from the source-io limiter's setting. Recommended defaults persist separately from the in-process queue. User overrides persist and are never silently overwritten by hardware reassessment. Hard provider, inference-session and model-instance safety limits, including serialized calls where required, are not overridable. The settings UI remains open under D90.
- **Memory policy.** Memory is limited by a configured worker-count cap derived once from detected RAM, not by a per-job RAM estimate. D90 as written covers CPU/GPU detection, so deriving the cap from RAM needs a D89 clarification at implementation. A cap would also be needed if per-worker pipelines were chosen as the fallback, because they multiply model memory; that is not decided here.
- **Preparation identity (D46, D50).** Adopt the faster resampler at every sample rate with a new `PREPARATION_IDENTITY` version. The preparation identity is part of the D46 speech-analysis input signature. The version change treats the non-bit-identical outputs as a materially different numerical result under D50; the identity is carried by D46. D50 itself permits, but does not require, reuse across minor numerical differences. Observed differences are confined to 44.1 and 22.05 kHz inputs in the retained tests, with a maximum observed float32 difference of 1.49e-8 (seeded-noise matrix). On tested inputs the new preparation was bit-identical at 48, 24 and 16 kHz (16 kHz evidence is synthetic noise only) and differed in float32 rounding at 44.1 and 22.05 kHz. Stored speech-analysis results therefore invalidate once and speech analysis reruns; a speech-analysis signature change does not invalidate native scan evidence (PERSIST-D01), so the file scan stays valid. The hybrid alternative (old code except at bit-identical power-of-two rates, no version bump) was considered and not chosen. The version-bump text and D46/D50 reasoning are recorded by [PR #119](https://github.com/heaje/muteinous/pull/119) and tracked in the coverage ledger. Worker and thread counts are execution limits and, as the current [speech guide](../speech-recognition.md#bounded-analysis-and-validity) states, thread count is not part of the stage identities; the controlled concurrent-call test found no difference in transcripts or word timings against the single-threaded reference across 2 to 24 workers and intra-op thread settings of 1 and 2 (T=1 versus T=2 at 8 workers) on the tested sample (evidence, not proof); if an effect were later found, its D46 signature treatment would be a separate decision.
- **Implementation consequences (historical; cross-job provisions superseded).** At the time of this decision, a speech capacity map without `source-io` yielded capacity 0, and the queue plan used a `resources` tuple. Those weighted-reservation requirements were superseded by the serial job amendment. The retained requirements pin N and T in the speech plan but not in the signature; these are implemented in [PR #119](https://github.com/heaje/muteinous/pull/119).
- **Not decided here.** The question of whether D88's FIFO rule needed clarification for a waiting weighted speech job was superseded by the serial job amendment. The settings UI, defaults for other hardware, and any in-job reader bound remain open. D93 is not amended. Current implementation and evidence status is in the decision-coverage ledger and speech-recognition guide.

## Amendment 2026-12-05: serial application job execution

> **Current interpretation (2026-12-08):** The [CPU-only amendment](#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the GPU portions; the [#130 amendment](#amendment-2026-12-08-audio-limit-and-per-core-worker-default) supersedes the default thread and worker formula below. Original text and its historical measurements are retained.

**Status: Agreed by the maintainer on 2026-12-05 for [#82](https://github.com/heaje/muteinous/issues/82); serial queue migration merged in [PR #118](https://github.com/heaje/muteinous/pull/118), and retained speech throughput provisions implemented in [PR #119](https://github.com/heaje/muteinous/pull/119).** Supersedes cross-job resource allocation and resource-aware scheduling in D87–D93 and the relevant portions of the 2026-11-27 source-verification and 2026-12-05 speech-throughput amendments. Refines D85–D86, D100, D102 and D121 as described below. Historical decisions and benchmark evidence remain available; the earlier concurrency contracts are not the intended implementation.

- **One physical job, FIFO (D85–D89).** The shared in-process queue starts valid jobs in submission order. At most one job may physically execute, even if the current job is logically Cancelled or an operation-specific timeout has been reported. Do not start another job until all physical provider work of the preceding invocation has stopped. Reject late results after cancellation or abandonment. A cancelled pending job or a plan found stale/unavailable does not block the next valid job. No cross-job named-resource reservations, weighted CPU slots, shared cross-job source-I/O slots, priority classes, starvation mechanism, preemption, or concurrency setting. Reconsider concurrent jobs only if representative use demonstrates material benefit. D86's at-most-one explicit pending alignment retry and D81's operation-specific execution timeout are unchanged.
- **Operation-level limits (D89–D90).** Jobs may use bounded internal workers and supported native threads/accelerators. Derive and persist conservative operation-level performance defaults independently of the queue, retain user overrides, reassess hardware only explicitly, and enforce non-overridable provider/model-instance safety. Check actual backend availability and provider constraints independently of scheduling. Source verification and installation scanning retain their existing sequential per-job processing; the former default of two concurrent source-I/O jobs is superseded, not a new in-job reader limit. No in-job source reader bound beyond the approved bounded workers is introduced absent evidence. This decision does not authorize a new dependency or model.
- **Resolved plans and waiting (D91–D93, D100, D102).** Resolve provider, backend, operation configuration and source identity at submission. Preserve valid queued plans across ordinary preference changes. Revalidate while waiting and immediately before dispatch; unusable or stale plans enter Needs attention with a visible reason and require explicit replanning/resubmission. Never silently switch backend or resize a pinned execution plan. Waiting for the active job is ordinary Queued status with a visible reason and cancellation; no default queue-wait or long-running execution deadline. Preserve progress, stable IDs, one attempt per submission, shutdown, and domain-specific result-publication safeguards. D103–D105 are unchanged.
- **Speech throughput (#82).** Retain the approved CPU design of one shared recognizer/aligner with bounded clip workers, individual streams, safe provider-call execution and joining all workers before return. Resolve the worker count and intra-op threads at submission from operation settings and a supported CPU budget, not queue slots; if a configuration is unusable, report Needs attention rather than silently changing a pinned plan. Retain the approved default of two threads and approximately logical CPUs divided by three workers, limited by the RAM-derived default cap; its exact formula is settled by the [2026-12-06 amendment](#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation). Retain the previously approved faster preparation and new preparation identity; coordinating activation with a replacement aligner is settled by the same [amendment](#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation), which does not wait for one. Worker/thread count is not part of the analysis signature; evidence of a material numerical effect requires a separate decision. Weighted CPU reservation, CPU slot admission, speech/GPU slots, cross-job source-I/O reservation, and the weighted-job starvation question are superseded. Keep GPU behavior otherwise unchanged. Prioritize aligner-independent work and necessary safety; no wav2vec2-specific optimization or model/dependency adoption is authorized. Preserve [#105](https://github.com/heaje/muteinous/issues/105) and [#116](https://github.com/heaje/muteinous/issues/116) restrictions. The shared-provider fallback's performance defaults remain undecided.
- **Housekeeping (D121–D122).** Routine optional-cache cleanup remains coalesced, opportunistic and nonblocking, not a priority class; if it enters the shared queue, it follows serial FIFO. Preserve expedited safe best-effort cleanup for reliably detected storage pressure within the affected operation as appropriate, without launching a competing queued job or weakening deletion protections. No new cleanup mechanism is authorized here.

## Amendment 2026-12-06: speech-analysis worker cap, performance settings and resampler activation

> **Current interpretation (2026-12-08):** The [CPU-only amendment](#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the GPU portions; the [#130 amendment](#amendment-2026-12-08-audio-limit-and-per-core-worker-default) supersedes the default thread and worker formula below. Original text and its historical measurements are retained.

**Status: Decisions recorded by the maintainer on 2026-12-06 for [#82](https://github.com/heaje/muteinous/issues/82) (82-D02, 82-D03); implemented in [PR #119](https://github.com/heaje/muteinous/pull/119), with its own tests and review.** Completes the two items the [serial application job execution amendment](#amendment-2026-12-05-serial-application-job-execution) left open and refines D46, D50, D89, D90 and D91 as stated below. It does not change the serial queue, the analysis signature mechanism beyond the specified preparation identity, or any #105/#116 restriction.

- **RAM-derived worker cap (82-D02; clarifies D89 and D90).** The cap on speech-analysis workers is derived once from detected physical RAM as `floor(0.7 × detected RAM ÷ 2 GiB)`, never less than 1. The 2 GiB per-worker budget and the 70% usable-RAM fraction are fixed documented constants chosen from the measured shared-model footprint (about 1.5 GiB at one worker and about 2.5 GiB at 24 workers on the 24-logical-CPU machine, one machine only), with headroom for per-clip decode buffers and for the operating system and game. They are not measured or estimated per job, per clip or per source. D89's prohibition on per-job RAM, GPU-memory and detailed hardware-capacity estimates stands; the clarification is that a fixed per-worker constant applied to hardware detected once is a hardware-informed default under D90, not a per-job estimate. Examples: 16 GiB gives 5 workers; 32 GiB gives 11. The constants may be revised only by a later decision, informed by measurement on other machines.
- **Effective defaults and resolution (D90, D91).** Default worker count N = max(1, min(floor(logical CPUs ÷ 3), RAM-derived cap)), further limited to the number of clips to analyze. Default threads per worker T = 2. N and T are resolved at submission and pinned in the plan; no dispatch-time resizing. A reduction from the configured value is shown on the job with its reason. If a configured or default T exceeds the logical CPU count the job goes to Needs attention with a visible reason and is not run with silently reduced threads. A manual worker override above the detected logical CPU count also makes the job unusable and sends it to Needs attention with a visible reason, judged on the configured override even when the clip count would reduce the resolved worker count below it. If the logical CPU count cannot be detected, this worker check does not apply. Overrides may exceed the RAM-derived cap, which remains a default rather than a hard limit, and an above-cap override is shown on the job.
- **Hardware detection (D90).** Logical CPU count and physical RAM are detected with the standard library only (no new dependency). Detection happens at an explicit reassessment point and its result is the recommended default; it never overwrites a user override. If RAM cannot be detected, the cap is 1 worker and the reason is shown. The implementation provides real detection for Windows, Linux and macOS; the 1-worker fallback is a visible guard, not a normal path.
- **Settings persistence (D90; interim until D181).** One small schema-versioned JSON settings file under an application-owned root stores recommended defaults and user overrides separately, written by atomic replace. Recommended defaults are written only at first detection or explicit hardware reassessment and never overwrite user overrides. The file is separate from scan and speech result bundles and from the #55 persistence. An invalid or unknown-schema file is refused with a visible reason, not trusted or silently repaired. The file holds performance settings only. Access is through a typed API; the settings UI remains open under D90 and outside #82. D181's durable-settings design (M3) is not pre-empted: this file is the interim D90 store, and moving it later is a migration, not a decision change.
- **Resampler activation (82-D03; D46, D50).** Activate the benchmarked phase-table resampler in production now, in the implementation PR, without waiting for a replacement aligner. It uses the same Kaiser-windowed sinc polyphase filter design and parameters as the current resampler, but computes weights once per polyphase index for each clip rather than once per output sample, so its outputs can differ in rounding. The preparation identity becomes `{"method": "numpy-kaiser-polyphase", "version": 2}` (same method string because the algorithm family and parameters are unchanged; only the evaluation strategy and non-bit-identical float32 rounding at 44.1 and 22.05 kHz differ). The preparation identity is part of the D46 speech-analysis input signature, so stored speech-analysis results invalidate once and speech analysis reruns; native scan evidence and scan bundles stay valid (PERSIST-D01). Observed differences: bit-identical at 48, 24 and 16 kHz on the tested inputs (16 kHz synthetic noise only); float32 rounding differences up to 1.49e-8 at 44.1 and 22.05 kHz, treated under D50 as a materially different numerical result. The implementation PR must record the measured agreement.
- **Replacement aligner (#105, #116).** This decision does not coordinate with any replacement aligner. Adopting a replacement aligner later changes the aligner identity and therefore invalidates stored speech results a second time; the maintainer accepts this consequence. No aligner, model, dependency or acquisition action is authorized here, and the #105 and #116 restrictions are unchanged.
- **Unchanged.** Serial FIFO and one physical job at a time; bounded in-job workers with a shared recognizer and aligner; the implementation conditions in the 2026-12-05 gate (one stream per call, lock or disable the aligner session's execution-provider fallback, join all workers before return); worker and thread count are not part of the analysis signature; results must be identical to sequential analysis for the same signature; cancellation, no partial publication and per-clip failure isolation. D93 is not amended.
- **Not decided here.** Constants for other hardware classes, any in-job source-reader bound, the settings UI, and the fallback to per-worker pipelines. Peak read concurrency and slow-storage behavior remain unmeasured.

## Amendment 2026-12-07: Replacement aligner maintainer interview (#120)

> **Current interpretation (2026-12-08):** The [CPU-only amendment](#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes GPU provisions; speech recognition and context judgment run on the CPU only. The [#130 amendment](#amendment-2026-12-08-audio-limit-and-per-core-worker-default) supersedes 120-D12/D13's former worker/thread defaults; its concurrency, signature, cancellation, failure and qualification requirements remain. Original text is retained.

**Status: agreed design and research direction; research/verification first, no adapter implementation go-ahead.** The maintainer completed 120-D01–D16 on 2026-12-07. This amendment supersedes conflicting #120 plan language; it does not activate or admit a model. See the [adoption plan](../aligner-adoption-proposal.md) for artifact pins, work packages and gates.

- **120-D01 A / D02 A+ (D46, D68–D71, ASR-D01):** Store model-derived word intervals separately from concrete censorship spans. No arbitrary end extension or next-word substitution in stored evidence. Replace the unconditional research clamp with strict validation; investigate actual frame geometry, partial final frames and boundary incidence. Qualify any genuine coordinate mapping/refinement with evidence and separate approval; no tolerance-based repair. Retain ordered recognized words with paired absent timings where alignment is legitimately unavailable; invalid provider output follows the existing failure contract.
- **120-D03 C / D06 custom:** Complete [#104](https://github.com/heaje/muteinous/issues/104) before adopting NeMo; the existing marks/listening are insufficient. Continue unrelated development independently; further censorship suitability research is required, but neither full #99 implementation nor completion of the entire censorship research workstream is a blanket NeMo activation prerequisite. Material adverse evidence must inform admission.
- **120-D04 B / D05 B with C investigation (D34–D39, D177–D179):** Design bounded neighboring-word-aware edit spans with configurable margins; qualify a fixed maximum *additional* expansion and investigate adaptive limits with an absolute ceiling. Investigate quiet-gap/acoustic boundaries and head start. Do not shorten the required target to fit the cap, skip intervening unaligned words, use unbounded next-word extension or fabricate stored times. Preserve required-unaligned refusal and existing optional-padding/fade rules. Numerical defaults and adaptive adoption remain undecided. Research tracked in [#124](https://github.com/heaje/muteinous/issues/124), coordinated with #99/#108/#104; implementation requires separate approval. Partly superseded on 2026-12-22 by the [end of censorship boundary research amendment](#amendment-2026-12-22-end-of-censorship-boundary-research-124).
- **120-D07 A / D08 B+ (D144–D145, D167–D171):** Exact pinned BranchKit NeMo INT8 and necessary tokenizer/supporting/license files, with pinned FP32 for comparison if needed, may be acquired for development/qualification only, subject to independently verified expected hashes, provenance and permitted use; reuse verified authorized copies. Prefer direct approved upstream downloads and verified local offline cache, with artifact-associated license/attribution notices, repository inventory, applicable distribution notices and eventual accessible UI attribution. No project hosting or bundled weights without separate exception approval. **Superseded 2026-12-17 only as to the independent-review requirement:** the maintainer makes and records the per-artifact admission/distribution decision under the [per-artifact licensing amendment](#amendment-2026-12-17-per-artifact-maintainer-licensing-decision); no separate independent legal review is required, and a declared license is not clearance. Product acquisition/distribution/activation remain separately gated.
- **120-D09 A+ / D10 A (historical GPU-specific portions superseded by the [2026-12-08 CPU-only amendment](#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu); retain CPU placement/refusal and applicable OS/hardware qualification, not GPU-vendor recognition, Whisper/Vulkan acquisition or WebGPU investigation):** Preserve whisper.cpp/Vulkan recognition and separate CPU aligner; reuse a verified local executable and obtain the existing exact pinned Whisper model if necessary for qualification. Check official upstream availability; new executables/builds, alternative models and dependencies require separate approval. Coordinate #78 vendor recognition and placement evidence with #120 native end-to-end replacement checks (at least one qualified vendor, additional checks where needed); verify CPU-only aligner placement and non-CPU refusal on AMD, Intel and NVIDIA environments. No hardware gate waiver. Investigate ORT/WebGPU alternatives as tracked independent research.
- **120-D11 A:** Use overlapping bounded acoustic inference windows with reconciled frame evidence and ordered transcript occurrence identity. Qualify duration, overlap, normalization/context, global coordinates and boundary policy; independently bound inference buffers, emissions and forced-alignment/backtracking memory. Leave unsupported long clips unaligned rather than guess. No long-form media segmentation or audiobook PoC adoption authorized. Material policies enter D46 identity.
- **120-D12 A / D13 A (original worker/thread formula superseded by the [2026-12-08 amendment](#amendment-2026-12-08-audio-limit-and-per-core-worker-default); concurrency, safety and CPU qualification remain active):** Preserve #82 serial physical queue and shared-instance CPU concurrency with invocation-local state, disabled provider fallback, deterministic same-signature results across worker/thread configurations, cancellation/join and failure contracts. Preserve pinned worker formula (70% RAM, 2 GiB allowance, logical CPUs / 3, default two threads, explicit overrides and existing refusal rules); measure full replacement pipeline, long windows and applicable hardware. Return for approval if safety or resource evidence requires changes.
- **120-D14 A with mandatory follow-up (historical investigation completed; see the 2026-12-10 interpretation below):** Use existing locked plain ORT for NeMo; track and pursue runtime consolidation in [#125](https://github.com/heaje/muteinous/issues/125), coordinated with #78/#97/#105/#110. Investigate cross-vendor recognition, duplicate runtime binaries, lifecycle/combined memory, quality, placement, licensing and maintenance. Not a blanket NeMo prerequisite; applicable safety and licensing gates remain mandatory. #105 U8 loader execution still requires separate approval; no consolidation or dependency changes adopted. The #125 follow-up closed 2026-12-10 UTC; the dated interpretation below records its disposition and the remaining restrictions.
- **120-D15 C:** Retain wav2vec2 for permitted comparative research until successful NeMo adoption, then retire its active registration and dedicated adapter; no permanent wav2vec2 production fallback. Preserve historic evidence and exact signatures. Coordinate baseline FP32 label disposition with the replacement transition, avoiding intermediate invalidation (superseded for the baseline label by the [2026-12-23 #209 amendment](#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209)); never rewrite historic signatures. Safe failed-update handling and reversible development changes remain required; NeMo FP32 is a documented alternative, separately qualified/approved before use. No automatic substitution, arbitrary model selector, blocked baseline download/re-export/hosting or automatic reassessment. #105 native and other independent obligations remain open; baseline-specific obligations require explicit reviewed disposition, not automatic closure. Subsequent #105 evidence-task closure did not waive these obligations; see the current tracking note below.
- **120-D16 B:** Research and verification first; defer production adapter implementation until #104 and major outstanding suitability and legal investigations establish stronger evidence and maintainer explicitly authorizes implementation. Documentation and existing issue scope changes and creation of research tracking issues are authorized; no merge, production admission, activation, distribution, hosting or unapproved acquisition. Research execution remains subject to applicable task, data and native-execution permissions. Revisit implementation readiness with reviewed evidence. Independent unrelated work continues under its own approvals.

> **2026-12-10 UTC interpretation of 120-D14:** The maintainer closed [#125](https://github.com/heaje/muteinous/issues/125#issuecomment-7572291117) as completed and chose to keep the two published CPU runtimes: published `sherpa-onnx` for Parakeet transcription and separate published `onnxruntime` for word alignment. The closure authorized no custom build, replacement adapter or alternate export for consolidation. This closes the consolidation investigation; it does not admit either runtime or clear provenance, notices, authenticity, distribution, or #105 U8 loader behavior. Later, separately maintainer-authorized U8 import and CPU-session tests are recorded in the [#105 evidence record](../speech-runtime-provenance-evidence.md#u8-maintainer-authorized-loader-and-session-tests-2026-12-10); they do not establish frozen-layout behavior or Parakeet/sherpa recognizer construction or inference, and the recorded authorization did not cover broader execution. The alternative plain-ORT Parakeet graph appears plausible from read-only evidence, but its execution and transcript equivalence remain unproven; earlier studies exercised the current two-runtime configuration. These additional graph checks were not required for the #125 decision. #104 remains required before #120 adoption; #97 and #110 retain their separate scopes; #105's evidence-task closure retains the outstanding obligations, now tracked in [#160](https://github.com/heaje/muteinous/issues/160) (retained runtime and recognizer admission), [#140](https://github.com/heaje/muteinous/issues/140) (frozen bundle), [#161](https://github.com/heaje/muteinous/issues/161) (deferred native platforms) and [#120](https://github.com/heaje/muteinous/issues/120) (baseline and replacement-specific disposition). See the [ownership register](../speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions).

## Amendment 2026-12-08: speech recognition and context judgment run on the CPU

**Status: Decided by the maintainer on 2026-12-08 ([#125](https://github.com/heaje/muteinous/issues/125)).** Supersedes D48 and D49, the CPU/GPU reuse provisions of D50, the GPU part of the [2026-11-27 engine selection](decisions-amendments-m1-m2.md#amendment-2026-11-27-speech-recognition-engine-selection-by-device), the whisper.cpp parts of ASR-D04 and ASR-D05, 120-D09's preservation of whisper.cpp/Vulkan and the GPU one-worker provision of 120-D13. Refines D47, D51, D90 and D175–D176 as stated below. D46, D144 and D145 are unchanged.

- **Recognition.** The application uses one engine: Parakeet TDT 0.6B v2 int8 through sherpa-onnx on the CPU, English. There is no GPU recognizer, no inference-device selection, no Whisper model and no whisper.cpp tool.
- **Alignment.** Unchanged: a separate CPU word aligner.
- **Context judgment (D175–D176).** Plan and qualify the context model for CPU execution only. Earlier GPU measurements remain as history.
- **Why.** A GPU path was not worth the extra complexity or extra models. The best GPU candidate was only modestly faster on a whole game on the tested desktop, needed a much larger model, new dependencies and safeguards for repeatable output and video memory, and still required qualification across GPU vendors and platforms. See the [GPU speech evaluation](../gpu-speech-evaluation.md).
- **Consequences.** Whisper was the intended route to other languages; later language support needs a new model decision, and D51's language-extensible foundations still apply. The CPU recognizer identity is unchanged, so existing speech results stay valid.
- **Extension point.** The recognizer is composed through a small `RecognizerBackend` (engine name, pinned model, identity, constructor) beside the aligner backend, and implements the shared `Recognizer` protocol. Adding a GPU or other engine requires a new maintainer decision; see [adding another recognizer engine](../speech-recognition.md#adding-another-recognizer-engine).

## Amendment 2026-12-08: audio limit and per-core worker default

**Status: Decided by the maintainer on 2026-12-08 ([#130](https://github.com/heaje/muteinous/issues/130)): fix the long-clip memory failure with a limit on audio analyzed at once, and adopt one thread per worker with one worker per physical core; implemented in [PR #131](https://github.com/heaje/muteinous/pull/131).**

> **Current interpretation (2026-12-27; 286-D01):** The 120-second in-flight floor remains. The former 120-second longest-accepted-clip limit is superseded; eligible decoded clips up to the configured maximum (30-minute default; 120-minute maximum) are analyzed in pieces. See the [#286 amendment](#amendment-2026-12-27-long-clips-are-analyzed-in-pieces-286) and the [#307 amendment](#amendment-2026-12-28-the-maximum-clip-length-for-speech-analysis-is-a-limit-setting-307).

> **Current interpretation (2026-12-30; #381):** Each eligible clip counts `min(duration, piece)` toward the in-flight limit; the former 1/30 share is removed. See the [#381 amendment](#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381).

The 15-seconds-per-GiB rate and 120-second floor were chosen from the measurements below. Revising them requires a later decision informed by measurements on other hardware, consistent with 82-D02.

Decision 130-D01 establishes a per-job in-flight audio-duration limit of `max(120, 15 × physical_memory_bytes // GiB)` seconds, with 120 seconds when physical RAM is unknown. The 120-second floor is the longest clip the pipeline accepts; the constant keeps measured peak memory at about half of RAM. The limit is not user-configurable, persisted, or part of `SpeechPlan` or the analysis signature. It applies on top of worker overrides: the coordinator admits clips in existing order only when both the worker count and total admitted duration remain within bounds. An individual clip longer than the limit runs alone; with the default 120-second floor and the 120-second pipeline clip maximum, this occurs only if a caller sets a lower limit or a future engine accepts longer clips. Clips rejected by the existing pipeline maximum count as zero because they are not decoded. Evidence is from one Windows machine: 113-second clips used about 8 GB peak with 240 seconds in flight, 15 GB with 480 seconds, and 24 GB with eight unlimited workers.

Decision 130-D02 supersedes the default of two threads and approximately logical CPUs divided by three workers from the 2026-12-05 throughput/serial amendments and the 2026-12-06 amendment. The default is one thread per worker and one worker per physical CPU core, limited by the existing RAM-derived worker cap and available clip count. If physical cores cannot be detected, estimate cores as half the logical CPU count (at least one), or use one if neither count is available; never exceed a known logical CPU count. Explicit worker/thread overrides and their existing validation remain unchanged. This refines D89/D90 and 82-D02; the serial queue and analysis signature remain unchanged.

The worker/thread default is the stored recommendation, written at first detection or explicit reassessment; existing stores retain their old recommendations until reassessed. This amendment changes what a new recommendation is. Only the audio-duration limit is read from detected RAM at submission. The duration limit remains in effect with worker overrides and is independent of worker count. Queue behavior, result order, cancellation and failure handling remain unchanged.

Evidence for the revised CPU default: one run each over 1,000 short clips from one game on a Ryzen 9 9900X, with cores restricted by process affinity, yielded identical output in every run. Old default → one thread per core, wall seconds / CPU-seconds: 2 cores 204/471 → 151/304; 4 cores 118/465 → 93/372; 6 cores 74/475 → 65/387; 8 cores 58/443 → 50/395; 12 cores 45/479 → 42/413 (10 workers). More workers than cores was faster still but used more CPU time, so was not selected. Final-code measurements on Windows 11, Ryzen 9 9900X (12 cores/24 threads), 32 GB, one run each: 24 clips of 113 seconds with default settings (11 workers × 1 thread, 474-second limit) used 14.1 GB peak, took 115 seconds, and had no failures (previously 24 GB with 8 × 2 and no limit). The same clips with the limit set for 16 GiB RAM (240 seconds, 5 workers) used 8.0 GB peak and took 194 seconds. For 1,000 short game clips, the final default took 45.6 seconds versus 46.5 seconds for the old 8 × 2 default, with identical transcripts and word counts for all 1,000. On this 12-core machine, the new thread default makes no meaningful difference to speed; the gains in the table come from smaller core counts. This evidence is from one Windows machine; the defaults are not verified on a real low-end machine, a non-SMT CPU, or a hybrid-core CPU.

## Amendment 2026-12-10: language evidence precedence and tag classification (#96)

**Status: 96-D01 to 96-D03 decided by the maintainer on 2026-12-10 ([#96](https://github.com/heaje/muteinous/issues/96)); 96-D04 is an implementation interpretation proposed for confirmation. Implemented in [PR #148](https://github.com/heaje/muteinous/pull/148); recorded here for review in [PR #152](https://github.com/heaje/muteinous/pull/152).** Resolves points that D54, D58 and D64 left open (language hint precedence, mapping value shape and tag handling) and refines D52, D54 and D174 as stated below. D55, D65, the complete-edit isolation requirement of D174 and D52's attempt-with-unverified-coverage rule for unknown language are unchanged.

- **96-D01 Precedence (D54, D58, D64).** Language evidence for one occurrence is interpreted in tiers: segment-scoped hints and explicit per-portion language tags first, then asset-scoped hints for the occurrence's source assets, then generic heuristics (path and name tokens, and the script of exact source-backed text). A tier with usable evidence decides and a lower tier never overrides it. Segment-scoped evidence overrides asset-scoped evidence for that occurrence. ASR output is never language evidence.
- **96-D02 Evidence shape (D64).** Hints remain plain asset- and segment-keyed mappings. Explicit per-portion language evidence uses one small immutable value (a language tag plus an optional segment-relative audio range in seconds and an optional source-text code-point range). Portion tags take part in segment-level classification for any occurrence that supplies them, and the ranges are what make isolation of a known mixed-language occurrence possible. The maintainer accepted this single value type as a deliberate exception to D64's wording against a dedicated language-evidence class. It is not persisted in scan metadata yet.
- **96-D03 Tag classification (D52, D54).** Only English (`en`, `eng`) tags identify supported content; English path or name signals are heuristic evidence (96-D01). Any other well-formed language tag (ISO 639-1, 639-2 or three-letter 639-3-shaped) is known non-English, which refines how D52's known-unsupported class is determined. Weak or special tags (`und`, `mul`, `zxx`, `mis`, private use) and malformed tags are unclassified: they add no classification, so D54's weak-evidence-is-unknown rule applies when nothing else decides (see 96-D04 for unclassified portions). No table of assigned ISO 639-3 codes is maintained, so a non-language placeholder in a language field (for example `unk`) is treated as unsupported (when it is the only classified evidence the occurrence is skipped; next to English evidence the occurrence is mixed and that portion is protected); this is accepted in exchange for having no list to keep current.
- **96-D04 Conflicting and unclassified evidence (D52, D54; proposed).** Explicit segment-level evidence for both English and an unsupported language makes the occurrence known mixed (D55). A conflict among asset hints or among heuristic signals is unknown (D52 applies) and is final for the occurrence: it does not fall through to a lower tier; a segment-scoped hint overrides a disagreeing asset-scoped hint (96-D01). An explicit portion tag that is unclassified never contributes English: next to English evidence it makes the occurrence unknown rather than verified English; inside a known mixed-language occurrence it is protected like unsupported-language material; with no classified segment-level evidence it forces unknown (with the evidence basis recorded as conflict) whenever a lower tier would establish English or find no signal, while a lower-tier unsupported result is kept.
- **Consequences and limits.** Implementation guidance is in the [language assessment guide](../language-assessment.md). Not decided here: persistence of hints in scan metadata, plugin-supplied hints, qualification of the heuristics on real installations, heuristic table contents and thresholds, and the D65 encoding choices (integer frames plus sample rate for audio, code points for text, schema version 1). Supporting another language needs a new decision under D51; the guide records the intended extension path.

## Amendment 2026-12-10: Windows code signing route (#141)

**Status: Decided by the maintainer on 2026-12-10 ([#141](https://github.com/heaje/muteinous/issues/141)) through the answers recorded in the [code signing decision brief](../code-signing-decision.md#maintainer-answers-chat-form-2026-12-10-utc).** Supplements D166's deferral of installer packaging. Draft-only automation, human publication, checksums and no PyPI are unchanged.

- **First release.** The first Windows release, including a stable release, may ship unsigned. It is labeled unsigned, the D166 SHA-256 checksums remain the integrity evidence, and release notes explain the SmartScreen and Smart App Control behavior. The first frozen build is to be tested on Windows 11 with Smart App Control enabled, for the installer and the bundled binaries, before that release is published.
- **Intended later route.** Signed releases, if pursued, use SignPath Foundation, so users would see "SignPath Foundation" as publisher. This is pursued only after an unsigned installer release exists. An application or any inquiry to SignPath requires separate explicit maintainer authorization, which is not granted by this amendment.
- **No paid route.** No spend is authorized. Azure Artifact Signing, commercial CA certificates and EV certificates are not adopted. If SignPath declines, or later requires signed third-party binaries, releases stay unsigned.
- **If signing is later adopted.** Only first-party binaries (installer, uninstaller, launcher, compiled first-party modules) would be signed and third-party binaries left unmodified. Signing would run in CI after the installer build and before the draft release is created, with a human approval step, and does not replace the D166 human publication gate. Checksums and build metadata would be computed over the signed artifacts. The `release.py` and `release.yml` changes this needs are listed in the brief; none is authorized or implemented. Installer packaging remains deferred until the desktop application exists and the tooling is chosen in [#140](https://github.com/heaje/muteinous/issues/140).
- **Licensing is separate.** Signing does not satisfy or waive the #105 items (U5–U15) or [release-time verification](../licensing.md#release-time-verification); a signed artifact with unresolved obligations still blocks redistribution.
- **Open.** Whether SignPath accepts a one-person team (answering it needs an inquiry), and whether to adopt a Microsoft Store/MSIX channel (research tracked in [#150](https://github.com/heaje/muteinous/issues/150); adoption would need a D166 amendment). Neither is adopted.
- **Evidence limits.** The brief's source claims were read on 2026-12-10 and several are unverified (SignPath acceptance and reputation threshold, Azure prices and individual eligibility, commercial CA certificate prices). This amendment records the maintainer's choices, not that SignPath will accept the project.
- **Tracking.** All signing work (this route, the Smart App Control test, the SignPath application or inquiry if authorized, and the release-workflow changes) is tracked in [#141](https://github.com/heaje/muteinous/issues/141). The workflow changes need a further D166 amendment.

## Amendment 2026-12-10: automatic discovery does not use network locations

**Status: Decided by the maintainer on 2026-12-10 ([#139](https://github.com/heaje/muteinous/issues/139)); refines D137.** Automatic launcher-derived discovery refuses UNC paths and Windows mapped network drives before filesystem access, returning no candidate and an issue directing the user to manual folder selection. Launcher metadata paths must not cause Windows to contact arbitrary hosts; a disconnected NAS can block uncancellable operating-system calls. Manual folder selection remains unchanged and may accept a network path chosen by the user. Links on the candidate path are read without following them and refused when their target is a UNC or mapped network location (best-effort; check/open races remain a documented limit); unreadable reparse points, such as cloud-file placeholders, are not classified as links. Network mounts on Linux/macOS are not detected (automatic discovery is not implemented there). One-machine read-only evidence on 2026-12-10 found mapped drive Z: reported DRIVE_REMOTE (4) and fixed drive C: reported 3; the maintainer mapped Z:, network traffic was not captured, and this is not proof of no server contact. D137's treatment of manual selection and untrusted launcher data is otherwise unchanged.

## Amendment 2026-12-11: project-owned regional word catalog and qualification (#92)

**Status: Maintainer-approved direction ([WC-D01–WC-D18](https://github.com/heaje/muteinous/issues/92#issuecomment-7643096459)); implementation, independent review, qualification and adoption remain distinct gates.** Refines D172, D173, D177, D180, D181 and D183; preserve all unaffected requirements.

- **WC-D01–D03, D07, D17:** Author a project-owned English catalog with a shared core and selectable regional extensions for United States, Canada, United Kingdom/Ireland, Australia/New Zealand and South Africa. Extensions may supply terms, aliases, variants, classifications, categories, severity, preset membership, contextual rules and exclusions without duplicating entry identity. Reuse applicable Hushpatch data and rules as an authorized starting source, subject to verified actual upstream rights, including monkeyplug and game-derived material, and required notices. Independently expand and correct. Other catalogs and linguistic sources are research references only; no further compiled catalog or severity dataset imports without separate approval. No blanket rights exception, copied private game assets or unauthorized dialogue.
- **WC-D04–D06:** Initialize global regions once using OS regional settings, falling back to US for unknown/unsupported regions. Persist selections; subsequent OS changes must not overwrite them. Content inherits the entire global set or replaces it with an independent set; no per-region tri-state overlay. Core remains available even when no regions are selected (see [#167](https://github.com/heaje/muteinous/issues/167)). Effective preset membership is the union of applicable core and enabled-region memberships; enabling a region cannot subtract preset membership. Apply global explicit entry preferences and then content-specific explicit entry preferences; retain the existing precedence. Membership is explicit for Light, Moderate and Strict, not inferred from severity.
- **D173/D177:** Preserve whole-word, explicit stem, phrase, explicit variant and qualified exclusion strategies, Unicode boundaries, deterministic precedence, exact source mapping and distinct evidence/target spans. Qualify any automatic inflection; regional rule differences must not create duplicate stable entry/variant identities. Applicable contextual conflicts not reliably resolved deterministically route to the judge; region activation is not a substitute for contextual classification. Preserve separate classification confidence and alignment quality.
- **D180/D181:** Effective regions and applicable catalog content/version and rule identities participate in filtering-input validity and reevaluation. Do not confuse validity signatures with concrete edit-outcome fingerprints. Preserve stable IDs, retired-ID nonreuse, inactive unknown preferences, explicit version changes for material data changes, and compatible durable-settings migration without silent preference loss. Exact representation, migration and rule-conflict details must be documented and reviewed against existing contracts; #167 owns production configuration changes.
- **WC-D08, D09, D12:** Agent catalog authoring, genuine independent review/fix cycles, representative and disputed/uncertain targeted maintainer review. New holdout independently authored without catalog or compromised/development examples; targeted human label validation. Research-backed independent regional validation using authoritative linguistic sources replaces unavailable native regional reviewers, with documented uncertainty and contradictions, not relaxed gates.
- **WC-D10, D11, D13–D16:** Apply the [revised qualification protocol](../word-catalog-qualification.md) including strengthened recall and regional Wilson lower-bound gates, separate synthetic/public-domain false-positive results, and existing rights, severity, contextual, structural and identity gates. Preserve exposure history; the entire old corpus is development/regression only. Exclude “heavenly” as an independently objectionable built-in word; separately objectionable phrases may be evaluated. Freeze exact artifacts before every formal run; after failures, correct, independently review, retire exposed cases to regression, obtain fresh independent affected evidence, refreeze and requalify without weakening criteria.
- **WC-D18:** Coordinate [#92](https://github.com/heaje/muteinous/issues/92), accepted #94, [#95](https://github.com/heaje/muteinous/issues/95) and #167; #92 covers catalog research, schema/reference matching and qualification, not all production matcher/configuration work. Production adoption, acceptance, merge and closure remain explicit gates. PR #149 is retained exploratory/DEV research only; no formal TEST or adoption.

See [catalog requirements](../word-catalog-requirements.md), [historical evaluation](../word-catalog-evaluation.md) and [coverage](decision-coverage-filtering.md).

## Amendment 2026-12-12: catalog policy and staged qualification (#92)

**Status: Maintainer-decided ([eight answers](https://github.com/heaje/muteinous/issues/92#issuecomment-7655158942)); implementation, rights verification, independent review, qualification and adoption remain separate.** Refines the 2026-12-11 amendment and D172/D173/D177/D183 only in the following scope.

- **A1/B1 — Inclusion and meaning.** Include profanity, vulgarity, slurs and demonstrably coarse expressions, not ordinary insults or harmless euphemisms. Route genuinely ambiguous religious, clinical, literal, reclaimed and historical uses for contextual evaluation; retain source-verified narrow deterministic exclusions and unambiguous classifications. No blanket exemption based on quotation or identity. Do not tune against disputed exposed labels; preserve original labels and record review dispositions.
- **C1 — Stages.** Qualify the catalog/reference matcher in #92, then the production matcher and contextual evaluator under their separate issues, and the complete filtering pipeline. Stage 1 retains G1/G2/G4/G5/G6 routing/G7 and sample/confidence requirements; G3a applies the existing innocent-word and sentence-token limits to unconditional candidates, and zero accidental substring hits to all candidates. Report historical all-candidate G3 alongside, never retrospectively convert a failure. Stage 2 independently measures contextual judge sensitivity and specificity (each Wilson 95% lower bound at least 90%, at least 40 examples per class); record valid uncertainty and inference failures separately; preserve existing D175/D176 requirements. Stage 3 applies existing G2 and G3 limits and sample rules to final exact targets, with unresolved results never a pass. #92 may complete after its own stage passes and required review; later stages remain mandatory for production qualification. No end-to-end quality relaxation or production integration authorization.
- **D1/E1 — Rights and evidence.** Independently substantiate lexical facts; preserve appropriately licensed/owned material and notices, reconstruct or remove unresolved material, preserve stable IDs and tombstones. Preserve genuine separation of catalog author, fresh holdout author, label reviewer and evaluator, restricted access and protected one-use evidence. Prior exposure is development-only. Independent qualification is not waived.
- **F1b — Individual control.** Global and then content explicit entry overrides take precedence over both preset membership and regional selection. Explicit enable activates all declared variants, with applicable profiles preferred and declared fallback profiles for otherwise inactive forms; explicit disable suppresses all forms. Support an empty preset baseline (individual-only configuration) without requiring selection of any region or preset. This is not a reusable named custom-preset feature. No change to contextual judging or exclusions for explicitly enabled forms. #167/#95 own production integration and migration.
- **F2a — Overlaps.** Resolve by exact target spans, not evidence-span length alone. Preserve independently enabled distinct valid targets, collapse duplicate same-target evidence, retain source identity and route genuinely incompatible target or classification conflicts for resolution. Prefer more specific evidence for the same entry and exact target; do not suppress a distinct target just because its evidence overlaps. #95 owns production occurrence/target construction. **Dated note (2026-12-23):** changed for nested targets by the [phrase-level censoring unit amendment (#108)](#amendment-2026-12-23-phrase-level-censoring-unit-108).
- **F3a — Strict.** Every qualifying built-in profile explicitly includes Strict; other memberships need not be nested. Individual overrides remain authoritative. Independently authored labels must reflect this policy. No automatic inference from severity.

See [stage-specific protocol](../word-catalog-qualification.md) and [catalog requirements](../word-catalog-requirements.md).

## Amendment 2026-12-15: bounded status for the regional word catalog (#92)

**Status: approved by the maintainer 2026-12-15; in force from the merge of PR #168.** Records the option-A status for the project-owned regional word catalog `0.8.0-draft`, whose current identity as of `a4133b2` is SHA-256 `40f84f07fb358062f799bdb998de943645b81bc4e208c7a813c4acfc2db0aaf5`, Git blob `f20b81628619b3172ebcff007d7c1157738f8b48`; it was approved on 2026-12-15 at the earlier identity SHA-256 `a602bf57923566380a6c7aa2568b9735e60c6b989d07e3294aa0efb3afb8b174`, Git blob `917eb8ae28ca1c8b7f15038d4c0fc80dadaeb908`, at approval-time PR #168 head `f87ddcb8ff45ff51b4bb9d66510629b81cff8634`. The change between these identities is described in the history sentence below. The bounded status takes effect on the merge of PR #168. Issue #92 remains open after the merge of PR #168 until those gates are separately satisfied; merging PR #168 does not close #92.

- **WC-D19 — bounded catalog status.** The exact status and limits below are approved, with effect from the merge of PR #168. This records neither qualification nor production integration and does not change a gate or threshold. Affected decisions: D172, D173, D177, D180, D181 and D183 (adoption and acceptance gates).

Approved 2026-12-15 at SHA-256 a602bf57923566380a6c7aa2568b9735e60c6b989d07e3294aa0efb3afb8b174; the same day the maintainer authorized applying the four findings of the independent round-2 review (PR comment 7665058639); the catalog identity became 40f84f07fb358062f799bdb998de943645b81bc4e208c7a813c4acfc2db0aaf5 (blob f20b81628619b3172ebcff007d7c1157738f8b48) at a4133b2 with no new forms, sources or references; the approved wording (a)-(e) is unchanged.

> The project-owned regional word catalog, version `0.8.0-draft`, digest `40f84f07fb358062f799bdb998de943645b81bc4e208c7a813c4acfc2db0aaf5` (Git blob `f20b81628619b3172ebcff007d7c1157738f8b48`), may be recorded as **adopted with documented limitations** for the bounded purposes in (a) to (e). This status is **not qualification**. It does not satisfy G1 or G7, and it does not establish that any other gate passed. The gates and thresholds in the 2026-12-11 and 2026-12-12 amendments and the qualification protocol are unchanged and are not waived, relaxed or retroactively applied. No formal result is claimed.
>
> (a) The catalog is the working reference draft for development, regression testing and the reference matcher in the repository and CI.
> (b) It is not enabled as a default or user-facing filtering configuration. Production configuration remains under #167 and #95.
> (c) Catalog text is not published or redistributed in a release until G1 closure is recorded for the exact published content.
> (d) No document, release note or interface states or implies that the catalog or the filter is qualified or validated.
> (e) The catalog's recall against the approved targets has not been established. An exploratory, non-qualifying pilot found single-term recall well below the approved targets (see [section 2.1](../word-catalog-limited-evidence-decision-proposal.md#21-exploratory-pilot-measurement-not-qualification)). The catalog must not be described as meeting any recall target.

Item (e) differs from the proposal only in link markup (a relative path to the proposal); the text is otherwise identical.

Stage 2 (#95/#97), stage 3, production integration and final acceptance remain separate gates. Issue #92 remains open after the merge of PR #168 until those gates are separately satisfied; merging PR #168 does not close #92. The maintainer accepted C1 route (iii), C2 (E-R2-01, covered by the rights re-review for that record), C3–C8, and the documented limitations in the approval record. C1 route (iii) is risk acceptance, not legal clearance or a G1 pass. The C1 rights re-review and C8 wording review passed at `2720f00`; both were AI reviews in the authors' model families, not human independence. Both holdout attempts and all exposed compiled-list material are development-only and excluded from any future holdout; raw datasets were deleted 2026-12-15 after retaining a hash-only fingerprint inventory for overlap checks.

**macOS portability exception.** The approval-time head `f87ddcb8ff45ff51b4bb9d66510629b81cff8634` has no macOS portability check: the macOS runner (label `macos-26`) was never assigned, and three attempts were cancelled after 15 minutes. The earlier macOS pass at `91fe02b` ([run 49067576706](https://github.com/heaje/muteinous/actions/runs/49067576706), as recorded in the [development evidence](../word-catalog-development.md)) does not cover `f87ddcb`. The maintainer accepted the documented exception for this record to the [testing policy](../testing.md) requirement (docs/testing.md:34) that the three named checks "must be required in repository settings"; the macOS check did not run for this head. The maintainer accepted Windows and Linux results only. The exception is not a pass and does not establish macOS portability for `f87ddcb` or any later head. No thresholds, gates, production integration or release permissions change. This applies to approval-time head f87ddcb; PR heads 9fced3a and a4133b2 passed all three required checks.

**Coordinator reconciliation.** The D172, D173, D177, D180, D181 and D183 coverage rows in [decision-coverage-filtering.md](decision-coverage-filtering.md) were updated with this record by the coordinator, as the merge-time reconciliation under the [coverage tracker](decision-coverage.md#updating-this-tracker). That update claims no implementation or verification evidence.

See the [limited-evidence proposal](../word-catalog-limited-evidence-decision-proposal.md), [qualification protocol](../word-catalog-qualification.md), [development evidence](../word-catalog-development.md) and [coverage](decision-coverage-filtering.md).

## Amendment 2026-12-16: ship catalog v1 scope (WC-D20)

> **Current interpretation (2026-12-17):** The [clarification](#amendment-2026-12-17-clarify-catalog-v1-benign-set-gate-and-tracking-status-92) specifies zero unconditional benign hits per retained set, with contextual referrals reported separately, and records #92's completed tracking status. The pre-shipment review and spot-check requirements remain.

**Status: Decided by the maintainer for #92.** This amendment supersedes only process and release-gate requirements in WC-D08–D14, WC-D16, the formal TEST and holdout/role-independence rules, and the release-blocking portions of WC-D19. It leaves all catalog-content and model decisions in force, including WC-D15's exclusion of “heavenly.” The amendment controls over the 2026-12-11, 2026-12-12 and 2026-12-15 catalog process and gate text where they conflict.

- **V1 content.** Ship all five approved regions (US, Canada, UK/Ireland, AU/NZ and South Africa). Keep every Hushpatch-derived entry, including entries overlapping monkeyplug, cleanvid and montag. The catalog is version `1.0.0` (`v1, expected to improve`; formerly named `0.8.0-draft`).
- **Attribution and publication.** Add one short credit section/line in `NOTICES.md` naming the upstream projects Hushpatch borrowed from, and retain copies of the upstream licenses. The maintainer owns Hushpatch, which was never released, and accepts reuse of all Hushpatch material in v1, including entries that match upstream lists; the credit line and retained upstream license copies satisfy WC-D01/WC-D07's “subject to upstream rights” condition for v1, with no further rights verification required for v1 publication. Catalog text may be included in a release with these notices; G1 is no longer a publication blocker for this v1 scope. No Hushpatch authority statement, complaint/removal process, evidence-collection statement or expanded licensing inventory is required.
- **V1 quality bar.** Before shipping, the maintainer personally spot-checks representative Light/Moderate/Strict assignments and regional terms; a separate agent reviews first; existing catalog regression and validity tests pass; and the existing synthetic and public-domain benign sets have no false positives. Report and track recall, but impose no recall minimum. The 95%/90% recall targets, Wilson-bound gates, independent holdout, formal TEST, freeze/replay, and role-separation requirements are dropped.
- **Historical record.** Earlier gates and evidence remain historical; their presence does not impose a v1 blocker or establish that v1 has passed the new checks. Issue #92 remains open through the catalog implementation, review and maintainer spot-check; it is intended to be completed after v1 ships.

**Decision-ID reconciliation.** The 2026-12-11 text groups WC-D13 and WC-D14 with the qualification gates, so their gate portions are superseded as well as WC-D09–D12 and WC-D16. WC-D08's required multi-cycle review process is superseded only to the extent it conflicts with the simpler review bar above. WC-D15's “heavenly” content exclusion is expressly retained. No content rules in WC-D01–D07 or WC-D17–D18 are changed.

See [qualification status](../word-catalog-qualification.md), [historical limited-evidence proposal](../word-catalog-limited-evidence-decision-proposal.md), and [coverage](decision-coverage-filtering.md).

## Amendment 2026-12-17: per-artifact maintainer licensing decision

**Status: Directed by the maintainer on 2026-12-17.** Clarifies D167–D171, the 2026-12-07 replacement-aligner interview amendment, and applicable licensing/release guidance: this one-person project has no separate or independent legal reviewer, and independent legal review is not a prerequisite to admission or distribution.

- **Decision owner and record.** The maintainer decides whether to admit or distribute each exact artifact and its intended use, based on the available license/provenance facts and applicable obligations. For release, record the artifact identity and version/hash, the license facts and evidence, required notices and other license-imposed actions, and any residual risk the maintainer accepts in the release-time record. This follows the existing [release-time verification](../licensing.md#release-time-verification).
- **Limits.** Removing a reviewer requirement does not establish legal clearance, itself admit or authorize any artifact, or waive any license-imposed attribution, notice, source-offer, relinking or other obligation. Unresolved license obligations for an artifact block its redistribution. It does not waive provenance, authenticity or expected-hash verification. Required obligations must still be met; the maintainer's decision records admission/distribution and accepted residual uncertainty, not a claim that an artifact is legally cleared.
- **Scope.** Supersedes only requirements for separate/independent legal review, including 120-D08's independent legal review before admission and dependent derived-document gates. Technical qualification, artifact-specific evidence, notice/provenance duties, applicable maintainer approvals, and separate acquisition, activation and distribution decisions remain. Open evidence and implementation gates are not closed by this amendment.

See [D167–D171](decisions-governance.md#d167--license-muteinous-under-apache-20), [licensing guidance](../licensing.md), [aligner adoption proposal](../aligner-adoption-proposal.md), [runtime provenance evidence](../speech-runtime-provenance-evidence.md), and [decision coverage](decision-coverage-governance.md).

## Amendment 2026-12-17: clarify catalog v1 benign-set gate and tracking status (#92)

**Status: Maintainer clarification for #92.** Clarifies WC-D20's v1 benign-set gate and records the current bounded evidence and disposition. It supersedes WC-D20's historical issue-open status sentence; the pre-shipment separate review and maintainer spot-check requirements remain. It does not add a recall threshold, establish qualification, authorize production integration, or make legal-clearance claims.

- **Benign-set gate.** The gate means zero unconditional benign hits in each of the retained synthetic and public-domain benign regression sets. Contextual referrals are permitted and must be reported separately; they are not unconditional hits or final censor decisions. Any judge outcomes would be separate evidence and are not established by these catalog checks.
- **Current evidence.** Catalog v1 is `1.0.0`, has 307 entries, and remains an unqualified reference catalog. The current regression evidence records zero unconditional benign hits, 13 contextual referrals in the synthetic set, and 2 in the public-domain set. Earlier Windows runs experienced catalog test timeouts; PR #177 optimized the reference matcher and its subsequent CI passed. Preserve the earlier failures as execution history.
- **Scope and disposition.** The catalog text is not included in the wheel or sdist and is not wired into production. The v1 checks and completion of #92 do not establish production matching, contextual judge outcomes, or downstream qualification. If catalog text is shipped, the WC-D20 credit line in `NOTICES.md` and upstream license copies are required. The previously documented G1/publication blocker and formal qualification gates are historical for v1, not current release blockers.
- **Tracking.** #92 catalog tracking is complete; it is not an open qualification or production-adoption gate. [#178](https://github.com/heaje/muteinous/issues/178) owns production artifact inclusion, notices and artifact tests. Production configuration, matching, and judgment remain separate work and approvals.

**Update 2026-12-18 (#178):** The unchanged catalog `1.0.0` and its WC-D20 credit (`NOTICES.md`) and upstream license copies are now included as package data in the built wheel and sdist and verified by `scripts/check_package.py`. It remains not wired into production, not qualified, and no legal-clearance claim is made; frozen-bundle inclusion is unverified and tracked by #140.

**Update 2026-12-22 (#178 closed):** The maintainer decided to move the remaining frozen-bundle check to [#140](https://github.com/heaje/muteinous/issues/140) and close [#178](https://github.com/heaje/muteinous/issues/178) as completed for wheel and sdist ([PR #182](https://github.com/heaje/muteinous/pull/182)). This replaces #178's ownership in the tracking item above. #140 must verify the same catalog data, required WC-D20 credit and license copies in the exact frozen release bundle and record artifact identities and evidence, with unresolved rights or limitations kept explicit. Presence is not legal clearance or qualification.

See [v1 quality status](../word-catalog-qualification.md), [development evidence](../word-catalog-development.md), [production handoff](../word-catalog-production-handoff.md), and [coverage](decision-coverage-filtering.md).

**Update 2026-12-23 (#95):** Production loading is recorded in the [#95 amendment](#amendment-2026-12-23-production-word-matcher-choices-95).

## Amendment 2026-12-23: production word matcher choices (#95)

**Status: Decided by the maintainer on 2026-12-23.** Resolves production matcher choices in the [word-catalog production handoff](../word-catalog-production-handoff.md). It changes no qualification requirement.

- **Production catalog and entry selection.** The maintainer answered: "Yes, but don't add a \"not qualified\" label.  No label is needed". Production loads the shipped v1 catalog with `load_word_catalog`. This supersedes WC-D19(b), “It is not enabled as a default or user-facing filtering configuration,” only where that statement conflicts. Explicitly enabling an entry activates all its forms, regardless of preset. For each form, use applicable region profiles; if none apply, use all profiles declared for that form.
- **Judge categories.** Map deity to `deity`, slur to `slur-ambiguous`, and profanity, crude and sexual-anatomical categories at mild or moderate tier to `profanity-mild`, or at strong or severe tier to `profanity-strong`.
- **Retired entry choices.** A saved choice for a retired entry ID applies to its replacement unless the replacement has its own choice at that same level (global or content). Do not rewrite settings. Report choices that have no effect as inactive.
- **Custom words.** Custom words match as a whole word or phrase, are always censored, and take precedence over the catalog on the same target. ASCII apostrophe (`'`) and U+2019 (`’`) are equivalent in custom words.
- **Identity.** Include the catalog file's SHA-256 in the policy fingerprint. Keep the v1 JSON format and v001 IDs.

**Implementation note (2026-12-23, #95):** Production matching implements the phrase-level censoring unit decided by [#108](#amendment-2026-12-23-phrase-level-censoring-unit-108). Its phrase marking remains untested and unqualified; #95 adds no evaluation or qualification.

## Amendment 2026-12-19: first release gate and U1-U4 ownership (#120, #160)

**Status: Decided by the maintainer on 2026-12-19.** Records two explicit maintainer decisions that change release gating and the ownership of recorded licensing and provenance items. It changes no D-number requirement, admits no artifact and clears no license item. Original text is retained for history.

- **First release gate.** The first release no longer waits for [#120](https://github.com/heaje/muteinous/issues/120). #120 is closed not planned, and wav2vec2 remains the aligner. This supersedes the #120 ownership and release-waiting text in the 2026-12-10 interpretation of 120-D14 and in [.agents/current-state.md](../../.agents/current-state.md) and [verification evidence](../verification-evidence.md), to the extent they made #120 a first-release gate. The release-ordering statement recorded from maintainer chat on 2026-12-10 is superseded on the same point; see the [release and provenance followups](../speech-runtime-provenance-evidence-release-and-provenance-followups.md).
- **U1-U4 ownership.** The licensing and provenance review items U1-U4, which apply to the wav2vec2 artifacts (converted-weights license, converter terms and the manifest precision label; see the [unresolved-items register](../speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions)), are reassigned from #120 to [#160](https://github.com/heaje/muteinous/issues/160). Reassignment changes ownership only. U1-U4 remain open, and no license item is cleared, waived or admitted.
- **Scope and limits.** This amendment does not authorize or admit any model or runtime. [#104](https://github.com/heaje/muteinous/issues/104) remains the qualification gate for any NeMo adoption (120-D03 C). The per-artifact maintainer admission and distribution decision and release-time verification of the [2026-12-17 amendment](#amendment-2026-12-17-per-artifact-maintainer-licensing-decision) remain in force, and #140 and #161 ownership is unchanged. The [2026-12-19 speech-boundary record](../speech-boundary-research-2026-12.md) changes no decision, model or margin default.

## Amendment 2026-12-22: neighbor-bounded tail rule for the censoring step (#99)

**Status: Maintainer design decision, recorded 2026-12-22; not implemented.** Asked whether the better tail should go into the application, the maintainer answered "Yes, record the rule." The rule below is the design for the censoring step in [#99](https://github.com/heaje/muteinous/issues/99), which is not yet built. This amendment adds no code, changes no settings default and is not qualification.

**Basis:** development listening only, comparing the tail rule with the production 80/80 cut in the [fresh-pool bounded-cut result](../speech-boundary-research-2026-12.md#result-fresh-pool-bounded-cut-round-2026-12-22). There was one judge, the maintainer, with the target word visible. The rule was chosen earlier, after aggregate inspection of the 32-clip study, so its selection is in-sample. The screened fresh-pool clips were chosen with the same recognizer used in ASR mode and came from two installed-game roots; the sample also includes first-draw English clips. Counts are descriptive, with no thresholds. This is not formal qualification and not [#104](https://github.com/heaje/muteinous/issues/104) held-out evidence.

**Rule** (constants as tested: 80 ms start margin, 60 ms extra tail, 40 ms guard; applied per target word):

- **Start margin:** 80 ms before the target start.
- **Tail after the target end:**
  - If the target is the last word of its sequence: 80 + 60 = 140 ms.
  - If the immediate next word is timed and valid and starts after the target ends: `max(0, min(140, next_start − 40 − target_end))` ms. This may be shorter than 80 ms, or 0.
  - If the next word is untimed, invalid, touching the target or overlapping it: 80 ms.
- **Never skip past an untimed word.** Only the immediate next word is consulted. The target interval is never shortened.
- **Rendering is unchanged:** the existing shared PCM censoring (`censor_blocks` in [`core/audio/pcm.py`](../../src/muteinous/core/audio/pcm.py)) with the 8 ms cosine fade and clip-edge behavior under [D34–D39](decisions-audio-editing.md).
- The rule applies only to concrete censorship spans. Stored word timings are unchanged ([120-D01](#amendment-2026-12-07-replacement-aligner-maintainer-interview-120)).

The start-of-word rule (research arm C) is **not adopted**.

**Not changed:** the settings model and its defaults (80/80/8 ms, cosine curve; [D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities)); the user-configurable before and after settings; any code, including the research harness; stored timings. This decision adds no settings for the rule's constants.

**Open for #99 implementation (not decided here and not waived):**

1. **User margins and settings.** How the rule works with a user-configured after margin other than 80 ms, and with a before margin other than 80 ms, and how the constants and any bounds enter the settings model. [D34](decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins) requires independently configurable margins.
2. **Sequence.** The research harness used one clip's ordered hypothesis words. The product meaning of "sequence" for "last word" and "immediate next word" is undecided.
3. **Phrase, repeated and overlapping targets.** Only single-word targets were tested. Multiword/phrase targets ([D177](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets); [#108](https://github.com/heaje/muteinous/issues/108)), repeated words and overlapping targets are undecided. **Dated note (2026-12-23):** the [phrase-level censoring unit amendment (#108)](#amendment-2026-12-23-phrase-level-censoring-unit-108) decides what a phrase target is and how nested targets combine; how this rule applies to such targets remains open.
4. **Adjacent censored words.** When a word and its timed, valid successor are both censored, the predecessor's tail and the successor's 80 ms start margin overlap. [D36](decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing) then merges them, and [D38](decisions-audio-editing.md#d38--place-censorship-fades-only-within-available-safety-margin-regions) allows no internal fade. The harness rendered each target alone, so product output for consecutive censored words is not the cut that was listened to.
5. **Requirements not satisfied and not waived.** [120-D04](#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) requires qualifying a fixed maximum additional expansion, investigating adaptive limits with an absolute ceiling, and investigating quiet-gap/acoustic boundaries and head start. It leaves numerical defaults and adaptive adoption undecided. Whether the 60 ms extra tail and 40 ms guard count as numerical defaults under 120-D04 is open. Implementing the rule still needs separate approval under 120-D04.
6. **Qualification.** Formal qualification of the rule, and of any default under [D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities), is not satisfied. The research note requires a fresh, separately annotated and authorized pool and a separate decision for confirmation. The [#104](https://github.com/heaje/muteinous/issues/104) held-out gates and the open [#124](https://github.com/heaje/muteinous/issues/124) adaptive-cap, head-tuning and quiet-gap work remain open. Timing accuracy was not assessed.

**Dated note (2026-12-22):** Open points 5 and 6 above, and the #124 research they name, are superseded by the [end of censorship boundary research amendment](#amendment-2026-12-22-end-of-censorship-boundary-research-124). Points 1 to 4 are unchanged.

**Dated note (2026-12-28):** Open points 1–3 are answered by the [2026-12-28 margins, sequence and multiword-target amendment (#243)](#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243). Point 1 and the rule's 80 ms tail values are refined there to use the user's after margin `A`; points 2 and 3 are decided there. Point 4's merge behavior is retained and addressed there.

## Amendment 2026-12-22: end of censorship boundary research (#124)

**Status: Maintainer decision, recorded 2026-12-22; not implemented.** The maintainer said there will be no pass mark because the current evidence is good enough, and that no more listening rounds will run, and agreed to record this and end the remaining #124 research. The remaining #124 research is ended by this amendment. It adds no code, changes no settings default and is not a formal qualification of any rule, default or policy.

**Accepted on development evidence.** The fixed maximum additional expansion for censorship cut boundaries: an 80 ms start margin, a 60 ms extra tail and a 40 ms guard, as applied by the [neighbor-bounded tail rule](#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99). This is maintainer acceptance on the [development record](../speech-boundary-research-2026-12.md), with its stated limits. It is not a formal qualification, not [#104](https://github.com/heaje/muteinous/issues/104) held-out evidence, and not a pass/fail result.

**Dropped and waived.** No pass mark or acceptance threshold is set for censorship boundaries. The following are dropped: further held-out or other listening for censorship boundaries; the adaptive-limit investigation and its absolute ceiling; the quiet-gap and acoustic-boundary investigation; further head-start investigation; and the #124 held-out research-protocol deliverables, including any further fresh-pool confirmation that the [research note](../speech-boundary-research-2026-12.md) calls for.

**Already done, not waived.** Word timing error was measured in the 2026-12-19 development work against maintainer-corrected word boundaries; see [Boundary accuracy and correction evidence](../speech-boundary-research-2026-12.md#boundary-accuracy-and-correction-evidence). Later rounds did not measure timing, and their notes state that timing was not assessed. No new timing figure is recorded here.

**Ordinary tests for #99, with no listening.** When the censoring step is built, phrase (multiword) targets, consecutive censored words (whose cuts merge under [D36](decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing)) and missing or untimed neighbor timing are covered by ordinary automated tests. Listening is not required for them.

**Unchanged.**
- The settings model and its defaults (80/80/8 ms, cosine curve; [D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities)), user-configurable margins ([D34](decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)), and all code, including the research harness. The 60 ms and 40 ms constants are neither settings nor settings defaults.
- The other requirements of [120-D04](#amendment-2026-12-07-replacement-aligner-maintainer-interview-120): design bounded neighboring-word-aware spans; do not shorten the required target, skip intervening unaligned words, use unbounded next-word extension or fabricate stored times; preserve required-unaligned refusal and the fade rules.
- Implementation of #99 still needs separate approval under 120-D04.
- The #99 design questions in the [tail-rule amendment](#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99) stay open and are not decided here: how user-set margins work with the rule, the product meaning of "sequence", and how phrase, repeated and overlapping targets are handled.
- [#104](https://github.com/heaje/muteinous/issues/104) and its remaining items: #188, #189, #200 and #201, and the other remaining scope in the [protocol](../speech-qualification-protocol.md); the NeMo adoption gates; and the [D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities) qualification of style fidelity, other styles and ranges.

**Open, not waived, no owner named here.**
- The aligner identity and runtime-version record (exact hash and versions, and the "FP32 bytes labeled int8" description) assigned to #124 in the [speech runtime provenance reconciliation](../speech-runtime-provenance-evidence-160-reconciliation.md). The [2026-12-23 ownership amendment](#amendment-2026-12-23-split-of-160-ownership-140-209-210) moves the U4 label item to [#209](https://github.com/heaje/muteinous/issues/209) but names no owner for this record. The maintainer must assign one. **Dated note (2026-12-22):** the maintainer moved this record, formerly assigned to #124 (research ended 2026-12-22), to [#209](https://github.com/heaje/muteinous/issues/209). This moves ownership only: nothing is done, cleared or waived, and the record remains open. The statements above that no owner is named for it and that the maintainer must assign one are superseded by this note. The heading's "no owner named here" now applies only to the margin bullet below. **Dated note (2026-12-23):** #209 recorded the identity and runtime versions; see the [2026-12-23 #209 amendment](#amendment-2026-12-23-wav2vec2-aligner-artifact-decision-and-fp32-label-209).
- Margin, cap and edit-policy ownership. Earlier records name #124 as owner of these values. No other owner is named here, and any change to a default or edit policy needs a new maintainer decision.

**Dated note (2026-12-28):** The #99 design questions listed above are answered by the [2026-12-28 margins, sequence and multiword-target amendment (#243)](#amendment-2026-12-28-margins-sequence-and-multiword-targets-for-the-censoring-step-243). This does not change the ended #124 research or its other retained boundaries.

## Amendment 2026-12-23: split of #160 ownership (#140, #209, #210)

**Status: Decided by the maintainer on 2026-12-23; ownership only.** Splits the retained speech runtime and recognizer provenance work among [#140](https://github.com/heaje/muteinous/issues/140), [#209](https://github.com/heaje/muteinous/issues/209) and [#210](https://github.com/heaje/muteinous/issues/210). Supersedes the 2026-12-19 amendment's assignment of U1–U4 to #160 and any 2026-12-22 references assigning ownership to #160, only as to ownership.

- **U1–U4.** The wav2vec2 aligner artifact license, attribution and precision-label items move from #160 to [#209](https://github.com/heaje/muteinous/issues/209).
- **Recognizer work.** U16 and the non-frozen recognizer portion of U8, covering Parakeet/sherpa construction, inference and loader behavior, move from #160 to [#210](https://github.com/heaje/muteinous/issues/210).
- **Remaining ownership.** U5, U7, U9, U12, U13 and U14 move to [#140](https://github.com/heaje/muteinous/issues/140). U6 has no separate work remaining because source access was confirmed on 2026-12-09; binary authenticity and correspondence are U12 work under #140. U10, U15 and frozen-layout U8 remain with #140; U11 remains with #161; #141 remains signing only.
- **Scope and limits.** Ownership moves only. Every open item remains open; nothing is cleared, waived, admitted or authorized. No D-number requirement changes.

## Amendment 2026-12-23: wav2vec2 aligner artifact decision and FP32 label (#209)

**Status: Decided by the maintainer; recorded 2026-12-23 (UTC). U1–U3 are a per-artifact decision under the [2026-12-17 amendment](#amendment-2026-12-17-per-artifact-maintainer-licensing-decision); U4 is implemented with this record.** It changes no D-number requirement.

Exact artifact: `onnx-community/wav2vec2-base-960h-ONNX` at `729c1a6730fb549c20a1c73a3d3f96f11020225e`.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `onnx/model.onnx` | 377,911,891 | `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1` |
| `vocab.json` | 358 | `4178db26b3c7570f6a47f14ac6a1c7b32950b8c2800fb097287e53776934f1c5` |

**U1–U3.** The maintainer's wording:

> I accept downloading on demand and using the pinned wav2vec2 ONNX files, not bundled. Accepted unknowns: the converted file declares no licence, the converter revision and its dependency licences are unverified, and LibriSpeech attribution is unassessed.

- **Effect.** U1–U3 are settled for these exact files and uses by acceptance, not by new evidence. The unknowns remain unknown. This supersedes earlier statements that these items block production admission of the artifact, only for on-demand download and use.
- **Not covered.** Bundling, mirroring, hosting or other redistribution of the files. A different file or revision needs its own review and decision.
- **Limits.** This is not legal clearance and waives no license duty. [D144–D145](decisions-speech.md#d144--require-approved-verified-on-demand-speech-model-downloads-with-offline-reuse) user approvals and hash verification still apply. The 2026-12-05 restrictions on upstream inquiry and on hosted or self-converted models are unchanged. The release-time record owned by [#140](https://github.com/heaje/muteinous/issues/140) still has to state this artifact's identity, license facts, required notices and accepted residual risk.

**U4.** The maintainer approved correcting the wav2vec2 precision label from `int8` to `fp32`, because the pinned file is FP32. The Parakeet label stays `int8`.

- **Supersedes** the 2026-12-05 decision to leave the label (recorded in the [unresolved-item register](../speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions)), the 2026-12-21 deferral, and, for this baseline label only, the [120-D15](#amendment-2026-12-07-replacement-aligner-maintainer-interview-120) direction to coordinate it with a replacement transition (no replacement was adopted).
- **Consequence, accepted.** The [D46](decisions-speech.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity) speech-analysis signature changes, so speech results stored under the `int8` label no longer match. Historical results, signatures and evidence records are not rewritten, and nothing is reassessed automatically (D145). Scan evidence is not affected.

The exact hashes, runtime versions and identities are in the [identity and runtime record](../speech-runtime-provenance-evidence-artifact-details.md#wav2vec2-aligner-identity-and-runtime-record-2026-12-23-209).

## Amendment 2026-12-23: phrase-level censoring unit (#108)

**Status: Decided by the maintainer on 2026-12-23 ([#108](https://github.com/heaje/muteinous/issues/108)); not implemented and not qualified.** Refines [D173](decisions-filtering.md#d173--deterministic-matching-and-contextual-classification-routing), [D175](decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty), [D177](decisions-filtering.md#d177--separate-matching-evidence-and-concrete-censorship-targets) and the F2a overlap rule of the [2026-12-12 catalog policy amendment](#amendment-2026-12-12-catalog-policy-and-staged-qualification-92), only as stated below.

**Basis.** In the #93 [private real-dialogue spot check](../context-model-evaluation-results-extended-evidence.md#real-dialogue-spot-check), all 13 items the maintainer labelled as a whole phrase were labelled censor (9 deity, 4 mild profanity). That check covered one transcript with one labeller and did not test phrase marking.

1. **What is cut.** Cut the whole phrase when the phrase itself is the swear: "oh my God", "Jesus Christ", "God damn", "damn it", "what the hell", "holy shit", "son of a bitch", "smart ass", "fuck off", "go to hell". Cut only the swear word when it sits inside ordinary speech: "ass" in "pain in the ass", "hell" in "a hell of a view", "fuck" in "fuck up", "God" in "God knows". The catalog lists which applies to each phrase. The matcher never widens a match by itself.
2. **What the judge sees.** The sentence, within D175's bounded context, with exactly the words that would be cut marked, for example `[[oh my God]]`. There is one answer for that unit.
3. **Targets inside or across other targets.**
   - When one target lies inside a longer phrase target, the longer one is the single target: "son of a bitch" does not also list "bitch".
   - A keep on a phrase never saves an always-censor word inside it; that word is still censored.
   - When the phrase is off by preset or user setting, the word's own rules apply.
   - Partly overlapping phrases both stay: "God damn" and "damn it" together cut "God damn it".

   For nested targets only, this changes F2a's preservation of independently enabled distinct targets. F2a otherwise stands, and overlapping cuts still merge under [D36](decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing).
4. **Spellings.** The spaced, hyphenated and joined spellings of a compound ("smart ass", "smart-ass", "smartass") are treated the same. A comma or full stop between words still breaks a phrase. A joined spelling is one word and is cut whole; for the other spellings rule 1 says which words are cut. A newly listed spelling takes the treatment of the spellings already listed; accepted cost: a rare innocent use of a spaced spelling may be cut without asking the judge.

   Six compounds are contextual in one listed spelling and always censored in another today. All their spellings, plurals included, go to the judge: "hand job" and "handjob", "rim job" and "rimjob", "ball sack" and "ballsack", "bell-end" and "bellend", "big ass" and "big-ass", "deep throat" and "deepthroat". The spellings that are always censored today become contextual.

**Unchanged.** Which presets censor which entries; D177's separation of evidence from targets, its valid mappings for every required target and its ban on invented timing; and required-edit completeness under D24/D143.

**Evaluation dropped.** The evaluation on a new, untouched TEST split that #108 planned is dropped. The judge's behaviour with a multiword marked unit (#93 measured single-word marks only), the whole-phrase or single-word assignments, and the nested-target and spelling rules remain untested and unqualified. This record claims no qualification. No other evaluation or qualification requirement changes.

**Not done by this record.** No catalog data, code, model or dependency changes. Catalog v1 and the reference matcher behave as before; for example, they still target one word in "oh my God", "damn it", "what the hell", "holy shit", "fuck off" and "go to hell". They also still always censor "handjob", "rimjob", "ballsack", "bellend" (and their plurals), "big-ass" and "deepthroat". The catalog data that applies these rules (a new catalog version) and the matcher changes belong to [#95](https://github.com/heaje/muteinous/issues/95), including assigning listed phrases beyond the examples in rule 1. Marking the unit in the judge input belongs to [#97](https://github.com/heaje/muteinous/issues/97). How the [#99](https://github.com/heaje/muteinous/issues/99) tail rule and margins apply to a phrase target remains open.

## Amendment 2026-12-23: turn off ONNX Runtime telemetry

**Status: Decided by the maintainer on 2026-12-23; implemented with this record.** This is a new requirement and changes no D-number.

Muteinous turns ONNX Runtime telemetry off on every application path that loads ONNX Runtime, using the measures available for the accepted artifacts. On 2026-12-23 the maintainer also decided to set `ORT_RUNNING_UNIT_TESTS=1` to block the four 1.32.0 startup events, knowing this internal upstream test setting could be silently ignored by a new version. Every ONNX Runtime upgrade must re-check it. The remaining known limit is that a later trace session can turn the sherpa copy's telemetry back on until its next load. No different DLL or build is authorized. See the [speech-recognition telemetry section](../speech-recognition.md#onnx-runtime-telemetry) for mechanism and evidence.

## Amendment 2026-12-23: treat a `jp` directory as Japanese (#153)

**Status: Decided by the maintainer on 2026-12-23 ([#153](https://github.com/heaje/muteinous/issues/153)); implemented with this record and not qualified.** Refines [D54](decisions-language.md#d54--establish-content-language-from-reliable-metadata-plus-cautious-heuristics) and [D174](decisions-filtering.md#d174--language-evidence-and-complete-edit-isolation) only as stated below.

- **Rule.** A directory component named `jp`, in any case, is a Japanese path signal on the same terms as the bare directory language codes: never a file name, and conflicting signals stay unknown. `jp` is a country code, not an ISO 639 code. It is a single explicit exception; no other country code is added.
- **Accepted risk.** The name is ambiguous: a `jp` folder may denote a Japan region and hold English audio. Unless other evidence applies, that audio is treated as unsupported, skipped by speech analysis (and reported as skipped) and left unfiltered. The maintainer accepted this as a specific exception to treating ambiguous evidence as unknown.
- **Unchanged.** Evidence tiers and precedence (96-D01), explicit hints overriding heuristics, and tag classification (96-D03; a `jp` language tag stays unclassified). This record does not qualify any heuristic or waive D174's qualification requirement, which remains open under #153. Implementation guidance is in the [language assessment guide](../language-assessment.md).

## Amendment 2026-12-23: reuse general format code from Hushpatch under Apache-2.0 (#64)

**Status: Permission decided by the maintainer on 2026-12-23.** This record grants permission only: it copies no code, adopts no dependency, and changes no D-number's text. The maintainer, as Hushpatch's author, permits reuse of its general file-format, container and codec code under Apache-2.0, refining application of D167.

This permission does not cover game adapters, per-title knowledge, game fixtures or game data; D132–D133 remain unchanged. Third-party code, data and derived material remain subject to their own terms, attribution and review. Downloaded tools and binaries are not covered. The maintainer privately keeps the source file, commit, what was taken and provenance check; a public port PR states only that the code came from Hushpatch, plus required notices.

See the [format-code reuse screening](../format-code-reuse.md). It records classifications and limits; it is not legal advice.

## Amendment 2026-12-23: use the official vgmstream r2168 release for Wwise reading (#64)

**Maintainer decisions, 2026-12-23:** “We aren't going down this route. For now, just use the existing vgmstream build” (the route was a project-built vgmstream; there is no project build). Download vgmstream from upstream on demand after consent; do not put it in the installer. Use r2168, not r2117; r2168 release notes report security fixes.

**Coordinator's reading:** This use is provisional. The maintainer accepts the open G.719 and Wwise-codebook rights questions for this use for now. Acquire from upstream's own release, pinned by SHA-256 under D169; Muteinous does not ship or re-host it. This is an exception to D167/D168's unknown-rights block for this one artifact and use only. For D171, this is read as provisional adoption approval for this one binary and use only.

**Pin:** release r2168, asset `vgmstream-win64.zip`, SHA-256 `692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229` (GitHub-published digest; 4,574,355 bytes). Windows x64 only; nothing is decided for other platforms.

**Not covered or unchanged:** Nothing is implemented. D169 consent, verification and the D170 wrapper apply to implementation. No other dependency is approved, and there is no shipping or re-hosting, PCM writing, or change to D-number text; the in-game gate stands. The same build contains G.722.1, ATRAC9 and Bink Audio decoders whose source headers describe reverse-engineering or decompilation; they were not named in the original decision. The later [#232 addendum](#addendum-2026-12-23-confirm-vgmstream-r2168-decoder-rights-scope-232) extends the rights-question acceptance to those decoders, without changing the other limits.

**Implementation note (2026-12-24):** Loose WEM reading is implemented; see [Wwise reading](../wwise-reading.md).

> **Later amendment:** The [2026-12-24 amendment](#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) widens this existing provisional permission beyond Wwise.

## Addendum 2026-12-23: confirm vgmstream r2168 decoder-rights scope (#232)

**Maintainer answer, 2026-12-23:** Asked whether acceptance of the G.719 and Wwise-codebook rights questions for pinned vgmstream r2168 also covers its ATRAC9, G.722.1 and Bink Audio decoders, the maintainer answered: “Yes, it does”.

**Coordinator's reading (not the maintainer's words):** The answer has the same scope as the original acceptance: that one pinned binary, for on-demand Wwise reading, provisionally, on Windows x64. It accepts the identified rights questions for these decoders but does not resolve them. It covers nothing about shipping or re-hosting the binary, or porting decoder code. All other original limits remain unchanged.

> **Later amendment:** The [2026-12-24 amendment](#amendment-2026-12-24-extend-vgmstream-r2168-decoder-approval-236) widens the use beyond Wwise to formats PyAV cannot read; the other limits are unchanged.

## Amendment 2026-12-23: use a ready-made LGPL FFmpeg build (#64)

**Status: Decided by the maintainer on 2026-12-23.** Use a ready-made LGPL FFmpeg build, not a project build. No specific build is selected or adopted. Whether it is bundled or downloaded remains open. This changes no D-number; D167/D168 review of the actual build configuration, licences and obligations, and D171 adoption approval of a specific build, remain required.

> **Later amendment:** The [2026-12-23 PyAV wheel decision](#amendment-2026-12-23-use-the-published-pyav-wheel-for-ogg-and-wavc-228) supersedes this direction for #228.

## Amendment 2026-12-23: use the published PyAV wheel for Ogg and WAVC (#228)

**Status: Decided by the maintainer on 2026-12-23.** About GPL terms restricting closed derivatives, the maintainer said, “I don't care about that. If it's legal for us, that's enough for me”. The maintainer then chose “Published PyAV wheel” on a card stating that this records GPL terms are acceptable for the shipped app and the installed app falls under GPL v3. This supersedes the [ready-made LGPL FFmpeg amendment](#amendment-2026-12-23-use-a-ready-made-lgpl-ffmpeg-build-64).

Issue #228 uses the published PyAV wheel from PyPI, `av` 19.1.0, in process to decode Ogg and WAVC. Content detection and WAVC wrapper validation remain project code. A separate `ffmpeg.exe` and a project ACM decoder were dropped. This is the GPL route, not an x264/x265 commercial exception. The wheel's metadata says BSD-3-Clause, but its Windows wheel contains FFmpeg libraries and libx264/libx265 DLLs; PyAV's FFmpeg patch moves these libraries into its version3 list. Its embedded configure string enables version3 but not GPL or nonfree, while the binaries still contain GPL code. PyAV's maintainer describes the wheel licensing as LGPLv2.1-or-later with commercial exceptions or GPLv2-or-later. PyAV v19.1.0 [`ffmpeg-latest.json`](https://github.com/PyAV-Org/PyAV/blob/v19.1.0/scripts/ffmpeg-latest.json) selects pyav-ffmpeg release 9.1-2. Its [pinned package recipe](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/scripts/pkg.py), [build script](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/scripts/build-ffmpeg.py) and [FFmpeg patch](https://github.com/PyAV-Org/pyav-ffmpeg/blob/9.1-2/patches/ffmpeg.patch) are in pyav-ffmpeg.

**Release gate: not yet done.** Before distributing anything that includes this wheel, identify and satisfy applicable obligations: include licence texts for bundled components; provide corresponding source for bundled GPL/LGPL components at exact versions with each release; apply GPL v3 terms to the combined application; ensure no closed non-system libraries share the process (including any future GPU package); identify source for unpinned MinGW runtime DLLs; check whether bundled Microsoft VC++ runtime copies qualify as GPL v3 System Libraries; and assess patents. The PyAV wheel ships only its own BSD licence and authors file. The project's wheel and sdist do not contain `av`; it is installed as a dependency. Nothing here claims the open release gate is satisfied.

> **Later amendment:** The [2026-12-24 residual licensing risk acceptance](#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140) records acceptance of the listed residual risks, including patents and the VC++ runtime question.

This materially changes D167's proprietary-derivative aim for the distributed application containing the wheel, is an exception to D168's permissive preference, and records D171 adoption approval for this dependency. Repository code remains Apache-2.0. D170 covers external tools; this decoding is in process, so there is no process boundary. A native decoder crash ends the application and job queue, and the job cannot catch it. Originals remain read-only and scan results publish only when a job finishes; no per-file process isolation is built. See the [licensing inventory](../licensing-inventory.md) for evidence and primary sources.

## Amendment 2026-12-24: accept residual licensing risk of the bundled PyAV wheel (#140)

**Status: Decided by the maintainer on 2026-12-24.** After discussing whether NumPy's renamed Microsoft DLL may ship with the GPL application, and alternatives to bundling the published wheel, the maintainer wrote, verbatim, "Accept the risk of the current licensing as is for now.  We can revisit in the future if needed". Told that the [2026-12-17 amendment](#amendment-2026-12-17-per-artifact-maintainer-licensing-decision) says unresolved licence obligations block redistribution, so the release record would need to say how this acceptance fits that rule, possibly through a short amendment, the maintainer replied "OK". Asked whether codec patent risk was also accepted, the maintainer replied "Accept it".

The accepted residual risk is:

- NumPy's renamed Microsoft `msvcp140` DLL ships unchanged, although the FSF's GPL FAQ says Visual C++ runtime DLLs may not be distributed with a GPL program. Microsoft's terms for the renamed copy also remain unresolved.
- The other open GPL v3 questions on [#140](https://github.com/heaje/muteinous/issues/140): CPython's runtime DLL and the VC++ runtime download, source for the sherpa-core ONNX Runtime DLL, other bundled binaries, and Nuitka. These were not examined one by one.
- Codec patents: codecs in the wheel, including the unused x264/x265 encoders, may be covered by others' patents. No patent research or assessment was done.

These listed questions are not treated as unresolved obligations that block redistribution under the 2026-12-17 amendment. Nothing else changes: known obligations (licence texts, corresponding source, GPL v3 terms) and provenance, authenticity and expected-hash verification are still required. This is not legal clearance and may be revisited.

## Amendment 2026-12-24: extend vgmstream r2168 decoder approval (#236)

**Status: Approved by the maintainer on 2026-12-24.** The maintainer stated:

> "We aren't going to build to a specific game though. We need a decoder that works for any game using MP3"
>
> "If pyav will work for something, use that. If that doesn't, then use vgmstream. If that doesn't, only then do we consider other options (like other tools or our own code)."
>
> "I already gave permission to use vgmstream. Why on earth would I need to give permission to use it again?"

The approved decoder order is PyAV, then vgmstream, then other tools or project code. The existing provisional vgmstream r2168 permission, including the accepted decoder rights questions, applies to formats PyAV cannot read; this widens it beyond Wwise. Those rights questions remain accepted, not resolved. The SHA-256 pin, consent, on-demand upstream download, no re-hosting or shipping, and Windows x64-only scope are unchanged. Nothing uses vgmstream for these formats in this change.

MP3, MS/IMA ADPCM and ATRAC9 decoding in this change uses the already-approved PyAV `av` 19.1.0 wheel; no dependency is added. Their patent position is unverified because no patent research was done. The existing [residual-risk acceptance](#amendment-2026-12-24-accept-residual-licensing-risk-of-the-bundled-pyav-wheel-140) accepts residual codec patent risk without constituting research or clearance.

## Amendment 2026-12-24: user-supplied tool identity (#238)

**Status: Approved by the maintainer on 2026-12-24.** On per-file checks in an installed vgmstream copy, the maintainer said: “This smells like an edge case that is extremely unlikely”. On verifying a copy the user brings, the maintainer said: “If someone is including their own copy, it's on them to make sure it is what they expect.  Not ours.”

Muteinous does not verify the identity or version of a tool copy the user supplies; the user is responsible for it. For D169's existing managed vgmstream install, the first quote applies narrowly: Muteinous does not check individual files after installation. This changes nothing about managed downloads: consent and the pinned archive SHA-256 verification remain required. This amendment says nothing about tools Muteinous finds on the system by itself.

## Amendment 2026-12-25: read uncompressed WAV with PyAV (#269)

**Status: Decided by the maintainer on 2026-12-25**, choosing PyAV alone after being told that a cut-off sound then passes as normal.

- Uncompressed WAV is parsed and decoded by the already-approved PyAV `av` 19.1.0, following the #236 decoder order. No project completeness check is added.
- A cut-short uncompressed WAV is accepted and yields the audio present. Sounds inside ZIP and VPK archives keep their checksum verification.
- Integer PCM and IEEE float are supported. This supersedes the strict structural rules and the float exclusion of the 2026-11-30 standalone PCM WAV amendment.
- A zero-byte `data` chunk is empty when the RIFF size plus eight equals the source size, including when another chunk follows it.
- Compressed WAV no longer refuses a RIFF size that differs from the file size; its other checks remain unchanged.
- Evidence: a read-only local census of two Source installations found 5,912 of 21,175 archived sounds refused by the strict reader, none with audio missing.
- No dependency is added; the PyAV release gate is unchanged.

## Amendment 2026-12-26: native Windows and containerised Linux builds, and the optional oozextract package (#277, #276)

**Status: Approved when the maintainer merges the pull request that adds this record ([#277](https://github.com/heaje/muteinous/issues/277)).** The [build architecture plan](../build-architecture.md) contains the build matrix,
setup, CI/release sequence and evidence.

- **D160.** Permit one additional distributable package in this repository:
  the optional compiled `oozextract` binding. `muteinous` remains one
  pure-Python package and works without the binding; Oodle entries then report
  unsupported. #276 proposed this packaging shape subject to confirmation;
  merging the pull request that adds this record confirms it.
- **D163–D165.** D163 is unchanged: build commands are Task targets. D164's uv
  rules are unchanged; add committed `Cargo.lock`, a pinned Rust toolchain, and
  Dependabot Cargo and Docker updates. D165 PR checks also build and test the
  binding on Windows and in the Linux container. Local `task check` and
  `task setup` do not require Rust. macOS does not build it.
- **D166.** Releases also carry `oozextract` wheels for Windows x64 and Linux
  x86_64, with corresponding source and notices, built from the same source
  revision and sharing the `muteinous` version. No PyPI, draft-only release,
  and human publication remain unchanged. The shared version and Linux wheel
  inclusion are defaults approved by merging the pull request that adds this
  record, not separately selected maintainer choices.
- **D168 exception.** The maintainer chose `oozextract` on 2026-12-25 after
  being told it needs a D168 exception (#276). Adopt `oozextract` 0.5.8, commit
  `f78768845bde41a7c528815e57660d5c5ceec369`, crate SHA-256
  `df732fee7a2c1896251517570b2504b4724069397ef83bbf019652b8851e0e53`, used
  in process. Although labelled MIT, it ports GPL-3.0+ `ooz`, whose author
  declined to relicense (#276); treat it as GPL. The binding wheel and any
  distributed application including it are under GPL v3; project source stays
  Apache-2.0. Before distribution, corresponding source for the binding and
  linked crates at exact versions, licence texts, and dependency review remain
  required; this amendment does not claim the licensing inventory or dependency
  review is complete. The crate panics on some corrupted input, so the binding
  must raise an ordinary Python exception; it can return wrong data without an
  error, so callers check the container hash. Version 0.5.8 has two `unsafe`
  blocks; recheck on updates.
- **D171.** This records adoption approval for this pinned version only.

Nothing here implements the build, binding, tests or release changes. The
throwaway Windows MSVC trial recorded in the [plan](../build-architecture.md)
succeeded; it is not the #276 binding. The licensing and distribution gates
above must be satisfied before distribution.

## Amendment 2026-12-26: one legacy release-history commit (#277)

**Status: Maintainer-approved on 2026-12-26 for [#277](https://github.com/heaje/muteinous/issues/277).** D166's Conventional Commit check exempts exactly commit `70c4813d6480b38ad9a2d083707204c5dc646912`, an existing nonconventional commit on `main`. Every other commit after the bootstrap commit remains subject to the existing check, including commits before and after this SHA. No other commit-rule behavior changes.

## Amendment 2026-12-27: long clips are analyzed in pieces (#286)

**Status: decided by the maintainer on 2026-12-27; 286-D01.** This updates 130-D01: its 120-second in-flight floor remains, but 120 seconds is no longer the longest accepted clip. Clips up to 30 minutes of decoded duration are analyzed; those longer than 60 seconds are split into pieces of at most 60 seconds at quiet spots. This is not a user setting. Stages retain their existing per-call maximums; pieces honor the pipeline maximum. Rejected clips over 30 minutes count as zero in-flight duration. Eligible clips count `min(duration, piece)` plus `max(0, duration - piece) / 30`, accounting for the held decoded audio during sequential piece inference. The speech qualification protocol's own 120-second eligibility limit is unchanged.

> **Current interpretation (2026-12-30; #381):** The original 1/30 share is superseded by [the one-piece accounting amendment](#amendment-2026-12-30-a-long-clip-counts-one-piece-toward-the-in-flight-limit-381); all other 286-D01 provisions remain.

> **Current interpretation (2026-12-28; #307):** The statements “This is not a user setting” and the fixed 30-minute maximum are amended by [#307](#amendment-2026-12-28-the-maximum-clip-length-for-speech-analysis-is-a-limit-setting-307). Splitting within this speech job covers clips up to the configured maximum (30-minute default; 120-minute maximum); it still authorizes no long-form or audiobook segmentation.

120-D11's “no long-form media segmentation” concerned the NeMo aligner work, which was not adopted. This decision authorizes splitting only within this speech job up to 30 minutes, not long-form or audiobook segmentation.

**Aggregate evidence (one Windows PC, 2026-12-27):** Three installed games had 177 of 23,777 clips over 120 seconds, representing about 13% of decoded audio; the longest was 862 seconds. Transcribed in 60-second pieces, 48 of the 177 had at least 10 words; the 177 over-120-second clips held 23 shipped-catalog matches against 216 in shorter clips (model output, not human-checked). For one synthetic-noise clip, peak process memory was about 1.1 GiB of loaded models; recognizer memory was 1.4 / 1.8 / 2.4 / 3.8 GiB at 30 / 60 / 120 / 240 seconds and failed with an ONNX Runtime error at 480 seconds; aligner memory was 1.4 / 1.8 / 2.0 / 2.7 / 5.6 GiB at 30 / 60 / 120 / 240 / 480 seconds. On 209 clips of 60–120 seconds, 3.0% of words differed between whole and 60-second pieces; of 35 catalog matches, two were lost and none gained. Cutting at the longest pause did not reduce differences, measured at 30- and 40-second maximums. Not verified: which transcript is right, word-timing effect, or other hardware.

## Amendment 2026-12-27: temporary disk space checks for scan and speech analysis (#282)

**Status: decided by the maintainer on 2026-12-27 ([#282](https://github.com/heaje/muteinous/issues/282)), except the statements marked Implementation choice, which the maintainer did not decide.** Refines D123 and D124 for scan and speech-analysis temporary storage; D122 is unchanged because no optional cache exists to evict.

- **Shared policy and write safeguards.** Use one shared `core/` policy for best-effort temporary-space checks immediately before each large temporary write. A known shortfall skips only the affected item, records a reason, and allows other items to continue; a later run can retry it. If storage fills during a write, fail the job and publish no result. Error messages contain no paths.
- **Placement and reason.** The policy lives in `core/`; the code about to write calls it, and the scan and speech jobs do the up-front reporting. A check inside the scanner alone was rejected because the scanner does not know the speech worker count or later write stages, and checking only from saved scan data was rejected because it would need new saved fields and repeat the policy in every job. Readers and jobs supply the sizes they already know.
- **Speech.** When either figure is nonzero, show the minimum when nonzero and the worker-based estimate, with the estimate floored at the minimum; omit all space text when both are zero. Warn with reported free space when it is below the estimate. This is advisory and never refuses the job.
- **Speech minimum and estimate floor — Implementation choice.** The minimum is the largest single decoder-PCM copy size for decoder-backed sounds or `minimum_temporary` size for loose files, among clips that will be read. It does not list containers or include their copy sizes, but does include decoder-backed PCM sizes for sounds inside them. Over-long supported-language clips are excluded; unsupported and reused clips are included. The worker estimate remains twice the sum of the largest `workers` decoded sizes and is floored at the minimum. Both speech figures come from the saved scan and assume the originals are unchanged and readable and the decoder is available. An item found otherwise when the job reaches it is not decoded, so the run can then need less than the reported minimum. Proving each container current up front would mean reading it in full.
- **Scan.** Before heavy work, report the maximum known minimum temporary copy required by candidate listings. This is a reporting floor, not an estimate of total scan use, and never refuses the scan. **Implementation choice:** the minimum inspects only ZIP/VPK entries larger than 8 MiB. Unknown requirements proceed (D124); decoder output size is not known before decoding.
- **Format contract and persistence.** The internal format descriptor may provide an optional minimum-temporary calculation; no mandatory plugin method or new saved `ScanResult` field is introduced. No space is reserved. Existing result and failure-publication safeguards remain.
- **Limits — Implementation choice.** After a decoder failure, less than 1 MiB free is treated as an exhausted disk. This is a heuristic, not verified with a real vgmstream binary. If free space cannot be measured, the up-front scan and speech reports continue without a warning, while a check before a write fails the job.

## Amendment 2026-12-28: margins, sequence and multiword targets for the censoring step (#243)

**Status: Decided by the maintainer on 2026-12-28; implementation approved under 120-D04.** This resolves open points 1–3 of the [2026-12-22 tail-rule amendment](#amendment-2026-12-22-neighbor-bounded-tail-rule-for-the-censoring-step-99) and the corresponding questions in the [2026-12-22 end-of-research amendment](#amendment-2026-12-22-end-of-censorship-boundary-research-124).

- **Margins and tail:** Keep the neighbor-bounded tail rule, using the user's “after” margin `A` instead of the 80 ms base (default 80 ms). The extra 60 ms and 40 ms guard remain fixed and are not settings. For the last word of its sequence, tail = `A + 60 ms`. If the immediate next word is timed, valid and starts after the target ends, tail = `max(0, min(A + 60, next_start - 40 - target_end))`. If the next word is untimed, invalid, touching or overlapping, tail = `A`. Never skip past an untimed word; never shorten the target; stored timings are unchanged.
- **Sequence:** The next recognized word in the same sound clip, including long clips analyzed in pieces. The clip's last word gets the longer tail.
- **Phrase, repeated and overlapping targets:** Cut a phrase as one block including its gaps; join overlapping targets first, then apply margins once; handle repeated words one by one; cuts that touch merge under [D36](decisions-audio-editing.md#d36--merge-overlapping-or-touching-audio-censorship-intervals-before-pcm-editing). If any word in a phrase has no timing, report it unresolved instead of guessing.

**Start margin (not a separate maintainer choice):** The start margin is the user's “before” setting (default 80 ms). The supervising session explained this as following from [D34](decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins) (configurable margins) and the accepted 80 ms start margin; the maintainer did not object.

**Unchanged:** The settings model, defaults and ranges; no new setting for 60 ms or 40 ms; stored timings; and the start-of-word rule remains not adopted. No qualification is claimed. Listening evidence covered single targets rendered alone with 80 ms margins only; other margins, phrases, overlaps and consecutive censored words were not listened to.

## Amendment 2026-12-28: the maximum clip length for speech analysis is a limit setting (#307)

**Status: range decided by the maintainer on 2026-12-27 ([#307](https://github.com/heaje/muteinous/issues/307)).** This amends 286-D01 only as to the statement that this is not a user setting and its fixed 30-minute maximum. The default and minimum are 30 minutes (1,800 seconds); the maximum is 120 minutes (7,200 seconds). The setting can only raise the limit: a lower one would miss words. The same configured value governs planning, admission and analysis. After lowering it, longer clips are reported as `not-assessed`. Rejected clips over the configured limit count as zero in flight. The maximum is removed from the speech signature, causing one full rerun of speech analysis; scan results remain valid.

286-D01's splitting within this speech job now covers clips up to the configured maximum; it still authorizes no long-form or audiobook segmentation.

**Implementation choice.** Store `max_speech_clip_seconds` in the existing `limit-settings.json` limits object (schema version 1); capture it at job submission; use speech identity version 3. Raising the limit again analyzes clips previously excluded by a lower limit. Nothing loads the settings file yet (#122), so editing it has no effect, and there is no settings screen. The 60-second pieces and the 130-D01 in-flight rule are unchanged.

## Amendment 2026-12-28: asterisk masking is one asterisk per letter (#244)

**Status: Decided by the maintainer on 2026-12-28.** Asterisk masking is one asterisk per letter, keeping spaces and punctuation: "damn it" becomes "**** **". This refines D179 only for asterisk masking length; it does not qualify the style, change defaults or selectability, or decide other styles or what counts as a letter.

## Amendment 2026-12-28: inactive contextual overrides apply again when their inputs return (#98)

**Status: Decided by the maintainer on 2026-12-28.** When exactly the same source and judge input return, an inactive contextual override applies again by itself. This clarifies D176.

## Amendment 2026-12-28: mixed-language isolation is independent per modality (D55)

**Status: Decided by the maintainer on 2026-12-28.** This was the maintainer's answer to a D55 question raised in PR #338. In a mixed-language line, censor the side that can be safely isolated. When audio or native text cannot be safely isolated, only that side is skipped; the other side's edits still apply, unsupported-language portions are never touched, and the line is still reported as incomplete coverage. This refines D55.

## Amendment 2026-12-28: binding checks run only when the binding changes (#340)

**Status: Approved by the maintainer ([#340](https://github.com/heaje/muteinous/issues/340)), including its trade-off.**

- Amends D165 as amended on 2026-12-26: PR binding checks run when `native/**`, `scripts/oozextract*.py`, `Taskfile.yml` or `.github/workflows/pr.yml` changes. Runs without a PR base run everything. Step-level conditions preserve the three required check names; the `muteinous` build/import remains on every PR. Release contents are unchanged.
- Install cargo-about from the upstream 0.8.4 release binary, verified against a pinned SHA-256.
- Trade-off: failures caused by changes outside those paths do not show until a later PR that touches them or a release build.

## Amendment 2026-12-28: provisionally adopt Phi-4-mini as the context judge model (#241)

**Status: Decided by the maintainer on 2026-12-28 ([#241](https://github.com/heaje/muteinous/issues/241)); provisional, not implemented and not qualified.** Refines [D175](decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty) and [D176](decisions-filtering.md#d176--required-context-model-and-narrow-initial-contextual-review), and records adoption approval for one model under [D171](decisions-governance.md#d171--incremental-adoption-and-early-feasibility-investigations).

The maintainer's words: "Phi-4-mini, provisional, but the code design needs to make it simple to swap models in the future (or to support more than one)".

- **Model.** `microsoft/Phi-4-mini-instruct-onnx` at revision `fc04c8f93df696602fd9f300a30d1bf2e3081347`, CPU int4 export. The [context model decision record](../context-model-decision.md) gives the exact files and hashes, the runtime, the licence facts and the evidence limits.
- **Runtime.** Confirmed by the maintainer on 2026-12-28: plain ONNX Runtime 1.32.0 with the CPU execution provider, reusing the fixed prompt prefix. ONNX Runtime GenAI is not adopted.
- **More than one model.** The recording session's reading, which the maintainer was told and did not correct: several models may be available, with one active at a time. It does not mean several models judging the same word together. This changes nothing in the [2026-11-27 rule](decisions-amendments-m1-m2.md#amendment-2026-11-27-supporting-models-and-replaceability) that there is no user model selection or model-management UI. The maintainer was told this and raised no objection.
- **Requirement for #242.** Everything specific to one model (its files, prompt, threshold and runtime code) stays in that model's adapter. Adding or swapping a model means adding an adapter or configuration, not changing filtering code. Saved results must keep recording which model and prompt produced them.
- **Adoption is not qualification.** No model met all of the research protocol's gates, and memory use alongside speech analysis is unmeasured ([#110](https://github.com/heaje/muteinous/issues/110)). D175 qualification, the D176 required-model gate, and D144–D145 approval, integrity and offline rules are unchanged.
- **Not covered.** No download, execution or dependency change; no bundling or re-hosting. No new comparative measurement was made. The judge's role ([#109](https://github.com/heaje/muteinous/issues/109)) is still open.

## Amendment 2026-12-28: possessives of listed words are matched like the word (#335)

**Status: Decided by the maintainer on 2026-12-28.** One matching rule, not per-word catalog forms: a listed word's `'s` possessive is treated like the word, including its existing exclusions. The accepted consequence is that `'s` can mean "is" or "has", so "hell's" is treated like "hell".

**Implementation choices, not decided by the maintainer:** only a final word of a listed phrase carries the suffix match. For exclusions, ignore `'s` only on the matched word itself or after the exclusion phrase's last word: "willow tit's" and "booby trap's" remain excluded, while "Willow's tit" matches.

This makes shipped `tit’s`, `chink's`/`chink’s` and `abo's`/`abo’s` inherit the word's exclusions. `spic's`/`spic’s` become contextual and go to the judge, like `spic`, rather than always being censored. Catalog data is unchanged.

**Unchanged:** no other inflection rules, and custom user entries remain unchanged.

**Qualification (D173/D177): NOT qualified.** Possessive counts use default `GlobalSettings()` (strict preset, US region); benign sets use the strict preset and all five regions. “Before” means base `b2d0bac`; “after” means with this change. Benign sets report zero unconditional matches both before and after, with 13 synthetic and 2 public-domain contextual matches in each. ASCII possessives unmatched were 128/0 of 207 plural-probe forms and 539/0 of 766 eligible listed forms; curly-apostrophe unmatched were 127/0 and 538/0. A plural-probe form F is one where "the F here" matches and that same entry also lists Fs. An eligible listed form F is a shipped variant text containing no apostrophe for which "the F here" matches under the default settings, counted per listed variant (including entry duplicates). No real game dialogue or transcripts, false-positive rate, is/has frequency, listening, or judge behavior is established; the rule is not qualified.

## Amendment 2026-12-28: custom words and phrases match their possessives (#356)

> **Later amendment:** [2026-12-29 listed possessive phrases (#382)](#amendment-2026-12-29-listed-phrases-containing-a-possessive-match-a-further-possessive-382) extends this final-suffix behavior to listed phrases containing `'s`.

**Status: Decided by the maintainer on 2026-12-28 ([#356](https://github.com/heaje/muteinous/issues/356)).** Custom words and phrases also match their `'s` possessive (ASCII apostrophe or U+2019), with the same suffix rule and evidence and target spans as listed words. This supersedes only the statement in the [#335 amendment](#amendment-2026-12-28-possessives-of-listed-words-are-matched-like-the-word-335) that custom user entries remain unchanged.

**Implementation choices, not decided by the maintainer:** a custom entry targets its whole match, so the target includes `'s`. Only the end of a custom phrase takes the suffix: with the entry `aa bb`, `aa bb's` matches and `aa's bb` does not. An entry that itself contains `'s` can still take the final suffix (`zork's den` matches `zork's den's`); listed forms with an internal `'s` do not.

**Consequences:** `'s` can mean "is" or "has", and custom entries have no exclusions and are always censored, so a custom word also catches those contractions. Custom entries already take precedence over the catalog on the same target; that now covers the possessive, so a contextual listed word also added as a custom word is censored without the judge there too.

Match rules identity becomes `match-rules-3`, so stored filtering results are not reused. Listed-word matching and catalog data are unchanged, and no other inflection rule is added.

**Qualification (D173/D177): NOT qualified.** Synthetic tests only. No real game dialogue or transcripts, false-positive rate, is/has frequency, listening or judge behavior is established.

## Amendment 2026-12-29: a beep that cannot be rendered is reported, not substituted (#354)

**Status: Decided by the maintainer on 2026-12-29 ([#354](https://github.com/heaje/muteinous/issues/354)).** When audio is sampled too low for the beep tone (2000 Hz or lower with today's tone), report that the clip cannot be censored with a beep. Do not fall back to silence or any other style. A preview must never report censored audio as available when the selected style cannot render it. This refines [D179](decisions-filtering.md#d179--censorship-styles-defaults-and-independent-modalities).

**Implementation choices, not decided by the maintainer:** the audio plan reports `rate-too-low-for-beep`, only for a clip that would otherwise have been edited. It counts as an incomplete required edit like a blocked one: no edit-outcome digest is produced and the line is not suggested. The beep frequency and level are part of the audio-settings fingerprint and edit digest only for the beep style.

**Unchanged:** the beep values, which styles are selectable and style qualification ([#246](https://github.com/heaje/muteinous/issues/246)). This is not qualification.

## Amendment 2026-12-29: binding checks cover every build and test input (#353)

> **Later change ([#380](https://github.com/heaje/muteinous/issues/380)):** The version line in the generated notices now comes from `scripts/oozextract_notices.py`, so a version change no longer needs an `about.hbs` edit (notice bytes unchanged); a test in the required suite runs `scripts/release_source.py` with real Git and a controlled Cargo, while real vendoring and the offline build still first run in a release. These are implementation choices, not maintainer decisions.

**Status: requested in [#353](https://github.com/heaje/muteinous/issues/353), an issue created at the maintainer's request.**

**Implementation choices, not decided by the maintainer:** the path list, the release-only choice and the cargo-about definition, described below.

- It amends the #340 path list: the checks now also run for the composite action installing cargo-about, `pyproject.toml`, `uv.lock`, `.python-version`, `.gitattributes`, `LICENSE`, `NOTICE`, and the application modules and test helpers the real-decoder test imports (the list lives in `pr.yml`; a unit test in the required Windows suite fails when a file loaded by importing the binding tests is missing from it). Runs without a PR base still run everything. A single list serves Windows and Linux, so a change to imported application code also rebuilds the Linux wheel, although only the Windows run exercises that code.
- Release-only steps get no separate check: `release.yml` is not on the list because the PR binding checks execute nothing in it. The cargo-about install is now one composite action that PR checks and the release workflow both use; the version used to install and check is defined once in `scripts/oozextract_notices.py`, and the Windows archive hash stays in the action. `native/oozextract/about.hbs` still names the version as text in the generated notices and must be updated by hand with a version change; it is left so the published notices do not change. The corresponding-source archive (`scripts/release_source.py`) and the release workflow's own orchestration are still first run for real by a manual release run, which only creates a draft.

## Amendment 2026-12-29: contextual overrides record the model and prompt they overrode (#355)

**Status: Decided by the maintainer on 2026-12-29 ([#355](https://github.com/heaje/muteinous/issues/355)).** This clarifies D176 and D181.

Keep the user's choice across a model or prompt change; record the model and prompt identity it overrode; label the stored original decision, including its confidence and low-confidence flag, as from that earlier identity when it differs from the current one. Do not ask the user to reconfirm; do not drop the override. Existing stored overrides are kept and marked model unknown.

**Implementation choices, not decided by the maintainer:** The whole `JudgeIdentity` is recorded, and any field difference counts as earlier. Unknown is reported separately from current and earlier. Override schema 2 reads schema-1 files as unknown and rewrites them only on the next change. The judge input hash is unchanged.

**Not covered:** no application caller or UI; synthetic tests only.

## Amendment 2026-12-29: quiet skipped notes for two expected Unreal cases (#352)

**Status: Decided by the maintainer on 2026-12-29 ([#352](https://github.com/heaje/muteinous/issues/352)).** For IoStore containers without a file-name index (including the engine's global container) and for `.pak` files that are not Unreal archives, show a quiet skipped note instead of a scan failure, and do not hide them completely. Truncated, corrupt, encrypted or unsupported-version Unreal archives are still reported as before.

**Implementation choices, not decided by the maintainer:**

- Notes are kept in `ScanResult.skipped`, separate from failures, and do not make a scan incomplete. They are saved with the scan, printed by `muteinous diagnose`, counted in the speech and filtering coverage summaries and counted by reason by the installation validation script. A skipped file is looked at again on every scan.
- A skipped file is still uninspected: the note is not evidence that it holds no speech, and nothing may present it as filtered.
- A `.pak` without pak footer magic is taken as not Unreal only if it also does not begin like one: eight zero bytes (every entry header records offset zero; an empty or all-zero short file counts) or a length-prefixed mount point starting `/` or `../` (an archive without files). So truncated pak archives keep their failure. Limits: a truncated archive with no files whose index is encrypted, or whose mount point is stored as UTF-16, and an archive damaged at both its start and footer, are noted as skipped; another program's `.pak` that begins with eight zero bytes is still reported as a failure.
- An IoStore container counts as having no file-name index only when the indexed flag is unset and the index size is zero; if only one holds, it is still reported as a failure.
- Listing speed-ups (see the [evidence entry](decision-coverage-evidence.md#unreal-quiet-skips-and-listing-cost-352)) change no reported result; a parsed-index cache was not added because its memory would grow with every container in an installation.

## Amendment 2026-12-29: turn off the word aligner's CPU memory arena (#289)

**Status: Decided by the maintainer on 2026-12-29 ([#289](https://github.com/heaje/muteinous/issues/289)); implemented with this record.** This is a new requirement and changes no D-number.

The maintainer's answer, as recorded on #289: "apply the aligner memory-arena change if speed holds". The wav2vec2 word aligner's ONNX Runtime session runs with its CPU memory arena off.

**Implementation choices and reading, not decided by the maintainer:**

- "Speed holds" was judged on the existing [measurement](../speech-memory-8gb.md), with no new run: full game A run 1808 s to 1874 s (66 s longer, 1% more CPU time, one run, loaded machine); game A subset pairs 779/702 s with the arena on and 789/730 s with it off; game B subset 2067 s to 2035 s. Machine load makes these timings unreliable, so this shows no clear time cost, not that there is none.
- The setting applies on every PC, although the evidence covers only the simulated 8 GB sizing on one Windows PC.
- The setting is not part of the speech analysis signature ([D46](decisions-speech.md#d46--track-relevant-speech-analysis-inputs-for-cached-result-validity) covers inputs that materially affect transcripts or word timings, and the compared results were identical), so stored results are reused and nothing reruns. The comparison counts a word timing as moved only above 0.05 s, so bit-identical timings were not checked.
- Recorded sizing, the in-flight limit and 60-second pieces are unchanged; the recognizer is unchanged (sherpa-onnx 2.0.4 `from_transducer` exposes no arena option).

## Amendment 2026-12-29: listed phrases containing a possessive match a further possessive (#382)

**Status: requested in [#382](https://github.com/heaje/muteinous/issues/382), an issue filed at the maintainer's request.** It applies the [#335 rule](#amendment-2026-12-28-possessives-of-listed-words-are-matched-like-the-word-335) to listed phrases that themselves contain `'s`, and supersedes only the #356 amendment's statement that listed forms with an internal `'s` do not take the final suffix.

**Implementation choices, not decided by the maintainer:** the internal `'s` must be present as declared; the equivalent spellings follow the bare phrase; an exclusion phrase that contains `'s` likewise ignores a further `'s` after its last word. Match rules identity becomes `match-rules-4`, so stored filtering results are not reused. Catalog data and custom matching are unchanged.

**Qualification (D173/D177): NOT qualified.** Synthetic tests only; no real dialogue/transcripts, false-positive rate, listening or judge behavior is established.

## Amendment 2026-12-29: do not hold speech and judge models together (#110)

**Status: Decided by the maintainer on 2026-12-29 (related issues [#110](https://github.com/heaje/muteinous/issues/110) and [#102](https://github.com/heaje/muteinous/issues/102)); not implemented.** This is a new requirement and changes no D-number.

On every PC, use one code path, with no switching on RAM size: speech analysis models and the context judge must not be held loaded together. Release the speech models before loading the judge, and do not load the judge while speech analysis holds its models.

In chat on 2026-12-29, the supervising agent session relayed the maintainer's reply "Let's do this" to a proposal for "every PC, one code path. I don't see a good reason not to." The quoted proposal is not the maintainer's wording.

**Proposed approach, not part of the decided requirement:** release the judge just before speech analysis starts, rather than when judging ends, so repeated judging does not require reloading it.

**Open for implementation:** what to do when re-judging or preview is requested during speech analysis (wait, queue, or refuse) is not decided.

**Not implemented:** the judge is not wired into the application (#102). The [#110 measurement](../context-judge-memory.md) is a Windows sizing simulation, not a physical 8 GB PC.

**Note (2026-12-29, #102):** the developer diagnostic command now runs speech analysis first and releases the speech models before the judge loads. No other application path runs the judge.

## Amendment 2026-12-29: report a voice file mostly not turned into clips (#385)

**Status: Decided by the maintainer on 2026-12-29 in chat, relayed by the supervising agent session ([#385](https://github.com/heaje/muteinous/issues/385)).** This is a new requirement and changes no D-number.

A recognized voice file where less than half is turned into clips is reported as a scan failure, so the scan shows as incomplete.

**Implementation choices, not decided by the maintainer:**

- This applies to headerless Opus packet files, the case in #385. Coverage is read clips plus their padding to the 128-byte boundary divided by file size; zero-filled and other non-clip bytes count against coverage.
- The message states the whole-percent share not turned into clips, rounded down; because the failure is raised only below half coverage, the displayed percentage never reads below 50%. It says what that part holds is not known and does not claim or imply speech is missing.
- The 256 MiB floor for deeper confirmation and ignoring identical-packet runs are implementation choices.
- A file with a report is listed again on every rescan. A scan saved before this change reuses an unchanged file and shows no report until a fresh scan.

## Amendment 2026-12-29: context judge low-confidence limit is 0.5 (#102)

**Status: Decided by the maintainer on 2026-12-29 ([#102](https://github.com/heaje/muteinous/issues/102)); used by the developer diagnostic command, not qualified.** Refines [D175](decisions-filtering.md#d175--qualify-contextual-inference-and-retain-valid-uncertainty).

A context judge decision is flagged for checking when the confidence in the chosen answer is below 0.5. With the Phi-4-mini censor threshold of 0.15, this flags censored words whose censor probability is from 0.15 to under 0.5. It changes flagging only, not what is censored.

**Implementation (chosen by the agent session, not by the maintainer):** the limit belongs to the Phi-4-mini adapter, like its threshold, and is part of the judge identity that saved results record.

## Amendment 2026-12-30: report intact pak data that is not its flagged compression as unsupported (#375)

**Status: Decided by the maintainer on 2026-12-30, relayed by the supervising agent session ([#375](https://github.com/heaje/muteinous/issues/375)).** This changes no D-number; it refines reporting under D132.

An Unreal pak entry flagged for compression is reported as unsupported, not malformed, when its stored data is intact but evidently is not the flagged compression. Damaged data remains malformed.

**Implementation choices, not decided by the maintainer:**

- Treat Gzip and Zstd like Zlib because their mandatory headers provide the same distinction. Apply this only to unencrypted entries.
- Require every stored block to lack the expected header and require the local stored-byte SHA-1 to match before calling the entry intact. Verify only when this can change the report.
- LZ4, Oodle, custom methods, and IoStore remain unchanged. LZ4 has no header for this test; IoStore hashes decompressed data and cannot prove the same intactness.

## Amendment 2026-12-30: report a cut-off modified-engine Unreal package as damaged (#411)

**Status: Decided by the maintainer on 2026-12-30, relayed by the supervising agent session ([#411](https://github.com/heaje/muteinous/issues/411)).** This changes no D-number; it refines reporting under D132.

A UE3 package with a nonzero licensee version that cannot be read remains unsupported, except a file that is clearly cut off (shorter than its own tables or headers say it must be), which is malformed. Where truncation cannot be told apart from a modified layout, it remains unsupported. This uses structure only and changes no successful reading or listing (D132).

**Implementation choices, not decided by the maintainer:**

- **Compressed chunk range past end:** report malformed if the 16-byte chunk header at the stored offset is fully inside the file and confirms the chunk: `tag == TAG`, `1 <= block_size <= MAX_BLOCK`, `uncompressed_total == output_size`, and `16 + 8 * ceil(output_size / block_size) + compressed_total <= stored_size`. If the header is not fully inside the file, report malformed only when at least one earlier chunk was verified and `stored == stored_end`. The entry must agree exactly with the verified chunk before it in both logical and stored position; a cut at a chunk boundary leaves no header to check. Otherwise retain “compressed range is invalid.” A cut before the first chunk header is complete remains unsupported for a nonzero licensee version.
- **Uncompressed export data past end:** negative size or offset fails immediately. Otherwise finish reading the export table. Report malformed only if there are no chunks, `depends_offset != 0`, the table ended exactly at `depends_offset`, every positive-size export starts at or after `depends_offset`, and at least one such export runs past the file. A zero-size export past the end is still refused as before and on its own is not proof of truncation. Otherwise retain “Unreal export data exceeds package.”
- **Uncompressed header-table failure:** wrap table reading from offset-range validation through the end of the export table. Convert a `MalformedFormat` (but not an existing `_CutOff`) to malformed only when all hold: `compression_flags == 0` and no chunks; `TotalHeaderSize > file_size`; `data_start <= name_offset < import_offset`; `import_offset + 28 * import_count == export_offset`; `export_offset <= depends_offset <= TotalHeaderSize`; `name_count > 0`; and the first name entry at `name_offset` lies in the file and parses as a valid non-empty string using `_Cursor.string()`. Otherwise re-raise the original error unchanged.

Everything else stays unsupported for nonzero-licensee packages, including cuts inside the summary or chunk table.

## Amendment 2026-12-30: a long clip counts one piece toward the in-flight limit (#381)

**Status: decided by the maintainer on 2026-12-30, after being told the measured numbers including the long-clip-heavy game's peak rising from 3.31 to 4.55 GiB at 8 GB sizing; relayed by the supervising agent session; amends 286-D01 only as to how an eligible clip counts toward the in-flight limit; implemented with this record.** Over-maximum clips still count zero. The limit formula, 120-second floor, worker-count rules, 60-second pieces, clip maximum and admission order are unchanged.

The 1/30 share was added in #300 on 2026-12-27 when the whole source clip was held in memory. #313 later that day made conversion streaming, so only 16 kHz audio is held (about 64 kB per second). Any positive share made two clips longer than 60 seconds exceed the 120-second floor, so they ran one at a time and one of two workers waited. An eligible clip now counts `min(duration, piece)`; pieces run one at a time, and the held 16 kHz audio is not counted.

**Measured cost and benefit:** On one Windows 11 PC (12 cores, 32 GB) at 8 GB sizing (2 workers × 1 thread, 120-second limit), with other sessions doing light work, two runs each at commit `0d79f4f` found:

| Subset | Accounting | Seconds (two runs) | CPU/wall | Peak working set / private GiB |
| --- | --- | ---: | ---: | ---: |
| Game A | with 1/30 | 717, 692 | 1.23 | 2.89 / 4.08–4.09 |
| Game A | no share | 430, 429 | 2.01 | 3.13–3.16 / 4.09–4.12 |
| Game B | with 1/30 | 2026, 1995 | 1.19 | 3.31–3.32 / 4.46–4.47 |
| Game B | no share | 1229, 1237 | 1.97 | 4.53–4.57 / 5.50 |

The “no share” setting was used in the measurement process only and is the same rule applied here. The subsets had 1,563 clips (62 over 60 seconds) and 407 clips (128 over 60 seconds), respectively. At 8 GB sizing, the long-clip-heavy game B peak rises by about 1.25 GiB working set to about 4.55 GiB, about 58% of the 7.8 GiB reported by an 8 GB PC, exceeding 130-D01's aim of about half of RAM. Two concurrent 60-second recognizer calls are a likely reason (inference, not isolated). Every comparison had identical assessment kinds, transcripts, words and catalog matches; no word timing moved by more than 0.05 seconds (bit-identical timings were not checked).

Synthetic built-in-voice runs (seconds; working set/private GiB) with share → without: 12 × 61 seconds: 89, 2.03/3.11 → 46, 2.58/3.37; 12 × 90 seconds: 139, 2.79/4.16 → 74, 3.56/4.43; 12 × 90 seconds then 150 × 3 seconds: 159, 2.25/3.17 → 99, 2.9–3.1/4.44. Twelve × 59.9 seconds already ran two at once with the share (50 seconds, 3.66/5.48). At 11 workers / 474 seconds on the mix, speed did not differ with or without a limit (36–37 seconds).

**Consequences:** Held 16 kHz audio is not counted (about 115 MB for 30 minutes, 460 MB for two hours). Clips that previously counted near the limit (for example, a 30-minute clip counted 118 of 120 seconds) can now run beside another long clip. At a 16 GB sizing (240 seconds), four long clips run at once instead of three (arithmetic, not measured). Stored speech results are not invalidated and nothing reruns: the share is not part of the analysis signature and compared outputs matched.

**Not verified:** Full libraries (these subsets contain more long clips than usual, so a full run should save a smaller percentage), a real 8 GB PC or memory pressure, 16 GB and larger sizings on game audio, clips longer than 330 seconds in these measurements, decoder process memory, Linux, macOS or other games.

## Amendment 2026-12-30: keep short xWMA audio at its decoded length (#400)

**Status: Decided by the maintainer on 2026-12-30 ([#400](https://github.com/heaje/muteinous/issues/400#issuecomment-8225657554)).** This changes no D-number and no behavior: the XACT wave bank reader already does this.

When an xWMA sound in an XACT wave bank decodes shorter than the bank says, it is kept at its decoded length rather than refused.

**Implementation choice, not decided by the maintainer:** a sound that decodes longer than the bank says is trimmed to the bank's length.

## Amendment 2026-12-30: log empty SEAD placeholder sounds at debug level (#374)

- **Status: Decided by the maintainer on 2026-12-30, relayed by the supervising agent session ([#374](https://github.com/heaje/muteinous/issues/374)).** This changes no D-number.
- Asked whether to keep the quiet note counting a file's empty placeholder sounds (added in [#414](https://github.com/heaje/muteinous/pull/414)), the maintainer answered "yes, but put it at debug level logging".
- Requirement as read by the supervising agent session: an empty SEAD placeholder sound (codec 0 with no data) is not listed and is not a failure; it is no longer a scan skipped note or part of skipped totals; the file and count are logged at DEBUG. The two #352 skipped notes are unchanged.
- **Implementation choices, not decided by the maintainer:** logger `muteinous.plugins.video_games.scanning.job`; one line per file in which this scan read empty sounds, with the file's path relative to the scanned folder; sounds reused from an earlier scan are not reread, so an unchanged file logs nothing and a file listed again can log fewer than it holds; a scan saved with the old note still loads and keeps it until that installation is rescanned, and a rescan drops it; banks are no longer staged again only to recount.
- The application configures no logging output, so the DEBUG line is not shown anywhere unless a caller enables it.

## Amendment 2026-12-30: first usable version choices (#449)

**Status: Decided by the maintainer on 2026-12-30 ([#448](https://github.com/heaje/muteinous/issues/448), [#449](https://github.com/heaje/muteinous/issues/449)); not implemented.** These choices refine [D17](decisions-native-boundaries.md#d17--plugins-propose-destinations-shared-installation-infrastructure-validates-and-writes), [D19](decisions-native-boundaries.md#d19--small-per-installation-manifest-for-ownership-and-recovery), [D159](decisions-governance.md#d159--phase-initial-release-around-automated-censorship-and-basic-review) and [D160](decisions-governance.md#d160--organize-the-python-implementation-around-models-core-plugins-infrastructure-and-presentation) where noted; the rest are new requirements. The related change to D135 is recorded [separately](#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449). Safeguards not named here are unchanged.

1. **Mod files first (refines D17).** Use a separate mod file wherever the engine loads one. Replace the game's own files only when that is the only way, with the original saved first.
2. **Second format to write.** Ogg Opus is the second audio format to write, after PCM WAV. This orders writing; it does not change which formats are read.
3. **First real-game test.** It uses an installed game the maintainer chose, with no separate copy. The tested lines must come as early in the game as possible. The test is tracked in [#462](https://github.com/heaje/muteinous/issues/462). Each test installation still needs explicit approval ([D135](decisions-discovery.md#d135--allow-explicitly-approved-reversible-experiments-for-unverified-mod-loader-acceptance)).
4. **Desktop toolkit (settles what D160 left open).** The desktop toolkit is PySide6: `PySide6-Essentials` for windows and `PySide6-Addons` for sound playback. Both are approved as dependencies. Neither is in the project's dependencies yet; the first work that uses each adds it. The app must work on Windows, Linux and macOS. See the [licensing inventory](../licensing-inventory.md#runtime-dependencies).
5. **First version (refines D159).** The first version is for the maintainer's own Windows PC. An installer comes later. This does not drop the requirement in item 4 that the app work on Windows, Linux and macOS.
6. **Audio first (refines D159).** The first version censors audio only; subtitles come later. The native-text decisions are kept for later, not rescinded. Content left unchanged must not be presented as censored ([D143](decisions-discovery.md#d143--allow-user-selected-partial-censorship-coverage-without-weakening-required-edit-completeness)).
7. **Anti-cheat.** For a game with anti-cheat, warn and let the player decide. The warning is in addition to the other safeguards. How anti-cheat is detected and how the warning is worded are not decided here; [D132](decisions-discovery.md#d132--prohibit-maintained-game-specific-knowledge-in-the-codebase) still forbids a per-title list.
8. **Saved originals (refines D19).** Saved originals are kept in the app's own folder. The layout inside it, and what uninstalling does with them, are not decided here.

## Amendment 2026-12-30: experimental installation may replace a game file (D135, #449)

**Status: Decided by the maintainer on 2026-12-30 ([#449](https://github.com/heaje/muteinous/issues/449)); not implemented. An agent session drafted the wording for the maintainer's review.** Amends [D135](decisions-discovery.md#d135--allow-explicitly-approved-reversible-experiments-for-unverified-mod-loader-acceptance).

D135 requires an experimental installation to use a standalone mod placement and never to replace original game archives or files in place. As the only exception, an experimental installation may replace a game file, including an archive or bundle that holds many sounds (so also changing entries inside one), when all of these hold:

- replacing is the only way to deliver the change: where the engine loads a separate mod file, that is used instead;
- the replacement has the same name and format as the file it replaces; it may be larger or smaller in bytes; and
- before the file is replaced, the original is saved and can be restored.

Without this exception, a game whose audio is only inside bundles and that has no mod route could never get the first test that proves acceptance.

Here the unverified part is whether the game accepts the changed file. For this exception only, replacement backed by the saved original stands in for the non-destructive standalone placement that D135, [D17](decisions-native-boundaries.md#d17--plugins-propose-destinations-shared-installation-infrastructure-validates-and-writes) and [D18](decisions-native-boundaries.md#d18--plugin-returns-small-declarative-installation-plan) otherwise require. The change must still be reversible.

Every other D135 safeguard stays, including:

- all requested native outputs first pass D05/D24 validation (format, engine structure, fidelity, completeness and freshness);
- the installation is clearly labelled experimental;
- before each test installation, the user is told that game acceptance and playback are unverified, is shown the proposed change and how to undo it, and gives a fresh, explicit approval separate from routine Apply; approval waives no validation or safety check;
- the shared installer rechecks destination identity, ownership and conflicts, path safety, installation state including D141's game-not-running check, and a safe restore plan; absence or uncertainty of any of these blocks the test;
- experimental status and managed-file hashes are recorded in the installation manifest, with normal verify, removal and restore;
- unowned or ambiguous third-party files are never overwritten or deleted, no path is guessed, and no game-specific knowledge is added (D132-D133);
- writing the file does not show that the game accepts it; only explicit, user-confirmed in-game evidence marks acceptance verified, and only for that local installation.

## Amendment 2026-12-30: desktop UI design (#479)

**Status: Decided by the maintainer on 2026-12-30 ([#479](https://github.com/heaje/muteinous/issues/479)), relayed by the supervising agent session; documentation and prototype only, not implemented.** This records a limited reuse permission and settles presentation choices without changing any D-number text.

1. **Prototype and written design permission (refines D167).** The maintainer permits publishing the `phase_1` UI prototype and a written design only in Muteinous under this project's Apache-2.0 licence. The permission does not cover other Hushpatch material, application code, game adapters, per-title knowledge, or game data; D132–D133 remain unchanged. Third-party material remains subject to its own terms. The prototype was first committed with a privacy scrub only and then changed to match Muteinous. The [written design](../ui-design/README.md) and [prototype](../ui-design/prototype.html) are design references; where they differ from Muteinous decisions, the decisions govern.
2. **Review presentation (D146, D159, D176).** Keep the short Close calls step, with playback of original and censored audio, and also offer a list of all found lines. The full list is not shown by default; users must navigate to it, as it is expected to be used rarely. This settles presentation only and adds no review abilities. Per-line Censor/Keep/reset remains limited to context-model decisions under D176; D159's deferrals stand.
3. **Failed Apply.** No rule changes: D18 and the other current installation rules stand. A failed Apply does not automatically put back the previous state. The earlier app's put-back requirement is not adopted.

## Amendment 2026-12-30: quiet skipped notes for YS7_SAI tables (#384)

**Status: Decided by the maintainer on 2026-12-30 ([#384](https://github.com/heaje/muteinous/issues/384)).** Scans stop reporting these files as failures, recognized by their `YS7_SAI` start and not by game name (D132). The maintainer asked to be consulted before they are made quiet if it cannot be confirmed that they hold no sound, dialogue or text-to-voice link. On 2026-12-30, the maintainer answered “All of them”: if the unexplained bytes stay unexplained, all files fitting the layout may be quiet, including the three with unexplained bytes. Two of those also hold part of a list of voice clip names and numbers without line text. This changes no D-number.

**Implementation choices, not decided by the maintainer:** the layout test, the reason text, raising the reader revision (saved scans and speech results from revision 1 are not reused), and leaving archive entries unchanged.

## Amendment 2026-12-31: censor Ogg Vorbis by silencing packets (#470)

**Status: Decided by the maintainer on 2026-12-31 ([#470](https://github.com/heaje/muteinous/issues/470)); implemented with this record.** Refines [D05](decisions-native-boundaries.md#d05--strict-audio-fidelity-and-engine-compatibility); it does not change other D-number text.

The maintainer's decision, relayed by the supervising agent session and also recorded in a [comment on #470](https://github.com/heaje/muteinous/issues/470): silence words in place; do not re-encode and do not add an encoder; the silence may extend slightly past the word. If this does not work, stop and ask before considering any encoder.

**Implementation choices, not decided by the maintainer:**

- Writing applies only to silence censorship. Loose mono or stereo Ogg Vorbis files, inline Ogg Vorbis sounds in uncompressed UE3 packages, and Ogg Vorbis in UE4 `.pak` files can be written. UE4 support covers loose `.ogg` entries and cooked `SoundWave` entries with inline Ogg. Other `.pak` audio, including Opus and banks, and IoStore remain unwritable. Issue #515 adds direct ZIP and VPK Vorbis entries through the existing archive routes (ZIP rebuilt and replaced; VPK added custom file or rewrite); P3A Vorbis remains unwritable.
- No audio packet is re-encoded. Each selected packet keeps its length and header bits, and its remaining bits are set to zero, which Vorbis I decodes as “channel unused.” Only those packet payload bytes and the CRCs of their pages change. File size, page layout, granule positions, header packets (including comments and loop tags), rate, channels, and sample count stay unchanged.
- Silence may extend beyond each requested span by less than half a long block on either side. Every decoded sample farther than one long block (the larger stream block size) from every censored span is identical to the source. No additional maximum is imposed on large block sizes.
- The staged copy is reread and decoded. It is refused unless format and length match, censored frames decode to exactly zero, frames outside the margin are identical, and headers and page layout remain unchanged. Chained and multiplexed streams and other unusual layouts are refused.
- Replacement is in place after saving a restorable original, through the shared installer.
- **UE3 delivery:** the package itself is replaced after saving the original, because the engine loads no separate mod file. The censored Ogg keeps the same byte length and is written at the same package offset; all other package bytes remain unchanged. The staged package is reread and checked. Whole package files are staged, so required disk space follows package size.
- A UE3 sound in a compressed package is refused because recompressing could move contents. An identical sound copy elsewhere that cannot be changed with it is refused. If any Unreal package in the folder cannot be read or may hold audio the app cannot read, every UE3 line is refused; this can make a whole game's UE3 lines unwritable. The refusal reason is shown.
- **UE4 delivery:** source paks are not changed. A sibling `<name>_muteinous_999_P.pak` mod pak contains changed files; cooked sounds include their `.uasset`, `.uexp`, and `.ubulk` files. Restore removes the added mod pak. It is uncompressed, unencrypted, uses a legacy index, and has the source version capped at 7. This is the separate-mod-file-first route described in the [#449 amendment](#amendment-2026-12-30-experimental-installation-may-replace-a-game-file-d135-449). Its `_999_P` override behavior and compatibility with older legacy versions are relied-on engine behavior, not verified here.
- Signed paks (`.sig`), encrypted source paks or entries, identical copies that cannot all be changed, and a different version of the same file in another pak (including delete records) are refused. If any pak or possibly-audio entry cannot be read, or the installation contains IoStore (`.utoc`/`.ucas`), every pak line is refused; this can make a whole game's lines unwritable. The refusal reason is shown.

**Not verified:** game acceptance; a game that checks package content hashes may reject or ignore a changed UE3 package, and the app cannot know whether it does; whether an engine lets `_999_P` override a virtual path, reads the older legacy pak version, or accepts an unsigned, unencrypted pak; files produced by libvorbis; or silence behavior with a decoder other than FFmpeg's. Tests use synthetic streams and FFmpeg's decoder only; UE3 and UE4 package tests are synthetic.

## Amendment 2026-12-31: read raw ACM sounds that end early as far as they go (#446)

**Status: Decided by the maintainer on 2026-12-31 ([#446](https://github.com/heaje/muteinous/issues/446)).** A raw ACM sound that ends slightly early is read as far as it goes, as decided for short xWMA sounds (#400), instead of being refused. This changes no D-number.

**Implementation choices, not decided by the maintainer:** only whole blocks are kept (the incomplete last block is dropped, up to 65,536 sample values); in a short stream, blocks whose bits are all in the file are kept, with the one-zero-byte allowance applying only to the declared final block; no minimum share of the declared length is required beyond one whole block, so “slightly” is not enforced by a threshold; invalid codes fully inside the file remain damage, while invalid codes requiring bits past the file mark short data; this applies to raw ACM only (WAVC is unchanged); reader revision 4 to 5 so saved scans and speech from revision 4 are not reused.

## Amendment 2026-12-31: report skipped clips in headerless Opus files (#385)

**Status: The maintainer decided on 2026-12-31 to fix this now because skipped
clips can contain speech that remains uncensored without the user knowing; the
decision was relayed by the supervising agent session.** This changes no
D-number. The implementation thresholds and detection rules below are
implementation choices, not separate maintainer decisions.

For recognized headerless Opus files, report varied constant-TOC packet chains
of at least 32 packets with single-frame TOCs at any offset; also report chains
of at least eight packets when their TOC configuration matches a read clip.
Report complete aligned clips of three to seven packets, identical packets or
not, when the exact TOC byte matches a read clip. Two-packet clips, clips whose TOC byte changes
within the clip, and clips with an exact TOC byte not used by a read clip remain
unreported by this rule. Merge overlapping packet-chain intervals, do not report
byte-identical packet runs (which can resemble repeated-value tables), and
preserve already-listed sounds and decoded audio. A repeated packet can carry
sound, so an identical-packet damaged run is a known limit, not proof of
silence. A separate matching chain can help confirm a file with one later
complete aligned clip; it must not overlap that clip.

## Amendment 2026-12-31: silence compressed Wwise Vorbis in place (#469)

**Status: Decided by the maintainer on 2026-12-31 ([#469 comment](https://github.com/heaje/muteinous/issues/469#issuecomment-8261750554)): “try silencing compressed Wwise audio in place first, keeping its codec and size, instead of replacing it with uncompressed audio. The planned in-game test checks in-place silencing. Changing any game file still needs a separate approval.”** This refines [D05](decisions-native-boundaries.md#d05--strict-audio-fidelity-and-engine-compatibility). It does not establish game acceptance or authorize changing a game file for the test.

- **D05.** Preserve the compressed Wwise codec and file size while silencing censored words in place. This is not permission to re-encode, convert to PCM, or change codec/container structure. Native and engine compatibility still require validation; actual in-game acceptance remains unverified until the planned test passes.
- **Test-plan note, not a maintainer decision.** A note on the issue ([#469 comment](https://github.com/heaje/muteinous/issues/469#issuecomment-8258806971)), posted by an AI agent session at the maintainer's request, reports that two test games keep engine archives beside Wwise audio; says searching those archives or another rule for unsearchable copies “is a later decision”; and says, “For the test itself, the experimental path can skip the refusal: if another copy plays, the word is heard and the test shows it.” Following that note, `--ignore-unsearched-archives` is an implementation choice for the planned test. The normal refusal remains the default. No user-facing rule for unsearchable copies has been decided. This note and option do not change D135; the installer's separate confirmation for unproven loading still applies.
- **Implementation choices, not maintainer decisions.** The CLI is opt-in and experimental; the supported packet/layout subset, refusing when vgmstream is unavailable, independent staged-byte checks, and decoder-based checks of complete copies are implementation safety choices. The off-by-default choice follows the same day's earlier recorded condition ([#469 comment](https://github.com/heaje/muteinous/issues/469#issuecomment-8258706009)) that support reaches users, marked experimental, only if the in-game test works. That earlier comment was about replacement; applying the condition to in-place silencing is this record's interpretation, not an additional maintainer decision. These implementation choices do not expand the maintainer decision into support for other Wwise layouts/codecs or establish playback compatibility.
- **Evidence and limits.** No real game audio or game acceptance has been tested. Synthetic tests use a decoder stand-in; real-vgmstream verification is opt-in and uses synthetic files only. Prefetch copies receive byte checks only. See the [Wwise writing guide](../wwise-reading.md#writing-censored-audio-back) and [coverage ledger](decision-coverage-native-boundaries.md#d05).

## Amendment 2026-12-31: silence SEAD HCA frames in place (#521)

**Status: Design recorded for [#521](https://github.com/heaje/muteinous/issues/521), a sub-issue of #471 and part of #448.** Refines [D05](decisions-native-boundaries.md#d05--strict-audio-fidelity-and-engine-compatibility). Game acceptance remains unverified.

- **Supported input.** Writing applies only to HCA sounds in SEAD `sabf`/`mabf` banks (`.sab`/`.mab`): codec 7, HCA versions `0x0101`–`0x0103` and `0x0200`, constant bit rate, no cipher, SEAD encryption flag 0, and little-endian. Material channels, sample rate and length must match the HCA header. Ogg Vorbis, PCM, ADPCM, encrypted, big-endian and v3 HCA are refused. Banks inside CRAF, IoStore, ZIP, VPK, P3A or other archives are not writable.
- **Silencing.** This is in-place silence censorship only, not encoding or re-encoding; no encoder or new dependency is added. HCA uses fixed-size frames of 1024 samples. Frames under a censored span are replaced with silent frames (sync, zero payload and CRC). The edit may silence up to about 30 ms on either side of the word. Bank size, codec, rate, channels, sample count and metadata stay unchanged.
- **Implementation choices, not maintainer decisions.** Treating replacement of HCA frames with silent frames as the same class of in-place silencing as #470/#469, rather than a new encoder or codec replacement, is an implementation choice by an AI agent session, open to the maintainer's override. The 2027-01-01 decision covers only the unencrypted mod pak and does not approve this or other choices.
- **Validation.** The staged result is reread. Bytes outside replaced frames must remain unchanged; replaced frames are decoded with PyAV's FFmpeg HCA decoder; censored spans must decode to exactly zero and audio away from them must be identical. Anything not meeting these checks is refused.
- **Copies and loose banks.** Identical frame data in any other bank found, loose or in a pak, must be included among the censored lines or the line is refused. Unreadable files or archives that could hide a bank refuse the lines; copies stored differently are not found. A loose bank is refused if the installation also contains a pak or another recognized archive. Many banks remain unwritable because they are inside archives the writer cannot yet change. For writable loose banks, the original is saved and the bank is replaced in place through the shared installer; there is no loose-bank mod route. Restore puts it back.
- **Unreal pak delivery.** For a bank in a pak, whether a cooked `.uexp` asset or a direct `.sab`/`.mab` entry, write a sibling `<name>_muteinous_999_P.pak` containing the changed entry. Cooked assets include their `.uasset` and `.ubulk` files. Source paks remain unchanged. This is the same route as Ogg pak mods; one mod pak may contain both. The route is chosen from engine files, never a game name.
- **Encrypted index exception.** For SEAD only, accept a pak with an encrypted index when the user supplies the archive key; write the mod pak unencrypted with a legacy index. The maintainer allowed this exception on 2027-01-01; see the [D134 amendment](#amendment-2027-01-01-write-an-unencrypted-sead-mod-pak-for-an-encrypted-index-pak-521). Encrypted entries and signed paks are still refused. Ogg lines continue to refuse encrypted indexes. An earlier maintainer tool's SEAD mod passed an in-game test (#471), and its unencrypted legacy-index mod pak loaded there. Loading is unproven for any other game, and the installer asks the user to confirm unproven mod loading. This does not establish that Muteinous output is accepted.
- **Evidence and status.** On a small read-only sample, unencrypted HCA 2.0 included mono 48 kHz and stereo 44.1 kHz streams and empty placeholder sounds. On 60 streams, in-memory frame silencing decoded to exact silence with unchanged audio outside the margin. No game was changed or run. This supports the specified sample behavior only; it does not verify game acceptance. **EXPERIMENTAL:** no game has been confirmed to accept Muteinous output. The earlier maintainer tool's change passed in game (#471), but that was not Muteinous output. The in-game test remains open. See the [SEAD writing guide](../fmod-isact-sead-reading.md#writing-censored-audio-back) and [D05 coverage](decision-coverage-native-boundaries.md#d05).

## Amendment 2026-12-31: refuse plan and Apply after speech-relevant game changes (#519)

**Status: Decided by the maintainer on 2026-12-31 ([#519](https://github.com/heaje/muteinous/issues/519)). Apply refuses in this case and asks to scan again.** This refines D142. Apply refuses when files that could hold speech have been added or changed since the saved scan, including changed or removed scanned sources, and asks for a new scan.

- **Implementation choices, not maintainer decisions.** Plan refuses too, as required by the issue's done-when; plan and Apply use the same rules as verify; a scan with no game-file record requires rescanning; the app's own files in an active installation are excluded; and detection retains verify's metadata-based limits. Synthetic fixtures are the only implementation evidence; no real game is used or verified.

## Amendment 2027-01-01: report audio decoder failures as unsupported (#444)

**Status: Decided by the maintainer, relayed by the supervising agent session on 2027-01-01 ([#444](https://github.com/heaje/muteinous/issues/444)).** This changes no D-number; it refines reporting under D132.

A failure of the audio decoder is reported under the existing unsupported category.

**Implementation choices, not decided by the maintainer:**

- Decoder output that disagrees with what the file declares (frame, sample or channel counts, or sample format) counts as a decoder failure.
- Malformed remains for problems the app's own checks of the bytes find. Real damage that only the decoder notices is therefore reported as unsupported.
- Writers' verification of their own staged output is unchanged.
- The reader revision is raised to 10, so saved scans and speech from an earlier revision are not reused.

Evidence is synthetic tests only; no real game file or real vgmstream binary was used, and no healthy real file reported this way has been confirmed. See the [coverage evidence](decision-coverage-evidence.md).

## Amendment 2027-01-01: write an unencrypted SEAD mod pak for an encrypted-index pak (#521)

**Status: Decided by the maintainer on 2027-01-01 (answer to a question card, relayed by the supervising agent session; [#521](https://github.com/heaje/muteinous/issues/521)).** Refines [D134](decisions-discovery.md#d134--permit-local-user-supplied-decryption-keys-for-discovered-encrypted-content) for this one case only.

Allow writing an unencrypted SEAD mod pak when the original archive index is encrypted and the user supplies the key. This grants nothing else. D134's rules on the key are unchanged: it stays private and user-local; it is never in the repository, logs, results, manifests, or the mod pak. Existing behavior is unchanged for everything else: Ogg lines still refuse an encrypted index, and encrypted entries and signed paks are still refused. This does not establish that a game loads or uses the mod; the existing confirmation for unproven mod loading still applies.

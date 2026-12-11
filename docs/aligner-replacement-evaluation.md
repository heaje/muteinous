# Aligner replacement research - Issue #116

> **2026-12-08:** The CPU-only decision supersedes the GPU recognizer, Whisper and Vulkan requirements below; they are historical ([Amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu)).

> **Later decision (2026-12-07):** This is the retained #116 research evidence. The completed maintainer interview supersedes conflicting plan/status statements; see the [current adoption plan](aligner-adoption-proposal.md) and [canonical amendment](architecture/decisions-amendments-december.md#amendment-2026-12-07-replacement-aligner-maintainer-interview-120). Research/verification first, no implementation or admission; #104 required, strict boundary policy and retirement on successful adoption approved as design. No new evidence is claimed here.

## 1. Status and scope

Research only: no candidate is admitted or adopted, and the existing wav2vec2
backend remains the production default. This comparison does not authorize
model hosting, redistribution, upstream contact, a signature or manifest
change, or any other adoption. A separate maintainer approval is required for
adoption and each of those decisions. Merge and Issue closure are
maintainer-owned. See [Issue #116](https://github.com/heaje/muteinous/issues/116)
and the [licensing policy](licensing.md).

Downloads of the research artifacts (candidate model files, the NVIDIA
original used for provenance, and the MFA archive) were performed under the
maintainer's research authorization 116-D01 A
([comment](https://github.com/heaje/muteinous/issues/116#issuecomment-7451006829)),
for research only and outside the repository; no production adoption was
authorized. ASR-D05 and D183 make clear that these research downloads do not
authorize production adoption.

The existing internal [Aligner protocol](../src/muteinous/core/speech/stages.py)
allows alternate backends; recognizer selection remains independent. The
research adapters are not production registrations or user-facing model
choices. The baseline artifact's manifest precision-label discrepancy is
unchanged. This change (PR #117) adds research-only adapter modules, an
explicit-backend composition seam in `pipeline.py` whose default is the
unchanged wav2vec2 backend, a harness and this report. It changes no production
default, model manifest, dependency, plan format or signature.

## 2. Summary and recommendation

The maintainer accepted the separate adoption proposal as the plan on
2026-12-06, but no implementation work starts until a separate explicit
go-ahead. The planned default is BranchKit's NeMo Conformer-CTC small INT8
conversion at revision `4b77ce39fd7da7f1c6ea3418f97c20a4306b2145`, with FP32 as
the documented fallback. Adoption and artifact acquisition/distribution are
not authorized by acceptance of the plan.
Research under #116 is complete. NeMo INT8 remains a candidate for its more
documented license chain, speed, and size: synthetic tests timed every word,
and INT8 was about 6x faster on the synthetic corpus (baseline vs NeMo RTF
0.0275 vs 0.0046) and about 5.5x faster on real voice clips (0.0287 vs 0.0052).
It used about one-quarter of the baseline peak working set (158.2 vs 621.3 MiB)
and had a roughly 14x smaller model file. FP32 was about 5.6x faster and used
about 30% of the baseline peak working set. Both use the already locked ONNX
Runtime.
On 150 locally processed real English voice clips, NeMo FP32 and INT8 timed
all 842 recognized words with no failed clips; their median onset difference
from baseline was 20 ms and median end difference was 60 ms. These are
backend-agreement figures, not accuracy measurements.
The initial blind listening check found the current aligner clearly better
than raw NeMo, while a 104 ms end extension helped NeMo but did not close the
gap (section 5G). A later blind check on unheard lines found poor clean-cut
results for both aligners under a rule with a 150 ms head start (section 5I);
neither result establishes equal timing accuracy.
Attribution duties appear concrete: identify NVIDIA's original model, state
that the conversion/quantization modified it, and carry the CC BY 4.0 license
link/text as required after legal review.

The hand-marked sample in section 5H found NeMo INT8 raw ends much earlier than
the baseline's on these acted voice lines; this difference was larger than in
the synthetic isolated-word results. One possible explanation is that acted
lines hold words longer, but that is a hypothesis. Raw aligner spans from
either model are unsuitable for muting on their own. On unheard lines, the
150 ms head start clipped the preceding word almost every time, while only
three of 30 cuts per aligner removed the target cleanly. The results are
consistent with ending at the next word start for removing the target; it also
removed a median 250-290 ms beyond the aligner's own span, and adopting it
needs separate design approval.
Choosing a better head start is muting-feature follow-up outside #116. The
similar outcomes do not establish equal timing accuracy; the rule was chosen
from earlier data, and the listener, source, and sample are limited. The
current research cap is 30 seconds because of full-attention memory growth.
Project-owned feature extraction and tokenizer code need maintenance.
Whisper-path results, GPU recognizer evidence, training-data licensing
assessment, and independent legal review are still unavailable. Like the
baseline, CTC alignment alone assigns timings to supplied words on non-speech.

Do not select MFA as the primary replacement: it misses invented names,
exhibits unexplained call-history-dependent timing, is not equivalent on
shared-instance tests, and has unresolved archive/word-list/test-audio
provenance and notices. Its strong precision for words it can time and its
refusal on non-speech could motivate a hybrid investigation, but a hybrid is
only a design idea and was not evaluated.

The baseline remains in production pending a separate decision. Its converted
artifact has an unresolved license/conversion-provenance gap (#105). A local
re-export of the Apache-2.0 original could address the conversion gap, but the
maintainer decided on 2026-12-06 that it is not authorized; hosting a converted
model is not authorized. The recorded [2026-12-05 U1
decision](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions)
allows no hosted or self-converted model for now.

## 3. Candidates and provenance

Sizes and SHA-256 values below distinguish locally verified downloaded bytes
from upstream-reported values. "Declared" licenses are evidence, not legal
clearance. The
baseline ONNX hash and FP32 finding are documented in [#105 evidence](speech-runtime-provenance-evidence.md#pinned-identity-manifest-versus-recomputed).
[#105 F1 establishes this exact file is FP32](speech-runtime-provenance-evidence.md#static-onnx-parse-of-the-pinned-modelonnx),
and U4 records the manifest label discrepancy.

| Candidate/artifact and revision | Size; SHA-256 | License and notices | Evidence status and remaining obligations |
| --- | --- | --- | --- |
| Baseline `onnx-community/wav2vec2-base-960h-ONNX` ONNX `model.onnx`, `729c1a6730fb549c20a1c73a3d3f96f11020225e` | 377,911,891 B; `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1` | Converted repository has no license declaration/file. README says automatically converted from `facebook/wav2vec2-base-960h` using the conversion Space. Source card at `22aad52d435eb6dbaf354bdad9b0da84ce7d6156` declares Apache-2.0; source tree has safetensors/PyTorch, no official ONNX. | Bytes/hash verified; conversion provenance and converted-weight rights unresolved. #105 F1 establishes this exact file is FP32; U4 records the manifest label discrepancy (`int8`). Do not infer that source-model Apache metadata clears converted weights. |
| NeMo FP32 `branchkit/nemo-ctc-en-conformer-small-onnx`, `model.onnx`, revision `4b77ce39fd7da7f1c6ea3418f97c20a4306b2145` | 60,136,330 B; `1088fc73ce8bd7dc39ccd72e36693bb574c47959fb5b60c930596f9daa255fbb` | BranchKit and NVIDIA source declare CC BY 4.0. NVIDIA source: `nvidia/stt_en_conformer_ctc_small` revision `e5b9941cc1b0b8a08c29b31a111c674f3040a80f`; `.nemo` SHA-256 `f9af79844c7160b3668f373cd62dbf28b69df0e2e441c3b5e0f20159dd8c7088`. | Locally computed hashes of downloaded bytes match upstream-reported values; no independent second source (see ASR-D05). BranchKit documents NeMo 2.1.0 `EncDecCTCModelBPE.export()`, metadata additions and no retraining. Carry NVIDIA attribution, modification statement and license. Legal review, including training-data licensing, remains open. |
| NeMo INT8, same revision, `model.int8.onnx` | 27,419,471 B; `06828c7bc831e3d1be3a9c4aedcfd82d947e70e536dd2b01eb4e06712b462b86` | Same CC BY 4.0 source and notice obligations as FP32. README says dynamic ONNX Runtime quantization of MatMul weights to QUInt8; weights were not retrained. | Download/hash verified; measurements below closely match FP32. Same legal gates apply. |
| NeMo supporting files, same revision | `tokens.txt`: 11,611 B, `1adce7866285e6a4aac6208b120d5b8e4302b7cae5f2ae541c343097773fd988`; `bpe.model`: 260,411 B, `d9b04033136c5d0413047fe94d2f0ab6cb088d292014bb076ee1700bdac545a9`; `bpe.vocab`: 26,947 B, `13d12e8b0fce5ad809774f53ddefb949b0b367b7217ec2e9875d32570030a095`; `README.md`: 2,730 B, `4b851fabc3430be1953de18dd82615deeb68a43d1f86ca61241b60e548612c8d` | As above. | Download/hash verified. NVIDIA `.nemo` tokenizer.model is byte-identical to `bpe.model`. Its config documents 80-band, 16 kHz log-mel input and unigram 1024-piece SentencePiece. Training data listed by NVIDIA includes LibriSpeech, Fisher, Switchboard-1, WSJ, NSC, VCTK, VoxPopuli, Europarl-ASR, MLS and Common Voice 7; data licensing is not assessed. |
| MFA `english-mfa-v3.1.0.tar.bz2`, sherpa-onnx release asset 830329595 | 47,559,669 B; `945eb4c4a7e620c10ec26d85976b8c9a4221c5d739e01260893acecc0fa81f1f` | Upstream MFA acoustic model and English dictionary declare CC BY 4.0 and have repository LICENSE files. sherpa-onnx code is Apache-2.0; MFA code is MIT and is not used. | Archive and contents verified by download. Archive has no license file or per-file attribution, despite README CC BY 4.0. Packaging script also uses separately hosted `lexicon-en-us.txt` (6,305,773 B; upstream release-reported SHA-256 `8b67ae549a465eee78f92ecb74644ad90c3c58ce65f19c68baf85878a10ef73a`; not downloaded); its provenance/license is unestablished. Bundled `en.wav` (184,608 B; SHA-256 `148b936b43ce7c546a866e64da059f0458aee2d65e617f16e9d94f06e8d99ed6`) origin/license is unestablished and it is not needed by the adapter. The sherpa-onnx native code imports `onnxruntime.dll` by name; the sherpa-onnx-core wheel supplies a build with that name, but which DLL the loader binds in-process was not tested ([#105 U8](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions)). The U5 restriction applies to that sherpa-onnx-core build. Archive/word-list/test-audio rights and complete notice compliance need review. |
| MFA archive contents | `final.alimdl` 50,106,787 B, `1780c629972e968a2fc4a7808c0076945df62865a0acb6ad09a02feed8d74edf`; `lda.mat` 14,575 B, `096f0a38207a5b58d9f5f36fa64440d26f1de7da9598acfdd7685809f08a9ffc`; `lexicon.txt` 1,104,823 B, `eb38afd9a6fceceb8164463ac7c2d3713ef63eb24e19c9e340b440877ead072a`; `meta.json` 4,294 B, `84cba5f36f0c9dd2d84e4bce4df41f07d3fa3957bd980094f31a433786a28451`; `phones.txt` 650 B, `e3b177d34ccb13730032fb008c48e056b27a2cefadb4af01a9562a74b2433da9`; `README.md` 2,545 B, `6c9559727f3277c05333f21e7b021838d158a19b295e77d2e7a8e5b4450e88ff`; `tree` 468,787 B, `71d2741b42fe55707ca41d908d6157bc94c6171623b156f71274b13ecb6dade7` | MFA CC BY 4.0 applies to upstream acoustic/dictionary components as declared; does not settle all repackaged content. | The v2.0.3 packaging script builds the lexicon from MFA dictionary pronunciations restricted/unioned with keys from the separately hosted word list; pronunciations come from the MFA dictionary. |

For NeMo, ONNX I/O was verified with ONNX Runtime: `audio_signal` float32
`[B,80,T]` mel input (preprocessing is not in the graph), `length` int64, and
`logprobs` `[B,T',1025]`, blank ID 1024. The
[NeMo adapter](../src/muteinous/infrastructure/inference/nemo_ctc.py) uses
project-owned feature extraction and unigram tokenization. **Local observations,
not reproducible from this PR's harness:** during adapter development,
throwaway scripts compared the tokenizer with SentencePiece 0.2.3 on 42,390
words with zero mismatches, and checked greedy decoding on a 3.8-second speech
clip, which both precisions decoded correctly. SentencePiece was used only in a
throwaway environment, not added as a project dependency. A review found and
corrected a mis-scaled filterbank.
The adapter currently clamps CTC end times to clip duration with
`min(end * frame_seconds, len(samples) / 16000)`; this boundary repair needs
the explicit policy disposition described in the adoption proposal.

The MFA adapter uses the locked sherpa-onnx 2.0.3 `ForcedAligner` API and no
extra runtime; its native API has no provider/thread controls and is CPU-only.
An older `csukuangfj/sherpa-onnx-nemo-ctc-en-conformer-small` export at
`808a1d9d688b060b008b4fb50817e0b1cb51e572` declares Apache-2.0 for an NVIDIA
CC BY 4.0 original. It was not used, and the license conflict is unresolved.
The MFA adapter code checks the configured OOV phone and withholds timing
when that phone overlaps a word; unknown words map to `spn`, and all-unknown
clips return no tiers. Words whose potentially spoken edge symbols were
stripped (such as `C++`) are also untimed by both candidate adapters; baseline
does not share that policy. Silence with words raises a native failure mapped
to `ClipAnalysisError`. See the [MFA adapter](../src/muteinous/infrastructure/inference/mfa.py)
and shared [symbol policy](../src/muteinous/infrastructure/inference/symbol_policy.py).

Surveyed alternatives (read-only; licenses from GitHub/HF API in 2026-12):
facebook wav2vec2 is Apache-2.0 but has no official ONNX; NVIDIA NeMo code is
Apache-2.0 while Parakeet CTC models are CC BY 4.0, larger and without official
ONNX; Qwen3 ForcedAligner is Apache-2.0 but large PyTorch; FuseAlign is
Apache-2.0, safetensors/GGUF and unevaluated; WhisperX is BSD-2-Clause and uses
PyTorch wav2vec2 aligners; ctc-segmentation is Apache-2.0 algorithm code only;
MFA is MIT code with the same candidate models; Gentle is MIT/Kaldi and aged.
Exclude torchaudio MMS_FA weights (Meta MMS CC BY-NC-4.0), aeneas (AGPL-3.0)
and Meta MMS-300M (CC BY-NC-4.0); Parseh's model is a third-party XLSR
derivative. None surveyed surpassed the shortlist on clear licensing, ONNX
availability and size. A local re-export from the Apache-2.0 facebook original
could resolve the baseline conversion-provenance gap, but the maintainer
decided on 2026-12-06 that it is not authorized; hosting is not authorized.

## 4. Method

The local [research harness](../benchmarks/aligner_replacement/README.md)
compared four backends on the same audio and ordered word lists. Synthetic
truth comprised 180 clips / 780.8 seconds made by concatenating separately
SAPI-synthesized words, with energy-trimmed word spans. Truth is exact for that
construction, but trimming can cut quiet phoneme tails or retain reverberation;
it is not human phonetic timing ground truth. Parakeet transcript measurements
used the same audio with Parakeet-recognized word lists. Signed bias is
predicted minus truth.

Hardware/runtime: AMD Ryzen 9 9900X, 12C/24T, 31.6 GB RAM, Windows 11, CPU
only; ONNX Runtime 1.32.0 providers `[Azure, CPU]`, sherpa-onnx 2.0.3,
threads 4. The adapters explicitly used CPU. GPU execution was not available.
Each aligner receives one warm-up pass followed by two measured passes.
RTF is per-pass wall time divided by audio duration (equivalently, total
measured wall time divided by audio duration times two); warm-up is excluded.
Tables below report aggregates only; no clip-level results are included.

## 5. Results

**A. Synthetic known transcript** (coverage = words with timing; absolute
errors in ms, median/p90/p99; thresholds are percent within stated error):

| Backend | Coverage | Onset bias; abs error; within 50/100/200 ms | End bias; abs error; within 50/100/200 ms | Invented-name coverage | RTF; wall (2 measured passes) |
| --- | --- | --- | --- | --- | --- |
| wav2vec2 baseline | 1.000 | +18.5; 20/68/110; 78.2/98.0/100% | -55; 55/110/130; 43.7/84.7/100% | 1.0 (median onset/end error 29/38.5) | 0.0275; 42.9 s |
| MFA | 0.879 (1123/1278) | -19; 19/28/36; 100/100/100% within 50/100/200 ms | -8; 9/20/39; 100% within 50 ms | 0.0 (118 invented words untimed) | 0.0047; 7.3 s |
| NeMo FP32 | 1.000 | 0; 23/56/140; 86.4/97.2/100% | -104; 104/238/344; 29.5/48.0/82.9% | 1.0 (median onset/end error 24.5/36) | 0.0049; 7.6 s |
| NeMo INT8 | 1.000 | 0; 23/56/140; 86.6/97.3/100% | -104; 104/238/344; 29.5/47.7/82.9% | 1.0 | 0.0046; 7.2 s |

NeMo's 40 ms frame mapping uses the left-edge convention. Synthetic median
onset bias of 0 ms supports the convention for this test construction; it
does not independently calibrate the phase. CTC ends are early because
alignment ends at the last emitted frame, as with the baseline mechanism.

**B. Parakeet word lists.** Parakeet recognized 1,118/1,278 words exactly
(accuracy 0.8748, WER 0.1401, substitutions/deletions/insertions 160/0/19).
On exactly matched words, Parakeet-word-list metrics closely track Table A.
Largest observed differences include NeMo FP32/INT8 onset p99 at 149/149 vs
140 ms and NeMo end bias at -108.5/-110 vs -104 ms (FP32/INT8). Other values: baseline onset
absolute error 20/69/110 and end bias -56 ms; MFA matched-word coverage 0.970,
onset 19/27/36, end 9/20/40. Whisper/whisper.cpp was
not measured; engine independence follows the Aligner contract, not a Whisper
measurement.

**C. Memory and scaling.** MiB; load RSS delta / steady RSS / peak working set
for fresh subprocesses over 180 clips:

| Backend | Load delta / steady / peak | Model artifact footprint |
| --- | --- | --- |
| wav2vec2 | 372.4 / 482.6 / 621.3 | 377,911,891 B |
| MFA | 80.3 / 151.0 / 215.1 | acoustic model 50.1 MB, plus lexicon 1.1 MB and tree 0.47 MB |
| NeMo FP32 | 78.5 / 157.7 / 189.6 | 60.1 MB |
| NeMo INT8 | 52.0 / 131.1 / 158.2 | 27.4 MB |

**Local observation, not reproducible from this PR's harness:** NeMo adapter
peak RSS at 10/30/60/120-second synthetic clips was 166.8/219.7/
384.9/1297.1 MiB FP32 and 158.9/209.5/371.2/1287.6 MiB INT8. This full-
attention growth motivates the 30-second research cap; baseline and MFA have
120-second research caps, not qualified duration claims. NeMo was about 5.6x
faster than baseline for FP32 (RTF 0.0049 vs 0.0275), INT8 about 6x (0.0046);
MFA about 5.9x. A full-run repeat
had identical timings for all four backends; wall-time variation was under 6%.
The duration-series values came from throwaway scripts during adapter
development, not committed harness commands.

**D. Shared-instance equivalence.** One four-thread instance versus sequential,
40 clips: baseline timings identical (1.94x speedup); NeMo FP32 identical
(2.13x), INT8 identical (2.11x); MFA was not identical. MFA diagnostics over
40 clips found fresh-per-clip, two-pass shared-instance and reversed-order
results differed from one another on 10-20 clips (13-28 words), by 10-30 ms
(1-3 frames). Repeating one clip ten times on one instance was stable. Cause
is unverified and not shown to be thread-related; MFA cannot be assumed
deterministic for stored signatures until explained.

**E. Forced words on non-speech.** Seven words (thank you / hello world / oh /
yeah okay) across 30 silence, white-noise and vocal-effort-like-noise clips
gave 210/210 timed words with no failure for baseline and both NeMo variants.
Mean scores were -5.16, -13.0 and -13.3 respectively; scores are neither
comparable across models nor calibrated. MFA timed 0/210 and raised
`ClipAnalysisError` on all 30 clips. CTC candidates and baseline do not
suppress timings on non-speech themselves; that responsibility belongs to
recognition and gating stages.

### F. Local real audio (aggregates published with maintainer approval, 2026-12-06)

The audio comprised a locally installed commercial game's English voice lines
(read-only) and its sound-effect clips: 150 voice clips (seed 1), 333.7 seconds
total, and 60 sound-effect clips (seed 1). The voice clips used production
audio preparation. Parakeet returned words for all 150 voice clips: 842
recognized words and no recognizer failures. Runs used four threads on CPU.
Per-clip data and raw outputs stay local. This section's aggregate runs had no
human-reference timing, so they make no accuracy claim; they report coverage,
failures, speed, and agreement between backends only.

**Table F1. Voice-clip timing, coverage, failures, and speed**

| Backend | Recognized/timed words | Timed fraction | Failed clips | Over-cap (NeMo cap 30 s; baseline/MFA cap 120 s) | Wall (2 measured passes, s) | RTF |
| --- | --- | --- | --- | --- | --- | --- |
| wav2vec2 baseline | 842/842 | 1.000 | 0 | 0 | 19.16 | 0.0287 |
| MFA | 842/700 | 0.831 | 20 (13.3%) | 0 | 3.62 | 0.0054 |
| NeMo FP32 | 842/842 | 1.000 | 0 | 0 | 3.71 | 0.0056 |
| NeMo INT8 | 842/842 | 1.000 | 0 | 0 | 3.48 | 0.0052 |

MFA left 142 words untimed: 28 were classified out-of-lexicon on clips that
aligned, and 114 occurred on the 20 clips that raised `ClipAnalysisError`.
The cause of those whole-clip native failures was not diagnosed.

**Table F2. Pairwise timing agreement on matched timed words**

Differences are absolute milliseconds. Span IoU is median intersection over
union. Each pair is ordered as median/p90.

| Backend pair | Timed word pairs | Onset difference (ms) | End difference (ms) | Median span IoU |
| --- | --- | --- | --- | --- |
| MFA vs wav2vec2 | 700 | 50/140 | 40/160 | 0.61 |
| NeMo FP32 vs wav2vec2 | 842 | 20/80 | 60/220 | 0.33 |
| NeMo INT8 vs wav2vec2 | 842 | 20/80 | 60/220 | 0.33 |
| NeMo FP32 vs MFA | 700 | 60/150 | 110/330 | 0.22 |
| NeMo INT8 vs MFA | 700 | 60/150 | 110/330 | 0.22 |

NeMo INT8 and FP32 were identical to the shown precision. Agreement is not
accuracy: NeMo onset agrees closely with the baseline (median 20 ms), while
ends differ more (median 60 ms; the models use different CTC end-of-spike
conventions). MFA spans agree more with the baseline (median IoU 0.61) than
NeMo's do (0.33); MFA-vs-NeMo agreement is lowest (0.22). The full-word spans
may explain this pattern, but that remains a hypothesis. This real-audio stage did not
reveal a NeMo-candidate failure mode missed by the synthetic corpus, but it
cannot establish accuracy.

**Table F3. Non-speech sound-effect control**

Parakeet returned words for 22 of 60 presumed non-speech sound-effect clips
(36.7%; 25 words). This is recognizer output on presumed non-speech (not
human-verified), not an aligner property.

| Backend | Timed words | Failed clips |
| --- | --- | --- |
| wav2vec2 baseline | 25/25 | 0 |
| NeMo FP32 | 25/25 | 0 |
| NeMo INT8 | 25/25 | 0 |
| MFA | 14/25 (0.56) | 5 of 22 |

The five MFA failures raised `ClipAnalysisError`. In real English voice clips,
MFA left 16.9% of recognized words untimed and failed 13.3% of clips. MFA's
real-audio gaps are consistent with out-of-lexicon words; the 20 whole-clip
native failures are undiagnosed, and their link to invented names is not
established. Aggregates were approved for publication by the maintainer on
2026-12-06. No transcripts or per-clip results are published.

Parakeet-list, memory, non-speech and shared-concurrency evidence also includes
local runs whose raw outputs are not committed; aggregate JSON remains local.

### G. Maintainer listening check (2026-12-06)

One listener, the maintainer, made a blind, per-line comparison of 30 voice
lines from the same local real audio, with one target word per line. Targets
were words of at least four letters, except that profanity was preferred and
exempt from the length rule; only two profanity targets were available.
Selection required at least 250 ms of baseline span, except profanity targets
needed only 150 ms. These thresholds slightly favored the baseline.
Each aligner's exact span was replaced by a beep or silence. No
[D34](architecture/decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)
safety margins were used. The three versions were current wav2vec2, raw NeMo INT8,
and a research-only NeMo INT8 trial with a 104 ms end extension capped at the
next word's start; the trial is not in production source.

**Correction (2026-12-07):** These figures replace the first recorded version,
which was wrong because the summary used one label-to-aligner map even though
labels were shuffled separately for each line. The saved answers were
recomputed. The figures in sections 5H and 5I are unchanged.

**Table G1. Corrected listening-check totals**

| Total measure | wav2vec2 | NeMo INT8 raw | NeMo INT8 end-extended |
| --- | ---: | ---: | ---: |
| Median muted length (ms; one-off script on saved per-line spans) | 410 | 260 | 332 |
| Target word completely gone | 1 | 0 | 0 |
| Part left at start only | 3 | 1 | 7 |
| Part left at end only | 3 | 1 | 2 |
| Parts left at both ends | 23 | 15 | 10 |
| Most of the word left | 0 | 13 | 11 |
| Neighbouring word damaged (any side; all were the word after) | 1 | 1 | 1 |

The neighboring-word count is a separate flag and can overlap the word-left
categories. The word-left categories total 30 for each version.
The median muted lengths were computed by a one-off script from saved per-line
spans, not by the committed summary command.

| Paired comparison (better / worse / same) | Totals |
| --- | --- |
| NeMo INT8 raw vs wav2vec2 | 1 / 17 / 12 |
| NeMo INT8 end-extended vs wav2vec2 | 5 / 14 / 11 |
| NeMo INT8 end-extended vs NeMo INT8 raw | 8 / 0 / 22 |

For each pair, the counts are how often the first version was judged better,
worse, or the same as the second.

Interpretation is limited. With bare spans and no margins, all three versions
usually left part of the target audible. The current aligner was clearly better
than raw NeMo: NeMo left most of the word on 13 lines, while the current
aligner did so on none. The end extension helped NeMo (better on eight lines
and worse on none compared with raw NeMo), but did not close the gap with the
current aligner. This agrees with the hand marks in section 5H. No
[D34](architecture/decisions-audio-editing.md#d34--user-configurable-beforeafter-censorship-safety-margins)
safety margins were used, so this does not test the product behavior as
designed. [D35](architecture/decisions-audio-editing.md#d35--limit-audio-censorship-safety-margins-to-segment-boundaries)
limits margins at segment boundaries. Neighbor-word damage was rare with bare
spans; damage after applying margins remains unmeasured. The comparison is
limited and is not the hand-marked reference required before switching;
section 5H adds marks for these targets, and section 5I records confirmation
listening on unheard lines.

The maintainer approved recording these totals on 2026-12-06. No individual
line data is recorded. This check led to the hand-marking exercise in section
5H, which can inform the still-open D34 default margins and how they apply
under D35 segment-boundary limits; it does not decide the defaults.

### H. Hand-marked boundaries and cutting rules (2026-12-06)

The maintainer hand-marked the start and end of each of the same 30 target
words while hearing a beep. Marked length had a 637 ms median (321 ms minimum,
1321 ms maximum). Nineteen targets were the last word in their line and 11
were mid-line (not the final word). As in section 5G, selection required at
least 250 ms of baseline span, except profanity targets needed only 150 ms.
These thresholds slightly favored the baseline. One listener and 30 targets
are limited evidence. The hand marks were collected with a throwaway local
page that is not committed.

**Table H1. Raw aligner boundaries compared with the hand marks**

Values are median / p90 milliseconds. Start margin is the amount needed before
the aligner start to reach the hand-marked start, clipped at zero. End-early
error is relative to the hand-marked end.

| Aligner | Start margin needed (ms) | Ends early (ms) | Whole word covered without margins |
| --- | ---: | ---: | ---: |
| wav2vec2 | 55 / 103 | 138 / 264 | 0/30 |
| NeMo INT8 raw | 80 / 120 | 299 / 519 | 0/30 |
| NeMo INT8 end-extended trial | Not measured | 195 / not reported | 1/30 |

The end-extended trial added 104 ms and stopped at the next word's start. It
was research-only. The p90 raw-span values in Table H1 come from local run
outputs. The much earlier raw NeMo ends on these acted voice lines
were not seen to the same degree in the synthetic isolated-word corpus
(NeMo's synthetic median end bias was -104 ms versus -55 ms for the baseline).
That difference may mean acted lines hold words longer; this is a hypothesis,
not a finding about all speech.

Rules in Table H2 were scored by
[`refine.py`](../benchmarks/aligner_replacement/refine.py) against these same
hand marks. Coverage means the marked word was covered within 10 ms. "Extra
audio" is audio removed outside the marked target; values are median / p90
milliseconds. It does not measure damage to a neighboring word. The medians
and margins in Table H1 were calculated with `summarize-marks` in
[`listen.py`](../benchmarks/aligner_replacement/listen.py).

**Table H2. Cutting-rule totals**

| Cutting rule | Aligner | Covered / 30 | Extra audio (median / p90 ms) |
| --- | --- | ---: | ---: |
| Own times, 150 ms before / 300 ms after | wav2vec2 | 27 | 121 / 337 |
| Own times, 150 ms before / 300 ms after | NeMo INT8 | 15 | 109 / 277 |
| End at next word start (or clip end), 100 ms before | wav2vec2 | 27 | 82 / 300 |
| End at next word start (or clip end), 100 ms before | NeMo INT8 | 25 | 84 / 280 |
| End at next word start (or clip end), 150 ms before | wav2vec2 | 29 | 121 / 310 |
| End at next word start (or clip end), 150 ms before | NeMo INT8 | 29 | 133 / 310 |
| From previous word end to next word start, 50 ms before | wav2vec2 | 30 | 121 / 356 |
| From previous word end to next word start, 50 ms before | NeMo INT8 | 30 | 180 / 378 |
| Quiet-point energy extension, 150 ms before / 300 ms after | wav2vec2 | 30 | 262 / 655 |
| Quiet-point energy extension, 150 ms before / 300 ms after | NeMo INT8 | 27 | 254 / 631 |

For the next-word rule with 150 ms before, both aligners covered 18/19 final
words and 11/11 mid-line words (not final words). This rule gave similar
results for both aligners on this sample. It suggests the cutting rule may
matter more than the aligner choice here, but the rules were chosen after
viewing these same 30 marks, not on held-out lines. This is not independent
confirmation.

Long pauses could make a next-word rule mute a large amount of audio, including
in longer movie or audiobook material, unless a maximum length is set. That
maximum and the rule itself need a separate maintainer design decision. The
quiet-point rule had a bug in its first version, fixed before these totals
were produced.

### I. Confirmation listening on unheard lines (2026-12-07)

The maintainer approved recording these aggregate results. One listener (the
maintainer) rated 30 voice lines in the same game audio, not heard in the
earlier rounds. Each line had one target, and the two aligners were presented
blind. For newly selected lines 4-30, targets were mid-line (neither the first
nor the final recognized word), selected from longer content words; two
targets were profanity. The
three retained lines were not re-checked against the selection rules. They
came from a generation with defective target selection, corrected before
rating continued. Those targets were valid words; one was 10 ms below the span
threshold.

The rule started 150 ms before the aligner's word start and ran to the next
timed word's start, but never ended before the target's own timed end. There
was no maximum run-on length.
No rating used the legacy "side not recorded" value. Damage answers were no,
before, or both; the word-after counts therefore come from "both" answers.
There were 60 aligner-line results (30 per aligner) but 58 distinct versions;
on two lines both aligners produced identical cuts, shown once.

| Outcome | wav2vec2 | NeMo INT8 |
| --- | ---: | ---: |
| Target completely gone | 29/30 | 28/30 |
| Word before damaged | 27/30 | 26/30 |
| Word after damaged | 2/30 | 2/30 |
| Clean: target gone and neither neighbor damaged | 3/30 | 3/30 |
| Median muted length | 700 ms | 670 ms |
| Median beyond own timed span | 250 ms | 290 ms |

The target was completely gone on 29 of the 30 wav2vec2 lines and 28 of the
30 NeMo INT8 lines.

For three clean results out of 30, the Wilson 95% interval is about
3.5%-25.6% for each aligner. In the paired comparison, both were clean on one
line, only wav2vec2 was clean on two, only NeMo was clean on two, and neither
was clean on 25. Across the 58 distinct versions rated, the target was gone
in 55 and the preceding word was damaged in 51.

The results are consistent with ending at the next word start for removing the
target; it also removed a median 250-290 ms beyond the aligner's own span, and
adopting it needs separate design approval. The 150 ms head start was too large
and clipped the preceding word almost every time. The marks in
section 5H show that aligner starts are late by varying amounts. A fixed head
start therefore trades leftover target audio against clipping the previous
word. Finding a quiet gap before the word is one possible alternative, but is
untested. The aligners were even under this rule; NeMo's documented license
chain, speed, and size remain advantages, but these results do not establish
equal timing accuracy. The listener, one source, 30 lines, and a rule chosen
from earlier data limit the result.

## 6. Findings against Issue #116 questions

- **Artifact and license:** Exact files/hashes, declared licenses and gaps are
  in section 3. NeMo's conversion chain, hashes and attribution requirements
  are more concrete than baseline's undeclared converted artifact. MFA's
  package has unresolved bundled-content provenance/notices. Neither research
  evidence nor a declared license is legal clearance; independent legal review
  remains required.
- **Admission checks:** Synthetic known-transcript scoring favors NeMo coverage
  and speed over baseline, while the baseline has less early end bias in that
  isolated-word test. Hand-marked acted lines in section 5H show a larger
  NeMo-to-baseline difference in early ends (299 ms vs 138 ms median). The
  reason is unknown; acted lines holding words longer is a hypothesis. MFA is
  precise on covered words but misses invented names. Parakeet transcript
  scoring suggests alignment metrics persist on exactly matched recognized
  words, but does not assess all transcript errors. Section 5I records the
  confirmation listening totals; the test remains limited to one listener,
  one source, and 30 lines, and its rule was chosen from earlier data.
  Silence/vocal-effort controls show only MFA
  refuses the forced non-speech word list; this is not a complete speech-gate
  qualification. NeMo INT8 aligner CPU RTF was about 0.0046 on the synthetic
  corpus versus 0.0275 for the baseline (about 6x faster), and 0.0052 on real
  voice clips versus 0.0287 for the baseline (about 5.5x faster), with four
  threads. No full-scan aligner timing was measured. The #82 full-run figure is
  38,105.991 audio seconds (about 10.6 hours), not 8.4 hours, so no 8.4-hour
  scan-time estimate is stated here. The maintainer's 2026-12-06 reading is
  that the aligner's device-placement gate
  is satisfied by verified CPU-only placement on all vendors, making
  CPU/GPU agreement not applicable to the aligner, not waived. The production
  construction check must reject non-CPU placement with `PlacementError` on
  AMD, Intel, and NVIDIA machines (the vendor-specific wording is historical).
  The subsequent [CPU-only amendment](architecture/decisions-amendments-december.md#amendment-2026-12-08-speech-recognition-and-context-judgment-run-on-the-cpu) supersedes the GPU recognizer and #78 vendor qualification; retain the CPU placement/refusal safeguard. Memory and speed are measurements
  in section 5, not cross-platform guarantees.
- **Invented names:** Both NeMo variants and baseline timed all synthetic
  invented names. MFA withheld all such timings because its lexicon maps
  unknown words to a generic phone. In the approved local real-audio
  aggregates, MFA timed 700/842 recognized words (0.831), leaving 142 untimed
  (28 out-of-lexicon on aligned clips and 114 on 20 failed clips); its
  `ClipAnalysisError` rate was 20/150 (13.3%). The whole-clip failure cause
  was not diagnosed. NeMo FP32 and INT8 each timed 842/842 words with no
  failures. These figures are not accuracy evidence.
- **Parakeet and Whisper / ASR-D01:** Parakeet-provided ordered words were
  measured (section 5). Whisper was not. Since alignment takes the supplied
  ordered word list independently of the recognizer, Whisper compatibility is
  an interface-level expectation, not demonstrated performance.
- **Runtime and #97/#110:** Baseline and NeMo use the project's locked ONNX
  Runtime CPU wheel; NeMo therefore does not add a runtime. MFA uses the
  sherpa-onnx bundled runtime and its native API exposes no provider/thread
  settings. The separate #93 context-model research recommends plain ORT; #97
  and #110 are dependent implementation/combined-footprint work. Thus MFA alone
  could remove the separate ONNX Runtime wheel for the aligner, but would not
  remove ONNX Runtime from the application if the #93 plain-ORT recommendation
  is adopted. The sherpa-onnx native code imports
  `onnxruntime.dll` by name; the sherpa-onnx-core wheel supplies a build with
  that name, but which DLL the loader binds in-process was not tested
  ([#105 U8](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions)).
  The U5 restriction applies to that sherpa-onnx-core build.
  The sherpa and ONNX Runtime Windows
  builds' provenance/notices and co-process loader behavior have separate
  unresolved gates in [#105 evidence](speech-runtime-provenance-evidence.md#the-two-onnx-runtime-builds).
- **#82 shared-instance design:** The observed baseline and NeMo equivalence
  supports further testing of a serial shared queue with bounded
  operation-local parallelism; it is not a concurrency guarantee. Bounded
  in-job workers were implemented in PR #119 for the current wav2vec2 aligner.
  A replacement aligner's shared-instance behavior and memory per worker,
  including the worker cap's memory assumptions, still need qualification.
  MFA's order-dependent results make it unsafe to assume a shared instance is
  equivalent. NeMo INT8 has the lowest per-run memory; NeMo FP32 and MFA are
  similar in steady RSS (157.7 vs 151.0 MiB), and all are well below the
  baseline.
- **D46 and precision label:** Any replacement changes aligner identity and
   therefore the stored-results signature under [D46](architecture/decisions.md).
   The maintainer's recorded 2026-12-06 decision was to correct the existing
   manifest's `int8` label for the FP32 baseline file together with the
   replacement signature change, so those two changes cause one invalidation.
   Its coordination with #82 `PREPARATION_IDENTITY` was superseded by the
   [later amendment](architecture/decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation):
   preparation version 2 shipped in PR #119, and the maintainer accepts that a
   replacement invalidates results again. Both replacement-related changes
   remain for a separately approved adoption step; this research changes
   neither.

## 7. Limitations and open gates

The following paragraphs retain the original study limitations and December 6–7 planning record as **historical evidence**, not a current action list. The current gates are listed below and in the [adoption proposal](aligner-adoption-proposal.md). In particular, the GPU/Whisper/vendor requirements, discretionary end clamp, automatic FP32 fallback and potential waiver of #104 do not apply under the recorded maintainer amendments.

Hand-marked boundaries and confirmation listening are available for 30
selected targets each, but both checks used one listener and the cutting rule
was selected using earlier data. The confirmation test found damage to the
preceding word on 51 of 58 rated versions with a 150 ms head start. Its
no-maximum run-on result does not qualify long pauses. The earlier blind
comparison omitted D34 margins. Neighbor-word damage after other margins is
unmeasured. Whisper path not measured; GPU recognizer vendor
qualification is not complete; no non-English qualification; long-clip
behavior not qualified beyond research caps; concurrency tested only on the
stated local workload; other platforms and hardware untested. The CPU-only
aligner placement gate is satisfied by the maintainer's 2026-12-06 reading,
not a waiver; the production construction check must reject non-CPU placement
with `PlacementError` on AMD, Intel, and NVIDIA machines. No full-scan aligner
timing was measured. MFA history dependence is unexplained. Legal review,
training-data rights/attribution and required notices remain open. NeMo end
time policy, long-clip handling, production placement-test coverage,
recognizer vendor qualification under #78, other-OS qualification, and
whether the hand marks and listening satisfy human-reference qualification
under #104 remains open for the maintainer. Other adoption gates remain.

Maintainer decisions recorded on 2026-12-06 and 2026-12-07 are detailed in the
[adoption proposal](aligner-adoption-proposal.md#decisions-recorded): the plan
is accepted, INT8 is the default with FP32 fallback, long audio uses qualified
overlapping windows or remains unaligned, a versioned end-time correction
(under review, see the adoption proposal) and
human-reference validation are required before switching, the aligner is
CPU-only with CPU/GPU agreement not applicable under the maintainer's reading
(not a waiver), GPU recognizer support is required across AMD, Intel, and
NVIDIA with vendor qualification under #78, the Whisper gate remains required,
the baseline precision label is corrected with the signature change, causing
one invalidation from those two changes; the earlier coordination with
`PREPARATION_IDENTITY` was superseded by the later amendment after preparation
version 2 shipped in PR #119, and the maintainer accepts a further invalidation
when a replacement is adopted. Local baseline re-export is not authorized, and
scope is English-only. Research is
complete for #116, and the muting-rule head start is follow-up outside that
scope. MFA is not pursued.

Historical proposed questions at the time of the study (superseded where answered or retired):

1. Decide whether to accept the adapter's end-time clamp as a documented
   boundary rule or replace it with D68-strict rejection.
2. Decide notice carriage (installer/UI attribution) and complete independent
   legal review; approve any product acquisition/distribution of artifacts.
3. Give the explicit go-ahead to begin implementation and a separate go-ahead
   for acquisition of `whisper.cpp` and its 574 MB model.
4. Decide whether the hand marks and listening satisfy the required
   human-reference validation. Complete the Whisper-path check (GPU recognizer
   followed by CPU aligner); its tool/model acquisition go-ahead remains
   separate. Complete GPU recognizer vendor qualification under #78. Production
   aligner placement refusal on non-CPU placement must be tested on AMD, Intel,
   and NVIDIA machines. Only local data and aggregate summaries are permitted.
5. As a follow-up outside #116, decide the head-start value under D34, whether
   to test a quiet-gap start, whether to cap run-on length, and whether ending
   at the next word start becomes a muting design decision. Maintainer approval
   and a decision-log entry are required for that design decision.

### Current remaining gates

- NeMo INT8 remains a candidate; wav2vec2 remains the production baseline. Strict D68 validation rejects out-of-range timing; arbitrary end-time clamping is not approved. FP32 is a separately qualified and approved alternative, not automatic fallback.
- Complete #104 with authorized held-out human-reference transcripts and timing/boundaries under 120-D03 C. Existing marks and listening do not satisfy that gate. [PR #136](https://github.com/heaje/muteinous/pull/136) merged the [protocol](speech-qualification-protocol.md) and offline tools, not the human-task interface or qualification results. The maintainer confirmed listening cut usability in place of hand-placed boundaries for #104; it does not establish millisecond accuracy, and [#120 reviewer confirmation](https://github.com/heaje/muteinous/issues/120#issuecomment-7625978571) is outstanding. Held-out evaluation is blocked by [#162](https://github.com/heaje/muteinous/issues/162); verify NeMo runner support and freeze criteria first. The single-annotator, unblinded pilot remains provisional after the fade fix; no retest was chosen.
- Qualify overlapping windows, timing geometry, bounded memory, deterministic sequential/concurrent CPU execution, supported OS/hardware and CPU provider placement/refusal safeguards. No GPU path, vendor gate, Whisper, Vulkan or WebGPU acquisition/integration remains required.
- Complete applicable artifact provenance, notices and independent legal review; obtain separate research/verification readiness and explicit implementation authorization, then separate admission, acquisition and activation approval. #125 is completed without runtime consolidation; #110 remains separate.
- #124 owns bounded censorship-boundary research, not a replacement for alignment accuracy or approval of a production edit policy. Preserve material adverse findings and coordinate #99/#108.

## 8. Reproduction

Use the [harness README](../benchmarks/aligner_replacement/README.md) for
commands and modes. Keep models, synthetic WAVs, transcripts and raw outputs
outside the repository. Substitute local placeholders such as `<research
dir>`, `<models>`, `<mfa>` and `<nemo>`; the harness does not download models.
For example, the documented PowerShell commands use
`.venv\Scripts\python.exe benchmarks\aligner_replacement\synth_corpus.py --out <research dir>\synthetic --seed 1 --count 180`
and
`.venv\Scripts\python.exe benchmarks\aligner_replacement\evaluate.py --synthetic <research dir>\synthetic --models-root <models> --mfa-dir <mfa> --nemo-dir <nemo> --raw <research dir>\raw.jsonl --aggregate-out <research dir>\aggregate.json`.
The README describes Parakeet transcript, memory, shared-instance and
non-speech modes. Real audio remains local; publish only
maintainer-approved aggregates, and keep per-clip data local.

## 9. Checkpoint

Research was done against base
`4d247dbc64e67be7e67d123160f6c40ddc539eb7`. On 2026-12-07, the branch was
rebased onto main at `f12aeae`, including [#118](https://github.com/heaje/muteinous/pull/118)
and [#119](https://github.com/heaje/muteinous/pull/119). Measurements were not
rerun after the rebase; they used audio preparation version 1, which PR #119
replaced with version 2. As the [2026-12-06 amendment](architecture/decisions-amendments-december.md#amendment-2026-12-06-speech-analysis-worker-cap-performance-settings-and-resampler-activation)
records, tested outputs were bit-identical at 48, 24 and 16 kHz (16 kHz
evidence is synthetic noise only); at 44.1 and 22.05 kHz the maximum observed
float32 difference was 1.49e-8. See [PR #117](https://github.com/heaje/muteinous/pull/117).

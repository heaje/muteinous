# Aligner replacement research - Issue #116 — method provenance

[Parent record and current limitations](aligner-replacement-evaluation.md) · [Documentation portal](README.md)

Retained detailed research/evidence from the parent record. This relocation establishes no new qualification, adoption, execution or legal authorization. Read the parent record and current canonical decisions for the controlling requirements.

**Superseded 2026-12-17:** Historical statements that legal review remains a prerequisite are not current gates. See the [per-artifact maintainer licensing amendment](architecture/decisions-amendments-december.md#amendment-2026-12-17-per-artifact-maintainer-licensing-decision); the maintainer makes and records the exact-artifact admission/distribution decision without waiving obligations or claiming legal clearance.

## 3. Candidates and provenance

Sizes and SHA-256 values below distinguish locally verified downloaded bytes
from upstream-reported values. "Declared" licenses are evidence, not legal
clearance. The
baseline ONNX hash and FP32 finding are documented in [#105 evidence](speech-runtime-provenance-evidence-artifact-details.md#pinned-identity-manifest-versus-recomputed).
[#105 F1 establishes this exact file is FP32](speech-runtime-provenance-evidence-artifact-details.md#static-onnx-parse-of-the-pinned-modelonnx),
and U4 records the manifest label discrepancy.

| Candidate/artifact and revision | Size; SHA-256 | License and notices | Evidence status and remaining obligations |
| --- | --- | --- | --- |
| Baseline `onnx-community/wav2vec2-base-960h-ONNX` ONNX `model.onnx`, `729c1a6730fb549c20a1c73a3d3f96f11020225e` | 377,911,891 B; `00b7cc69516c1ab63c429e63a2b543e4d42bb77441ec5b98ee935de175b00de1` | Converted repository has no license declaration/file. README says automatically converted from `facebook/wav2vec2-base-960h` using the conversion Space. Source card at `22aad52d435eb6dbaf354bdad9b0da84ce7d6156` declares Apache-2.0; source tree has safetensors/PyTorch, no official ONNX. | Bytes/hash verified; conversion provenance and converted-weight rights unresolved. #105 F1 establishes this exact file is FP32; U4 records the manifest label discrepancy (`int8`). Do not infer that source-model Apache metadata clears converted weights. |
| NeMo FP32 `branchkit/nemo-ctc-en-conformer-small-onnx`, `model.onnx`, revision `4b77ce39fd7da7f1c6ea3418f97c20a4306b2145` | 60,136,330 B; `1088fc73ce8bd7dc39ccd72e36693bb574c47959fb5b60c930596f9daa255fbb` | BranchKit and NVIDIA source declare CC BY 4.0. NVIDIA source: `nvidia/stt_en_conformer_ctc_small` revision `e5b9941cc1b0b8a08c29b31a111c674f3040a80f`; `.nemo` SHA-256 `f9af79844c7160b3668f373cd62dbf28b69df0e2e441c3b5e0f20159dd8c7088`. | Locally computed hashes of downloaded bytes match upstream-reported values; no independent second source (see ASR-D05). BranchKit documents NeMo 2.1.0 `EncDecCTCModelBPE.export()`, metadata additions and no retraining. Carry NVIDIA attribution, modification statement and license. Legal review, including training-data licensing, remains open. |
| NeMo INT8, same revision, `model.int8.onnx` | 27,419,471 B; `06828c7bc831e3d1be3a9c4aedcfd82d947e70e536dd2b01eb4e06712b462b86` | Same CC BY 4.0 source and notice obligations as FP32. README says dynamic ONNX Runtime quantization of MatMul weights to QUInt8; weights were not retrained. | Download/hash verified; [measurements](aligner-replacement-evaluation-measurements.md#5-results) closely match FP32. Same legal gates apply. |
| NeMo supporting files, same revision | `tokens.txt`: 11,611 B, `1adce7866285e6a4aac6208b120d5b8e4302b7cae5f2ae541c343097773fd988`; `bpe.model`: 260,411 B, `d9b04033136c5d0413047fe94d2f0ab6cb088d292014bb076ee1700bdac545a9`; `bpe.vocab`: 26,947 B, `13d12e8b0fce5ad809774f53ddefb949b0b367b7217ec2e9875d32570030a095`; `README.md`: 2,730 B, `4b851fabc3430be1953de18dd82615deeb68a43d1f86ca61241b60e548612c8d` | As above. | Download/hash verified. NVIDIA `.nemo` tokenizer.model is byte-identical to `bpe.model`. Its config documents 80-band, 16 kHz log-mel input and unigram 1024-piece SentencePiece. Training data listed by NVIDIA includes LibriSpeech, Fisher, Switchboard-1, WSJ, NSC, VCTK, VoxPopuli, Europarl-ASR, MLS and Common Voice 7; data licensing is not assessed. |
| MFA `english-mfa-v3.1.0.tar.bz2`, sherpa-onnx release asset 830329595 | 47,559,669 B; `945eb4c4a7e620c10ec26d85976b8c9a4221c5d739e01260893acecc0fa81f1f` | Upstream MFA acoustic model and English dictionary declare CC BY 4.0 and have repository LICENSE files. sherpa-onnx code is Apache-2.0; MFA code is MIT and is not used. | Archive and contents verified by download. Archive has no license file or per-file attribution, despite README CC BY 4.0. Packaging script also uses separately hosted `lexicon-en-us.txt` (6,305,773 B; upstream release-reported SHA-256 `8b67ae549a465eee78f92ecb74644ad90c3c58ce65f19c68baf85878a10ef73a`; not downloaded); its provenance/license is unestablished. Bundled `en.wav` (184,608 B; SHA-256 `148b936b43ce7c546a866e64da059f0458aee2d65e617f16e9d94f06e8d99ed6`) origin/license is unestablished and it is not needed by the adapter. The sherpa-onnx native code imports `onnxruntime.dll` by name; the sherpa-onnx-core wheel supplies a build with that name, but which DLL the loader binds in-process was not tested ([#105 U8](speech-runtime-provenance-evidence.md#unresolved-items-and-restrictions); dated note 2026-12-23: the Parakeet recognizer's binding was later observed in the [2026-12-23 load-order test](speech-runtime-provenance-evidence-binary-review.md#two-runtime-load-order-test-2026-12-23-utc-210); MFA was not tested). The U5 restriction applies to that sherpa-onnx-core build. Archive/word-list/test-audio rights and complete notice compliance need review. |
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
The [results tables](aligner-replacement-evaluation-measurements.md#5-results) report aggregates only; no clip-level results are included.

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


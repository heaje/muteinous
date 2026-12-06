# Aligner replacement research — Issue #116

Status: incomplete research checkpoint; no candidate admitted.

The maintainer approved research acquisition of the three shortlisted variants
subject to provenance, licensing and notice checks; interchangeable classes
inside the application using its existing Aligner protocol; and staged
controlled testing followed by local real-audio and hardware qualification.
See [the authorization](https://github.com/heaje/muteinous/issues/116#issuecomment-7451006829).

## Composition boundary

The existing [Aligner protocol](../src/muteinous/core/speech/stages.py) is
unchanged. [Pipeline composition](../src/muteinous/infrastructure/inference/pipeline.py)
accepts an explicit backend description (model manifest, weight-free identity,
constructor) for planning and building. Omission selects the existing wav2vec2
backend, with the same manifest, identity, plan format and resource policy.
Recognizer selection remains independent. Planning requires an active model,
and construction refuses a mismatched pinned aligner or pipeline signature.
The alternate backend is an internal research entry point, not a user-facing
model selector. Use a separate research model-store root and never activate a
candidate in the normal application store. No candidate is in the production
model catalog; no dependencies or model files are added.

[Controlled tests](../tests/unit/infrastructure/inference/test_pipeline.py)
exercise the composition with both recognizer choices, pinned identity,
unchanged resource policy, and missing or mismatched activation. These are
contract tests, not actual inference measurements.

## Candidate interface and metadata review

### sherpa-onnx English MFA v3.1.0

The locked sherpa-onnx 2.0.3 [Python example](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/python-api-examples/forced-alignment-english.py)
and [binding source](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/python/csrc/forced-aligner.cc)
expose a model-directory/lexicon configuration, fresh stream per clip, and
phone/word intervals. Word-tier empty labels denote silence. The upstream
[implementation](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/csrc/forced-aligner-impl.cc)
maps unknown pronunciations to a generic phone; it returns no tiers when all
words are unknown. Its word labels alone therefore cannot establish reliable
word timings.

The experimental [MFA adapter](../src/muteinous/infrastructure/inference/mfa.py)
uses the existing Aligner contract, checks that returned nonempty word labels
match its input, preserves original recognition text and withholds times when
the model's unknown phone overlaps a word or potentially spoken symbols
were stripped (for example, C++). Remaining normalized tokens may still
assist alignment of neighboring words; the accuracy of those neighboring
timings requires qualification. Empty results preserve untimed words;
invalid output is a per-clip failure. It uses only the already pinned
runtime API; no candidate manifest or production registration. Controlled
[fakes](../tests/unit/infrastructure/inference/test_mfa.py) cover this policy,
not native alignment or concurrent-call safety. The 120-second cap is a
research ceiling, not evidence that the candidate handles clips of that
length. Actual normalization, timing, dictionary coverage and phone-tier
behavior require real qualification.

The [release asset](https://github.com/k2-fsa/sherpa-onnx/releases/tag/fa-models)
`english-mfa-v3.1.0.tar.bz2` (asset ID 830329595, 47,559,669 bytes) has
publisher-reported SHA-256
`945eb4c4a7e620c10ec26d85976b8c9a4221c5d739e01260893acecc0fa81f1f`.
The original [acoustic model](https://mfa-models.readthedocs.io/en/latest/acoustic/English/English%20MFA%20acoustic%20model%20v3_1_0.html)
and [dictionary](https://mfa-models.readthedocs.io/en/latest/dictionary/English/English%20MFA%20dictionary%20v3_1_0.html)
declare CC-BY-4.0. The pinned
[packaging script](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/scripts/mfa/en/v3.1.0/english-mfa/run.sh)
also consumes a separately hosted English word list and bundles a test WAV;
it retains an attribution README but does not copy a license file.
Repackaged lexicon/word-list and test audio terms, exact archive contents and
notice compliance remain unresolved. Do not treat the whole archive as
cleared or acquire it until the approved research acquisition conditions are
met. GitHub asset metadata is not a hash of locally inspected bytes.

### NeMo CTC small (FP32 and INT8)

[BranchKit conversion commit](https://huggingface.co/branchkit/nemo-ctc-en-conformer-small-onnx/commit/4b77ce39fd7da7f1c6ea3418f97c20a4306b2145)
and [model card](https://huggingface.co/branchkit/nemo-ctc-en-conformer-small-onnx)
declare CC-BY-4.0, identify the
[NVIDIA original revision](https://huggingface.co/nvidia/stt_en_conformer_ctc_small/tree/e5b9941cc1b0b8a08c29b31a111c674f3040a80f),
describe conversion and dynamic MatMul quantization and report hashes. The
original publisher's pinned tree also declares CC-BY-4.0. The model card
reports fourfold subsampling and a 1024-piece SentencePiece vocabulary;
ordinary sherpa-onnx recognition is not itself forced alignment. A CTC
candidate needs verified input features, tokenization, blank identity,
emissions and frame-to-time mapping. The locked dependencies do not include
a separately installed SentencePiece library. Verify whether the existing
runtime exposes the required features; do not silently acquire/adopt another
runtime. Exact pinned file sizes/digests and notice obligations must still be
verified, not inferred from rounded card sizes or a mutable main page.

The exact v2.0.3 [Python package exports](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/python/sherpa_onnx/__init__.py)
include a [SentencePieceTokenizer](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/python/csrc/sentence-piece-tokenizer.cc)
that consumes vocabulary and token-score JSON, not the binary NeMo tokenizer.
This is a possible way to avoid adding a dependency, but equivalence to
NeMo's tokenizer must be established with actual artifact/reference evidence.
The Python [features binding](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/python/csrc/features.cc)
exposes feature configuration, not a frame-extraction API. The
[offline NeMo model implementation](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/csrc/offline-nemo-enc-dec-ctc-model.cc)
passes transposed feature tensors and lengths into ONNX and uses model
metadata for normalization/subsampling. The
[Python stream binding](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.3/sherpa-onnx/python/csrc/offline-stream.cc)
returns recognition results rather than the full frame emissions needed for
forced alignment. Thus ordinary recognition timestamps cannot substitute
for forced alignment of Parakeet/Whisper's supplied words. Before implementing
the NeMo adapter, inspect the exact ONNX graph, tokenizer and reference
feature path; compare project-owned preprocessing against the source
implementation or qualify a separately authorized research dependency.
Do not introduce speculative feature extraction or an unapproved runtime.

The experimental
[NeMo CTC adapter](../src/muteinous/infrastructure/inference/nemo_ctc.py)
uses NumPy-only preprocessing and unigram Viterbi tokenization, with separate
feature/tokenizer policy versions in its weight-free identity. Its feature
implementation was checked against the conversion card's NeMo 2.1.0 reference
and the pinned ONNX oracle. NeMo's
[v2.1.0 filterbank source](https://github.com/NVIDIA/NeMo/blob/v2.1.0/nemo/collections/asr/parts/preprocessing/features.py)
uses a non-periodic Hann window, centered STFT, Slaney mel filters, log-power
features and unbiased per-feature standard deviation; the frame timestamp
assumption remains an uncalibrated 40 ms left edge.

On the local CPU, measured peak RSS was 166.8/158.9 MiB at 10 seconds,
219.7/209.5 MiB at 30 seconds, 384.9/371.2 MiB at 60 seconds, and
1297.1/1287.6 MiB at 120 seconds (FP32/INT8). The research cap is therefore
30 seconds; these are local measurements, not a portable resource guarantee.
On the 3.845-second MFA JFK clip, greedy decoding from both variants was
`ask not what your country can do for you ask what you can do for your country`.
This oracle and the synthetic RSS measurements do not establish human-reference
timing accuracy, concurrency safety, or redistribution clearance.

### Additional read-only candidates

- [Qwen3-ForcedAligner-0.6B](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B-hf)
  is published by Qwen under Apache-2.0 and predicts timestamps for supplied
  text. It is substantially larger than the shortlisted NeMo model and would
  require qualification of a different inference/tokenization path. No
  acquisition authorized.
- [Zyphra FuseAlign](https://huggingface.co/Zyphra/fusealign) declares Apache-2.0
  and publishes a word-presence probability as well as boundaries, useful
  for inaccurate ASR transcripts. The card describes 1.34 GB PyTorch and
  0.51 GB quantized GGUF artifacts, including additional components; runtime
  and combined licensing/footprint require separate review. No acquisition
  authorized.
- [Meta MMS-300M](https://huggingface.co/facebook/mms-300m) declares CC-BY-NC-4.0;
  exclude it and derivatives retaining that restriction.
- [Parseh's converted English aligner](https://huggingface.co/parseh/aligner-en)
  declares Apache-2.0 and includes a provenance record, but derives from a
  third-party XLSR model; not an original-publisher candidate. Its reported
  roughly 2.9 GB peak RSS on a 30-second generated clip is not a directly
  comparable benchmark. Read-only lead only; no acquisition authorized.

## Remaining comparison and gates

- Verify candidate artifact revisions, hashes, license and required notices
  before acquisition; record exact bytes and runtime versions. The preliminary
  shortlist in [#116](https://github.com/heaje/muteinous/issues/116#issuecomment-7450902180)
  is not clearance. Survey other commercially compatible original-publisher
  aligners. No upstream contact or hosting.
- Implement original candidate adapters only against verified interfaces;
  use the same prepared audio and ordered recognition words for each backend.
  Score aligned-word coverage, human-reference onset/end timing error and
  missing or incorrectly timed words, including invented names, silence,
  vocal effort and overlapping speech. Keep recognizer errors distinct from
  alignment failures; do not treat guessed timing as ground truth.
- Compare CPU/GPU agreement where supported, per-clip failures, duration
  limits, cancellation, sequential versus concurrent-call equivalence,
  wall time, real-time factor, and peak/steady memory. Use identical
  hardware, preparation, transcript and workload for paired comparisons.
  Record warm-up, repeats and actual provider placement. Keep real audio,
  identifiers, transcripts and per-clip results local. Publish only
  maintainer-approved aggregates.
- Preserve #82 provider-independent scheduling/preparation and qualify each
  candidate's shared-instance safety independently. Coordinate #104 natural
  speech qualification, #105 unresolved rights and binaries, and #97/#110
  context-model runtime and combined footprint.
- D46: do not change the existing wav2vec2 precision label or production
  signature in this research checkpoint. Coordinate the eventual replacement
  and precision correction at the separately approved adoption step; #82's
  independent preparation identity amendment remains its own obligation.
- No routine CI model downloads, no production model/runtime adoption or
  dependency changes, no redistribution clearance. Independent review and
  required locked checks remain gates. No measurements are claimed here.

## Checkpoint

Base: `4d247dbc64e67be7e67d123160f6c40ddc539eb7`.
Branch: `research/116-interchangeable-aligners`.
This change prepares the composition seam and first unadmitted MFA adapter.
NeMo adapters, binary acquisition, empirical comparison, independent review
and local locked
`task check` remain outstanding. See the draft PR for the exact pushed revision
and CI evidence.

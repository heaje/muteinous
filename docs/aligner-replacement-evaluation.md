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
This change prepares the composition seam only. Candidate adapters, binary
acquisition, empirical comparison, independent review and local locked
`task check` remain outstanding. See the draft PR for the exact pushed revision
and CI evidence.
